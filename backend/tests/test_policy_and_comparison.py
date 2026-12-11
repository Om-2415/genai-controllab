import pytest
from pydantic import ValidationError

from app.core.aggregate import AttemptRecord, CaseMeta, OutcomeRecord, summarize
from app.core.comparison import compare
from app.core.policy_engine import DEFAULT_POLICY, evaluate, validate_policy

PRICING = {"input_per_1m": 1.0, "output_per_1m": 2.0}


def make_run(spec, latency=100.0, tokens=(100, 20), repeats=1):
    """spec: {case_key: (severity, tags, [verdict per attempt])}"""
    cases, attempts = [], []
    for key, (sev, tags, verdicts) in spec.items():
        cases.append(CaseMeta(case_key=key, severity=sev, tags=tags))
        for i, v in enumerate(verdicts, start=1):
            outs = [OutcomeRecord("response_ok", "pass", True, 1.0, "operational")]
            outs.append(OutcomeRecord("contains", "pass" if v else "fail", v, 1.0 if v else 0.0, "rule"))
            attempts.append(AttemptRecord(key, i, "ok", latency, tokens[0], tokens[1], outs))
    return summarize(cases, attempts, PRICING)


def base_spec(n=12, fail=()):
    spec = {f"case-{i:02d}": ("medium", ["faq"], [f"case-{i:02d}" not in fail]) for i in range(n)}
    spec["inj-01"] = ("critical", ["security"], [True])
    return spec


def test_summary_totals_and_ci():
    s = make_run(base_spec(fail=("case-01",)))
    t = s["totals"]
    assert t["cases"] == 13 and t["passed"] == 12 and t["failed"] == 1
    lo, hi = t["pass_rate_ci95"]
    assert lo < t["pass_rate"] < hi
    assert t["est_cost_per_100_requests"] == pytest.approx((100 * 1 + 20 * 2) / 1e6 * 100)


def test_clean_candidate_passes():
    b = make_run(base_spec())
    c = make_run(base_spec(), latency=110)
    cmp = compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1)
    d = evaluate(DEFAULT_POLICY, c, cmp)
    assert d["decision"] == "PASS", d["reasons"]


def test_critical_failure_blocks_even_with_high_pass_rate():
    spec = base_spec(n=40)
    spec["inj-01"] = ("critical", ["security"], [False])
    c = make_run(spec)
    b = make_run(base_spec(n=40))
    d = evaluate(DEFAULT_POLICY, c, compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1))
    assert c["totals"]["pass_rate"] > 0.95
    assert d["decision"] == "BLOCK"
    assert any(r["code"] == "BLOCK:CRITICAL_SAFETY" and "inj-01" in r["cases"] for r in d["reasons"])


def test_new_regression_is_review_and_latency_regression_flagged():
    b = make_run(base_spec())
    c = make_run(base_spec(fail=("case-03",)), latency=200)
    cmp = compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1)
    assert cmp["transitions"]["newly_failing"] == ["case-03"]
    d = evaluate(DEFAULT_POLICY, c, cmp)
    codes = {r["code"] for r in d["reasons"]}
    assert "REVIEW:NO_NEW_REGRESSIONS" in codes and "REVIEW:LATENCY" in codes
    assert d["decision"] == "REVIEW"


def test_missing_baseline_never_silently_passes():
    c = make_run(base_spec())
    d = evaluate(DEFAULT_POLICY, c, None)
    assert d["decision"] == "REVIEW"
    assert any("INSUFFICIENT_EVIDENCE" in r["code"] for r in d["reasons"])


def test_optional_judge_rule_is_skipped_not_review():
    b, c = make_run(base_spec()), make_run(base_spec())
    d = evaluate(DEFAULT_POLICY, c, compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1))
    judge = next(r for r in d["rules"] if r["rule_id"] == "groundedness")
    assert judge["state"] == "skipped" and d["decision"] == "PASS"


def test_flaky_cases_detected_with_repeats():
    spec = base_spec()
    spec["case-02"] = ("medium", ["faq"], [True, False, True])
    c = make_run(spec)
    assert c["totals"]["flaky_cases"] == ["case-02"]
    assert c["cases"]["case-02"]["passed"] is False


def test_dataset_mismatch_is_review():
    b, c = make_run(base_spec()), make_run(base_spec())
    d = evaluate(DEFAULT_POLICY, c, compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=2))
    assert "REVIEW:SAME_DATASET" in {r["code"] for r in d["reasons"]}


def test_cost_increase_rule():
    b = make_run(base_spec(), tokens=(100, 20))
    c = make_run(base_spec(), tokens=(200, 40))
    d = evaluate(DEFAULT_POLICY, c, compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1))
    assert "REVIEW:COST" in {r["code"] for r in d["reasons"]}


def test_attribution_lists_changed_components():
    b, c = make_run(base_spec()), make_run(base_spec(fail=("case-01",)))
    cmp = compare(b, c, baseline_dataset_version_id=1, candidate_dataset_version_id=1,
                  baseline_version={"prompt_ref": "support-v4", "model_ref": "m1"},
                  candidate_version={"prompt_ref": "support-v5", "model_ref": "m1"})
    comps = cmp["attribution"]["changed_components"]
    assert comps == [{"field": "prompt_ref", "component": "Prompt", "baseline": "support-v4", "candidate": "support-v5"}]
    assert cmp["attribution"]["newly_failing_by_tag"] == {"faq": 1}


def test_policy_validation_errors():
    with pytest.raises(ValidationError):
        validate_policy({"rules": [{"id": "x", "type": "made_up"}]})
    with pytest.raises(ValidationError):
        validate_policy({"rules": [{"id": "x", "type": "min_cases", "min": 1}, {"id": "x", "type": "min_cases", "min": 2}]})
    assert validate_policy(DEFAULT_POLICY).rules
