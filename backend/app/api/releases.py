"""Release bundles, reviewer actions, evidence reports, CI decision API and audit log."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import reports
from ..core.hashing import sha256_of
from ..db import get_db
from ..models import Application, AuditEvent, Policy, ReleaseBundle, Run, User
from ..schemas import CiGateIn, CiRunIn, ReleaseIn, ReviewIn
from ..security import current_user, require_roles
from ..serializers import audit_out, bundle_out, run_out
from ..services import catalog_service, release_service, run_service
from .runs import start

router = APIRouter(prefix="/api", tags=["releases"])


def _get_bundle(db: Session, bundle_id: int) -> ReleaseBundle:
    b = db.get(ReleaseBundle, bundle_id)
    if b is None:
        raise HTTPException(404, "Release bundle not found")
    return b


@router.get("/releases")
def list_releases(application_id: Optional[int] = None, limit: int = 50, db: Session = Depends(get_db),
                  _: User = Depends(current_user)):
    q = select(ReleaseBundle)
    if application_id:
        q = q.where(ReleaseBundle.application_id == application_id)
    return [bundle_out(b) for b in db.scalars(q.order_by(ReleaseBundle.id.desc()).limit(min(limit, 200)))]


@router.post("/releases", status_code=201)
def create_release(body: ReleaseIn, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("developer"))):
    b = release_service.create_bundle(db, user, body.candidate_run_id, body.policy_id, body.baseline_run_id,
                                      body.use_app_baseline)
    db.commit()
    return bundle_out(b, full=True)


@router.get("/releases/{bundle_id}")
def get_release(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return bundle_out(_get_bundle(db, bundle_id), full=True)


@router.post("/releases/{bundle_id}/actions")
def release_action(bundle_id: int, body: ReviewIn, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    release_service.review(db, user, _get_bundle(db, bundle_id), body.action, body.comment)
    db.commit()
    db.expire_all()  # reload status and the action history
    return bundle_out(_get_bundle(db, bundle_id), full=True)


@router.get("/releases/{bundle_id}/verify")
def verify(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    b = _get_bundle(db, bundle_id)
    actual = sha256_of(b.evidence)
    return {"bundle_id": b.id, "stored_sha256": b.evidence_sha256, "recomputed_sha256": actual,
            "intact": actual == b.evidence_sha256}


@router.get("/releases/{bundle_id}/report.html", response_class=HTMLResponse)
def report_html(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    b = _get_bundle(db, bundle_id)
    return HTMLResponse(reports.render_html(b.evidence, b.evidence_sha256, release_service.review_block(b)))


@router.get("/releases/{bundle_id}/report.json")
def report_json(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    b = _get_bundle(db, bundle_id)
    return {"evidence": b.evidence, "evidence_sha256": b.evidence_sha256,
            "review": release_service.review_block(b), "decision": release_service.decision_payload(b)}


@router.get("/releases/{bundle_id}/report.csv")
def report_csv(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    b = _get_bundle(db, bundle_id)
    return PlainTextResponse(reports.render_csv(b.evidence), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="release-{b.id}-cases.csv"'})


# ---------------------------------------------------------------- CI
@router.post("/ci/runs", status_code=201)
def ci_start_run(body: CiRunIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("developer"))):
    """Register (or reuse) a version and start a run. Poll GET /api/runs/{id} until completed."""
    app = db.scalar(select(Application).where(Application.name == body.application))
    if app is None:
        raise HTTPException(404, f"Application '{body.application}' not found")
    dv = catalog_service.latest_dataset_version(db, body.dataset, body.dataset_version)
    if dv is None:
        raise HTTPException(404, f"Dataset '{body.dataset}' (version {body.dataset_version or 'latest'}) not found")
    version = catalog_service.get_or_create_version(db, app, body.model_dump(), user.username)
    run = run_service.create_run(db, app_version_id=version.id, dataset_version_id=dv.id, actor=user.username,
                                 repeats=body.repeats, judge_enabled=body.judge_enabled, notes="Started from CI")
    db.commit()
    start(background, run.id)
    return run_out(run)


@router.post("/ci/gate")
def ci_gate(body: CiGateIn, db: Session = Depends(get_db), user: User = Depends(require_roles("developer"))):
    """Gate a completed run against the application's current baseline (or a given one)."""
    run = db.get(Run, body.run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    policy = catalog_service.latest_policy(db, body.policy)
    if policy is None:
        raise HTTPException(404, f"Policy '{body.policy}' not found")
    b = release_service.create_bundle(db, user, run.id, policy.id, body.baseline_run_id, True)
    db.commit()
    return release_service.decision_payload(b)


@router.get("/ci/decision/{bundle_id}")
def ci_decision(bundle_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Machine-readable decision. exit_code: 0 = PASS, 1 = BLOCK, 2 = REVIEW (pending human approval)."""
    return release_service.decision_payload(_get_bundle(db, bundle_id))


# ---------------------------------------------------------------- audit & overview
@router.get("/audit")
def audit_log(entity_type: Optional[str] = None, entity_id: Optional[int] = None, limit: int = 100,
              db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = select(AuditEvent)
    if entity_type:
        q = q.where(AuditEvent.entity_type == entity_type)
    if entity_id is not None:
        q = q.where(AuditEvent.entity_id == entity_id)
    return [audit_out(a) for a in db.scalars(q.order_by(AuditEvent.id.desc()).limit(min(limit, 500)))]


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(current_user)):
    from ..models import Dataset

    releases = db.scalars(select(ReleaseBundle).order_by(ReleaseBundle.id.desc()).limit(8)).all()
    runs = db.scalars(select(Run).order_by(Run.id.desc()).limit(8)).all()
    return {
        "counts": {"applications": catalog_service.count(db, Application),
                   "datasets": catalog_service.count(db, Dataset),
                   "runs": catalog_service.count(db, Run),
                   "releases": catalog_service.count(db, ReleaseBundle),
                   "policies": catalog_service.count(db, Policy)},
        "pending_reviews": len(db.scalars(select(ReleaseBundle.id).where(
            ReleaseBundle.status == "PENDING_REVIEW")).all()),
        "recent_releases": [bundle_out(b) for b in releases],
        "recent_runs": [run_out(r) for r in runs],
    }
