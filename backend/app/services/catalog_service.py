"""Applications, versions, datasets and policies: creation rules that keep things immutable."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..core.dataset_io import DatasetError, validate_cases
from ..core.hashing import sha256_of
from ..core.policy_engine import validate_policy
from ..models import AppVersion, Application, Case, Dataset, DatasetVersion, Policy


def version_config_hash(fields: dict[str, Any]) -> str:
    keys = ("code_commit", "prompt_ref", "model_ref", "retrieval_ref", "tool_schema_ref", "config_json")
    return sha256_of({k: fields.get(k) for k in keys})[:16]


def create_version(db: Session, app: Application, data: dict[str, Any], actor: str) -> AppVersion:
    label = data["version_label"].strip()
    if db.scalar(select(AppVersion).where(AppVersion.application_id == app.id, AppVersion.version_label == label)):
        raise HTTPException(409, f"Version '{label}' already exists for {app.name}. Versions are immutable; use a new label.")
    fields = {k: data.get(k) for k in ("code_commit", "prompt_ref", "model_ref", "retrieval_ref", "tool_schema_ref")}
    fields["config_json"] = data.get("config_json") or {}
    v = AppVersion(application_id=app.id, version_label=label, notes=data.get("notes") or "",
                   config_hash=data.get("config_hash") or version_config_hash(fields), created_by=actor, **fields)
    db.add(v)
    db.flush()
    audit.log(db, actor, "version.create", "app_version", v.id, {"application": app.name, "label": label})
    return v


def get_or_create_version(db: Session, app: Application, data: dict[str, Any], actor: str) -> AppVersion:
    existing = db.scalar(select(AppVersion).where(AppVersion.application_id == app.id,
                                                  AppVersion.version_label == data["version_label"]))
    return existing or create_version(db, app, data, actor)


def add_dataset_version(db: Session, dataset: Dataset, cases: list[dict[str, Any]], notes: str,
                        actor: str) -> DatasetVersion:
    try:
        norm = validate_cases(cases)
    except DatasetError as exc:
        raise HTTPException(422, str(exc)) from exc
    content_hash = sha256_of(norm)
    latest = db.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id)
                       .order_by(DatasetVersion.version.desc()))
    if latest and latest.content_hash == content_hash:
        return latest  # nothing changed: reuse the pinned version
    number = (latest.version + 1) if latest else 1
    dv = DatasetVersion(dataset_id=dataset.id, version=number, notes=notes or "", content_hash=content_hash,
                        case_count=len(norm), created_by=actor)
    db.add(dv)
    db.flush()
    for c in norm:
        db.add(Case(dataset_version_id=dv.id, case_key=c["case_key"], input_json=c["input"],
                    expected_output=c["expected_output"], context=c["context"], tags=c["tags"],
                    severity=c["severity"], checks=c["checks"], enabled=c["enabled"]))
    audit.log(db, actor, "dataset.version", "dataset_version", dv.id,
              {"dataset": dataset.name, "version": number, "cases": len(norm), "hash": content_hash[:12]})
    return dv


def create_dataset(db: Session, name: str, description: str, cases: list[dict[str, Any]], notes: str,
                   actor: str) -> tuple[Dataset, DatasetVersion]:
    if db.scalar(select(Dataset).where(Dataset.name == name)):
        raise HTTPException(409, f"Dataset '{name}' already exists; add a new version instead.")
    ds = Dataset(name=name, description=description or "", created_by=actor)
    db.add(ds)
    db.flush()
    audit.log(db, actor, "dataset.create", "dataset", ds.id, {"name": name})
    return ds, add_dataset_version(db, ds, cases, notes or "Initial version", actor)


def save_policy(db: Session, name: str, doc: dict[str, Any], description: str, actor: str) -> Policy:
    try:
        validated = validate_policy(doc)
    except Exception as exc:
        raise HTTPException(422, f"Invalid policy: {exc}") from exc
    clean = validated.model_dump(exclude_none=True)
    latest = db.scalar(select(Policy).where(Policy.name == name).order_by(Policy.version.desc()))
    if latest and sha256_of(latest.doc) == sha256_of(clean):
        return latest
    number = (latest.version + 1) if latest else 1
    p = Policy(name=name, version=number, description=description or "", doc=clean, created_by=actor)
    db.add(p)
    db.flush()
    audit.log(db, actor, "policy.version", "policy", p.id, {"name": name, "version": number})
    return p


def latest_policy(db: Session, name: str) -> Optional[Policy]:
    return db.scalar(select(Policy).where(Policy.name == name).order_by(Policy.version.desc()))


def latest_dataset_version(db: Session, dataset_name: str, version: Optional[int] = None) -> Optional[DatasetVersion]:
    q = select(DatasetVersion).join(Dataset).where(Dataset.name == dataset_name)
    if version:
        q = q.where(DatasetVersion.version == version)
    return db.scalar(q.order_by(DatasetVersion.version.desc()))


def count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0
