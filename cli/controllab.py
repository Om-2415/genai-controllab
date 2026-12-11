#!/usr/bin/env python3
"""ControlLab CLI for CI pipelines. Standard library only — no install needed.

  export CONTROLLAB_URL=http://localhost:8000 CONTROLLAB_TOKEN=<CI_API_TOKEN>

  # register/reuse a version, run the suite, gate against the current baseline
  python cli/controllab.py gate --app "ShopEase Support Bot" --version v3 \
      --prompt-ref support-v6 --commit "$GITHUB_SHA" --dataset support-bot-regression

  # read an existing decision
  python cli/controllab.py decision 12

Exit codes: 0 = PASS, 1 = BLOCK, 2 = REVIEW (waiting for a human), 3 = error.
Use --review-as-pass if your pipeline should continue while a review is pending.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

COLORS = {"PASS": "\033[32m", "REVIEW": "\033[33m", "BLOCK": "\033[31m"}
RESET = "\033[0m"


class ApiError(Exception):
    pass


def call(base: str, token: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(base.rstrip("/") + path, method="POST" if body is not None else "GET")
    req.add_header("Authorization", f"Bearer {token}")
    data = None
    if body is not None:
        req.add_header("Content-Type", "application/json")
        data = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(req, data=data, timeout=60) as resp:
            return json.loads(resp.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        try:
            detail = json.loads(detail).get("detail", detail)
        except json.JSONDecodeError:
            pass
        raise ApiError(f"{exc.code} {path}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"cannot reach {base}: {exc.reason}") from exc


def paint(decision: str) -> str:
    return f"{COLORS.get(decision, '')}{decision}{RESET}" if sys.stdout.isatty() else decision


def print_decision(d: dict, base: str) -> None:
    print(f"\nRelease bundle #{d['bundle_id']} · {d['application']}")
    print(f"  policy decision : {paint(d['computed_decision'])}")
    print(f"  review status   : {d['status']}")
    print(f"  final decision  : {paint(d['final_decision'])}")
    for code in d["reason_codes"]:
        print(f"    - {code}")
    print(f"  evidence sha256 : {d['evidence_sha256']}")
    print(f"  report          : {base.rstrip('/')}{d['report_path']}")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### ControlLab release gate: **{d['final_decision']}**\n\n"
                     f"Bundle #{d['bundle_id']} · policy decision {d['computed_decision']} · status {d['status']}\n\n"
                     + "".join(f"- `{c}`\n" for c in d["reason_codes"])
                     + f"\nEvidence: {base.rstrip('/')}{d['report_path']}\n")


def cmd_gate(a) -> int:
    run = call(a.url, a.token, "/api/ci/runs", {
        "application": a.app, "version_label": a.version, "prompt_ref": a.prompt_ref, "model_ref": a.model_ref,
        "code_commit": a.commit, "retrieval_ref": a.retrieval_ref, "tool_schema_ref": a.tool_schema_ref,
        "dataset": a.dataset, "dataset_version": a.dataset_version, "repeats": a.repeats, "judge_enabled": a.judge,
    })
    print(f"Started run #{run['id']} for {a.app} {a.version} ({run['progress_total']} requests)")
    deadline = time.time() + a.timeout
    while True:
        run = call(a.url, a.token, f"/api/runs/{run['id']}")
        if run["status"] in ("completed", "failed"):
            break
        if time.time() > deadline:
            print(f"Timed out after {a.timeout}s waiting for run #{run['id']}", file=sys.stderr)
            return 3
        print(f"  {run['status']} {run['progress_done']}/{run['progress_total']}")
        time.sleep(2)
    if run["status"] == "failed":
        print(f"Run failed: {run['error']}", file=sys.stderr)
        return 3
    t = run["totals"]
    print(f"Run #{run['id']} completed: {t['passed']}/{t['determinable']} passed, "
          f"{len(t['critical_failures'])} critical failure(s)")
    decision = call(a.url, a.token, "/api/ci/gate", {"run_id": run["id"], "policy": a.policy})
    print_decision(decision, a.url)
    code = decision["exit_code"]
    return 0 if (code == 2 and a.review_as_pass) else code


def cmd_decision(a) -> int:
    d = call(a.url, a.token, f"/api/ci/decision/{a.bundle_id}")
    print_decision(d, a.url)
    return 0 if (d["exit_code"] == 2 and a.review_as_pass) else d["exit_code"]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="controllab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default=os.getenv("CONTROLLAB_URL", "http://localhost:8000"))
    p.add_argument("--token", default=os.getenv("CONTROLLAB_TOKEN", ""))
    p.add_argument("--review-as-pass", action="store_true", help="exit 0 when the decision is REVIEW")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gate", help="run the suite for a version and gate it")
    g.add_argument("--app", required=True)
    g.add_argument("--version", required=True, help="version label sent to the app as metadata.version")
    g.add_argument("--dataset", required=True)
    g.add_argument("--dataset-version", type=int)
    g.add_argument("--policy", default="default")
    g.add_argument("--prompt-ref")
    g.add_argument("--model-ref")
    g.add_argument("--retrieval-ref")
    g.add_argument("--tool-schema-ref")
    g.add_argument("--commit")
    g.add_argument("--repeats", type=int, default=1)
    g.add_argument("--judge", action="store_true")
    g.add_argument("--timeout", type=int, default=900, help="seconds to wait for the run")
    g.set_defaults(fn=cmd_gate)

    d = sub.add_parser("decision", help="print the decision for an existing bundle")
    d.add_argument("bundle_id", type=int)
    d.set_defaults(fn=cmd_decision)

    a = p.parse_args(argv)
    if not a.token:
        print("Set CONTROLLAB_TOKEN (the server's CI_API_TOKEN) or pass --token.", file=sys.stderr)
        return 3
    try:
        return a.fn(a)
    except ApiError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
