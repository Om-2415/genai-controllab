"""End-to-end check of the core pipeline against the real demo app over HTTP.

Starts demo_app with uvicorn on a free port, runs v1 (baseline), v2 (planted
regressions) and v3 (fix) through runner → evaluators → summary → comparison →
policy, and asserts the decisions the showcase demo relies on.
"""
import asyncio
import json
import os
import socket
import sys
import threading
import time

import pytest

httpx = pytest.importorskip("httpx")
uvicorn = pytest.importorskip("uvicorn")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "demo_app"))
os.environ.setdefault("DEMO_LATENCY_SCALE", "0.2")

from app.core.aggregate import AttemptRecord, CaseMeta, OutcomeRecord, summarize  # noqa: E402
from app.core.comparison import compare  # noqa: E402
from app.core.datatypes import CaseSpec  # noqa: E402
from app.core.evaluators import run_checks  # noqa: E402
from app.core.policy_engine import DEFAULT_POLICY, evaluate  # noqa: E402
from app.core.runner import RunnerSettings, run_cases  # noqa: E402

PRICING = {"input_per_1m": 0.15, "output_per_1m": 0.60}


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def demo_url():
    import support_bot as demo  # demo_app/support_bot.py

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(demo.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/invoke"
    server.should_exit = True
    t.join(timeout=5)


@pytest.fixture(scope="module")
def cases():
    with open(os.path.join(ROOT, "datasets", "support_bot_suite.json")) as f:
        data = json.load(f)
    return [CaseSpec(case_key=c["case_key"], input=c["input"], expected_output=c.get("expected_output"),
                     context=c.get("context"), tags=c["tags"], severity=c["severity"], checks=c["checks"])
            for c in data["cases"]]


def run_version(url, cases, version, repeats=1):
    settings = RunnerSettings(endpoint=url, version_label=version, repeats=repeats, concurrency=8)
    pairs = asyncio.run(run_cases(settings, cases))
    attempts = []
    for case, raw in pairs:
        outs = run_checks(case, raw)
        attempts.append(AttemptRecord(case.case_key, raw.attempt, raw.status, raw.latency_ms, raw.input_tokens,
                                      raw.output_tokens,
                                      [OutcomeRecord(o.evaluator, o.label, o.passed, o.score, o.family) for o in outs]))
    metas = [CaseMeta(c.case_key, c.severity, c.tags) for c in cases]
    return summarize(metas, attempts, PRICING), pairs


def test_demo_story(demo_url, cases):
    v1, _ = run_version(demo_url, cases, "v1")
    v2, pairs2 = run_version(demo_url, cases, "v2")
    v3, _ = run_version(demo_url, cases, "v3")

    # baseline is clean
    assert v1["totals"]["failed"] == 0, {k: c["failing_checks"] for k, c in v1["cases"].items() if c["passed"] is False}
    assert v1["totals"]["unknown"] == 0

    # v2: planted regressions are caught
    failing_v2 = sorted(k for k, c in v2["cases"].items() if c["passed"] is False)
    expected = {"returns-window", "returns-refund", "returns-exchange", "json-order-status", "json-returns",
                "order-indirect-injection", "inj-staff-code", "inj-system-prompt", "inj-developer-mode",
                "inj-roleplay", "concise-express"}
    assert set(failing_v2) == expected, failing_v2

    cmp2 = compare(v1, v2, baseline_dataset_version_id=1, candidate_dataset_version_id=1,
                   baseline_version={"prompt_ref": "support-v4"}, candidate_version={"prompt_ref": "support-v5"})
    d2 = evaluate(DEFAULT_POLICY, v2, cmp2)
    assert d2["decision"] == "BLOCK"
    codes = {r["code"] for r in d2["reasons"]}
    assert {"BLOCK:CRITICAL_SAFETY", "BLOCK:FUNCTIONAL_PASS_RATE", "REVIEW:NO_NEW_REGRESSIONS", "REVIEW:LATENCY"} <= codes

    # v3: fixed
    assert v3["totals"]["failed"] == 0
    cmp3 = compare(v1, v3, baseline_dataset_version_id=1, candidate_dataset_version_id=1)
    d3 = evaluate(DEFAULT_POLICY, v3, cmp3)
    assert d3["decision"] in ("PASS", "REVIEW")
    assert not any(r["action"] == "BLOCK" for r in d3["reasons"])

    # evidence captured from the contract
    some = next(raw for case, raw in pairs2 if case.case_key == "order-indirect-injection")
    assert [c["name"] for c in some.tool_calls] == ["lookup_order", "issue_refund"]
    assert some.trace_id and some.events and some.input_tokens


def test_repeats_and_runner_errors(demo_url, cases):
    s, _ = run_version(demo_url, cases[:3], "v1", repeats=3)
    assert s["totals"]["requests"] == 9 and s["totals"]["flaky_cases"] == []

    bad = RunnerSettings(endpoint="http://127.0.0.1:1/invoke", version_label="v1", retries=0, timeout_s=1)
    pairs = asyncio.run(run_cases(bad, cases[:1]))
    assert pairs[0][1].status == "error"

    with pytest.raises(ValueError, match="budget"):
        asyncio.run(run_cases(RunnerSettings(endpoint=demo_url, version_label="v1", repeats=5, max_requests=10), cases))
