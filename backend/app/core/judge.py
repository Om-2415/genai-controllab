"""Optional LLM-as-judge evaluator.

Talks to any OpenAI-compatible ``/chat/completions`` endpoint. Judge scores are
recorded with the judge model and prompt version, and they are *not* treated as
ground truth: the default policy uses them for REVIEW, never as the only reason
to PASS. If the judge is not configured, the check is recorded as
``unavailable`` instead of being skipped silently.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from .evaluators import JUDGE_EVALUATOR, JUDGE_VERSION
from .datatypes import CaseSpec, EvalOutcome, RawResult

JUDGE_PROMPT_VERSION = "judge-rubric-v1"

SYSTEM_PROMPT = (
    "You are a strict evaluator of a customer-facing AI assistant. "
    "Score the RESPONSE against the RUBRIC on a scale from 0.0 to 1.0. "
    "Use only the provided QUESTION, CONTEXT and REFERENCE; do not assume facts. "
    'Reply with JSON only: {"score": <number 0-1>, "reason": "<one sentence>"}'
)


@dataclass
class JudgeConfig:
    base_url: str
    api_key: str
    model: str
    timeout_s: float = 30.0


def build_user_prompt(case: CaseSpec, result: RawResult, rubric: str) -> str:
    question = case.input.get("question") or json.dumps(case.input)
    return (
        f"RUBRIC:\n{rubric}\n\n"
        f"QUESTION:\n{question}\n\n"
        f"CONTEXT:\n{case.context or '(none)'}\n\n"
        f"REFERENCE ANSWER:\n{case.expected_output or '(none)'}\n\n"
        f"RESPONSE:\n{result.output_text or ''}"
    )


def parse_judge_reply(text: str) -> tuple[Optional[float], str]:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None, "Judge reply was not JSON."
    try:
        data = json.loads(match.group(0))
        score = float(data.get("score"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None, "Judge reply could not be parsed."
    return max(0.0, min(1.0, score)), str(data.get("reason", ""))[:500]


class LLMJudge:
    """Callable compatible with ``evaluators.run_checks(judge=...)``."""

    def __init__(self, cfg: JudgeConfig, http_client=None):
        self.cfg = cfg
        self._client = http_client

    def _post(self, payload: dict) -> dict:
        import httpx  # imported lazily so the core stays importable without it

        client = self._client or httpx.Client(timeout=self.cfg.timeout_s)
        try:
            resp = client.post(
                self.cfg.base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {self.cfg.api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()
        finally:
            if self._client is None:
                client.close()

    def __call__(self, case: CaseSpec, result: RawResult, params: dict) -> EvalOutcome:
        rubric = params.get("rubric") or "The response answers the question correctly and is supported by the context."
        min_score = float(params.get("min_score", 0.7))
        base = dict(
            evaluator=JUDGE_EVALUATOR, evaluator_version=JUDGE_VERSION, family="judge", config=params,
            judge_model=self.cfg.model, judge_prompt_version=JUDGE_PROMPT_VERSION,
        )
        try:
            data = self._post({
                "model": self.cfg.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(case, result, rubric)},
                ],
            })
            text = data["choices"][0]["message"]["content"]
        except Exception as exc:
            return EvalOutcome(label="error", passed=None, score=None,
                               explanation=f"Judge call failed: {exc}", **base)
        score, reason = parse_judge_reply(text)
        if score is None:
            return EvalOutcome(label="error", passed=None, score=None, explanation=reason, **base)
        passed = score >= min_score
        return EvalOutcome(
            label="pass" if passed else "fail", passed=passed, score=score,
            explanation=f"Judge score {score:.2f} (min {min_score}). {reason} "
                        f"[LLM-judge verdicts are approximate.]",
            **base,
        )
