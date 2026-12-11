# GenAI ControlLab

**Test it. Understand it. Trust the release.**

ControlLab is a release-quality workbench for GenAI applications. It runs a pinned, versioned test suite against a candidate version of your app, records the evidence (outputs, evaluator verdicts, tokens, latency, traces), compares the candidate with the last approved baseline, and applies a severity-aware release policy that returns **PASS / REVIEW / BLOCK**. Reviewers then sign off in a review workflow, and CI reads the decision over an API.

It is a focused pre-release validation layer. It does not host models, build agents or replace observability platforms (see `docs/ARCHITECTURE.md` → *Positioning*).

```
connect app → import dataset → run candidate → inspect failures → compare with baseline → gate → review → CI
```

## Quick start (Docker)

```bash
cp .env.example .env              # change SECRET_KEY, ADMIN_PASSWORD, CI_API_TOKEN
docker compose up --build -d      # db, api, worker, demo-app, frontend
python scripts/seed_demo.py       # users, demo app v1/v2/v3, 32-case dataset, v1 baseline
```

Open **http://localhost:8080**:

| User | Password | Role |
|------|----------|------|
| `admin` | from `.env` | admin (users, override a BLOCK) |
| `dev` | `demo1234` | developer (apps, datasets, runs, gating) |
| `rev` | `demo1234` | reviewer (approve / reject, edit policies) |

API docs (Swagger): http://localhost:8000/docs. Demo app: http://localhost:9000.

Then follow **`docs/DEMO_GUIDE.md`** for the 8-minute showcase script.

## Local development (without Docker)

```bash
# backend (needs a Postgres, or use SQLite for quick tries)
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=sqlite:///./controllab.db EXECUTION_MODE=inline
uvicorn app.main:app --reload --port 8000

# demo app under test (another terminal)
cd demo_app && pip install -r requirements.txt && uvicorn support_bot:app --port 9000

# frontend (another terminal)
cd frontend && npm install && npm run dev          # http://localhost:5173 (proxies /api → :8000)

# seed (the app endpoint is localhost when the API runs outside Docker)
python scripts/seed_demo.py --endpoint http://localhost:9000/invoke
```

`EXECUTION_MODE=inline` runs tests inside the API process; in Docker a separate `worker` process picks up queued runs.

## Tests

```bash
cd backend && pytest -q
```

* `test_evaluators.py`, `test_policy_and_comparison.py`, `test_dataset_io_and_reports.py`: core engine unit tests
* `test_end_to_end_core.py` starts the real demo app and checks the showcase story: v1 clean; v2 fails exactly the 11 planted regressions → **BLOCK**; v3 fixed → no BLOCK
* `test_api.py` runs the full workflow through FastAPI + SQLAlchemy on SQLite: register, version, import, run, compare, gate, role checks, approve, baseline promotion, evidence-hash verification, CI endpoints, dataset immutability and policy versioning

## Repository layout

```
backend/
  app/core/        framework-free engine: runner, evaluators, judge, aggregate, comparison,
                   policy_engine, reports, dataset_io, redaction, hashing
  app/services/    run execution, release bundles & review state machine, catalogue rules
  app/api/         FastAPI routers (auth, catalog, runs, releases + CI + audit)
  app/models.py    SQLAlchemy models        worker/  background run executor
  tests/           pytest suite              alembic/ migrations scaffold
frontend/          React + TypeScript + Tailwind (no router/chart deps; SVG charts)
demo_app/          ShopEase support bot: deterministic demo target with v1/v2/v3 behaviour
datasets/          support_bot_suite.json (32 cases)    policies/  default_policy.json
cli/controllab.py  stdlib-only CLI for CI pipelines     scripts/   seed_demo.py
.github/workflows/ ci.yml (this repo) and release-gate.example.yml (for an app repo)
docs/              ARCHITECTURE.md · API.md · DEMO_GUIDE.md · TEAM_TASKS.md
```

## What the MVP covers (proposal P0 + most of P1)

| Proposal item | Where |
|---|---|
| App registry, endpoint adapter, environment | Applications page · `POST /api/applications` · *Test connection* |
| Version metadata, config hash | `AppVersion` (immutable) |
| Dataset CRUD, CSV/JSON import, severity & tags | Datasets · immutable `DatasetVersion` + content hash |
| Test runner with timeouts, retries, concurrency cap, request budget | `core/runner.py`, worker |
| 4+ evaluator families | structured, rule, safety, tools, optional LLM judge (`core/evaluators.py`, `core/judge.py`) |
| Baseline comparison + regression attribution | Compare page · `core/comparison.py` |
| Severity-aware policy, reason codes, insufficient evidence ≠ PASS | `core/policy_engine.py` · Policies page |
| Run detail with explanations and trace timeline | Run & result pages |
| Reviewer approve / reject / override, audit trail | Release page · `ReviewAction`, `AuditEvent` |
| Exportable evidence (HTML / JSON / CSV) with SHA-256 | `/api/releases/{id}/report.*` · *Verify integrity* |
| CI decision API + GitHub Actions example | `/api/ci/*` · `cli/controllab.py` |
| Secrets as references, redaction by default | `auth_secret_ref`, `core/redaction.py` |
| Stability (repeats, flaky detection) | `repeats` on runs · `flaky_cases` rule |

Stretch (P2, not built): second provider adapter, OpenTelemetry ingestion, PDF export (print the HTML report to PDF), scheduled monitoring, SSO / fine-grained RBAC.

## Honest limits

* Evaluation is approximate and task-dependent; the LLM judge is optional and never the only reason to PASS.
* A passing suite shows the tested behaviours held — it does not prove an app is safe.
* Tables are created on start-up (`create_all`). Use `alembic revision --autogenerate` once you need schema migrations with real data.
* Authentication is intentionally simple (HMAC tokens, three roles) for the showcase.
