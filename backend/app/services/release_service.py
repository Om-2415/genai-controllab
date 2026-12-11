"""Release bundles: gate a candidate run against a baseline and a policy, then track review."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .. import audit
from ..core import policy_engine, reports
from ..core.comparison import compare
from ..core.hashing import sha256_of
from ..models import Application, Policy, ReleaseBundle, Result, ReviewAction, Run, User, utcnow
from ..serializers import iso, version_out

APPROVED_STATES = {"AUTO_APPROVED", "APPROVED", "OVERRIDDEN"}
FINAL = {"AUTO_APPROVED": "PASS", "APPROVED": "PASS", "OVERRIDDEN": "PASS",
         "PENDING_REVIEW": "REVIEW", "BLOCKED": "BLOCK", "REJECTED": "BLOCK"}
EXIT_CODES = {"PASS": 0, "BLOCK": 1, "REVIEW": 2}


def comparison_for(candidate: Run, baseline: Optional[Run]) -> Optional[dict]:
    if baseline is None:
        return None
    return compare(baseline.summary, candidate.summary,
                   baseline_dataset_version_id=baseline.dataset_version_id,
                   candidate_dataset_version_id=candidate.dataset_version_id,
                   baseline_version=version_out(baseline.app_version),
                   candidate_version=version_out(candidate.app_version))


def _run_block(run: Run) -> dict[str, Any]:
    return {
        "version": version_out(run.app_version),
        "run": {"id": run.id, "started_at": iso(run.started_at), "completed_at": iso(run.completed_at),
                "repeats": run.repeats, "evaluator_suite_version": run.evaluator_suite_version,
                "judge_enabled": run.judge_enabled and bool(run.judge_model), "judge_model": run.judge_model,
                "environment": run.environment, "case_keys": run.case_keys},
    }


def _critical_findings(db: Session, run: Run, summary: dict) -> list[dict]:
    findings = []
    keys = [k for k, c in summary["cases"].items() if c["severity"] in ("critical", "high") and c["passed"] is False]
    for key in sorted(keys, key=lambda k: (summary["cases"][k]["severity"] != "critical", k)):
        res = db.scalar(select(Result).where(Result.run_id == run.id, Result.case_key == key,
                                             Result.passed.is_(False)).order_by(Result.attempt))
        if res is None:
            continue
        findings.append({
            "case_key": key, "severity": summary["cases"][key]["severity"], "result_id": res.id,
            "input": res.case.input_json if res.case else None,
            "output": (res.output_text or "")[:600], "trace_id": res.trace_id,
            "failed_checks": [{"evaluator": e.evaluator, "explanation": e.explanation}
                              for e in res.evaluations if e.label == "fail"],
        })
    return findings


def create_bundle(db: Session, user: User, candidate_run_id: int, policy_id: int,
                  baseline_run_id: Optional[int] = None, use_app_baseline: bool = True) -> ReleaseBundle:
    cand = db.get(Run, candidate_run_id)
    if cand is None:
        raise HTTPException(404, "Candidate run not found")
    if cand.status != "completed" or not cand.summary:
        raise HTTPException(409, f"Candidate run is '{cand.status}'; only completed runs can be gated.")
    app: Application = cand.app_version.application
    policy = db.get(Policy, policy_id)
    if policy is None:
        raise HTTPException(404, "Policy not found")

    if baseline_run_id is None and use_app_baseline and app.baseline_run_id and app.baseline_run_id != cand.id:
        baseline_run_id = app.baseline_run_id
    base = None
    if baseline_run_id is not None:
        base = db.get(Run, baseline_run_id)
        if base is None or base.status != "completed":
            raise HTTPException(409, "Baseline run must exist and be completed.")
        if base.app_version.application_id != app.id:
            raise HTTPException(422, "Baseline run belongs to a different application.")
        if base.id == cand.id:
            raise HTTPException(422, "Baseline and candidate must be different runs.")

    comparison = comparison_for(cand, base)
    decision = policy_engine.evaluate(policy.doc, cand.summary, comparison)

    if comparison:
        case_rows = comparison["cases"]
    else:
        case_rows = [{"case_key": k, "severity": c["severity"], "tags": c["tags"], "baseline_passed": None,
                      "candidate_passed": c["passed"], "change": "no_baseline",
                      "candidate_failing_checks": c["failing_checks"], "candidate_result_ids": c["result_ids"],
                      "baseline_result_ids": []}
                     for k, c in sorted(cand.summary["cases"].items())]

    dv = cand.dataset_version
    evidence = {
        "schema": "controllab.evidence/v1",
        "bundle": {"created_by": user.username, "created_at": iso(utcnow())},
        "application": {"id": app.id, "name": app.name, "environment": app.environment,
                        "adapter_type": app.adapter_type},
        "candidate": _run_block(cand),
        "baseline": _run_block(base) if base else None,
        "dataset": {"id": dv.id, "name": dv.dataset.name, "version": dv.version, "content_hash": dv.content_hash,
                    "case_count": dv.case_count},
        "policy": {"id": policy.id, "name": policy.name, "version": policy.version, "doc": policy.doc},
        "summary": {k: cand.summary[k] for k in ("totals", "by_evaluator", "by_tag", "by_severity", "pricing")},
        "comparison": ({k: comparison[k] for k in ("same_dataset_version", "metrics", "transitions",
                                                   "evaluator_deltas", "attribution")} if comparison else None),
        "decision": decision,
        "cases": case_rows,
        "critical_findings": _critical_findings(db, cand, cand.summary),
        "limitations": reports.derive_limitations(cand.summary, comparison,
                                                  cand.judge_enabled and bool(cand.judge_model)),
    }

    doc = policy_engine.validate_policy(policy.doc)
    computed = decision["decision"]
    if computed == "BLOCK":
        status = "BLOCKED"
    elif computed == "REVIEW" or doc.require_approval_on_pass:
        status = "PENDING_REVIEW"
    else:
        status = "AUTO_APPROVED"

    bundle = ReleaseBundle(application_id=app.id, candidate_run_id=cand.id,
                           baseline_run_id=base.id if base else None, policy_id=policy.id,
                           computed_decision=computed, reason_codes=[r["code"] for r in decision["reasons"]],
                           evidence={}, evidence_sha256="", status=status, final_decision=FINAL[status],
                           created_by=user.username)
    db.add(bundle)
    db.flush()
    # The id is only known after the INSERT. Write the complete evidence afterwards and
    # flag it explicitly: SQLAlchemy does not detect in-place changes to JSON values.
    evidence["bundle"]["id"] = bundle.id
    bundle.evidence = evidence
    flag_modified(bundle, "evidence")
    bundle.evidence_sha256 = sha256_of(evidence)
    if status == "AUTO_APPROVED":
        bundle.decided_by, bundle.decided_at = "policy", utcnow()
        app.baseline_run_id = cand.id
    audit.log(db, user.username, "release.gate", "release_bundle", bundle.id, {
        "decision": computed, "status": status, "candidate_run_id": cand.id,
        "baseline_run_id": bundle.baseline_run_id, "policy": f"{policy.name} v{policy.version}",
        "evidence_sha256": bundle.evidence_sha256})
    return bundle


def review(db: Session, user: User, bundle: ReleaseBundle, action: str, comment: str) -> ReleaseBundle:
    comment = (comment or "").strip()
    doc = policy_engine.validate_policy(bundle.policy.doc)
    before = bundle.status
    after = before

    if action == "comment":
        if not comment:
            raise HTTPException(422, "Comment text is required.")
    elif action in ("approve", "reject"):
        if user.role not in ("admin", "reviewer"):
            raise HTTPException(403, "Only reviewers or admins can approve or reject.")
        if doc.separate_reviewer and user.username == bundle.created_by:
            raise HTTPException(403, "Policy requires a reviewer other than the person who gated the release.")
        if action == "approve":
            if before != "PENDING_REVIEW":
                raise HTTPException(409, f"Cannot approve a bundle in state {before}.")
            after = "APPROVED"
        else:
            if before not in ("PENDING_REVIEW", "AUTO_APPROVED"):
                raise HTTPException(409, f"Cannot reject a bundle in state {before}.")
            after = "REJECTED"
    elif action == "override":
        if user.role != "admin":
            raise HTTPException(403, "Only admins can override a BLOCK.")
        if before != "BLOCKED":
            raise HTTPException(409, "Only BLOCKED bundles can be overridden.")
        if len(comment) < 15:
            raise HTTPException(422, "Overrides need a justification of at least 15 characters.")
        after = "OVERRIDDEN"
    else:
        raise HTTPException(422, "action must be one of: comment, approve, reject, override")

    db.add(ReviewAction(bundle_id=bundle.id, actor=user.username, action=action, comment=comment,
                        from_status=before, to_status=after))
    if after != before:
        bundle.status = after
        bundle.final_decision = FINAL[after]
        bundle.decided_by, bundle.decided_at = user.username, utcnow()
        app = bundle.application
        if after in APPROVED_STATES:
            app.baseline_run_id = bundle.candidate_run_id
    audit.log(db, user.username, f"release.{action}", "release_bundle", bundle.id,
              {"from": before, "to": after, "comment": comment[:300]})
    return bundle


def review_block(bundle: ReleaseBundle) -> dict[str, Any]:
    return {"status": bundle.status, "final_decision": bundle.final_decision,
            "history": [{"created_at": iso(a.created_at), "actor": a.actor, "action": a.action,
                         "comment": a.comment} for a in bundle.actions]}


def decision_payload(bundle: ReleaseBundle) -> dict[str, Any]:
    return {
        "bundle_id": bundle.id,
        "application": bundle.application.name,
        "candidate_run_id": bundle.candidate_run_id,
        "baseline_run_id": bundle.baseline_run_id,
        "computed_decision": bundle.computed_decision,
        "status": bundle.status,
        "final_decision": bundle.final_decision,
        "exit_code": EXIT_CODES[bundle.final_decision],
        "reason_codes": bundle.reason_codes,
        "evidence_sha256": bundle.evidence_sha256,
        "report_path": f"/api/releases/{bundle.id}/report.html",
    }
