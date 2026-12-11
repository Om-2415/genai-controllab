"""Runs, results, comparisons and the evaluator catalogue."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..core.evaluators import catalog
from ..db import get_db
from ..models import AppVersion, Result, Run, User
from ..schemas import RunIn
from ..security import current_user, require_roles
from ..serializers import result_out, run_out
from ..services import run_service
from ..services.release_service import comparison_for

router = APIRouter(prefix="/api", tags=["runs"])


def start(background: BackgroundTasks, run_id: int) -> None:
    """In inline mode run inside the API process; otherwise the worker picks it up."""
    if settings.execution_mode == "inline":
        background.add_task(run_service.execute_run, run_id)


@router.get("/evaluators")
def evaluators(_: User = Depends(current_user)):
    return {"evaluators": catalog(), "judge_configured": settings.judge_configured,
            "judge_model": settings.judge_model if settings.judge_configured else None}


@router.get("/runs")
def list_runs(application_id: Optional[int] = None, status: Optional[str] = None, limit: int = 50,
              db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = select(Run).join(AppVersion)
    if application_id:
        q = q.where(AppVersion.application_id == application_id)
    if status:
        q = q.where(Run.status == status)
    return [run_out(r) for r in db.scalars(q.order_by(Run.id.desc()).limit(min(limit, 200)))]


@router.post("/runs", status_code=201)
def create_run(body: RunIn, background: BackgroundTasks, db: Session = Depends(get_db),
               user: User = Depends(require_roles("developer"))):
    run = run_service.create_run(db, actor=user.username, **body.model_dump())
    db.commit()
    start(background, run.id)
    return run_out(run)


def _get_run(db: Session, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return run_out(_get_run(db, run_id), full=True)


@router.post("/runs/{run_id}/rerun", status_code=201)
def rerun(run_id: int, background: BackgroundTasks, body: dict | None = None, db: Session = Depends(get_db),
          user: User = Depends(require_roles("developer"))):
    """Replay a run with the same pinned version and dataset (optionally only some cases)."""
    src = _get_run(db, run_id)
    case_keys = (body or {}).get("case_keys") or src.case_keys
    run = run_service.create_run(
        db, app_version_id=src.app_version_id, dataset_version_id=src.dataset_version_id, actor=user.username,
        repeats=(body or {}).get("repeats") or src.repeats, concurrency=src.concurrency,
        judge_enabled=src.judge_enabled, case_keys=case_keys,
        notes=(body or {}).get("notes") or f"Replay of run #{src.id}")
    db.commit()
    start(background, run.id)
    return run_out(run)


@router.get("/runs/{run_id}/results")
def run_results(run_id: int, status: Optional[str] = None, tag: Optional[str] = None,
                severity: Optional[str] = None, db: Session = Depends(get_db), _: User = Depends(current_user)):
    _get_run(db, run_id)
    rows = db.scalars(select(Result).where(Result.run_id == run_id)
                      .options(selectinload(Result.evaluations), selectinload(Result.case))
                      .order_by(Result.case_key, Result.attempt)).all()
    out = []
    for r in rows:
        if status == "failed" and r.passed is not False:
            continue
        if status == "passed" and r.passed is not True:
            continue
        if status == "unknown" and r.passed is not None:
            continue
        if tag and tag not in (r.case.tags or []):
            continue
        if severity and r.case.severity != severity:
            continue
        out.append(result_out(r))
    return out


@router.get("/results/{result_id}")
def get_result(result_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    r = db.get(Result, result_id)
    if r is None:
        raise HTTPException(404, "Result not found")
    out = result_out(r, full=True)
    run = db.get(Run, r.run_id)
    out["version_label"] = run.app_version.version_label
    out["application_name"] = run.app_version.application.name
    return out


@router.get("/compare")
def compare_runs(baseline_run_id: int, candidate_run_id: int, db: Session = Depends(get_db),
                 _: User = Depends(current_user)):
    base, cand = _get_run(db, baseline_run_id), _get_run(db, candidate_run_id)
    for r in (base, cand):
        if r.status != "completed" or not r.summary:
            raise HTTPException(409, f"Run #{r.id} is '{r.status}'; compare needs completed runs.")
    if base.app_version.application_id != cand.app_version.application_id:
        raise HTTPException(422, "Runs belong to different applications.")
    return {"baseline": run_out(base), "candidate": run_out(cand), "comparison": comparison_for(cand, base)}
