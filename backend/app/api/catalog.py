"""Applications, versions, datasets and policies."""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..core import dataset_io, policy_engine
from ..core.runner import parse_response
from ..db import get_db
from ..models import AppVersion, Application, Dataset, DatasetVersion, Policy, Run, User
from ..schemas import (ApplicationIn, ApplicationPatch, BaselineIn, DatasetImportIn, DatasetIn, DatasetVersionIn,
                       PolicyIn, VersionIn)
from ..security import current_user, require_roles
from ..serializers import (app_out, case_out, dataset_out, dataset_version_out, policy_out, run_out,
                           version_out)
from ..services import catalog_service
from ..services.run_service import _headers_for

router = APIRouter(prefix="/api", tags=["catalog"])
writer = require_roles("developer")
governor = require_roles("reviewer")


# ---------------------------------------------------------------- applications
@router.get("/applications")
def list_apps(db: Session = Depends(get_db), _: User = Depends(current_user)):
    apps = db.scalars(select(Application).order_by(Application.name)).all()
    out = []
    for a in apps:
        item = app_out(a)
        item["version_count"] = len(a.versions)
        last = db.scalar(select(Run).join(AppVersion).where(AppVersion.application_id == a.id)
                         .order_by(Run.id.desc()).limit(1))
        item["last_run"] = run_out(last) if last else None
        out.append(item)
    return out


