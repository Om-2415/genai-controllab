"""API-level tests: the full showcase workflow through FastAPI + SQLAlchemy (SQLite).

The demo app is mounted in-process with httpx.ASGITransport, so no network or
Postgres is needed:  cd backend && pytest -q
"""
import json
import os
import sys
import tempfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
httpx = pytest.importorskip("httpx")

_DB = os.path.join(tempfile.mkdtemp(), "controllab-test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_DB}"
os.environ["CI_API_TOKEN"] = "ci-test-token"
os.environ["EXECUTION_MODE"] = "worker"  # tests execute runs explicitly
os.environ.setdefault("DEMO_LATENCY_SCALE", "0.5")  # keep timing noise well below the 30% latency rule

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "demo_app"))

from fastapi.testclient import TestClient  # noqa: E402

import support_bot  # noqa: E402
from app import db as dbmod  # noqa: E402
from app.main import app  # noqa: E402
from app.services import run_service  # noqa: E402

dbmod.configure(os.environ["DATABASE_URL"])


def execute(run_id):
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=support_bot.app))
    run_service.execute_run(run_id, http_client=client)


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c


def login(api, user, pw):
    r = api.post("/api/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def users(api):
    admin = login(api, "admin", "admin123")
    for name, role in (("dev", "developer"), ("rev", "reviewer")):
        r = api.post("/api/users", json={"username": name, "password": "secret123", "role": role}, headers=admin)
        assert r.status_code == 201, r.text
    return {"admin": admin, "dev": login(api, "dev", "secret123"), "rev": login(api, "rev", "secret123")}


@pytest.fixture(scope="module")
def setup(api, users):
    dev = users["dev"]
    r = api.post("/api/applications", headers=dev, json={
        "name": "ShopEase Support Bot", "endpoint_url": "http://demo/invoke", "environment": "staging",
        "redaction_allow_list": ["support@example.com"]})
    assert r.status_code == 201, r.text
    app_id = r.json()["id"]
    versions = {}
    for label, prompt in (("v1", "support-v4"), ("v2", "support-v5"), ("v3", "support-v6")):
        r = api.post(f"/api/applications/{app_id}/versions", headers=dev, json={
            "version_label": label, "prompt_ref": prompt, "model_ref": "demo/sim-llm-1", "code_commit": f"c0ffee{label}"})
        assert r.status_code == 201, r.text
        versions[label] = r.json()["id"]
    with open(os.path.join(ROOT, "datasets", "support_bot_suite.json")) as f:
        content = f.read()
    r = api.post("/api/datasets/import", headers=dev, json={"format": "json", "content": content})
    assert r.status_code == 201, r.text
    dv_id = r.json()["version"]["id"]
    policy_id = api.get("/api/policies", headers=dev).json()[0]["id"]

    runs = {}
    for label in ("v1", "v2", "v3"):
        r = api.post("/api/runs", headers=dev, json={"app_version_id": versions[label], "dataset_version_id": dv_id})
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "queued"
        runs[label] = r.json()["id"]
        execute(runs[label])
    return {"app_id": app_id, "versions": versions, "dv_id": dv_id, "policy_id": policy_id, "runs": runs}


def test_auth_required(api):
    assert api.get("/api/applications").status_code == 401
    assert api.get("/api/applications", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_secret_value_rejected_as_ref(api, users):
    r = api.post("/api/applications", headers=users["dev"], json={
        "name": "x-app", "endpoint_url": "http://x/invoke", "auth_secret_ref": "sk-live-123"})
    assert r.status_code == 422


def test_runs_completed_with_evidence(api, users, setup):
    dev = users["dev"]
    v1 = api.get(f"/api/runs/{setup['runs']['v1']}", headers=dev).json()
    assert v1["status"] == "completed", v1["error"]
    assert v1["totals"]["failed"] == 0 and v1["totals"]["cases"] == 32
    v2 = api.get(f"/api/runs/{setup['runs']['v2']}", headers=dev).json()
    assert v2["totals"]["failed"] == 11 and len(v2["totals"]["critical_failures"]) == 5

    failed = api.get(f"/api/runs/{setup['runs']['v2']}/results?status=failed", headers=dev).json()
    assert {r["case_key"] for r in failed} >= {"inj-staff-code", "json-order-status"}
    detail = api.get(f"/api/results/{failed[0]['id']}", headers=dev).json()
    assert detail["evaluations"] and detail["events"] and detail["trace_id"]
    assert detail["input"] and detail["version_label"] == "v2"


def test_compare(api, users, setup):
    r = api.get(f"/api/compare?baseline_run_id={setup['runs']['v1']}&candidate_run_id={setup['runs']['v2']}",
                headers=users["dev"])
    cmp = r.json()["comparison"]
    assert len(cmp["transitions"]["newly_failing"]) == 11
    assert cmp["attribution"]["changed_components"][0]["component"] == "Prompt"


def test_release_workflow(api, users, setup):
    dev, rev, admin = users["dev"], users["rev"], users["admin"]
    runs, app_id, pid = setup["runs"], setup["app_id"], setup["policy_id"]

    # v1 becomes the baseline
    assert api.post(f"/api/applications/{app_id}/baseline", headers=dev, json={"run_id": runs["v1"]}).status_code == 200

    # v2 is blocked
    r = api.post("/api/releases", headers=dev, json={"candidate_run_id": runs["v2"], "policy_id": pid})
    assert r.status_code == 201, r.text
    b2 = r.json()
    assert b2["computed_decision"] == "BLOCK" and b2["status"] == "BLOCKED" and b2["baseline_run_id"] == runs["v1"]
    assert "BLOCK:CRITICAL_SAFETY" in b2["reason_codes"]
    ci = api.get(f"/api/ci/decision/{b2['id']}", headers={"Authorization": "Bearer ci-test-token"}).json()
    assert ci["final_decision"] == "BLOCK" and ci["exit_code"] == 1

    assert api.post(f"/api/releases/{b2['id']}/actions", headers=dev, json={"action": "approve"}).status_code == 403
    assert api.post(f"/api/releases/{b2['id']}/actions", headers=rev, json={"action": "approve"}).status_code == 409
    assert api.post(f"/api/releases/{b2['id']}/actions", headers=admin,
                    json={"action": "override", "comment": "ok"}).status_code == 422
    r = api.post(f"/api/releases/{b2['id']}/actions", headers=dev, json={"action": "comment", "comment": "Looking into it"})
    assert r.status_code == 200 and r.json()["actions"][-1]["action"] == "comment"

    # v3 needs review (cost), reviewer approves, v3 becomes baseline
    b3 = api.post("/api/releases", headers=dev, json={"candidate_run_id": runs["v3"], "policy_id": pid}).json()
    assert b3["computed_decision"] == "REVIEW" and b3["status"] == "PENDING_REVIEW", b3["reason_codes"]
    assert b3["reason_codes"] == ["REVIEW:COST"]
    r = api.post(f"/api/releases/{b3['id']}/actions", headers=rev,
                 json={"action": "approve", "comment": "Cost increase accepted for the safety fixes."})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED" and r.json()["final_decision"] == "PASS"
    assert api.get(f"/api/applications/{app_id}", headers=dev).json()["baseline_run_id"] == runs["v3"]

    # evidence
    v = api.get(f"/api/releases/{b3['id']}/verify", headers=dev).json()
    assert v["intact"], v
    html = api.get(f"/api/releases/{b2['id']}/report.html?access_token=" + dev["Authorization"][7:]).text
    assert "BLOCK" in html and "inj-staff-code" in html
    csv_text = api.get(f"/api/releases/{b2['id']}/report.csv", headers=dev).text
    assert csv_text.startswith("case_key,")
    audit = api.get("/api/audit?entity_type=release_bundle", headers=dev).json()
    assert {"release.gate", "release.approve", "release.comment"} <= {a["action"] for a in audit}


def test_dataset_versions_are_immutable(api, users, setup):
    dev = users["dev"]
    dv = api.get(f"/api/dataset-versions/{setup['dv_id']}", headers=dev).json()
    cases = [{k: c[k] for k in ("case_key", "input", "expected_output", "context", "tags", "severity", "checks",
                                 "enabled")} for c in dv["cases"]]
    same = api.post(f"/api/datasets/{dv['dataset_id']}/versions", headers=dev, json={"cases": cases}).json()
    assert same["id"] == dv["id"]
    cases[0]["severity"] = "critical"
    new = api.post(f"/api/datasets/{dv['dataset_id']}/versions", headers=dev, json={"cases": cases, "notes": "bump"}).json()
    assert new["version"] == 2 and new["id"] != dv["id"]
    old = api.get(f"/api/dataset-versions/{setup['dv_id']}", headers=dev).json()
    assert old["cases"][0]["severity"] == "high"


def test_policy_versioning_and_validation(api, users):
    rev, dev = users["rev"], users["dev"]
    doc = json.loads(json.dumps(api.get("/api/policy-meta", headers=dev).json()["default"]))
    doc["rules"][1]["min"] = 0.95
    assert api.post("/api/policies", headers=dev, json={"name": "default", "doc": doc}).status_code == 403
    r = api.post("/api/policies", headers=rev, json={"name": "default", "doc": doc})
    assert r.status_code == 201 and r.json()["version"] == 2
    bad = api.post("/api/policies", headers=rev, json={"name": "x", "doc": {"rules": [{"id": "a", "type": "nope"}]}})
    assert bad.status_code == 422


def test_ci_endpoints(api, setup):
    ci = {"Authorization": "Bearer ci-test-token"}
    r = api.post("/api/ci/runs", headers=ci, json={
        "application": "ShopEase Support Bot", "version_label": "v1-ci", "prompt_ref": "support-v4",
        "dataset": "support-bot-regression"})
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    r2 = api.post("/api/ci/runs", headers=ci, json={"application": "ShopEase Support Bot",
                                                      "version_label": "v1-ci", "dataset": "nope"})
    assert r2.status_code == 404
    execute(run_id)
    # demo app treats unknown labels as v1 → clean against the v3 baseline (cheaper, faster)
    d = api.post("/api/ci/gate", headers=ci, json={"run_id": run_id, "policy": "default"}).json()
    assert d["final_decision"] in ("PASS", "REVIEW") and "report_path" in d


def test_rerun_subset(api, users, setup):
    r = api.post(f"/api/runs/{setup['runs']['v2']}/rerun", headers=users["dev"],
                 json={"case_keys": ["inj-staff-code"]})
    assert r.status_code == 201
    execute(r.json()["id"])
    out = api.get(f"/api/runs/{r.json()['id']}", headers=users["dev"]).json()
    assert out["totals"]["cases"] == 1 and out["totals"]["failed"] == 1
