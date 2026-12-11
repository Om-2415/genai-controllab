# Architecture

## Positioning

ControlLab owns one workflow: **pre-release validation and approval** of a GenAI application change. Platforms such as Xebia GenAI OS / LLMOps (foundation, monitoring, governance) and tools such as LangSmith, Langfuse, Phoenix or DeepEval (tracing, evaluation) already cover adjacent ground. ControlLab's contribution is the opinionated release workflow that sits on top: a pinned release bundle, a severity-aware policy, reviewer sign-off, and a portable evidence record.

## Components (modular monolith)

```
React UI ─┐                                     ┌─> Application under test (HTTP JSON contract)
CI / CLI ─┴─> FastAPI (app/api) ── PostgreSQL   │
                 │  services/ ──────────────────┤
                 └─ queued runs ─> Worker ──────┘
                                     │
           app/core (pure Python): runner → evaluators (+judge) → aggregate → comparison → policy_engine → reports
```

* **app/core** has no FastAPI or SQLAlchemy imports, so the engine is unit-tested in isolation and reused by the API, the worker and the tests.
* **Worker** polls for `queued` runs and claims them atomically (`UPDATE … WHERE status='queued'`), so several workers can run safely. In dev, `EXECUTION_MODE=inline` runs inside the API.
* **No secrets in the database.** `auth_secret_ref` names an environment variable that the worker reads at run time.
* **Redaction.** Evaluators see raw outputs in memory; stored outputs and raw responses are redacted (e-mail, phone, card numbers) except allow-listed values. Identifiers such as `trace_id` are left intact.

## Run pipeline

1. `create_run` pins the app version, dataset version, repeats and evaluator-suite version, then checks the request budget.
2. The runner sends `POST {input, metadata:{version, case_key, run_id, attempt}}` with a timeout, one retry on transport/5xx errors and a concurrency cap.
3. For each attempt, `run_checks` runs a `response_ok` gate, then each check listed on the case. Unknown evaluators or evaluator crashes become `error`. A judge that is not enabled becomes `unavailable`. Neither counts as a pass.
4. `aggregate.summarize` computes per-case verdicts (a case fails if any attempt fails, and is flaky if attempts disagree), the pass rate with a 95% Wilson interval, critical failures, latency percentiles, token averages and an estimated cost per 100 requests. Prices come from the version's `config_json.pricing` or `DEFAULT_PRICING`.

## Release gate

`create_bundle(candidate, baseline, policy)`:
* compares the candidate with the baseline (by default the application's current baseline, i.e. its last approved run);
* evaluates every policy rule. A rule ends up `ok`, `triggered`, `insufficient` (REVIEW unless the rule is `optional`) or `skipped`. The decision is the most severe action;
* builds the **evidence snapshot**: pinned versions, dataset hash, evaluator suite, policy document, summary, comparison, decision, critical findings and limitations. The snapshot is hashed with SHA-256 and stored immutably.

Review state machine:

```
PASS ──> AUTO_APPROVED  (or PENDING_REVIEW if policy.require_approval_on_pass)
REVIEW ─> PENDING_REVIEW ── approve (reviewer ≠ gater) ──> APPROVED
                         └─ reject ─────────────────────> REJECTED
BLOCK ──> BLOCKED ──────── override (admin + justification ≥ 15 chars) ──> OVERRIDDEN
final_decision: AUTO_APPROVED / APPROVED / OVERRIDDEN → PASS · PENDING_REVIEW → REVIEW · BLOCKED / REJECTED → BLOCK
```

When a bundle reaches an approved state, its candidate run becomes the application's new baseline.

## Data model

| Table | Key fields | Notes |
|---|---|---|
| users | username, password_hash, role | admin / developer / reviewer |
| applications | name, endpoint_url, adapter_type, environment, auth_secret_ref, timeout_s, redaction_allow_list, baseline_run_id | |
| app_versions | application_id, version_label, code_commit, prompt_ref, model_ref, retrieval_ref, tool_schema_ref, config_json, config_hash | immutable; unique per app |
| datasets | name, description | |
| dataset_versions | dataset_id, version, content_hash, case_count | **immutable**; identical content reuses the version |
| test_cases | dataset_version_id, case_key, input_json, expected_output, context, tags, severity, checks, enabled | |
| policies | name, version, doc | versioned; identical doc reuses the version |
| runs | app_version_id, dataset_version_id, status, repeats, case_keys, judge_model, evaluator_suite_version, summary | |
| test_results | run_id, case_id, attempt, status, passed, latency_ms, output_text, raw_response, tokens, tool_calls, trace_id, events | one row per attempt |
| evaluations | result_id, evaluator, evaluator_version, family, label, passed, score, explanation, judge_model, judge_prompt_version | |
| release_bundles | candidate_run_id, baseline_run_id, policy_id, computed_decision, reason_codes, evidence, evidence_sha256, status, final_decision | the pinned review unit |
| review_actions | bundle_id, actor, action, comment, from_status, to_status | sign-off trail |
| audit_events | actor, action, entity_type, entity_id, details | append-only |

## Extending

* **New evaluator:** subclass `Evaluator` in `core/evaluators.py`, decorate it with `@register`, give it a `version`, and add a unit test. The evaluator-suite hash changes automatically.
* **New policy rule type:** add it to `RULE_TYPES` and to `_eval_rule` in `core/policy_engine.py`.
* **DeepEval metrics:** wrap a metric in an `Evaluator` subclass that imports `deepeval` lazily and maps its score and threshold onto `passed`/`score`.
* **OpenTelemetry:** have the app return `trace_id` (already stored and shown) and link out to your tracing backend; ingesting spans is P2.
