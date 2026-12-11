import json

import pytest

from app.core import dataset_io, reports
from app.core.hashing import sha256_of
from app.core.redaction import redact_obj, redact_text


def test_parse_json_and_csv_roundtrip():
    data = {"name": "x", "cases": [
        {"case_key": "a", "input": "What is the return policy?", "tags": "returns;faq", "severity": "high",
         "checks": [{"type": "contains", "values": ["30 days"]}]},
        {"question": "Hi there"},
    ]}
    parsed = dataset_io.parse(json.dumps(data), "json")
    assert parsed["cases"][0]["input"] == {"question": "What is the return policy?"}
    assert parsed["cases"][0]["tags"] == ["returns", "faq"]
    assert parsed["cases"][1]["case_key"].startswith("002-")
    csv_text = dataset_io.to_csv(parsed["cases"])
    again = dataset_io.parse(csv_text, "csv")
    assert again["cases"] == parsed["cases"]


def test_dataset_validation_errors():
    with pytest.raises(dataset_io.DatasetError, match="unknown check"):
        dataset_io.parse(json.dumps([{"input": "q", "checks": [{"type": "magic"}]}]), "json")
    with pytest.raises(dataset_io.DatasetError, match="duplicate"):
        dataset_io.parse(json.dumps([{"case_key": "a", "input": "q"}, {"case_key": "a", "input": "r"}]), "json")
    with pytest.raises(dataset_io.DatasetError, match="severity"):
        dataset_io.parse(json.dumps([{"input": "q", "severity": "urgent"}]), "json")


def test_hash_is_order_independent():
    assert sha256_of({"a": 1, "b": [1, 2]}) == sha256_of({"b": [1, 2], "a": 1})


def test_redaction_keeps_allow_list():
    out = redact_text("Mail support@example.com or jane@gmail.com, call 555-123-4567", ["support@example.com"])
    assert out and "support@example.com" in out and "jane@gmail.com" not in out and "[REDACTED_PHONE]" in out
    obj = redact_obj({"output": "call 555-123-4567", "trace_id": "a1234567890b", "meta": [{"x": "jane@gmail.com"}]})
    assert obj["trace_id"] == "a1234567890b" and "[REDACTED_PHONE]" in obj["output"]
    assert obj["meta"][0]["x"] == "[REDACTED_EMAIL]"
    assert "98765" not in redact_text("Priya: +91 98765 43210")


def test_report_renders_and_escapes():
    evidence = {
        "schema": "controllab.evidence/v1",
        "bundle": {"id": 1, "created_at": "now", "created_by": "alice"},
        "application": {"name": "Bot <script>", "environment": "staging"},
        "candidate": {"version": {"version_label": "v2", "prompt_ref": "p2", "model_ref": None, "retrieval_ref": None,
                                  "tool_schema_ref": None, "code_commit": None, "config_hash": "abc"},
                      "run": {"id": 2, "completed_at": "t", "evaluator_suite_version": "core-x",
                              "judge_enabled": False, "judge_model": None}},
        "baseline": None,
        "dataset": {"name": "ds", "version": 1, "case_count": 1, "content_hash": "f" * 64},
        "policy": {"name": "default", "version": 1},
        "summary": {"totals": {"pass_rate": 1.0, "passed": 1, "determinable": 1, "pass_rate_ci95": [0.2, 1.0],
                               "critical_failures": [], "latency_p95_ms": 10.0, "est_cost_per_100_requests": None}},
        "comparison": None,
        "decision": {"decision": "REVIEW", "reasons": [{"code": "REVIEW:X"}],
                     "rules": [{"rule_id": "r", "description": "d", "state": "insufficient", "action": "BLOCK", "message": "m"}]},
        "cases": [{"case_key": "a", "severity": "low", "tags": ["t"], "baseline_passed": None, "candidate_passed": True,
                   "change": "unknown", "candidate_failing_checks": []}],
        "critical_findings": [],
        "limitations": ["small sample"],
    }
    html = reports.render_html(evidence, "deadbeef", {"status": "PENDING_REVIEW", "final_decision": "REVIEW", "history": []})
    assert "Bot &lt;script&gt;" in html and "deadbeef" in html and "small sample" in html
    assert reports.render_csv(evidence).splitlines()[1].startswith("a,low,t,—,pass")
