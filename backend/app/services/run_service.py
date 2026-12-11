"""Create and execute test runs (bridges the ORM and the core engine)."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from .. import audit
from ..config import settings
from ..core.aggregate import AttemptRecord, CaseMeta, OutcomeRecord, summarize
from ..core.datatypes import CaseSpec
from ..core.evaluators import run_checks, suite_version
from ..core.judge import JudgeConfig, LLMJudge
from ..core.redaction import redact_obj, redact_text
from ..core.runner import RunnerSettings, run_cases
from ..models import AppVersion, Case, DatasetVersion, Evaluation, Result, Run, utcnow

log = logging.getLogger("controllab.runs")


def create_run(db: Session, *, app_version_id: int, dataset_version_id: int, actor: str, repeats: int = 1,
               concurrency: int = 4, judge_enabled: bool = False, case_keys: Optional[list[str]] = None,
               notes: str = "") -> Run:
    version = db.get(AppVersion, app_version_id)
    if not version:
        raise HTTPException(404, "App version not found")
    dv = db.get(DatasetVersion, dataset_version_id)
    if not dv:
        raise HTTPException(404, "Dataset version not found")
    cases = [c for c in dv.cases if c.enabled and (not case_keys or c.case_key in case_keys)]
    if not cases:
        raise HTTPException(422, "No enabled cases to run (check case_keys).")
    repeats = max(1, min(int(repeats), 10))
    total = len(cases) * repeats
    if total > settings.max_requests_per_run:
        raise HTTPException(422, f"Run needs {total} requests; the limit is {settings.max_requests_per_run}.")
    run = Run(app_version_id=version.id, dataset_version_id=dv.id, repeats=repeats,
              concurrency=max(1, min(int(concurrency), settings.max_concurrency)),
              case_keys=case_keys or None, judge_enabled=bool(judge_enabled),
              judge_model=settings.judge_model if judge_enabled and settings.judge_configured else None,
              evaluator_suite_version=suite_version(), environment=version.application.environment,
              progress_total=total, created_by=actor, notes=notes or "")
    db.add(run)
    db.flush()
    audit.log(db, actor, "run.create", "run", run.id, {
        "application": version.application.name, "version": version.version_label,
        "dataset_version_id": dv.id, "repeats": repeats, "cases": len(cases)})
    return run


def claim(db: Session, run_id: int) -> bool:
    """Atomically move a queued run to running. Safe with several workers."""
    res = db.execute(update(Run).where(Run.id == run_id, Run.status == "queued")
                     .values(status="running", started_at=utcnow()))
    db.commit()
    return res.rowcount == 1


def next_queued(db: Session) -> Optional[int]:
    return db.scalar(select(Run.id).where(Run.status == "queued").order_by(Run.id).limit(1))


def _headers_for(app) -> dict[str, str]:
    if not app.auth_secret_ref:
        return {}
    secret = os.getenv(app.auth_secret_ref)
    if not secret:
        raise RuntimeError(f"Environment variable '{app.auth_secret_ref}' (auth_secret_ref) is not set on the worker.")
    return {"Authorization": f"Bearer {secret}"}


def _case_spec(c: Case) -> CaseSpec:
    return CaseSpec(case_key=c.case_key, input=c.input_json, expected_output=c.expected_output, context=c.context,
                    tags=list(c.tags or []), severity=c.severity, checks=list(c.checks or []), id=c.id)


def execute_run(run_id: int, session_factory: Optional[sessionmaker] = None, http_client=None) -> None:
    """Execute a run end to end. Called by the worker (or inline in dev)."""
    from ..db import SessionLocal

    factory = session_factory or SessionLocal
    with factory() as db:
        run = db.get(Run, run_id)
        if run is None:
            return
        if run.status == "queued" and not claim(db, run_id):
            return  # another worker took it
        db.refresh(run)
        try:
            _execute(db, run, http_client)
        except Exception as exc:  # record the failure on the run instead of crashing the worker
            log.exception("run %s failed", run_id)
            db.rollback()
            run = db.get(Run, run_id)
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"
            run.completed_at = utcnow()
            audit.log(db, "system", "run.failed", "run", run_id, {"error": run.error[:500]})
            db.commit()


def _execute(db: Session, run: Run, http_client=None) -> None:
    version = run.app_version
    app = version.application
    cases = [c for c in run.dataset_version.cases if c.enabled and (not run.case_keys or c.case_key in run.case_keys)]
    specs = {c.case_key: _case_spec(c) for c in cases}
    case_ids = {c.case_key: c.id for c in cases}

    runner_settings = RunnerSettings(
        endpoint=app.endpoint_url, version_label=version.version_label, run_id=run.id,
        repeats=run.repeats, concurrency=run.concurrency, timeout_s=app.timeout_s or settings.default_timeout_s,
        retries=1, max_requests=settings.max_requests_per_run, headers=_headers_for(app),
    )
    judge = None
    if run.judge_enabled and settings.judge_configured:
        judge = LLMJudge(JudgeConfig(settings.judge_base_url, settings.judge_api_key, settings.judge_model))

    last_flush = [time.monotonic()]

    def progress(_case, _raw):
        run.progress_done += 1
        if time.monotonic() - last_flush[0] > 1.0:  # keep progress visible without a commit per call
            db.commit()
            last_flush[0] = time.monotonic()

    pairs = asyncio.run(run_cases(runner_settings, list(specs.values()), on_result=progress, client=http_client))

    allow = app.redaction_allow_list or []
    attempts: list[AttemptRecord] = []
    for spec, raw in pairs:
        outcomes = run_checks(spec, raw, judge=judge)  # evaluators see the unredacted output
        verdict = None
        if any(o.passed is False for o in outcomes):
            verdict = False
        elif any(o.passed is not None and o.evaluator != "response_ok" for o in outcomes):
            verdict = True
        store_text = redact_text(raw.output_text, allow) if settings.redact_stored_outputs else raw.output_text
        store_raw = redact_obj(raw.raw_response, allow) if settings.redact_stored_outputs else raw.raw_response
        res = Result(run_id=run.id, case_id=case_ids[spec.case_key], case_key=spec.case_key, attempt=raw.attempt,
                     status=raw.status, passed=verdict, latency_ms=raw.latency_ms, http_status=raw.http_status,
                     output_text=store_text, raw_response=store_raw, model=raw.model,
                     prompt_version=raw.prompt_version, input_tokens=raw.input_tokens,
                     output_tokens=raw.output_tokens, tool_calls=raw.tool_calls, trace_id=raw.trace_id,
                     events=raw.events, error=raw.error)
        db.add(res)
        db.flush()
        for o in outcomes:
            db.add(Evaluation(result_id=res.id, evaluator=o.evaluator, evaluator_version=o.evaluator_version,
                              family=o.family, label=o.label, passed=o.passed, score=o.score,
                              explanation=o.explanation, config=o.config, judge_model=o.judge_model,
                              judge_prompt_version=o.judge_prompt_version))
        attempts.append(AttemptRecord(
            case_key=spec.case_key, attempt=raw.attempt, status=raw.status, latency_ms=raw.latency_ms,
            input_tokens=raw.input_tokens, output_tokens=raw.output_tokens, result_id=res.id,
            outcomes=[OutcomeRecord(o.evaluator, o.label, o.passed, o.score, o.family) for o in outcomes]))

    pricing = (version.config_json or {}).get("pricing") or settings.default_pricing
    metas = [CaseMeta(s.case_key, s.severity, s.tags) for s in specs.values()]
    run.summary = summarize(metas, attempts, pricing)
    run.progress_done = len(pairs)
    run.status = "completed"
    run.completed_at = utcnow()
    t = run.summary["totals"]
    audit.log(db, "system", "run.completed", "run", run.id, {
        "passed": t["passed"], "failed": t["failed"], "unknown": t["unknown"],
        "critical_failures": len(t["critical_failures"])})
    db.commit()
