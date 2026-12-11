"""Parse and validate test datasets from JSON or CSV.

JSON format::

    {"name": "support-bot", "description": "...",
     "cases": [{"case_key": "returns-window", "input": {"question": "..."},
                "expected_output": "30 days", "context": "...", "tags": ["returns"],
                "severity": "high", "checks": [{"type": "contains", "values": ["30 days"]}]}]}

CSV columns: case_key, question | input_json, expected_output, context,
tags (separated by ; or |), severity, checks (a JSON array), enabled.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from .datatypes import SEVERITIES
from .evaluators import JUDGE_EVALUATOR, REGISTRY


class DatasetError(ValueError):
    pass


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "case"


def normalise_case(raw: dict[str, Any], index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise DatasetError(f"case #{index + 1}: must be an object")
    inp = raw.get("input")
    if inp is None and raw.get("question") is not None:
        inp = {"question": raw["question"]}
    if isinstance(inp, str):
        inp = {"question": inp}
    if not isinstance(inp, dict) or not inp:
        raise DatasetError(f"case #{index + 1}: 'input' must be a non-empty object or string")

    key = str(raw.get("case_key") or "").strip() or f"{index + 1:03d}-{_slug(json.dumps(inp))}"
    severity = str(raw.get("severity") or "medium").lower()
    if severity not in SEVERITIES:
        raise DatasetError(f"case '{key}': severity must be one of {SEVERITIES}")

    tags = raw.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[;|,]", tags) if t.strip()]
    checks = raw.get("checks") or []
    if isinstance(checks, str):
        try:
            checks = json.loads(checks) if checks.strip() else []
        except json.JSONDecodeError as exc:
            raise DatasetError(f"case '{key}': 'checks' is not valid JSON ({exc.msg})") from exc
    if not isinstance(checks, list):
        raise DatasetError(f"case '{key}': 'checks' must be a list")
    for chk in checks:
        if not isinstance(chk, dict) or "type" not in chk:
            raise DatasetError(f"case '{key}': every check needs a 'type'")
        if chk["type"] not in REGISTRY and chk["type"] != JUDGE_EVALUATOR:
            raise DatasetError(f"case '{key}': unknown check type '{chk['type']}'")

    enabled = raw.get("enabled", True)
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() not in ("0", "false", "no", "n")

    return {
        "case_key": key,
        "input": inp,
        "expected_output": (str(raw["expected_output"]) if raw.get("expected_output") not in (None, "") else None),
        "context": (str(raw["context"]) if raw.get("context") not in (None, "") else None),
        "tags": [str(t) for t in tags],
        "severity": severity,
        "checks": checks,
        "enabled": bool(enabled),
    }


def validate_cases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not cases:
        raise DatasetError("dataset has no cases")
    out = [normalise_case(c, i) for i, c in enumerate(cases)]
    keys = [c["case_key"] for c in out]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise DatasetError(f"duplicate case_key values: {dupes}")
    return out


def parse_json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"invalid JSON: {exc.msg} (line {exc.lineno})") from exc
    if isinstance(data, list):
        data = {"cases": data}
    if not isinstance(data, dict) or "cases" not in data:
        raise DatasetError("JSON must be a list of cases or an object with a 'cases' list")
    return {"name": data.get("name"), "description": data.get("description"),
            "cases": validate_cases(data["cases"])}


def parse_csv(text: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames:
        raise DatasetError("CSV has no header row")
    rows = []
    for row in reader:
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue
        if row.get("input_json"):
            try:
                row["input"] = json.loads(row["input_json"])
            except json.JSONDecodeError as exc:
                raise DatasetError(f"row {reader.line_num}: input_json is not valid JSON") from exc
        elif row.get("question"):
            row["input"] = {"question": row["question"]}
        rows.append(row)
    return {"name": None, "description": None, "cases": validate_cases(rows)}


def parse(text: str, fmt: str) -> dict[str, Any]:
    fmt = fmt.lower()
    if fmt == "json":
        return parse_json(text)
    if fmt == "csv":
        return parse_csv(text)
    raise DatasetError("format must be 'json' or 'csv'")


def to_csv(cases: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["case_key", "input_json", "expected_output", "context", "tags", "severity", "checks", "enabled"])
    for c in cases:
        w.writerow([c["case_key"], json.dumps(c["input"], ensure_ascii=False), c.get("expected_output") or "",
                    c.get("context") or "", ";".join(c.get("tags") or []), c.get("severity", "medium"),
                    json.dumps(c.get("checks") or [], ensure_ascii=False), str(c.get("enabled", True)).lower()])
    return buf.getvalue()
