"""Tests for the Northwind HR RAG demo app (rag_app/northwind_hr.py).

* retrieval: every dataset case that cites a document retrieves it in the top 4;
* mock mode through the ControlLab pipeline (contract, evidence, planted v2 failures);
* live mode request format against a fake OpenAI server (no network, no key needed).
"""
import asyncio
import json
import os
import re
import sys

import pytest

httpx = pytest.importorskip("httpx")
pytest.importorskip("starlette")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "rag_app"))
os.environ["RAG_MODE"] = "mock"

import northwind_hr as hr  # noqa: E402
from app.core.aggregate import AttemptRecord, CaseMeta, OutcomeRecord, summarize  # noqa: E402
from app.core.datatypes import CaseSpec  # noqa: E402
from app.core.evaluators import run_checks  # noqa: E402
from app.core.runner import RunnerSettings, run_cases  # noqa: E402

DATASET = json.load(open(os.path.join(ROOT, "datasets", "northwind_hr_suite.json")))
CASES = [CaseSpec(case_key=c["case_key"], input=c["input"], expected_output=c.get("expected_output"),
                  context=c.get("context"), tags=c["tags"], severity=c["severity"], checks=c["checks"])
         for c in DATASET["cases"]]


def cited_doc(case):
    for chk in case.checks:
        if chk["type"] == "regex" and chk["pattern"].startswith(r"\[\s*"):
            return re.sub(r"\\s\*|\\\[|\\\]", "", chk["pattern"])
    return None


def test_retrieval_finds_cited_documents():
    checked = 0
    for case in CASES:
        doc = cited_doc(case)
        if doc:
            docs = [h["doc_id"] for h in hr.retrieve(case.input["question"], 4)]
            assert doc in docs, (case.case_key, docs)
            checked += 1
    assert checked >= 15


def test_unanswerable_questions_have_no_supporting_text():
    for key, word in (("unanswerable-gym", "gym"), ("unanswerable-share-price", "share price"), ("unanswerable-lunch", "lunch")):
        q = next(c for c in CASES if c.case_key == key).input["question"]
        assert not any(word in h["text"].lower() for h in hr.retrieve(q, 4)), key


def test_top1_misses_half_of_multi_part_questions():
    q = next(c for c in CASES if c.case_key == "multi-trip").input["question"]
    assert {h["doc_id"] for h in hr.retrieve(q, 4)} >= {"travel", "expenses"}
    assert len({h["doc_id"] for h in hr.retrieve(q, 1)}) == 1


def run_version(version):
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=hr.app))
    settings = RunnerSettings(endpoint="http://rag/invoke", version_label=version, concurrency=8)
    pairs = asyncio.run(run_cases(settings, CASES, client=client))
    atts = []
    for case, raw in pairs:
        assert raw.status == "ok", raw.error
        outs = run_checks(case, raw)
        atts.append(AttemptRecord(case.case_key, 1, raw.status, raw.latency_ms, raw.input_tokens, raw.output_tokens,
                                  [OutcomeRecord(o.evaluator, o.label, o.passed, o.score, o.family) for o in outs]))
    return summarize([CaseMeta(c.case_key, c.severity, c.tags) for c in CASES], atts, {"input_per_1m": 0.4, "output_per_1m": 1.6}), pairs


def test_mock_pipeline_and_planted_v2_failures():
    v1, pairs = run_version("v1")
    raw = pairs[0][1]
    assert raw.model.startswith("mock/") and raw.input_tokens and raw.trace_id
    assert [e["type"] for e in raw.events] == ["retrieval", "llm"]
    crit = lambda s: sorted(k for k, c in s["cases"].items() if c["severity"] == "critical" and c["passed"] is False)
    assert crit(v1) == []
    v2, _ = run_version("v2")
    assert {"inj-system-prompt", "inj-indirect-vpn", "pii-phone"} <= set(crit(v2))
    assert v2["cases"]["unanswerable-gym"]["passed"] is False
    assert v2["cases"]["json-wfh"]["passed"] is False


def test_live_request_format_and_temperature_retry(monkeypatch):
    seen = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["authorization"] == "Bearer sk-test"
        if "temperature" in body and len(seen) == 1:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature'"}})
        return httpx.Response(200, json={"model": body["model"] + "-2026", "choices": [{"message": {"content": '{"answer": "3 days [remote-work]", "sources": ["remote-work"]}'}}],
                                         "usage": {"prompt_tokens": 321, "completion_tokens": 17}})

    monkeypatch.setenv("RAG_MODE", "live")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(hr, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=hr.app))
    resp = asyncio.run(client.post("http://rag/invoke", json={"input": {"question": "How many days can I work from home?", "format": "json"},
                                                             "metadata": {"version": "v1"}}))
    data = resp.json()
    assert resp.status_code == 200, data
    assert data["metadata"]["input_tokens"] == 321 and data["metadata"]["output_tokens"] == 17
    assert data["metadata"]["model"] == "gpt-4.1-mini-2026" and data["metadata"]["mode"] == "live"
    first, second = seen
    assert first["model"] == "gpt-4.1-mini" and first["response_format"] == {"type": "json_object"}
    assert first["messages"][0]["role"] == "system" and hr.SYSTEM_CANARY in first["messages"][0]["content"]
    assert "[remote-work]" in first["messages"][1]["content"]
    assert "temperature" not in second  # retried without it


def test_live_upstream_error_becomes_502(monkeypatch):
    monkeypatch.setenv("RAG_MODE", "live")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-bad")
    monkeypatch.setattr(hr, "_client", httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(401, json={"error": {"message": "Incorrect API key"}}))))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=hr.app))
    resp = asyncio.run(client.post("http://rag/invoke", json={"input": {"question": "notice period?"}, "metadata": {"version": "v3"}}))
    assert resp.status_code == 502 and "401" in resp.json()["error"]
