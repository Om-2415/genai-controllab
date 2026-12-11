"""Execution runner: calls the application under test for every case and attempt.

Integration contract (HTTP JSON adapter)::

    POST <endpoint>
    {"input": {...}, "metadata": {"version": "v2", "case_key": "...", "run_id": 12, "attempt": 1}}

    200 OK
    {"output": "..." | {...},
     "metadata": {"model": "...", "prompt_version": "...", "input_tokens": 120,
                  "output_tokens": 18, "tool_calls": [{"name": "...", "arguments": {...}}]},
     "trace_id": "optional",
     "events": [{"name": "retrieve", "type": "retrieval", "start_ms": 0, "duration_ms": 12}]}

Fields the application does not return are stored as ``None`` ("unavailable"),
never invented. Safety limits: per-request timeout, bounded retries on
transport errors / 5xx, a concurrency cap and a hard request budget.
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from .datatypes import CaseSpec, RawResult


@dataclass
class RunnerSettings:
    endpoint: str
    version_label: str
    run_id: Optional[int] = None
    repeats: int = 1
    concurrency: int = 4
    timeout_s: float = 30.0
    retries: int = 1
    max_requests: int = 500
    headers: dict[str, str] = field(default_factory=dict)


def _to_int(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def parse_response(case_key: str, attempt: int, status_code: int, body_text: str,
                   latency_ms: float) -> RawResult:
    """Normalise an HTTP response into a RawResult."""
    base = RawResult(case_key=case_key, attempt=attempt, status="ok",
                     latency_ms=round(latency_ms, 2), http_status=status_code)
    if status_code >= 400:
        base.status = "error"
        base.error = f"HTTP {status_code}: {body_text[:300]}"
        base.raw_response = body_text[:2000]
        return base
    try:
        body = json.loads(body_text)
    except json.JSONDecodeError:
        base.status = "invalid_response"
        base.error = "Response body is not JSON (contract requires a JSON object)."
        base.raw_response = body_text[:2000]
        return base
    if not isinstance(body, dict) or "output" not in body:
        base.status = "invalid_response"
        base.error = "Response JSON has no 'output' field."
        base.raw_response = body
        return base

    base.raw_response = body
    output = body.get("output")
    if isinstance(output, (dict, list)):
        base.output_json = output
        base.output_text = json.dumps(output, ensure_ascii=False)
    else:
        base.output_text = "" if output is None else str(output)

    meta = body.get("metadata") or {}
    if isinstance(meta, dict):
        base.model = meta.get("model")
        base.prompt_version = meta.get("prompt_version")
        base.input_tokens = _to_int(meta.get("input_tokens"))
        base.output_tokens = _to_int(meta.get("output_tokens"))
        calls = meta.get("tool_calls") or []
        base.tool_calls = [c for c in calls if isinstance(c, dict)] if isinstance(calls, list) else []
    base.trace_id = body.get("trace_id")
    events = body.get("events") or []
    base.events = [e for e in events if isinstance(e, dict)] if isinstance(events, list) else []
    return base


async def _call_once(client, settings: RunnerSettings, case: CaseSpec, attempt: int) -> RawResult:
    import httpx

    payload = {
        "input": case.input,
        "metadata": {
            "version": settings.version_label,
            "case_key": case.case_key,
            "run_id": settings.run_id,
            "attempt": attempt,
        },
    }
    last_error = "unknown error"
    for try_no in range(settings.retries + 1):
        start = time.perf_counter()
        try:
            resp = await client.post(settings.endpoint, json=payload, headers=settings.headers,
                                     timeout=settings.timeout_s)
            latency = (time.perf_counter() - start) * 1000
            if resp.status_code >= 500 and try_no < settings.retries:
                last_error = f"HTTP {resp.status_code}"
                await asyncio.sleep(0.2 * (2 ** try_no))
                continue
            return parse_response(case.case_key, attempt, resp.status_code, resp.text, latency)
        except httpx.TimeoutException:
            last_error = f"timed out after {settings.timeout_s}s"
            status = "timeout"
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            status = "error"
        if try_no < settings.retries:
            await asyncio.sleep(0.2 * (2 ** try_no))
    return RawResult(case_key=case.case_key, attempt=attempt, status=status, error=last_error)


async def run_cases(
    settings: RunnerSettings,
    cases: list[CaseSpec],
    on_result: Optional[Callable[[CaseSpec, RawResult], Awaitable[None] | None]] = None,
    client=None,
) -> list[tuple[CaseSpec, RawResult]]:
    """Execute every (case, attempt). Returns results in a stable order."""
    import httpx

    jobs = [(c, a) for c in cases for a in range(1, max(1, settings.repeats) + 1)]
    if len(jobs) > settings.max_requests:
        raise ValueError(
            f"Run would make {len(jobs)} requests, above the budget of {settings.max_requests}. "
            "Reduce repeats or cases, or raise MAX_REQUESTS_PER_RUN."
        )
    sem = asyncio.Semaphore(max(1, settings.concurrency))
    own_client = client is None
    client = client or httpx.AsyncClient()

    async def worker(case: CaseSpec, attempt: int):
        async with sem:
            res = await _call_once(client, settings, case, attempt)
        if on_result is not None:
            maybe = on_result(case, res)
            if asyncio.iscoroutine(maybe):
                await maybe
        return case, res

    try:
        results = await asyncio.gather(*(worker(c, a) for c, a in jobs))
    finally:
        if own_client:
            await client.aclose()
    return list(results)
