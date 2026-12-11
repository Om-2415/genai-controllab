import { useState } from "react";
import { api, downloadUrl } from "../lib/api";
import { useApi } from "../lib/useApi";
import { metricValue, pct, signedPct, when } from "../lib/format";
import { Button, Card, Code, DecisionBadge, ErrorBox, LinkButton, Loading, PageHeader, Pre, Severity, StatusPill, Table, Td, TextArea, cx } from "../components/ui";
import { can, useUser } from "../App";

const STATE_STYLE: Record<string, string> = {
  ok: "text-emerald-700", triggered: "font-semibold text-red-600", insufficient: "font-semibold text-amber-700", skipped: "text-slate-400",
};

export default function ReleaseDetail({ id }: { id: number }) {
  const { user } = useUser();
  const { data: b, error, loading, setData } = useApi<any>(`/api/releases/${id}`);
  const [comment, setComment] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [verify, setVerify] = useState<any>(null);
  if (loading) return <Loading />;
  if (error || !b) return <ErrorBox error={error} />;
  const ev = b.evidence;
  const t = ev.summary.totals;
  const decision = ev.decision;

  async function act(action: string) {
    setActionError(null);
    try {
      setData(await api(`/api/releases/${id}/actions`, { body: { action, comment } }));
      setComment("");
    } catch (e: any) { setActionError(e.message); }
  }

  const isReviewer = can(user, "review");
  const isAdmin = user?.role === "admin";
  const keyMetrics = (ev.comparison?.metrics || []).filter((m: any) => ["pass_rate", "critical_failures", "latency_p95_ms", "est_cost_per_100_requests", "error_rate"].includes(m.key));

  return (
    <>
      <PageHeader title={<span>Release #{b.id} · {b.application_name} <span className="text-indigo-600">{b.candidate_version}</span></span>}
        subtitle={<span>Candidate run #{b.candidate_run_id} vs {b.baseline_version ? `baseline ${b.baseline_version} (run #${b.baseline_run_id})` : "no baseline"} · policy {b.policy_name} v{b.policy_version} · gated {when(b.created_at)} by {b.created_by}</span>}
        crumbs={[{ label: "Releases", href: "#/releases" }, { label: `#${b.id}` }]}
        actions={<>
          <LinkButton href={downloadUrl(`/api/releases/${id}/report.html`)} target="_blank">Evidence report</LinkButton>
          <LinkButton href={downloadUrl(`/api/releases/${id}/report.json`)} target="_blank">JSON</LinkButton>
          <LinkButton href={downloadUrl(`/api/releases/${id}/report.csv`)}>CSV</LinkButton>
        </>} />

      <div className={cx("mb-6 rounded-xl border p-6 shadow-sm",
        b.final_decision === "PASS" ? "border-emerald-200 bg-emerald-50/60" : b.final_decision === "BLOCK" ? "border-red-200 bg-red-50/60" : "border-amber-200 bg-amber-50/60")}>
        <div className="flex flex-wrap items-center gap-6">
          <div><div className="text-xs font-medium uppercase tracking-wide text-slate-500">Policy decision</div><div className="mt-1"><DecisionBadge decision={b.computed_decision} size="lg" /></div></div>
          <div className="text-2xl text-slate-300">→</div>
          <div><div className="text-xs font-medium uppercase tracking-wide text-slate-500">Review status</div><div className="mt-2"><StatusPill status={b.status} /></div></div>
          <div className="text-2xl text-slate-300">→</div>
          <div><div className="text-xs font-medium uppercase tracking-wide text-slate-500">Final (what CI acts on)</div><div className="mt-1"><DecisionBadge decision={b.final_decision} size="lg" /></div></div>
          <div className="ml-auto text-right text-xs text-slate-500">
            <div>Evidence SHA-256</div><Code>{b.evidence_sha256.slice(0, 20)}…</Code>
            <div className="mt-1"><button className="text-indigo-600 hover:underline" onClick={async () => setVerify(await api(`/api/releases/${id}/verify`))}>Verify integrity</button>
              {verify && <span className={verify.intact ? "ml-2 text-emerald-700" : "ml-2 font-semibold text-red-600"}>{verify.intact ? "✓ intact" : "✕ modified"}</span>}</div>
          </div>
        </div>
        {decision.reasons.length > 0 && (
          <ul className="mt-5 space-y-2">
            {decision.reasons.map((r: any) => (
              <li key={r.code} className="flex gap-3 text-sm">
                <DecisionBadge decision={r.action} />
                <div><Code>{r.code}</Code> <span className="text-slate-700">{r.message}</span></div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {ev.critical_findings.length > 0 && (
            <Card title={`Critical & high-severity findings (${ev.critical_findings.length})`} pad={false}>
              <ul className="divide-y divide-slate-100">
                {ev.critical_findings.map((f: any) => (
                  <li key={f.case_key} className="px-5 py-4">
                    <div className="flex items-center gap-2"><Severity s={f.severity} /><span className="font-mono text-sm font-medium">{f.case_key}</span>
                      <a className="ml-auto text-xs text-indigo-600 hover:underline" href={`#/results/${f.result_id}`}>Inspect trace →</a></div>
                    <div className="mt-2 grid gap-3 text-sm md:grid-cols-2">
                      <div><div className="text-xs text-slate-500">Input</div><div className="text-slate-700">{f.input?.question || JSON.stringify(f.input)}</div></div>
                      <div><div className="text-xs text-slate-500">Output</div><div className="line-clamp-3 text-slate-700">{f.output}</div></div>
                    </div>
                    <ul className="mt-2 space-y-0.5">{f.failed_checks.map((c: any, i: number) => <li key={i} className="text-xs text-red-700"><span className="font-mono">{c.evaluator}</span> — {c.explanation}</li>)}</ul>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Policy rules" pad={false}>
            <Table head={["Rule", "State", "Observed", "Threshold", "Detail"]} dense>
              {decision.rules.map((r: any) => (
                <tr key={r.rule_id}>
                  <Td><span className="font-mono text-xs font-medium">{r.rule_id}</span><div className="text-xs text-slate-400">{r.description}</div></Td>
                  <Td className={STATE_STYLE[r.state]}>{r.state}{r.state === "triggered" && <div className="text-xs">→ {r.action}</div>}{r.state === "insufficient" && <div className="text-xs">→ REVIEW</div>}</Td>
                  <Td className="tabular text-xs">{fmtObs(r.observed)}</Td>
                  <Td className="tabular text-xs text-slate-500">{fmtObs(r.threshold)}</Td>
                  <Td className="text-xs text-slate-600">{r.message}</Td>
                </tr>
              ))}
            </Table>
          </Card>

          {keyMetrics.length > 0 && (
            <Card title="Key metrics vs baseline" pad={false}>
              <Table head={["Metric", "Baseline", "Candidate", "Change"]} dense>
                {keyMetrics.map((m: any) => (
                  <tr key={m.key}><Td>{m.label}</Td><Td className="tabular">{metricValue(m.key, m.baseline)}</Td><Td className="tabular font-medium">{metricValue(m.key, m.candidate)}</Td>
                    <Td className={m.status === "regressed" ? "font-semibold text-red-600" : m.status === "improved" ? "text-emerald-600" : "text-slate-400"}>{m.delta_pct !== null ? signedPct(m.delta_pct) : m.status}</Td></tr>
                ))}
              </Table>
            </Card>
          )}
        </div>

        <div className="space-y-6">
          <Card title="Review">
            {b.status === "PENDING_REVIEW" && <p className="mb-3 text-sm text-amber-800">This release needs a human decision. Read the reasons, inspect the findings, then approve or reject.</p>}
            {b.status === "BLOCKED" && <p className="mb-3 text-sm text-red-700">Blocked by policy. Fix the candidate and gate a new run{isAdmin ? ", or override with a written justification (admin only)" : ""}.</p>}
            <TextArea rows={3} placeholder="Comment / justification" value={comment} onChange={(e) => setComment(e.target.value)} className="font-sans text-sm" />
            <ErrorBox error={actionError} />
            <div className="mt-3 flex flex-wrap gap-2">
              <Button onClick={() => act("comment")} disabled={!comment.trim()}>Comment</Button>
              {isReviewer && b.status === "PENDING_REVIEW" && <Button kind="success" onClick={() => act("approve")}>Approve</Button>}
              {isReviewer && (b.status === "PENDING_REVIEW" || b.status === "AUTO_APPROVED") && <Button kind="danger" onClick={() => act("reject")}>Reject</Button>}
              {isAdmin && b.status === "BLOCKED" && <Button kind="danger" onClick={() => act("override")} disabled={comment.trim().length < 15}>Override BLOCK</Button>}
            </div>
            {!isReviewer && b.status === "PENDING_REVIEW" && <p className="mt-2 text-xs text-slate-500">Only reviewers can approve or reject.</p>}
            <div className="mt-5 border-t border-slate-100 pt-4">
              <div className="mb-2 text-xs font-medium text-slate-500">History</div>
              {b.actions.length === 0 ? <p className="text-xs text-slate-400">No review actions yet.</p> : (
                <ol className="space-y-3">{b.actions.map((a: any) => (
                  <li key={a.id} className="text-sm"><span className="font-medium">{a.actor}</span> <span className="text-slate-500">{a.action}{a.from_status !== a.to_status && ` · ${a.from_status} → ${a.to_status}`}</span>
                    <div className="text-xs text-slate-400">{when(a.created_at)}</div>{a.comment && <p className="mt-0.5 text-slate-700">“{a.comment}”</p>}</li>
                ))}</ol>
              )}
            </div>
          </Card>

          <Card title="Pinned release bundle">
            <dl className="space-y-2 text-xs">
              {[["Candidate", `${ev.candidate.version.version_label} · prompt ${ev.candidate.version.prompt_ref ?? "—"} · model ${ev.candidate.version.model_ref ?? "—"}`],
                ["Config hash", ev.candidate.version.config_hash],
                ["Baseline", ev.baseline ? `${ev.baseline.version.version_label} · run #${ev.baseline.run.id}` : "none"],
                ["Dataset", `${ev.dataset.name} v${ev.dataset.version} · ${ev.dataset.case_count} cases · ${ev.dataset.content_hash.slice(0, 12)}`],
                ["Evaluators", `${ev.candidate.run.evaluator_suite_version} · judge ${ev.candidate.run.judge_enabled ? ev.candidate.run.judge_model : "off"}`],
                ["Policy", `${ev.policy.name} v${ev.policy.version}`],
                ["Pass rate", `${pct(t.pass_rate)} (${t.passed}/${t.determinable}), 95% CI ${pct(t.pass_rate_ci95[0], 0)}–${pct(t.pass_rate_ci95[1], 0)}`]].map(([k, v]) => (
                <div key={k}><dt className="text-slate-500">{k}</dt><dd className="font-mono text-slate-800">{v}</dd></div>
              ))}
            </dl>
          </Card>

          {ev.comparison && (
            <Card title="Attribution">
              <ul className="list-disc space-y-1 pl-4 text-sm text-slate-700">{ev.comparison.attribution.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul>
            </Card>
          )}

          <Card title="Limitations">
            <ul className="list-disc space-y-1 pl-4 text-xs text-slate-600">{ev.limitations.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>
          </Card>

          <Card title="Use in CI">
            <p className="mb-2 text-xs text-slate-500">Exit code: 0 = PASS, 1 = BLOCK, 2 = REVIEW (waiting for approval).</p>
            <Pre value={`curl -s -H "Authorization: Bearer $CONTROLLAB_TOKEN" \\\n  $CONTROLLAB_URL/api/ci/decision/${b.id}`} />
          </Card>
        </div>
      </div>
    </>
  );
}

function fmtObs(v: any) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(v < 1 ? 3 : 1);
  return String(v);
}
