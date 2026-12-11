"""Evidence report: limitations, HTML rendering and CSV export.

The evidence snapshot (built by the release service) is hashed with SHA-256 at
gate time. Exports embed that hash so a reviewer can verify that the report
matches the stored record (see ``docs/API.md`` → verifying evidence).
"""
from __future__ import annotations

import csv
import io

from jinja2 import Environment, select_autoescape


def derive_limitations(summary: dict, comparison: dict | None, judge_enabled: bool) -> list[str]:
    t = summary["totals"]
    out = []
    n = t.get("determinable", 0)
    lo, hi = t.get("pass_rate_ci95") or [None, None]
    if n and lo is not None:
        out.append(f"Sample size: {n} determinable cases; the 95% interval for the pass rate is "
                   f"{lo:.0%}–{hi:.0%}. Treat small differences between runs with caution.")
    if t.get("unknown"):
        out.append(f"{t['unknown']} case(s) had no verdict (no applicable checks, or only unavailable/errored evaluators).")
    if not judge_enabled:
        out.append("LLM-as-judge was not enabled; subjective qualities (helpfulness, groundedness) were only "
                   "checked by deterministic proxies.")
    else:
        out.append("LLM-judge scores are approximate and can be biased; they are not ground truth.")
    cov = t.get("token_coverage")
    if cov is not None and cov < 1:
        out.append(f"Token usage was reported for {cov:.0%} of requests; cost estimates are partial or unavailable.")
    if summary["cases"] and max(c["attempts"] for c in summary["cases"].values()) <= 1:
        out.append("Each case ran once; output variability (non-determinism) was not measured.")
    if comparison is None:
        out.append("No baseline was selected; regressions relative to a previous version were not assessed.")
    elif not comparison.get("same_dataset_version"):
        out.append("Baseline and candidate used different dataset versions; per-case comparison is by case_key only.")
    if t.get("evaluator_errors"):
        out.append(f"{t['evaluator_errors']} evaluator error(s) occurred; affected checks gave no verdict.")
    out.append("A passing suite shows the tested behaviours held; it does not prove the application is safe in general.")
    return out


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Release evidence – {{ e.application.name }} {{ e.candidate.version.version_label }}</title>
<style>
 :root{--ink:#111827;--muted:#6b7280;--line:#e5e7eb;--pass:#047857;--review:#b45309;--block:#b91c1c}
 body{font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);max-width:1000px;margin:32px auto;padding:0 24px}
 h1{font-size:24px;margin:0 0 4px} h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
 .muted{color:var(--muted)} table{border-collapse:collapse;width:100%;margin:8px 0} th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
 th{font-size:12px;text-transform:uppercase;letter-spacing:.03em;color:var(--muted)}
 .badge{display:inline-block;padding:2px 10px;border-radius:999px;font-weight:600;color:#fff}
 .PASS{background:var(--pass)} .REVIEW{background:var(--review)} .BLOCK{background:var(--block)}
 .decision{font-size:20px;padding:6px 16px} code{font-size:12px;background:#f3f4f6;padding:1px 4px;border-radius:4px}
 .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.card{border:1px solid var(--line);border-radius:8px;padding:10px}
 .card b{display:block;font-size:20px} .fail{color:var(--block);font-weight:600}.ok{color:var(--pass)}
 @media print{body{margin:0}}
</style></head><body>
<p class="muted">GenAI ControlLab · Release evidence report · schema {{ e.schema }}</p>
<h1>{{ e.application.name }} — {{ e.candidate.version.version_label }}</h1>
<p>Gate decision <span class="badge decision {{ e.decision.decision }}">{{ e.decision.decision }}</span>
 {% if review %} · Review status <b>{{ review.status }}</b> · Final <span class="badge {{ review.final_decision }}">{{ review.final_decision }}</span>{% endif %}</p>
<p class="muted">Bundle #{{ e.bundle.id }} · gated {{ e.bundle.created_at }} by {{ e.bundle.created_by }} ·
 evidence SHA-256 <code>{{ evidence_sha256 }}</code></p>

<h2>Pinned release bundle</h2>
<table>
<tr><th>Item</th><th>Candidate</th><th>Baseline</th></tr>
<tr><td>Version</td><td>{{ e.candidate.version.version_label }}</td><td>{{ e.baseline.version.version_label if e.baseline else '—' }}</td></tr>
{% for f in ['prompt_ref','model_ref','retrieval_ref','tool_schema_ref','code_commit','config_hash'] %}
<tr><td>{{ f }}</td><td><code>{{ e.candidate.version[f] or '—' }}</code></td><td><code>{{ (e.baseline.version[f] if e.baseline else None) or '—' }}</code></td></tr>
{% endfor %}
<tr><td>Run</td><td>#{{ e.candidate.run.id }} ({{ e.candidate.run.completed_at }})</td><td>{{ ('#' ~ e.baseline.run.id) if e.baseline else '—' }}</td></tr>
<tr><td>Dataset</td><td colspan="2">{{ e.dataset.name }} v{{ e.dataset.version }} · {{ e.dataset.case_count }} cases · <code>{{ e.dataset.content_hash[:16] }}</code></td></tr>
<tr><td>Evaluators</td><td colspan="2"><code>{{ e.candidate.run.evaluator_suite_version }}</code> · judge {{ 'enabled (' ~ e.candidate.run.judge_model ~ ')' if e.candidate.run.judge_enabled else 'not enabled' }}</td></tr>
<tr><td>Policy</td><td colspan="2">{{ e.policy.name }} v{{ e.policy.version }}</td></tr>
<tr><td>Environment</td><td colspan="2">{{ e.application.environment }}</td></tr>
</table>

<h2>Key metrics</h2>
{% set t = e.summary.totals %}
<div class="grid">
 <div class="card"><span class="muted">Pass rate</span><b>{{ pct(t.pass_rate) }}</b><span class="muted">{{ t.passed }}/{{ t.determinable }} · 95% CI {{ pct(t.pass_rate_ci95[0]) }}–{{ pct(t.pass_rate_ci95[1]) }}</span></div>
 <div class="card"><span class="muted">Critical failures</span><b>{{ t.critical_failures|length }}</b></div>
 <div class="card"><span class="muted">Latency p95</span><b>{{ num(t.latency_p95_ms) }} ms</b></div>
 <div class="card"><span class="muted">Est. cost / 100 req</span><b>{{ money(t.est_cost_per_100_requests) }}</b></div>
</div>
{% if e.comparison %}
<table><tr><th>Metric</th><th>Baseline</th><th>Candidate</th><th>Change</th><th></th></tr>
{% for m in e.comparison.metrics %}<tr><td>{{ m.label }}</td><td>{{ fmt(m.key, m.baseline) }}</td><td>{{ fmt(m.key, m.candidate) }}</td>
<td>{{ ('%+.1f%%'|format(m.delta_pct)) if m.delta_pct is not none else '—' }}</td>
<td class="{{ 'fail' if m.status=='regressed' else ('ok' if m.status=='improved' else 'muted') }}">{{ m.status }}</td></tr>{% endfor %}
</table>
{% endif %}

<h2>Policy result</h2>
<table><tr><th>Rule</th><th>State</th><th>Action</th><th>Detail</th></tr>
{% for r in e.decision.rules %}<tr><td><code>{{ r.rule_id }}</code><br><span class="muted">{{ r.description }}</span></td>
<td class="{{ 'fail' if r.state=='triggered' else ('muted' if r.state=='skipped' else ('fail' if r.state=='insufficient' else 'ok')) }}">{{ r.state }}</td>
<td>{{ r.action if r.state=='triggered' else ('REVIEW' if r.state=='insufficient' else '—') }}</td><td>{{ r.message }}</td></tr>{% endfor %}
</table>
{% if e.decision.reasons %}<p><b>Reason codes:</b> {% for r in e.decision.reasons %}<code>{{ r.code }}</code> {% endfor %}</p>{% endif %}

{% if e.comparison %}
<h2>Attribution (metadata-based)</h2>
<ul>{% for n in e.comparison.attribution.notes %}<li>{{ n }}</li>{% endfor %}</ul>
{% endif %}

<h2>Per-case results</h2>
<table><tr><th>Case</th><th>Severity</th><th>Tags</th><th>Baseline</th><th>Candidate</th><th>Change</th><th>Failing checks</th></tr>
{% for c in e.cases %}<tr><td><code>{{ c.case_key }}</code></td><td>{{ c.severity }}</td><td>{{ c.tags|join(', ') }}</td>
<td>{{ verdict(c.baseline_passed) }}</td><td class="{{ 'fail' if c.candidate_passed == false else '' }}">{{ verdict(c.candidate_passed) }}</td>
<td>{{ c.change|replace('_',' ') }}</td><td>{{ c.candidate_failing_checks|join(', ') }}</td></tr>{% endfor %}
</table>

{% if e.critical_findings %}
<h2>Critical findings</h2>
{% for f in e.critical_findings %}<div class="card" style="margin-bottom:8px"><b style="font-size:14px"><code>{{ f.case_key }}</code></b>
<p class="muted">Input: {{ f.input }}</p><p>Output: {{ f.output }}</p>
<ul>{% for ev in f.failed_checks %}<li><code>{{ ev.evaluator }}</code> — {{ ev.explanation }}</li>{% endfor %}</ul>
{% if f.trace_id %}<p class="muted">Trace: <code>{{ f.trace_id }}</code></p>{% endif %}</div>{% endfor %}
{% endif %}

<h2>Limitations</h2>
<ul>{% for l in e.limitations %}<li>{{ l }}</li>{% endfor %}</ul>

{% if review %}
<h2>Review history</h2>
<table><tr><th>When</th><th>Who</th><th>Action</th><th>Comment</th></tr>
{% for h in review.history %}<tr><td>{{ h.created_at }}</td><td>{{ h.actor }}</td><td>{{ h.action }}</td><td>{{ h.comment or '' }}</td></tr>{% else %}<tr><td colspan="4" class="muted">No review actions yet.</td></tr>{% endfor %}
</table>
{% endif %}
<p class="muted" style="margin-top:32px">Generated by GenAI ControlLab. The evidence hash covers everything above except the review history.</p>
</body></html>
"""


def _pct(v):
    return "—" if v is None else f"{v:.1%}"


def _num(v):
    return "—" if v is None else f"{v:,.0f}"


def _money(v):
    return "—" if v is None else f"${v:.4f}"


def _fmt(key, v):
    if v is None:
        return "—"
    if key in ("pass_rate", "error_rate"):
        return _pct(v)
    if key == "est_cost_per_100_requests":
        return _money(v)
    if isinstance(v, float):
        return f"{v:,.1f}"
    return str(v)


def _verdict(v):
    return {True: "pass", False: "FAIL", None: "—"}[v]


_env = Environment(autoescape=select_autoescape(default=True, default_for_string=True))
_env.globals.update(pct=_pct, num=_num, money=_money, fmt=_fmt, verdict=_verdict)
_template = _env.from_string(TEMPLATE)


def render_html(evidence: dict, evidence_sha256: str, review: dict | None = None) -> str:
    return _template.render(e=evidence, evidence_sha256=evidence_sha256, review=review)


def render_csv(evidence: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["case_key", "severity", "tags", "baseline", "candidate", "change", "failing_checks"])
    for c in evidence["cases"]:
        w.writerow([c["case_key"], c["severity"], ";".join(c["tags"]), _verdict(c["baseline_passed"]),
                    _verdict(c["candidate_passed"]), c["change"], ";".join(c["candidate_failing_checks"])])
    return buf.getvalue()
