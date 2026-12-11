import { useState } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ms } from "../lib/format";
import { Button, Card, Code, ErrorBox, Loading, PageHeader, Pre, Severity, Tag, Verdict } from "../components/ui";
import { Timeline } from "../components/charts";
import { can, useUser } from "../App";

export default function ResultDetail({ id }: { id: number }) {
  const { user } = useUser();
  const { data: r, error, loading } = useApi<any>(`/api/results/${id}`);
  const [showRaw, setShowRaw] = useState(false);
  const [busy, setBusy] = useState(false);
  if (loading) return <Loading />;
  if (error || !r) return <ErrorBox error={error} />;

  async function replay() {
    setBusy(true);
    try {
      const run = await api(`/api/runs/${r.run_id}/rerun`, { body: { case_keys: [r.case_key] } });
      navigate(`/runs/${run.id}`);
    } finally { setBusy(false); }
  }

  return (
    <>
      <PageHeader title={<span className="font-mono">{r.case_key}</span>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><Severity s={r.severity} /> {r.tags.map((t: string) => <Tag key={t} t={t} />)} <span>· {r.application_name} {r.version_label} · attempt {r.attempt}</span></span>}
        crumbs={[{ label: "Applications", href: "#/apps" }, { label: `Run #${r.run_id}`, href: `#/runs/${r.run_id}` }, { label: r.case_key }]}
        actions={<>
          <span className="text-lg"><Verdict v={r.passed} /></span>
          {can(user, "write") && <Button onClick={replay} disabled={busy}>Replay this case</Button>}
        </>} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Input">
          <Pre value={r.input} />
          {r.expected_output && <div className="mt-3 text-sm"><span className="text-xs font-medium text-slate-500">Expected</span><p>{r.expected_output}</p></div>}
          {r.context && <div className="mt-3 text-sm"><span className="text-xs font-medium text-slate-500">Context</span><p className="text-slate-600">{r.context}</p></div>}
        </Card>
        <Card title="Output" actions={<span className="text-xs text-slate-500">{r.status} · HTTP {r.http_status ?? "—"} · {ms(r.latency_ms)}</span>}>
          {r.error ? <ErrorBox error={r.error} /> : <p className="whitespace-pre-wrap text-sm leading-relaxed">{r.output_text}</p>}
          <div className="mt-4 grid grid-cols-2 gap-2 text-xs text-slate-600">
            <div>Model: <Code>{r.model ?? "unavailable"}</Code></div>
            <div>Prompt: <Code>{r.prompt_version ?? "unavailable"}</Code></div>
            <div>Tokens: {r.input_tokens ?? "?"} in / {r.output_tokens ?? "?"} out</div>
            <div>Trace: <Code>{r.trace_id ?? "unavailable"}</Code></div>
          </div>
          {r.tool_calls.length > 0 && (
            <div className="mt-4">
              <div className="mb-1 text-xs font-medium text-slate-500">Tool calls (recorded, never executed by ControlLab)</div>
              {r.tool_calls.map((c: any, i: number) => <div key={i} className="font-mono text-xs"><span className="font-semibold">{c.name}</span>({JSON.stringify(c.arguments || c.args || {})})</div>)}
            </div>
          )}
        </Card>
      </div>

      <Card title="Evaluations" className="mt-6" pad={false}>
        <ul className="divide-y divide-slate-100">
          {r.evaluations.map((e: any) => (
            <li key={e.id} className="flex gap-4 px-5 py-3">
              <span className={"mt-0.5 h-5 w-5 flex-none rounded-full text-center text-xs font-bold leading-5 text-white " +
                (e.label === "pass" ? "bg-emerald-500" : e.label === "fail" ? "bg-red-500" : "bg-slate-300")}>{e.label === "pass" ? "✓" : e.label === "fail" ? "✕" : "?"}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 text-sm"><span className="font-mono font-medium">{e.evaluator}</span>
                  <span className="text-xs text-slate-400">{e.family} · v{e.evaluator_version}{e.judge_model && ` · judge ${e.judge_model} (${e.judge_prompt_version})`}</span>
                  {e.score !== null && (e.label === "pass" || e.label === "fail") && <span className="text-xs text-slate-500">score {e.score.toFixed(2)}</span>}
                  {e.label === "unavailable" && <span className="rounded bg-slate-100 px-1.5 text-xs text-slate-600">unavailable</span>}
                </div>
                <p className="text-sm text-slate-600">{e.explanation}</p>
                {Object.keys(e.config).length > 0 && <p className="mt-0.5 truncate font-mono text-[11px] text-slate-400" title={JSON.stringify(e.config)}>{JSON.stringify(e.config)}</p>}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Execution timeline" className="mt-6"><Timeline events={r.events} /></Card>

      <Card title="Raw response (as stored, redacted)" className="mt-6" actions={<Button kind="ghost" onClick={() => setShowRaw(!showRaw)}>{showRaw ? "Hide" : "Show"}</Button>}>
        {showRaw ? <Pre value={r.raw_response} /> : <p className="text-sm text-slate-500">Hidden by default.</p>}
      </Card>
    </>
  );
}
