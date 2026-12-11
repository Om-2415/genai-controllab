"""Candidate-vs-baseline comparison and rule-based regression attribution."""
from __future__ import annotations

from typing import Any, Optional

from .stats import pct_change

SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# (key in totals, label, which direction is better)
METRICS = [
    ("pass_rate", "Pass rate", "higher"),
    ("failed", "Failed cases", "lower"),
    ("critical_failures", "Critical failures", "lower"),
    ("error_rate", "Error rate", "lower"),
    ("latency_p50_ms", "Latency p50 (ms)", "lower"),
    ("latency_p95_ms", "Latency p95 (ms)", "lower"),
    ("avg_input_tokens", "Avg input tokens", "lower"),
    ("avg_output_tokens", "Avg output tokens", "lower"),
    ("est_cost_per_100_requests", "Est. cost / 100 requests", "lower"),
    ("flaky_cases", "Flaky cases", "lower"),
]

COMPONENT_FIELDS = [
    ("prompt_ref", "Prompt"),
    ("model_ref", "Model"),
    ("retrieval_ref", "Retrieval configuration"),
    ("tool_schema_ref", "Tool schema"),
    ("code_commit", "Application build"),
    ("config_hash", "Configuration"),
]


def _metric_value(totals: dict, key: str) -> Optional[float]:
    v = totals.get(key)
    if isinstance(v, list):
        return float(len(v))
    return v


def _transition(b: Optional[bool], c: Optional[bool]) -> str:
    if b is True and c is False:
        return "newly_failing"
    if b is False and c is True:
        return "newly_passing"
    if b is False and c is False:
        return "still_failing"
    if b is True and c is True:
        return "still_passing"
    if c is None and b is not None:
        return "became_unknown"
    return "unknown"


def changed_components(baseline_version: Optional[dict], candidate_version: Optional[dict]) -> list[dict]:
    if not baseline_version or not candidate_version:
        return []
    out = []
    for key, label in COMPONENT_FIELDS:
        b, c = baseline_version.get(key), candidate_version.get(key)
        if (b or c) and b != c:
            out.append({"field": key, "component": label, "baseline": b, "candidate": c})
    return out


def compare(baseline: dict, candidate: dict, *,
            baseline_dataset_version_id: Any = None, candidate_dataset_version_id: Any = None,
            baseline_version: Optional[dict] = None, candidate_version: Optional[dict] = None) -> dict[str, Any]:
    bt, ct = baseline["totals"], candidate["totals"]

    metrics = []
    for key, label, better in METRICS:
        bv, cv = _metric_value(bt, key), _metric_value(ct, key)
        delta = (cv - bv) if (bv is not None and cv is not None) else None
        status = "n/a"
        if delta is not None:
            if abs(delta) < 1e-12:
                status = "unchanged"
            elif (delta > 0) == (better == "higher"):
                status = "improved"
            else:
                status = "regressed"
        metrics.append({
            "key": key, "label": label, "better": better,
            "baseline": bv, "candidate": cv, "delta": delta,
            "delta_pct": pct_change(bv, cv), "status": status,
        })

    bcases, ccases = baseline["cases"], candidate["cases"]
    transitions: dict[str, list[str]] = {k: [] for k in (
        "newly_failing", "newly_passing", "still_failing", "still_passing",
        "became_unknown", "unknown", "new_cases", "removed_cases")}
    rows = []
    for key in sorted(set(bcases) | set(ccases)):
        b, c = bcases.get(key), ccases.get(key)
        if b is None:
            change = "new_cases"
        elif c is None:
            change = "removed_cases"
        else:
            change = _transition(b["passed"], c["passed"])
        transitions[change].append(key)
        src = c or b
        rows.append({
            "case_key": key,
            "severity": src["severity"],
            "tags": src["tags"],
            "baseline_passed": b["passed"] if b else None,
            "candidate_passed": c["passed"] if c else None,
            "change": change,
            "candidate_failing_checks": c["failing_checks"] if c else [],
            "baseline_latency_ms": b["latency_ms"] if b else None,
            "candidate_latency_ms": c["latency_ms"] if c else None,
            "candidate_result_ids": c["result_ids"] if c else [],
            "baseline_result_ids": b["result_ids"] if b else [],
        })
    order = {"newly_failing": 0, "became_unknown": 1, "still_failing": 2, "newly_passing": 3,
             "new_cases": 4, "removed_cases": 5, "unknown": 6, "still_passing": 7}
    rows.sort(key=lambda r: (order.get(r["change"], 9), SEV_RANK.get(r["severity"], 9), r["case_key"]))

    evaluator_deltas = {}
    for name in sorted(set(baseline["by_evaluator"]) | set(candidate["by_evaluator"])):
        be, ce = baseline["by_evaluator"].get(name, {}), candidate["by_evaluator"].get(name, {})
        bm, cm = be.get("mean_score"), ce.get("mean_score")
        evaluator_deltas[name] = {
            "family": ce.get("family") or be.get("family"),
            "baseline_mean": bm, "candidate_mean": cm,
            "delta": (cm - bm) if (bm is not None and cm is not None) else None,
            "baseline_failed": be.get("failed", 0), "candidate_failed": ce.get("failed", 0),
        }

    # rule-based attribution: what changed, and where the new failures concentrate
    newly = [r for r in rows if r["change"] == "newly_failing"]
    tag_counts: dict[str, int] = {}
    check_counts: dict[str, int] = {}
    for r in newly:
        for t in r["tags"]:
            tag_counts[t] = tag_counts.get(t, 0) + 1
        for chk in r["candidate_failing_checks"]:
            check_counts[chk] = check_counts.get(chk, 0) + 1
    components = changed_components(baseline_version, candidate_version)
    notes = []
    if components:
        notes.append("Changed between baseline and candidate: " +
                     ", ".join(f"{c['component']} ({c['baseline']} → {c['candidate']})" for c in components) + ".")
    else:
        notes.append("No component metadata changed between versions (or metadata was not supplied).")
    if newly:
        top_tags = sorted(tag_counts.items(), key=lambda x: -x[1])[:3]
        notes.append(f"{len(newly)} newly failing case(s), concentrated in tags: " +
                     ", ".join(f"{t} ({n})" for t, n in top_tags) + ".")
    notes.append("Attribution is a metadata comparison, not causal analysis.")

    same_ds = (baseline_dataset_version_id is not None and
               baseline_dataset_version_id == candidate_dataset_version_id)
    return {
        "same_dataset_version": same_ds,
        "baseline_dataset_version_id": baseline_dataset_version_id,
        "candidate_dataset_version_id": candidate_dataset_version_id,
        "metrics": metrics,
        "transitions": transitions,
        "cases": rows,
        "evaluator_deltas": evaluator_deltas,
        "attribution": {
            "changed_components": components,
            "newly_failing_by_tag": dict(sorted(tag_counts.items(), key=lambda x: -x[1])),
            "newly_failing_by_check": dict(sorted(check_counts.items(), key=lambda x: -x[1])),
            "notes": notes,
        },
    }
