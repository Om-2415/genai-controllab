# Team of four: ownership and remaining work

The P0 MVP is built end to end. Each member owns one area: understand it well enough to explain it in the showcase, harden it, and add one improvement.

| Member | Owns (code) | Explain in the demo | Next tasks |
|---|---|---|---|
| **1 · Backend** | `app/api/*`, `models.py`, `security.py`, `services/catalog_service.py`, alembic | data model, immutability (dataset / policy / version), auth and roles | run the API tests on Postgres (`DATABASE_URL=postgresql+psycopg://…`); create the first Alembic migration; pagination on list endpoints |
| **2 · Evaluation** | `core/runner.py`, `core/evaluators.py`, `core/judge.py`, `core/aggregate.py`, `datasets/` | evaluator families, judge = unavailable when off, Wilson interval, repeats and flakiness | add 10+ cases (multi-turn, PII leak); calibrate the judge on 20 hand-labelled answers and record the agreement; optional DeepEval adapter |
| **3 · Frontend** | `frontend/src/**` | guided flow, run page, compare page, release review | run `npm run typecheck` and fix findings; empty/error states for each page; keyboard and mobile pass; dataset case editor (edit in UI → new version) |
| **4 · Integration / DevOps** | `core/policy_engine.py`, `core/comparison.py`, `services/release_service.py`, `cli/`, `docker-compose.yml`, `.github/` | policy rules, insufficient-evidence rule, review state machine, evidence hash, CI exit codes | wire `release-gate.example.yml` into a sample repo; load test (concurrency, `MAX_REQUESTS_PER_RUN`); backup/restore notes |

## Remaining six-week plan (adjusted, since the skeleton exists)

| Week | Focus |
|---|---|
| 1 | Everyone runs it locally, reads their area and adds tests. Fix anything found on Postgres or in `npm run typecheck`. |
| 2 | Dataset growth (Member 2) · dataset editor UI (3) · migrations (1) · CI example repo (4) |
| 3 | Judge calibration + groundedness rule with the judge on (2) · review UX polish (3) · rate limiting (1) |
| 4 | Second application under test (for example a small RAG bot) to prove the adapter is generic |
| 5 | Security hardening (secret handling, retention/deletion endpoint) · PDF export via print CSS (stretch) |
| 6 | Rehearse `DEMO_GUIDE.md` twice; freeze; record a backup video |

## Showcase success metrics (measure them; don't just claim them)
* End-to-end: 32 cases run reliably (target 50 by week 3).
* Reproducibility: rerunning v1 on the same pinned dataset gives identical verdicts (`Replay run`).
* Evaluation coverage: 5 evaluator families (target met).
* Explainability: every BLOCK/REVIEW has reason codes and failing cases (target met).
* Usability: time a classmate going from login → first run on the demo app.
