"""ORM → JSON-ready dicts. Kept explicit so the API contract is easy to read."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from . import models as m


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:  # SQLite drops the timezone; values are stored in UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def user_out(u: m.User) -> dict[str, Any]:
    return {"id": u.id, "username": u.username, "role": u.role, "created_at": iso(u.created_at)}


def app_out(a: m.Application) -> dict[str, Any]:
    return {
        "id": a.id, "name": a.name, "description": a.description, "endpoint_url": a.endpoint_url,
        "adapter_type": a.adapter_type, "environment": a.environment, "auth_secret_ref": a.auth_secret_ref,
        "timeout_s": a.timeout_s, "redaction_allow_list": a.redaction_allow_list or [],
        "baseline_run_id": a.baseline_run_id, "owner": a.owner.username if a.owner else None,
        "created_at": iso(a.created_at),
    }


def version_out(v: m.AppVersion) -> dict[str, Any]:
    return {
        "id": v.id, "application_id": v.application_id, "version_label": v.version_label,
        "code_commit": v.code_commit, "prompt_ref": v.prompt_ref, "model_ref": v.model_ref,
        "retrieval_ref": v.retrieval_ref, "tool_schema_ref": v.tool_schema_ref,
        "config_json": v.config_json or {}, "config_hash": v.config_hash, "notes": v.notes,
        "created_by": v.created_by, "created_at": iso(v.created_at),
    }


def case_out(c: m.Case) -> dict[str, Any]:
    return {
        "id": c.id, "case_key": c.case_key, "input": c.input_json, "expected_output": c.expected_output,
        "context": c.context, "tags": c.tags or [], "severity": c.severity, "checks": c.checks or [],
        "enabled": c.enabled,
    }


def dataset_version_out(dv: m.DatasetVersion, with_cases: bool = False) -> dict[str, Any]:
    out = {
        "id": dv.id, "dataset_id": dv.dataset_id, "dataset_name": dv.dataset.name if dv.dataset else None,
        "version": dv.version, "notes": dv.notes, "content_hash": dv.content_hash, "case_count": dv.case_count,
        "created_by": dv.created_by, "created_at": iso(dv.created_at),
    }
    if with_cases:
        out["cases"] = [case_out(c) for c in dv.cases]
    return out


def dataset_out(d: m.Dataset) -> dict[str, Any]:
    return {
        "id": d.id, "name": d.name, "description": d.description, "created_by": d.created_by,
        "created_at": iso(d.created_at),
        "versions": [dataset_version_out(v) for v in d.versions],
    }


def policy_out(p: m.Policy) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "version": p.version, "description": p.description, "doc": p.doc,
            "created_by": p.created_by, "created_at": iso(p.created_at)}


def run_out(r: m.Run, full: bool = False) -> dict[str, Any]:
    v = r.app_version
    out = {
        "id": r.id, "status": r.status, "app_version_id": r.app_version_id,
        "application_id": v.application_id if v else None,
        "application_name": v.application.name if v and v.application else None,
        "version_label": v.version_label if v else None,
        "dataset_version_id": r.dataset_version_id,
        "dataset_name": r.dataset_version.dataset.name if r.dataset_version else None,
        "dataset_version": r.dataset_version.version if r.dataset_version else None,
        "repeats": r.repeats, "concurrency": r.concurrency, "case_keys": r.case_keys,
        "judge_enabled": r.judge_enabled, "judge_model": r.judge_model,
        "evaluator_suite_version": r.evaluator_suite_version, "environment": r.environment,
        "progress_done": r.progress_done, "progress_total": r.progress_total,
        "error": r.error, "notes": r.notes, "created_by": r.created_by,
        "created_at": iso(r.created_at), "started_at": iso(r.started_at), "completed_at": iso(r.completed_at),
        "totals": (r.summary or {}).get("totals"),
    }
    if full:
        out["summary"] = r.summary
        out["app_version"] = version_out(v) if v else None
    return out


def evaluation_out(e: m.Evaluation) -> dict[str, Any]:
    return {"id": e.id, "evaluator": e.evaluator, "evaluator_version": e.evaluator_version, "family": e.family,
            "label": e.label, "passed": e.passed, "score": e.score, "explanation": e.explanation,
            "config": e.config or {}, "judge_model": e.judge_model, "judge_prompt_version": e.judge_prompt_version}


def result_out(res: m.Result, full: bool = False) -> dict[str, Any]:
    out = {
        "id": res.id, "run_id": res.run_id, "case_id": res.case_id, "case_key": res.case_key,
        "attempt": res.attempt, "status": res.status, "passed": res.passed, "latency_ms": res.latency_ms,
        "severity": res.case.severity if res.case else None, "tags": res.case.tags if res.case else [],
        "input_tokens": res.input_tokens, "output_tokens": res.output_tokens, "error": res.error,
        "failing_checks": list(dict.fromkeys(e.evaluator for e in res.evaluations if e.label == "fail")),
        "output_preview": (res.output_text or "")[:200],
    }
    if full:
        out.update({
            "input": res.case.input_json if res.case else None,
            "expected_output": res.case.expected_output if res.case else None,
            "context": res.case.context if res.case else None,
            "checks": res.case.checks if res.case else [],
            "output_text": res.output_text, "raw_response": res.raw_response, "http_status": res.http_status,
            "model": res.model, "prompt_version": res.prompt_version, "tool_calls": res.tool_calls or [],
            "trace_id": res.trace_id, "events": res.events or [],
            "evaluations": [evaluation_out(e) for e in res.evaluations],
            "created_at": iso(res.created_at),
        })
    return out


def action_out(a: m.ReviewAction) -> dict[str, Any]:
    return {"id": a.id, "actor": a.actor, "action": a.action, "comment": a.comment,
            "from_status": a.from_status, "to_status": a.to_status, "created_at": iso(a.created_at)}


def bundle_out(b: m.ReleaseBundle, full: bool = False) -> dict[str, Any]:
    ev = b.evidence or {}
    out = {
        "id": b.id, "application_id": b.application_id,
        "application_name": b.application.name if b.application else None,
        "candidate_run_id": b.candidate_run_id, "baseline_run_id": b.baseline_run_id,
        "candidate_version": ((ev.get("candidate") or {}).get("version") or {}).get("version_label"),
        "baseline_version": (((ev.get("baseline") or {}).get("version")) or {}).get("version_label"),
        "policy_id": b.policy_id, "policy_name": b.policy.name if b.policy else None,
        "policy_version": b.policy.version if b.policy else None,
        "computed_decision": b.computed_decision, "reason_codes": b.reason_codes or [],
        "status": b.status, "final_decision": b.final_decision,
        "evidence_sha256": b.evidence_sha256, "created_by": b.created_by, "created_at": iso(b.created_at),
        "decided_by": b.decided_by, "decided_at": iso(b.decided_at),
    }
    if full:
        out["evidence"] = ev
        out["actions"] = [action_out(a) for a in b.actions]
    return out


def audit_out(a: m.AuditEvent) -> dict[str, Any]:
    return {"id": a.id, "actor": a.actor, "action": a.action, "entity_type": a.entity_type,
            "entity_id": a.entity_id, "timestamp": iso(a.timestamp), "details": a.details or {}}
