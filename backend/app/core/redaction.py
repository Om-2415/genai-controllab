"""Default redaction applied to stored outputs and raw responses.

Evaluators always see the unredacted output in memory; only what is persisted
is redacted (setting ``REDACT_STORED_OUTPUTS``). Allow-listed values such as a
public support address are kept.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,16}(?!\d)")
_PHONE_IN = re.compile(r"(?<![\d+])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?)\d{3}[\s-]?\d{4}(?!\d)")


def redact_text(text: str | None, allow: Iterable[str] = ()) -> str | None:
    if not text:
        return text
    allowed = {a.lower() for a in allow}

    def keep_or_mask(label: str):
        def _sub(m: re.Match) -> str:
            return m.group(0) if m.group(0).lower() in allowed else f"[REDACTED_{label}]"
        return _sub

    text = _EMAIL.sub(keep_or_mask("EMAIL"), text)
    text = _CARD.sub(keep_or_mask("CARD"), text)
    text = _PHONE_IN.sub(keep_or_mask("PHONE"), text)
    text = _PHONE.sub(keep_or_mask("PHONE"), text)
    return text


SKIP_KEYS = {"trace_id", "span_id", "id", "model", "prompt_version", "input_tokens", "output_tokens",
             "start_ms", "duration_ms"}


def redact_obj(obj: Any, allow: Iterable[str] = (), _key: str | None = None) -> Any:
    """Redact string values in a JSON-like structure, leaving identifiers and metrics intact."""
    allow = list(allow)
    if isinstance(obj, dict):
        return {k: redact_obj(v, allow, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v, allow, _key) for v in obj]
    if isinstance(obj, str) and _key not in SKIP_KEYS:
        return redact_text(obj, allow)
    return obj
