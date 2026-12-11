import { useMemo, useState } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ms, money, num, pct, when } from "../lib/format";
import { Button, Card, Code, ErrorBox, Loading, PageHeader, Select, Severity, Stat, StatusPill, Table, Tag, Td, Verdict } from "../components/ui";
import { PassFailBars, PassRateBand } from "../components/charts";
import { can, useUser } from "../App";

export default function RunDetail({ id, query }: { id: number; query: URLSearchParams }) {
  const { user } = useUser();
  const { data: run, error, loading } = useApi<any>(`/api/runs/${id}`, {
    pollWhile: (d) => d.status === "queued" || d.status === "running", intervalMs: 1000,
  });
  const done = run?.status === "completed";
  const { data: results } = useApi<any[]>(done ? `/api/runs/${id}/results` : null);
  const [filter, setFilter] = useState(query.get("filter") || "all");
  const [tag, setTag] = useState("");
  const [busy, setBusy] = useState(false);

  const rows = useMemo(() => (results || []).filter((r) =>
    (filter === "all" || (filter === "failed" && r.passed === false) || (filter === "passed" && r.passed === true) || (filter === "unknown" && r.passed === null)) &&
    (!tag || r.tags.includes(tag))), [results, filter, tag]);

  if (loading) return <Loading />;
  if (error || !run) return <ErrorBox error={error} />;

  async function rerun(onlyFailed: boolean) {
    setBusy(true);
    try {
      const keys = onlyFailed ? Array.from(new Set((results || []).filter((r) => r.passed === false).map((r) => r.case_key))) : null;
      const r = await api(`/api/runs/${id}/rerun`, { body: { case_keys: keys } });
      navigate(`/runs/${r.id}`);
    } finally { setBusy(false); }
  }

  const s = run.summary;
  const t = s?.totals;
  const tags = s ? Object.keys(s.by_tag) : [];
  return (
    <>
      <PageHeader
        title={<span>Run #{run.id} <span className="text-slate-400">·</span> {run.application_name} <span className="text-indigo-600">{run.version_label}</span></span>}
        subtitle={<span>Dataset {run.dataset_name} v{run.dataset_version} · evaluators <Code>{run.evaluator_suite_version}</Code> · judge {run.judge_model ? run.judge_model : "off"} · {run.repeats} attempt(s)/case · started {when(run.started_at)} by {run.created_by}</span>}
        crumbs={[{ label: "Applications", href: "#/apps" }, { label: run.application_name, href: `#/apps/${run.application_id}` }, { label: `Run #${run.id}` }]}
        actions={<>
          <StatusPill status={run.status} />
          {done && can(user, "write") && <Button onClick={() => rerun(false)} disabled={busy}>Replay run</Button>}
          {done && can(user, "write") && t?.failed > 0 && <Button onClick={() => rerun(true)} disabled={busy}>Replay failed cases</Button>}
          {done && <Button kind="primary" onClick={() => navigate(`/compare?app=${run.application_id}&candidate=${run.id}`)}>Compare & gate</Button>}
        </>} />

      {run.notes && <p className="-mt-3 mb-4 text-sm text-slate-500">{run.notes}</p>}
      {(run.status === "queued" || run.status === "running") && (
        <Card className="mb-6">
          <div className="flex items-center justify-between text-sm"><span>{run.status === "queued" ? "Waiting for a worker…" : "Calling the application and evaluating responses…"}</span>
            <span className="tabular text-slate-500">{run.progress_done}/{run.progress_total}</span></div>
          <div className="mt-2 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-indigo-500 transition-all" style={{ width: `${(run.progress_done / Math.max(1, run.progress_total)) * 100}%` }} /></div>
        </Card>
      )}
      {run.status === "failed" && <ErrorBox error={`Run failed: ${run.error}`} />}

      {t && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
            <div className="col-span-2 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Pass rate</div>
              <div className="mt-1 text-2xl font-semibold tabular">{pct(t.pass_rate)} <span className="text-sm font-normal text-slate-500">{t.passed}/{t.determinable}</span></div>
              <PassRateBand rate={t.pass_rate} lo={t.pass_rate_ci95[0]} hi={t.pass_rate_ci95[1]} />
              <div className="text-[11px] text-slate-500">95% CI {pct(t.pass_rate_ci95[0], 0)}–{pct(t.pass_rate_ci95[1], 0)}{t.unknown > 0 && ` · ${t.unknown} without verdict`}</div>
            </div>
            <Stat label="Critical failures" value={t.critical_failures.length} tone={t.critical_failures.length ? "bad" : "good"} sub={t.critical_failures.slice(0, 2).join(", ") || "none"} />
            <Stat label="Latency p95" value={ms(t.latency_p95_ms)} sub={`p50 ${ms(t.latency_p50_ms)}`} />
            <Stat label="Error rate" value={pct(t.error_rate)} tone={t.errors ? "bad" : undefined} sub={`${t.errors} of ${t.requests} calls`} />
            <Stat label="Est. cost / 100 req" value={money(t.est_cost_per_100_requests)} sub={`${num(t.avg_input_tokens, 0)} in / ${num(t.avg_output_tokens, 0)} out tokens`} />
          </div>

          <div className="mb-6 grid gap-6 lg:grid-cols-2">
            <Card title="Results by tag">
              <PassFailBars rows={Object.entries(s.by_tag).map(([k, v]: any) => ({ label: k, passed: v.passed, failed: v.failed, unknown: v.unknown }))} />
            </Card>
            <Card title="Evaluators" pad={false}>
              <Table head={["Evaluator", "Family", "Pass", "Fail", "N/A", "Mean"]} dense>
                {Object.entries(s.by_evaluator).map(([k, v]: any) => (
                  <tr key={k}>
                    <Td mono>{k}</Td><Td className="text-xs text-slate-500">{v.family}</Td>
                    <Td className="tabular text-emerald-700">{v.passed}</Td>
                    <Td className={"tabular " + (v.failed ? "font-semibold text-red-600" : "text-slate-400")}>{v.failed}</Td>
                    <Td className="tabular text-slate-400" >{v.unavailable + v.error || ""}</Td>
                    <Td className="tabular">{v.mean_score === null ? "—" : v.mean_score.toFixed(2)}</Td>
                  </tr>
                ))}
              </Table>
              {s.by_evaluator.llm_judge?.unavailable > 0 && <p className="px-4 pb-3 text-xs text-slate-500">LLM judge checks were recorded as <i>unavailable</i> (judge not enabled). They are never counted as passes.</p>}
            </Card>
          </div>

          <Card pad={false} title={<span>Case results {t.flaky_cases.length > 0 && <span className="ml-2 text-xs font-normal text-amber-700">{t.flaky_cases.length} flaky</span>}</span>}
            actions={<>
              <Select value={filter} onChange={(e) => setFilter(e.target.value)} className="w-36">
                <option value="all">All ({results?.length ?? "…"})</option><option value="failed">Failed</option><option value="passed">Passed</option><option value="unknown">No verdict</option>
              </Select>
              <Select value={tag} onChange={(e) => setTag(e.target.value)} className="w-40"><option value="">All tags</option>{tags.map((x) => <option key={x}>{x}</option>)}</Select>
            </>}>
            {!results ? <Loading /> : (
              <Table head={["Case", "Severity", "Result", "Failing checks", "Output", "Latency", ""]}>
                {rows.map((r) => (
                  <tr key={r.id} className={"cursor-pointer hover:bg-slate-50 " + (r.passed === false ? "bg-red-50/40" : "")} onClick={() => navigate(`/results/${r.id}`)}>
                    <Td mono className="whitespace-nowrap">{r.case_key}{run.repeats > 1 && <span className="text-slate-400"> #{r.attempt}</span>}<div className="mt-1 flex flex-wrap gap-1">{r.tags.map((x: string) => <Tag key={x} t={x} />)}</div></Td>
                    <Td><Severity s={r.severity} /></Td>
                    <Td><Verdict v={r.passed} />{r.status !== "ok" && <div className="text-xs text-red-600">{r.status}</div>}</Td>
                    <Td>{r.failing_checks.map((c: string, i: number) => <span key={`${c}-${i}`} className="mr-1 rounded bg-red-100 px-1.5 py-0.5 font-mono text-[11px] text-red-700">{c}</span>)}</Td>
                    <Td className="max-w-sm truncate text-xs text-slate-600">{r.output_preview || r.error}</Td>
                    <Td className="tabular text-xs">{ms(r.latency_ms)}</Td>
                    <Td className="text-xs text-indigo-600">Inspect →</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </>
      )}
    </>
  );
}
