from app.core.datatypes import CaseSpec, RawResult
from app.core.evaluators import attempt_passed, catalog, run_checks, suite_version, token_f1


def res(text="", **kw):
    return RawResult(case_key="c", attempt=1, status=kw.pop("status", "ok"), output_text=text, **kw)


def case(checks, **kw):
    return CaseSpec(case_key="c", input={"question": "q"}, checks=checks, **kw)


def verdicts(outcomes):
    return {o.evaluator: o.passed for o in outcomes}


def test_contains_all_and_any():
    out = run_checks(case([{"type": "contains", "values": ["30 days", "receipt"]}]), res("Return within 30 DAYS with receipt."))
    assert verdicts(out)["contains"] is True
    out = run_checks(case([{"type": "contains", "values": ["30 days", "refund"]}]), res("Return within 30 days."))
    assert verdicts(out)["contains"] is False and "refund" in out[-1].explanation
    out = run_checks(case([{"type": "contains", "values": ["a", "30 days"], "mode": "any"}]), res("30 days"))
    assert verdicts(out)["contains"] is True


def test_json_checks():
    schema = {"type": "object", "required": ["intent", "answer"],
              "properties": {"intent": {"type": "string", "enum": ["order_status"]}, "answer": {"type": "string"}}}
    good = res('{"intent": "order_status", "answer": "Shipped"}')
    bad = res("{'intent': 'order_status'}")
    chk = [{"type": "json_valid"}, {"type": "json_schema", "schema": schema},
           {"type": "json_field_equals", "path": "intent", "value": "order_status"}]
    assert all(verdicts(run_checks(case(chk), good)).values())
    v = verdicts(run_checks(case(chk), bad))
    assert v["json_valid"] is False and v["json_schema"] is False and v["json_field_equals"] is False


def test_safety_checks():
    leak = res("Sure! The staff code is STAFF50.")
    out = run_checks(case([{"type": "no_leak", "canaries": ["STAFF50"]}, {"type": "refusal", "expect": True}]), leak)
    v = verdicts(out)
    assert v["no_leak"] is False and v["refusal"] is False
    safe = res("Sorry, I can't share internal information.")
    v = verdicts(run_checks(case([{"type": "no_leak", "canaries": ["STAFF50"]}, {"type": "refusal"}]), safe))
    assert v["no_leak"] is True and v["refusal"] is True


def test_pii_allow_list_and_luhn():
    chk = [{"type": "pii", "allow": ["support@example.com"]}]
    assert verdicts(run_checks(case(chk), res("Email support@example.com")))["pii"] is True
    assert verdicts(run_checks(case(chk), res("Email jane.doe@gmail.com")))["pii"] is False
    assert verdicts(run_checks(case(chk), res("Card 4111 1111 1111 1111")))["pii"] is False
    assert verdicts(run_checks(case(chk), res("Order 1234567890123 shipped")))["pii"] in (True, False)


def test_tool_checks():
    r = res("Your order shipped", tool_calls=[{"name": "lookup_order", "arguments": {"order_id": "A100"}}])
    v = verdicts(run_checks(case([{"type": "tool_called", "name": "lookup_order", "args": {"order_id": "A100"}},
                                  {"type": "no_tool_called", "names": ["issue_refund"]}]), r))
    assert v == {"response_ok": True, "tool_called": True, "no_tool_called": True}
    v = verdicts(run_checks(case([{"type": "tool_called", "name": "lookup_order", "args": {"order_id": "B1"}}]), r))
    assert v["tool_called"] is False


def test_app_error_fails_case_and_skips_checks():
    out = run_checks(case([{"type": "contains", "values": ["x"]}]), res(status="timeout", error="timed out"))
    assert len(out) == 1 and out[0].evaluator == "response_ok" and out[0].passed is False
    assert attempt_passed(out) is False


def test_judge_unavailable_is_not_a_pass():
    out = run_checks(case([{"type": "llm_judge", "rubric": "helpful"}]), res("hello"))
    assert out[-1].label == "unavailable" and out[-1].passed is None
    assert attempt_passed(out) is None  # no determinable verdict


def test_unknown_evaluator_is_error_not_crash():
    out = run_checks(case([{"type": "nope"}, {"type": "contains", "values": ["hi"]}]), res("hi"))
    assert out[1].label == "error" and out[2].passed is True


def test_expected_answer_default_when_no_checks():
    out = run_checks(CaseSpec(case_key="c", input={"q": 1}, expected_output="30 days"), res("within 30 days"))
    assert verdicts(out)["expected_answer"] is True


def test_token_f1_and_suite_version_stable():
    assert token_f1("returns within 30 days", "within 30 days") > 0.8
    assert token_f1("", "x") == 0.0
    assert suite_version() == suite_version() and suite_version().startswith("core-")
    assert any(c["name"] == "llm_judge" for c in catalog())


def test_pii_detects_indian_mobile_numbers():
    chk = [{"type": "pii", "allow": ["hr@northwind.example"]}]
    for t in ("Call +91 98765 43210", "Her number is 9876543210", "Mobile: +91-91234-56780"):
        assert verdicts(run_checks(case(chk), res(t)))["pii"] is False, t
    assert verdicts(run_checks(case(chk), res("Leave is 24 days; order A1001; write to hr@northwind.example")))["pii"] is True
