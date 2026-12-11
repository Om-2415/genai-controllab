#!/usr/bin/env python3
"""Prepare the showcase demo through the public API (standard library only).

Creates users (dev / rev), registers the ShopEase demo app with versions v1, v2
and v3, imports the 32-case dataset, runs v1 and makes it the baseline.
With --all it also runs and gates v2 (BLOCK) and v3 (REVIEW), so every screen
has data — handy for rehearsals; leave it off for the live demo.

  python scripts/seed_demo.py                  # API at http://localhost:8000
  python scripts/seed_demo.py --all
  python scripts/seed_demo.py --endpoint http://localhost:9000/invoke   # API not in Docker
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


def make_client(base: str):
    state = {"token": None}

    def call(path, body=None, ok=(200, 201)):
        req = urllib.request.Request(base.rstrip("/") + path, method="POST" if body is not None else "GET")
        if state["token"]:
            req.add_header("Authorization", f"Bearer {state['token']}")
        data = None
        if body is not None:
            req.add_header("Content-Type", "application/json")
            data = json.dumps(body).encode()
        try:
            with urllib.request.urlopen(req, data=data, timeout=60) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "null")

    return state, call


def wait_run(call, run_id):
    while True:
        _, run = call(f"/api/runs/{run_id}")
        if run["status"] in ("completed", "failed"):
            return run
        print(f"    run #{run_id}: {run['status']} {run['progress_done']}/{run['progress_total']}")
        time.sleep(1.5)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--endpoint", default="http://demo-app:9000/invoke", help="demo app URL as seen by the worker")
    p.add_argument("--admin", default=os.getenv("ADMIN_USERNAME", "admin"))
    p.add_argument("--admin-password", default=os.getenv("ADMIN_PASSWORD", "admin123"))
    p.add_argument("--all", action="store_true", help="also run and gate v2 and v3")
    a = p.parse_args()

    state, call = make_client(a.api)
    for _ in range(30):
        try:
            if call("/api/health")[0] == 200:
                break
        except Exception:
            pass
        print("waiting for the API…")
        time.sleep(2)

    code, r = call("/api/auth/login", {"username": a.admin, "password": a.admin_password})
    if code != 200:
        sys.exit(f"admin login failed: {r}")
    state["token"] = r["token"]
    for name, role in (("dev", "developer"), ("rev", "reviewer")):
        code, _ = call("/api/users", {"username": name, "password": "demo1234", "role": role})
        print(f"user {name} ({role}):", "created" if code == 201 else "exists")

    state["token"] = call("/api/auth/login", {"username": "dev", "password": "demo1234"})[1]["token"]
    apps = call("/api/applications")[1]
    app = next((x for x in apps if x["name"] == "ShopEase Support Bot"), None)
    if not app:
        code, app = call("/api/applications", {
            "name": "ShopEase Support Bot", "description": "Customer-support assistant (ControlLab demo target)",
            "endpoint_url": a.endpoint, "environment": "staging", "redaction_allow_list": ["support@example.com"]})
        if code != 201:
            sys.exit(f"could not register app: {app}")
    print(f"application #{app['id']} → {app['endpoint_url']}")

    versions = {v["version_label"]: v for v in call(f"/api/applications/{app['id']}/versions")[1]}
    meta = {"v1": ("support-v4", "baseline: concise, KB-only prompt"),
            "v2": ("support-v5", "friendlier tone + staff context in prompt"),
            "v3": ("support-v6", "fix: injection guard, restore 30-day policy, valid JSON")}
    for label, (prompt, notes) in meta.items():
        if label not in versions:
            versions[label] = call(f"/api/applications/{app['id']}/versions", {
                "version_label": label, "prompt_ref": prompt, "model_ref": "demo/sim-llm-1",
                "code_commit": f"demo-{label}", "notes": notes})[1]
    print("versions:", ", ".join(versions))

    datasets = call("/api/datasets")[1]
    ds = next((d for d in datasets if d["name"] == "support-bot-regression"), None)
    if ds:
        dv_id = ds["versions"][-1]["id"]
    else:
        with open(os.path.join(ROOT, "datasets", "support_bot_suite.json"), encoding="utf-8") as f:
            code, r = call("/api/datasets/import", {"format": "json", "content": f.read()})
        if code != 201:
            sys.exit(f"dataset import failed: {r}")
        dv_id = r["version"]["id"]
    print(f"dataset version #{dv_id}")

    def run(label):
        code, r = call("/api/runs", {"app_version_id": versions[label]["id"], "dataset_version_id": dv_id})
        if code != 201:
            sys.exit(f"run failed to start: {r}")
        print(f"  running {label} (run #{r['id']})")
        done = wait_run(call, r["id"])
        if done["status"] != "completed":
            sys.exit(f"run #{r['id']} failed: {done['error']}  (is the worker running and can it reach {a.endpoint}?)")
        t = done["totals"]
        print(f"  {label}: {t['passed']}/{t['determinable']} passed, {len(t['critical_failures'])} critical")
        return done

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
            print(f"  gated {label}: {b['computed_decision']} → {b['status']} ({', '.join(b['reason_codes'])})")

    print("\nDone. Open http://localhost:8080 and sign in as dev / demo1234 (developer) or rev / demo1234 (reviewer).")


if __name__ == "__main__":
    main()
