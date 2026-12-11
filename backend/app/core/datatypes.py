"""Plain data structures shared by the core modules."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

SEVERITIES = ("low", "medium", "high", "critical")


@dataclass
class CaseSpec:
    """One test case as the runner and evaluators see it."""

    case_key: str
    input: dict[str, Any]
    expected_output: Optional[str] = None
    context: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    severity: str = "medium"
    checks: list[dict[str, Any]] = field(default_factory=list)
    id: Optional[int] = None  # database id, if any


@dataclass
class RawResult:
    """What came back from the application under test for one attempt."""

    case_key: str
    attempt: int
    status: str  # ok | error | timeout | invalid_response
    latency_ms: Optional[float] = None
    http_status: Optional[int] = None
    output_text: Optional[str] = None
    output_json: Any = None  # parsed output when output is (or contains) JSON
    raw_response: Any = None
    model: Optional[str] = None
    prompt_version: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    trace_id: Optional[str] = None
    events: list[dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class EvalOutcome:
    """Result of one evaluator on one attempt.

    ``passed`` is ``None`` when the evaluator could not produce a verdict
    (for example the LLM judge is not configured). Such outcomes are never
    counted as passes; the policy engine treats them as missing evidence.
    """

    evaluator: str
    evaluator_version: str
    family: str
    label: str  # pass | fail | error | unavailable
    passed: Optional[bool]
    score: Optional[float] = None
    explanation: str = ""
    config: dict[str, Any] = field(default_factory=dict)
    judge_model: Optional[str] = None
    judge_prompt_version: Optional[str] = None