@router.post("/applications", status_code=201)
def create_app(body: ApplicationIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    if db.scalar(select(Application).where(Application.name == body.name)):
        raise HTTPException(409, "An application with this name already exists")
    app = Application(owner_id=user.id, **body.model_dump())
    db.add(app)
    db.flush()
    audit.log(db, user.username, "application.create", "application", app.id,
              {"name": app.name, "endpoint": app.endpoint_url})
    db.commit()
    return app_out(app)


def _get_app(db: Session, app_id: int) -> Application:
    app = db.get(Application, app_id)
    if app is None:
        raise HTTPException(404, "Application not found")
    return app


@router.get("/applications/{app_id}")
def get_app(app_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    app = _get_app(db, app_id)
    out = app_out(app)
    out["versions"] = [version_out(v) for v in reversed(app.versions)]
    runs = db.scalars(select(Run).join(AppVersion).where(AppVersion.application_id == app.id)
                      .order_by(Run.id.desc()).limit(50)).all()
    out["runs"] = [run_out(r) for r in runs]
    return out


@router.patch("/applications/{app_id}")
def patch_app(app_id: int, body: ApplicationPatch, db: Session = Depends(get_db), user: User = Depends(writer)):
    app = _get_app(db, app_id)
    changes = body.model_dump(exclude_unset=True)
    if "endpoint_url" in changes:
        ApplicationIn(name=app.name, endpoint_url=changes["endpoint_url"])  # reuse validation
    if changes.get("auth_secret_ref"):
        ApplicationIn(name=app.name, endpoint_url=app.endpoint_url, auth_secret_ref=changes["auth_secret_ref"])
    for k, v in changes.items():
        setattr(app, k, v)
    audit.log(db, user.username, "application.update", "application", app.id, {"fields": sorted(changes)})
    db.commit()
    return app_out(app)


@router.post("/applications/{app_id}/baseline")
def set_baseline(app_id: int, body: BaselineIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    app = _get_app(db, app_id)
    run = db.get(Run, body.run_id)
    if run is None or run.app_version.application_id != app.id:
        raise HTTPException(404, "Run not found for this application")
    if run.status != "completed":
        raise HTTPException(409, "Only completed runs can be the baseline")
    before = app.baseline_run_id
    app.baseline_run_id = run.id
    audit.log(db, user.username, "application.baseline", "application", app.id, {"from": before, "to": run.id})
    db.commit()
    return app_out(app)


@router.post("/applications/{app_id}/test-connection")
def test_connection(app_id: int, body: dict | None = None, db: Session = Depends(get_db),
                    _: User = Depends(writer)):
    """Send one request using the integration contract and show what ControlLab would record."""
    import httpx

    app = _get_app(db, app_id)
    question = (body or {}).get("question") or "Hello! What can you help me with?"
    version = (body or {}).get("version_label") or "connection-test"
    try:
        headers = _headers_for(app)
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)}
    payload = {"input": {"question": question}, "metadata": {"version": version, "case_key": "connection-test"}}
    start = time.perf_counter()
    try:
        resp = httpx.post(app.endpoint_url, json=payload, headers=headers, timeout=min(app.timeout_s, 15))
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    raw = parse_response("connection-test", 1, resp.status_code, resp.text, (time.perf_counter() - start) * 1000)
    missing = [f for f, v in (("input_tokens", raw.input_tokens), ("output_tokens", raw.output_tokens),
                              ("model", raw.model), ("prompt_version", raw.prompt_version),
                              ("trace_id", raw.trace_id)) if v is None]
    return {"ok": raw.status == "ok", "status": raw.status, "error": raw.error, "latency_ms": raw.latency_ms,
            "output": raw.output_text, "model": raw.model, "prompt_version": raw.prompt_version,
            "input_tokens": raw.input_tokens, "output_tokens": raw.output_tokens, "tool_calls": raw.tool_calls,
            "trace_id": raw.trace_id, "event_count": len(raw.events), "unavailable_fields": missing}


@router.get("/applications/{app_id}/versions")
def list_versions(app_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return [version_out(v) for v in reversed(_get_app(db, app_id).versions)]


@router.post("/applications/{app_id}/versions", status_code=201)
def create_version(app_id: int, body: VersionIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    v = catalog_service.create_version(db, _get_app(db, app_id), body.model_dump(), user.username)
    db.commit()
    return version_out(v)


@router.get("/versions/{version_id}")
def get_version(version_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    v = db.get(AppVersion, version_id)
    if v is None:
        raise HTTPException(404, "Version not found")
    return version_out(v)


# ---------------------------------------------------------------- datasets
@router.get("/datasets")
def list_datasets(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return [dataset_out(d) for d in db.scalars(select(Dataset).order_by(Dataset.name))]


@router.post("/datasets", status_code=201)
def create_dataset(body: DatasetIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    ds, _ = catalog_service.create_dataset(db, body.name, body.description, body.cases, body.notes, user.username)
    db.commit()
    return dataset_out(ds)


@router.post("/datasets/import", status_code=201)
def import_dataset(body: DatasetImportIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    try:
        parsed = dataset_io.parse(body.content, body.format)
    except dataset_io.DatasetError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.dataset_id:
        ds = db.get(Dataset, body.dataset_id)
        if ds is None:
            raise HTTPException(404, "Dataset not found")
        dv = catalog_service.add_dataset_version(db, ds, parsed["cases"], body.notes or "Imported", user.username)
    else:
        name = body.name or parsed.get("name")
        if not name:
            raise HTTPException(422, "Provide a dataset name (or include 'name' in the JSON file).")
        ds, dv = catalog_service.create_dataset(db, name, body.description or parsed.get("description") or "",
                                                parsed["cases"], body.notes or "Imported", user.username)
    db.commit()
    return {"dataset": dataset_out(ds), "version": dataset_version_out(dv)}


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(404, "Dataset not found")
    return dataset_out(ds)


@router.post("/datasets/{dataset_id}/versions", status_code=201)
def add_version(dataset_id: int, body: DatasetVersionIn, db: Session = Depends(get_db),
                user: User = Depends(writer)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(404, "Dataset not found")
    dv = catalog_service.add_dataset_version(db, ds, body.cases, body.notes, user.username)
    db.commit()
    return dataset_version_out(dv, with_cases=True)


@router.get("/dataset-versions/{dv_id}")
def get_dataset_version(dv_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    dv = db.get(DatasetVersion, dv_id)
    if dv is None:
        raise HTTPException(404, "Dataset version not found")
    return dataset_version_out(dv, with_cases=True)


@router.get("/dataset-versions/{dv_id}/export")
def export_dataset_version(dv_id: int, format: Literal["json", "csv"] = "json", db: Session = Depends(get_db),
                           _: User = Depends(current_user)):
    dv = db.get(DatasetVersion, dv_id)
    if dv is None:
        raise HTTPException(404, "Dataset version not found")
    cases = [case_out(c) for c in dv.cases]
    if format == "csv":
        return PlainTextResponse(dataset_io.to_csv(cases), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="{dv.dataset.name}-v{dv.version}.csv"'})
    for c in cases:
        c.pop("id", None)
    return {"name": dv.dataset.name, "description": dv.dataset.description, "version": dv.version, "cases": cases}


# ---------------------------------------------------------------- policies
@router.get("/policies")
def list_policies(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return [policy_out(p) for p in db.scalars(select(Policy).order_by(Policy.name, Policy.version.desc()))]


@router.get("/policy-meta")
def policy_meta(_: User = Depends(current_user)):
    return {"rule_types": policy_engine.RULE_TYPES, "default": policy_engine.DEFAULT_POLICY}


@router.post("/policies/validate")
def validate_policy(body: dict, _: User = Depends(current_user)):
    try:
        policy_engine.validate_policy(body)
        return {"valid": True}
    except Exception as exc:
        return {"valid": False, "error": str(exc)}


@router.post("/policies", status_code=201)
def save_policy(body: PolicyIn, db: Session = Depends(get_db), user: User = Depends(governor)):
    p = catalog_service.save_policy(db, body.name, body.doc, body.description, user.username)
    db.commit()
    return policy_out(p)


@router.get("/policies/{policy_id}")
def get_policy(policy_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    p = db.get(Policy, policy_id)
    if p is None:
        raise HTTPException(404, "Policy not found")
    return policy_out(p)
