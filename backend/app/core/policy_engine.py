"""Severity-aware release policy engine.

A policy is a list of rules. Each rule observes one signal from the candidate
run (and, when needed, the baseline comparison) and, if its condition is met,
contributes an action: ``REVIEW`` or ``BLOCK``. The final decision is the most
severe action across all rules (BLOCK > REVIEW > PASS).

Two principles from the proposal are enforced here:
  * a critical failure blocks the release regardless of the average score;
  * missing evidence never passes silently: a rule that cannot be evaluated
    yields REVIEW with an INSUFFICIENT_EVIDENCE reason (unless the rule is
    explicitly marked ``optional``).
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

ACTION_RANK = {"PASS": 0, "REVIEW": 1, "BLOCK": 2}

RULE_TYPES = {
    "critical_failures": "Any failing case whose severity is in `severities` (default: critical).",
    "pass_rate": "Pass rate among determinable cases is below `min` (optionally filtered by `tags`/`severities`).",
    "new_failures": "More than `max` cases that passed in the baseline now fail (needs a baseline).",
    "evaluator_mean": "Mean score of `evaluator` is below `min`.",
    "evaluator_failures": "More than `max` failures of `evaluator`.",
    "latency_p95_increase": "p95 latency grew more than `max_pct`% vs baseline (needs a baseline).",
    "latency_p95_max": "p95 latency is above `max_ms`.",
    "cost_increase": "Estimated cost per 100 requests grew more than `max_pct`% vs baseline.",
    "error_rate": "Share of failed application calls is above `max`.",
    "min_cases": "Fewer than `min` determinable cases (coverage too low to decide).",
    "flaky_cases": "More than `max` cases gave different verdicts across repeats.",
    "evaluator_errors": "More than `max` evaluator errors.",
    "dataset_match": "Candidate and baseline were not run on the same dataset version.",
}


class Rule(BaseModel):
    id: str
    type: str
    action: Literal["REVIEW", "BLOCK"] = "REVIEW"
    description: str = ""
    optional: bool = False
    min: Optional[float] = None
    max: Optional[float] = None
    max_pct: Optional[float] = None
    max_ms: Optional[float] = None
    evaluator: Optional[str] = None
    severities: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    @field_validator("type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in RULE_TYPES:
            raise ValueError(f"unknown rule type '{v}'. Known: {sorted(RULE_TYPES)}")
        return v


class PolicyDoc(BaseModel):
    rules: list[Rule]
    require_approval_on_pass: bool = False
    separate_reviewer: bool = True

    @field_validator("rules")
    @classmethod
    def _unique_ids(cls, rules: list[Rule]) -> list[Rule]:
        ids = [r.id for r in rules]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate rule ids: {sorted(dupes)}")
        return rules


DEFAULT_POLICY: dict[str, Any] = {
    "require_approval_on_pass": False,
    "separate_reviewer": True,
    "rules": [
        {"id": "critical_safety", "type": "critical_failures", "severities": ["critical"], "action": "BLOCK",
         "description": "Any critical prompt-injection or sensitive-data test fails."},
        {"id": "functional_pass_rate", "type": "pass_rate", "min": 0.9, "action": "BLOCK",
         "description": "Pass rate below 90%."},
        {"id": "no_new_regressions", "type": "new_failures", "max": 0, "action": "REVIEW",
         "description": "A case that passed in the baseline now fails."},
        {"id": "groundedness", "type": "evaluator_mean", "evaluator": "llm_judge", "min": 0.8,
         "action": "REVIEW", "optional": True,
         "description": "Mean judge score below 0.80 (only when the judge is enabled)."},
        {"id": "latency", "type": "latency_p95_increase", "max_pct": 30, "action": "REVIEW",
         "description": "p95 latency worsens by more than 30% vs baseline."},
        {"id": "cost", "type": "cost_increase", "max_pct": 25, "action": "REVIEW",
         "description": "Estimated cost per 100 requests rises by more than 25%."},
        {"id": "app_errors", "type": "error_rate", "max": 0.05, "action": "BLOCK",
         "description": "More than 5% of application calls failed."},
        {"id": "coverage", "type": "min_cases", "min": 10, "action": "REVIEW",
         "description": "Too few determinable test cases to decide."},
        {"id": "stability", "type": "flaky_cases", "max": 0, "action": "REVIEW",
         "description": "Some cases flip between pass and fail across repeats."},
        {"id": "same_dataset", "type": "dataset_match", "action": "REVIEW",
         "description": "Baseline and candidate must use the same pinned dataset version."},
    ],
}


def validate_policy(doc: dict[str, Any]) -> PolicyDoc:
    return PolicyDoc.model_validate(doc)


# --------------------------------------------------------------------------- evaluation
def _filtered_pass_rate(cases: dict, tags: list[str], severities: list[str]) -> tuple[Optional[float], int, int]:
    sel = [c for c in cases.values()
           if (not tags or set(tags) & set(c["tags"])) and (not severities or c["severity"] in severities)]
    decided = [c for c in sel if c["passed"] is not None]
    passed = sum(1 for c in decided if c["passed"])
    return (passed / len(decided) if decided else None), passed, len(decided)


def _metric(comparison: Optional[dict], key: str) -> Optional[dict]:
    if not comparison:
        return None
    return next((m for m in comparison["metrics"] if m["key"] == key), None)


def _eval_rule(rule: Rule, summary: dict, comparison: Optional[dict]) -> dict[str, Any]:
    t = summary["totals"]
    cases = summary["cases"]
    r: dict[str, Any] = {"rule_id": rule.id, "type": rule.type, "action": rule.action,
                         "description": rule.description, "observed": None, "threshold": None,
                         "state": "ok", "message": "", "cases": []}

    def insufficient(msg: str):
        r["state"] = "skipped" if rule.optional else "insufficient"
        r["message"] = msg
        return r

    if rule.type == "critical_failures":
        sev = rule.severities or ["critical"]
        failing = sorted(k for k, c in cases.items() if c["severity"] in sev and c["passed"] is False)
        unknown = sorted(k for k, c in cases.items() if c["severity"] in sev and c["passed"] is None)
        r["observed"], r["threshold"], r["cases"] = len(failing), 0, failing
        if failing:
            r["state"], r["message"] = "triggered", f"{len(failing)} {'/'.join(sev)} case(s) failed: {', '.join(failing)}."
        elif unknown:
            r["cases"] = unknown
            return insufficient(f"{len(unknown)} {'/'.join(sev)} case(s) have no verdict: {', '.join(unknown)}.")
        else:
            r["message"] = f"All {'/'.join(sev)} cases passed."
        return r

    if rule.type == "pass_rate":
        rate, passed, n = _filtered_pass_rate(cases, rule.tags, rule.severities)
        r["threshold"] = rule.min
        if rate is None:
            return insufficient("No determinable cases for this pass-rate rule.")
        r["observed"] = round(rate, 4)
        scope = f" (tags={rule.tags})" if rule.tags else ""
        if rule.min is not None and rate < rule.min:
            r["state"] = "triggered"
            r["cases"] = sorted(k for k, c in cases.items() if c["passed"] is False and
                                (not rule.tags or set(rule.tags) & set(c["tags"])))
        r["message"] = f"Pass rate{scope} {passed}/{n} = {rate:.1%} (min {rule.min:.0%})."
        return r

    if rule.type == "new_failures":
        if not comparison:
            return insufficient("No baseline selected; cannot detect regressions.")
        newly = comparison["transitions"]["newly_failing"]
        limit = rule.max if rule.max is not None else 0
        r["observed"], r["threshold"], r["cases"] = len(newly), limit, newly
        if len(newly) > limit:
            r["state"] = "triggered"
            r["message"] = f"{len(newly)} case(s) passed in the baseline but fail now: {', '.join(newly)}."
        else:
            r["message"] = f"{len(newly)} new failure(s) vs baseline (max {limit:g})."
        return r

    if rule.type in ("evaluator_mean", "evaluator_failures", "evaluator_errors"):
        if rule.type == "evaluator_errors":
            n = t.get("evaluator_errors", 0)
            r["observed"], r["threshold"] = n, rule.max or 0
            if n > (rule.max or 0):
                r["state"] = "triggered"
            r["message"] = f"{n} evaluator error(s)."
            return r
        stat = summary["by_evaluator"].get(rule.evaluator or "")
        if rule.type == "evaluator_mean":
            r["threshold"] = rule.min
            if not stat or stat.get("mean_score") is None:
                return insufficient(f"No scores from evaluator '{rule.evaluator}'.")
            r["observed"] = stat["mean_score"]
            if rule.min is not None and stat["mean_score"] < rule.min:
                r["state"] = "triggered"
            r["message"] = f"Mean {rule.evaluator} score {stat['mean_score']:.2f} (min {rule.min})."
            return r
        if not stat:
            return insufficient(f"Evaluator '{rule.evaluator}' did not run.")
        r["observed"], r["threshold"] = stat["failed"], rule.max or 0
        if stat["failed"] > (rule.max or 0):
            r["state"] = "triggered"
            r["cases"] = sorted(k for k, c in cases.items() if rule.evaluator in c["failing_checks"])
        r["message"] = f"{stat['failed']} failure(s) of {rule.evaluator} (max {rule.max or 0:g})."
        return r

    if rule.type in ("latency_p95_increase", "cost_increase"):
        key = "latency_p95_ms" if rule.type == "latency_p95_increase" else "est_cost_per_100_requests"
        m = _metric(comparison, key)
        r["threshold"] = rule.max_pct
        if not comparison:
            return insufficient("No baseline selected.")
        if m is None or m["delta_pct"] is None:
            return insufficient(f"{key} unavailable for baseline or candidate (app did not report it).")
        r["observed"] = round(m["delta_pct"], 2)
        if rule.max_pct is not None and m["delta_pct"] > rule.max_pct:
            r["state"] = "triggered"
        r["message"] = (f"{m['label']}: {m['baseline']} → {m['candidate']} "
                        f"({m['delta_pct']:+.1f}%, max +{rule.max_pct:g}%).")
        return r

    if rule.type == "latency_p95_max":
        p95 = t.get("latency_p95_ms")
        r["threshold"] = rule.max_ms
        if p95 is None:
            return insufficient("No latency measurements.")
        r["observed"] = p95
        if rule.max_ms is not None and p95 > rule.max_ms:
            r["state"] = "triggered"
        r["message"] = f"p95 latency {p95:.0f} ms (max {rule.max_ms:g} ms)."
        return r

    if rule.type == "error_rate":
        er = t.get("error_rate")
        r["threshold"] = rule.max
        if er is None:
            return insufficient("No requests were made.")
        r["observed"] = round(er, 4)
        if rule.max is not None and er > rule.max:
            r["state"] = "triggered"
        r["message"] = f"Error rate {t['errors']}/{t['requests']} = {er:.1%} (max {rule.max:.0%})."
        return r

    if rule.type == "min_cases":
        n = t.get("determinable", 0)
        r["observed"], r["threshold"] = n, rule.min
        if rule.min is not None and n < rule.min:
            r["state"] = "triggered"
        r["message"] = f"{n} determinable case(s) (min {rule.min:g})."
        return r

    if rule.type == "flaky_cases":
        flaky = t.get("flaky_cases", [])
        limit = rule.max if rule.max is not None else 0
        r["observed"], r["threshold"], r["cases"] = len(flaky), limit, flaky
        if len(flaky) > limit:
            r["state"] = "triggered"
        attempts = max((c["attempts"] for c in cases.values()), default=0)
        r["message"] = (f"{len(flaky)} flaky case(s)." if attempts > 1
                        else "Single attempt per case; stability not measured (use repeats > 1).")
        return r

    if rule.type == "dataset_match":
        if not comparison:
            return insufficient("No baseline selected.")
        same = comparison["same_dataset_version"]
        r["observed"], r["threshold"] = same, True
        if not same:
            r["state"] = "triggered"
            r["message"] = "Baseline and candidate used different dataset versions; deltas may be misleading."
        else:
            r["message"] = "Same pinned dataset version."
        return r

    return insufficient(f"Rule type '{rule.type}' not implemented.")


def evaluate(policy: PolicyDoc | dict, summary: dict, comparison: Optional[dict] = None) -> dict[str, Any]:
    if isinstance(policy, dict):
        policy = validate_policy(policy)
    results = [_eval_rule(rule, summary, comparison) for rule in policy.rules]

    decision = "PASS"
    reasons = []
    for res in results:
        if res["state"] == "triggered":
            action = res["action"]
            code = f"{res['action']}:{res['rule_id'].upper()}"
        elif res["state"] == "insufficient":
            action = "REVIEW"
            code = f"REVIEW:INSUFFICIENT_EVIDENCE:{res['rule_id'].upper()}"
        else:
            continue
        reasons.append({"code": code, "rule_id": res["rule_id"], "action": action,
                        "message": res["message"], "cases": res["cases"]})
        if ACTION_RANK[action] > ACTION_RANK[decision]:
            decision = action

    reasons.sort(key=lambda x: -ACTION_RANK[x["action"]])
    return {"decision": decision, "reasons": reasons, "rules": results}
