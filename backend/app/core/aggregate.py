"""Turn per-attempt results + evaluations into a run summary.

The summary is plain JSON so it can be stored on the run, compared with a
baseline, fed to the policy engine and embedded in the evidence report.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .stats import mean, percentile, wilson_interval


@dataclass
class OutcomeRecord:
    evaluator: str
    label: str
    passed: Optional[bool]
    score: Optional[float] = None
    family: str = ""


@dataclass
class AttemptRecord:
    case_key: str
    attempt: int
    status: str
    latency_ms: Optional[float]
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    outcomes: list[OutcomeRecord] = field(default_factory=list)
    result_id: Optional[int] = None


@dataclass
class CaseMeta:
    case_key: str
    severity: str = "medium"
    tags: list[str] = field(default_factory=list)


def _attempt_verdict(outcomes: list[OutcomeRecord]) -> Optional[bool]:
    if any(o.passed is False for o in outcomes):
        return False
    determinable = [o for o in outcomes if o.passed is not None and o.evaluator != "response_ok"]
    return True if determinable else None


def estimate_cost(input_tokens: Optional[float], output_tokens: Optional[float],
                  pricing: Optional[dict[str, float]]) -> Optional[float]:
    if not pricing or input_tokens is None or output_tokens is None:
        return None
    return (input_tokens * float(pricing.get("input_per_1m", 0)) +
            output_tokens * float(pricing.get("output_per_1m", 0))) / 1_000_000


def summarize(cases: list[CaseMeta], attempts: list[AttemptRecord],
              pricing: Optional[dict[str, float]] = None) -> dict[str, Any]:
    by_case: dict[str, list[AttemptRecord]] = {}
    for a in attempts:
        by_case.setdefault(a.case_key, []).append(a)

    case_rows: dict[str, dict[str, Any]] = {}
    by_eval: dict[str, dict[str, Any]] = {}
    by_tag: dict[str, dict[str, int]] = {}
    by_sev: dict[str, dict[str, int]] = {}
    latencies: list[float] = []
    in_tok: list[int] = []
    out_tok: list[int] = []
    requests = errors = evaluator_errors = token_known = 0

    for meta in cases:
        atts = sorted(by_case.get(meta.case_key, []), key=lambda a: a.attempt)
        verdicts = [_attempt_verdict(a.outcomes) for a in atts]
        if not atts:
            passed: Optional[bool] = None
        elif any(v is False for v in verdicts):
            passed = False
        elif all(v is True for v in verdicts):
            passed = True
        else:
            passed = None
        decided = [v for v in verdicts if v is not None]
        pass_fraction = (sum(1 for v in decided if v) / len(decided)) if decided else None
        flaky = len(decided) > 1 and 0 < sum(1 for v in decided if v) < len(decided)

        failing: list[str] = []
        scores: dict[str, list[float]] = {}
        for a in atts:
            requests += 1
            if a.status != "ok":
                errors += 1
            if a.latency_ms is not None and a.status == "ok":
                latencies.append(a.latency_ms)
            if a.input_tokens is not None and a.output_tokens is not None:
                token_known += 1
                in_tok.append(a.input_tokens)
                out_tok.append(a.output_tokens)
            for o in a.outcomes:
                stat = by_eval.setdefault(o.evaluator, {
                    "family": o.family, "n": 0, "passed": 0, "failed": 0,
                    "unavailable": 0, "error": 0, "_scores": []})
                stat["n"] += 1
                if o.label == "pass":
                    stat["passed"] += 1
                elif o.label == "fail":
                    stat["failed"] += 1
                    if o.evaluator not in failing:
                        failing.append(o.evaluator)
                elif o.label == "unavailable":
                    stat["unavailable"] += 1
                else:
                    stat["error"] += 1
                    evaluator_errors += 1
                if o.score is not None:
                    stat["_scores"].append(o.score)
                    scores.setdefault(o.evaluator, []).append(o.score)

        case_lat = [a.latency_ms for a in atts if a.latency_ms is not None]
        case_rows[meta.case_key] = {
            "severity": meta.severity,
            "tags": list(meta.tags),
            "passed": passed,
            "attempts": len(atts),
            "pass_fraction": pass_fraction,
            "flaky": flaky,
            "failing_checks": failing,
            "scores": {k: round(mean(v), 4) for k, v in scores.items()},
            "latency_ms": round(mean(case_lat), 1) if case_lat else None,
            "result_ids": [a.result_id for a in atts if a.result_id is not None],
        }
        for tag in meta.tags or ["(untagged)"]:
            t = by_tag.setdefault(tag, {"cases": 0, "failed": 0, "passed": 0, "unknown": 0})
            t["cases"] += 1
            t["passed" if passed else ("failed" if passed is False else "unknown")] += 1
        s = by_sev.setdefault(meta.severity, {"cases": 0, "failed": 0, "passed": 0, "unknown": 0})
        s["cases"] += 1
        s["passed" if passed else ("failed" if passed is False else "unknown")] += 1

    for stat in by_eval.values():
        sc = stat.pop("_scores")
        stat["mean_score"] = round(mean(sc), 4) if sc else None

    n_passed = sum(1 for c in case_rows.values() if c["passed"] is True)
    n_failed = sum(1 for c in case_rows.values() if c["passed"] is False)
    determinable = n_passed + n_failed
    lo, hi = wilson_interval(n_passed, determinable)

    avg_in = mean(in_tok) if in_tok else None
    avg_out = mean(out_tok) if out_tok else None
    cost_per_req = estimate_cost(avg_in, avg_out, pricing)

    totals = {
        "cases": len(case_rows),
        "determinable": determinable,
        "passed": n_passed,
        "failed": n_failed,
        "unknown": len(case_rows) - determinable,
        "pass_rate": (n_passed / determinable) if determinable else None,
        "pass_rate_ci95": [lo, hi],
        "critical_failures": sorted(k for k, c in case_rows.items() if c["severity"] == "critical" and c["passed"] is False),
        "critical_unknown": sorted(k for k, c in case_rows.items() if c["severity"] == "critical" and c["passed"] is None),
        "flaky_cases": sorted(k for k, c in case_rows.items() if c["flaky"]),
        "requests": requests,
        "errors": errors,
        "error_rate": (errors / requests) if requests else None,
        "evaluator_errors": evaluator_errors,
        "latency_p50_ms": _r(percentile(latencies, 50)),
        "latency_p95_ms": _r(percentile(latencies, 95)),
        "latency_mean_ms": _r(mean(latencies)),
        "avg_input_tokens": _r(avg_in),
        "avg_output_tokens": _r(avg_out),
        "token_coverage": (token_known / requests) if requests else None,
        "est_cost_per_100_requests": round(cost_per_req * 100, 6) if cost_per_req is not None else None,
    }
    return {
        "totals": totals,
        "by_evaluator": dict(sorted(by_eval.items())),
        "by_tag": dict(sorted(by_tag.items())),
        "by_severity": by_sev,
        "cases": case_rows,
        "pricing": pricing,
    }


def _r(v: Optional[float], nd: int = 2) -> Optional[float]:
    return round(v, nd) if v is not None else None
