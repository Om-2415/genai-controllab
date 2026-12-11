#!/usr/bin/env python3
"""Register the Northwind HR Assistant (real OpenAI RAG app) in ControlLab and run its v1 baseline.

Standard library only. Prerequisites: the ControlLab API is running, and the RAG
app is running on port 9100 with OPENAI_API_KEY set (see docs/RAG_APP.md).

  python scripts/seed_rag_demo.py                 # register, import dataset, run v1 (3 repeats), set baseline
  python scripts/seed_rag_demo.py --all           # also run and gate v2 and v3
  python scripts/seed_rag_demo.py --repeats 1     # cheaper/faster

Prices are per 1M tokens from OpenAI's pricing page (checked November 2026):
gpt-4.1-mini $0.40 in / $1.60 out; gpt-4o-mini $0.15 in / $0.60 out.
If you change models with RAG_V*_MODEL, update the pricing below to match.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "Northwind HR Assistant"
DATASET = "northwind-hr-rag"
VERSIONS = {
    "v1": {"prompt_ref": "hr-rag-strict-v1", "model_ref": "openai/gpt-4.1-mini", "retrieval_ref": "bm25-top4",
           "pricing": {"input_per_1m": 0.40, "output_per_1m": 1.60}, "notes": "Baseline: strict grounded prompt, top-4 retrieval"},
    "v2": {"prompt_ref": "hr-rag-friendly-v2", "model_ref": "openai/gpt-4o-mini", "retrieval_ref": "bm25-top1",
           "pricing": {"input_per_1m": 0.15, "output_per_1m": 0.60}, "notes": "Cost-cutting: cheaper model, top-1 retrieval, friendlier prompt"},
    "v3": {"prompt_ref": "hr-rag-strict-v3", "model_ref": "openai/gpt-4o-mini", "retrieval_ref": "bm25-top4",
           "pricing": {"input_per_1m": 0.15, "output_per_1m": 0.60}, "notes": "Fix: keep cheaper model, restore strict prompt and top-4"},
}


def client(base):
    state = {"token": None}

    def call(path, body=None):
        req = urllib.request.Request(base.rstrip("/") + path, method="POST" if body is not None else "GET")
        if state["token"]:
            req.add_header("Authorization", f"Bearer {state['token']}")
        data = None
        if body is not None:
            req.add_header("Content-Type", "application/json")
            data = json.dumps(body).encode()
        try:
            with urllib.request.urlopen(req, data=data, timeout=120) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "null")

    return state, call


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--endpoint", default="http://localhost:9100/invoke", help="use http://rag-app:9100/invoke under Docker")
    p.add_argument("--repeats", type=int, default=3, help="attempts per case (real models vary between calls)")
    p.add_argument("--admin", default=os.getenv("ADMIN_USERNAME", "admin"))
    p.add_argument("--admin-password", default=os.getenv("ADMIN_PASSWORD", "admin123"))
    p.add_argument("--all", action="store_true", help="also run and gate v2 and v3")
    a = p.parse_args()

    # check the RAG app first: a missing key is the most common problem
    try:
        with urllib.request.urlopen(a.endpoint.rsplit("/", 1)[0] + "/health", timeout=10) as r:
            health = json.loads(r.read().decode())
        print(f"RAG app: mode={health['mode']} models={health['versions']}")
        if health["mode"] != "live":
            print("WARNING: the RAG app is in MOCK mode (OPENAI_API_KEY not set where it runs). Results will not use a real model.")
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"Cannot reach the RAG app at {a.endpoint} ({exc}). Start it first (docs/RAG_APP.md).")

    state, call = client(a.api)
    code, r = call("/api/auth/login", {"username": a.admin, "password": a.admin_password})
    if code != 200:
        sys.exit(f"admin login failed: {r}")
    state["token"] = r["token"]
    for name, role in (("dev", "developer"), ("rev", "reviewer")):
        call("/api/users", {"username": name, "password": "demo1234", "role": role})
    state["token"] = call("/api/auth/login", {"username": "dev", "password": "demo1234"})[1]["token"]

    judge = call("/api/evaluators")[1]
    print("LLM judge:", f"enabled ({judge['judge_model']})" if judge["judge_configured"]
          else "NOT configured (set JUDGE_API_KEY before starting the API to score the judge checks)")

    app = next((x for x in call("/api/applications")[1] if x["name"] == APP), None)
    if not app:
        code, app = call("/api/applications", {
            "name": APP, "description": "RAG HR chatbot on a real OpenAI model (second application under test)",
            "endpoint_url": a.endpoint, "environment": "staging", "timeout_s": 60,
            "redaction_allow_list": ["hr@northwind.example", "security@northwind.example", "privacy@northwind.example"]})
        if code != 201:
            sys.exit(f"could not register app: {app}")
    print(f"application #{app['id']} -> {app['endpoint_url']}")

    have = {v["version_label"]: v for v in call(f"/api/applications/{app['id']}/versions")[1]}
    for label, v in VERSIONS.items():
        if label not in have:
            have[label] = call(f"/api/applications/{app['id']}/versions", {
                "version_label": label, "prompt_ref": v["prompt_ref"], "model_ref": v["model_ref"],
                "retrieval_ref": v["retrieval_ref"], "code_commit": f"rag-{label}", "notes": v["notes"],
                "config_json": {"pricing": v["pricing"]}})[1]
    print("versions:", ", ".join(have))

    ds = next((d for d in call("/api/datasets")[1] if d["name"] == DATASET), None)
    if ds:
        dv_id = ds["versions"][-1]["id"]
    else:
        with open(os.path.join(ROOT, "datasets", "northwind_hr_suite.json"), encoding="utf-8") as f:
            code, r = call("/api/datasets/import", {"format": "json", "content": f.read()})
        if code != 201:
            sys.exit(f"dataset import failed: {r}")
        dv_id = r["version"]["id"]
    print(f"dataset version #{dv_id}")

    def run(label):
        code, r = call("/api/runs", {"app_version_id": have[label]["id"], "dataset_version_id": dv_id,
                                     "repeats": a.repeats, "concurrency": 4, "judge_enabled": judge["judge_configured"]})
        if code != 201:
            sys.exit(f"run failed to start: {r}")
        print(f"  running {label} (run #{r['id']}, {r['progress_total']} calls)")
        while True:
            run_ = call(f"/api/runs/{r['id']}")[1]
            if run_["status"] in ("completed", "failed"):
                break
            print(f"    {run_['status']} {run_['progress_done']}/{run_['progress_total']}")
            time.sleep(3)
        if run_["status"] != "completed":
            sys.exit(f"run #{r['id']} failed: {run_['error']}")
        t = run_["totals"]
        print(f"  {label}: {t['passed']}/{t['determinable']} passed, {len(t['critical_failures'])} critical, "
              f"{len(t['flaky_cases'])} flaky, {t['errors']} app errors, est. cost/100 req ${t['est_cost_per_100_requests']}")
        return run_

    app = call(f"/api/applications/{app['id']}")[1]
    if not app["baseline_run_id"]:
        v1 = run("v1")
        call(f"/api/applications/{app['id']}/baseline", {"run_id": v1["id"]})
        print(f"baseline = run #{v1['id']} (v1)")

    if a.all:
        policy = next(p for p in call("/api/policies")[1] if p["name"] == "default")
        for label in ("v2", "v3"):
            r = run(label)
            code, b = call("/api/releases", {"candidate_run_id": r["id"], "policy_id": policy["id"]})
            print(f"  gated {label}: {b['computed_decision']} -> {b['status']} ({', '.join(b['reason_codes']) or 'no reasons'})")

    print("\nDone. Open the web UI, go to Applications -> Northwind HR Assistant.")


if __name__ == "__main__":
    main()
