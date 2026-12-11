import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { metricValue, pct, signedPct } from "../lib/format";
import { Button, Card, Empty, ErrorBox, Field, Loading, PageHeader, Select, Severity, Table, Tag, Td, Verdict } from "../components/ui";
import { PairBar } from "../components/charts";
import { can, useUser } from "../App";

const CHANGE_LABEL: Record<string, [string, string]> = {
  newly_failing: ["Newly failing", "bg-red-100 text-red-700"],
  became_unknown: ["Lost verdict", "bg-amber-100 text-amber-800"],
  still_failing: ["Still failing", "bg-orange-50 text-orange-700"],
  newly_passing: ["Fixed", "bg-emerald-100 text-emerald-700"],
  still_passing: ["Unchanged pass", "bg-slate-100 text-slate-500"],
  new_cases: ["New case", "bg-indigo-50 text-indigo-700"],
  removed_cases: ["Removed", "bg-slate-100 text-slate-500"],
  unknown: ["No verdict", "bg-slate-100 text-slate-500"],
};

export default function Compare({ query }: { query: URLSearchParams }) {
  const { user } = useUser();
  const { data: apps } = useApi<any[]>("/api/applications");
  const [appId, setAppId] = useState<string>(query.get("app") || "");
  const { data: app } = useApi<any>(appId ? `/api/applications/${appId}` : null);
  const [baseline, setBaseline] = useState<string>(query.get("baseline") || "");
  const [candidate, setCandidate] = useState<string>(query.get("candidate") || "");

  useEffect(() => { if (!appId && apps?.length === 1) setAppId(String(apps[0].id)); }, [apps, appId]);
  useEffect(() => {
    if (!app) return;
    if (!baseline && app.baseline_run_id && String(app.baseline_run_id) !== candidate) setBaseline(String(app.baseline_run_id));
  }, [app]);

  const ready = baseline && candidate && baseline !== candidate;
  const { data: cmp, error, loading } = useApi<any>(ready ? `/api/compare?baseline_run_id=${baseline}&candidate_run_id=${candidate}` : null);
  const completed = (app?.runs || []).filter((r: any) => r.status === "completed");

  return (
    <>
      <PageHeader title="Compare & gate" subtitle="Compare a candidate run with a baseline on the same pinned dataset, then apply a release policy." />
      <Card className="mb-6">
        <div className="grid gap-4 md:grid-cols-3">
          <Field label="Application">
            <Select value={appId} onChange={(e) => { setAppId(e.target.value); setBaseline(""); setCandidate(""); }}>
              <option value="">Select…</option>{(apps || []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
          </Field>
          <Field label="Baseline run">
            <Select value={baseline} onChange={(e) => setBaseline(e.target.value)} disabled={!app}>
              <option value="">Select…</option>{completed.map((r: any) => <option key={r.id} value={r.id}>#{r.id} · {r.version_label} · {pct(r.totals?.pass_rate)}{r.id === app?.baseline_run_id ? " (current baseline)" : ""}</option>)}
            </Select>
          </Field>
          <Field label="Candidate run">
            <Select value={candidate} onChange={(e) => setCandidate(e.target.value)} disabled={!app}>
              <option value="">Select…</option>{completed.map((r: any) => <option key={r.id} value={r.id}>#{r.id} · {r.version_label} · {pct(r.totals?.pass_rate)}</option>)}
            </Select>
          </Field>
        </div>
      </Card>

      {!ready ? <Empty title="Choose a baseline and a candidate run">The candidate is the build you want to release; the baseline is the last approved run.</Empty>
        : loading ? <Loading /> : error ? <ErrorBox error={error} /> : cmp && <CompareView cmp={cmp} canGate={can(user, "write")} />}
    </>
  );
}

function CompareView({ cmp, canGate }: { cmp: any; canGate: boolean }) {
  const c = cmp.comparison;
  const tr = c.transitions;
  const [show, setShow] = useState<"changes" | "all">("changes");
  const rows = c.cases.filter((r: any) => show === "all" || !["still_passing"].includes(r.change));
  return (
    <>
      {!c.same_dataset_version && <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-800">Baseline and candidate used different dataset versions. Cases are matched by case key; the default policy will require review.</div>}

      <div className="mb-6 grid gap-3 md:grid-cols-4">
        {[["newly_failing", "Newly failing", "text-red-600"], ["newly_passing", "Fixed", "text-emerald-600"], ["still_failing", "Still failing", "text-orange-600"], ["still_passing", "Unchanged pass", "text-slate-700"]].map(([k, l, cls]) => (
          <div key={k} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"><div className="text-xs text-slate-500">{l}</div><div className={"mt-1 text-2xl font-semibold " + cls}>{tr[k].length}</div></div>
        ))}
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-3">
        <Card title={`#${cmp.baseline.id} ${cmp.baseline.version_label} → #${cmp.candidate.id} ${cmp.candidate.version_label}`} className="lg:col-span-2">
          <div className="grid gap-x-8 gap-y-5 md:grid-cols-2">
            {c.metrics.filter((m: any) => m.baseline !== null || m.candidate !== null).map((m: any) => (
              <div key={m.key}>
                <div className="mb-1 flex justify-between text-xs"><span className="font-medium text-slate-700">{m.label}</span>
                  <span className={m.status === "regressed" ? "font-semibold text-red-600" : m.status === "improved" ? "text-emerald-600" : "text-slate-400"}>{m.delta_pct !== null ? signedPct(m.delta_pct) : m.status}</span></div>
                <PairBar baseline={m.baseline} candidate={m.candidate} better={m.better} format={(v) => metricValue(m.key, v)} />
              </div>
            ))}
          </div>
        </Card>
        <div className="space-y-6">
          <Card title="What changed (attribution)">
            {c.attribution.changed_components.length > 0 ? (
              <ul className="space-y-2 text-sm">{c.attribution.changed_components.map((x: any) => (
                <li key={x.field}><div className="font-medium">{x.component}</div><div className="font-mono text-xs"><span className="text-slate-400 line-through">{x.baseline || "∅"}</span> → <span className="text-indigo-700">{x.candidate || "∅"}</span></div></li>
              ))}</ul>
            ) : <p className="text-sm text-slate-500">No component metadata changed.</p>}
            {Object.keys(c.attribution.newly_failing_by_tag).length > 0 && (
              <div className="mt-4"><div className="text-xs font-medium text-slate-500">New failures by tag</div>
                <div className="mt-1 flex flex-wrap gap-1">{Object.entries(c.attribution.newly_failing_by_tag).map(([t, n]: any) => <span key={t} className="rounded bg-red-50 px-1.5 py-0.5 text-xs text-red-700">{t} · {n}</span>)}</div></div>
            )}
            <p className="mt-4 text-[11px] text-slate-400">Rule-based metadata comparison, not causal inference.</p>
          </Card>
          {canGate && <GatePanel cmp={cmp} />}
        </div>
      </div>

      <Card pad={false} title="Per-case changes" actions={<Select value={show} onChange={(e) => setShow(e.target.value as any)} className="w-44"><option value="changes">Changes only ({c.cases.length - tr.still_passing.length})</option><option value="all">All cases ({c.cases.length})</option></Select>}>
        <Table head={["Case", "Severity", "Baseline", "Candidate", "Change", "Failing checks", ""]}>
          {rows.map((r: any) => {
            const [label, cls] = CHANGE_LABEL[r.change] || [r.change, ""];
            return (
              <tr key={r.case_key} className="hover:bg-slate-50">
                <Td mono>{r.case_key}<div className="mt-1 flex flex-wrap gap-1">{r.tags.map((t: string) => <Tag key={t} t={t} />)}</div></Td>
                <Td><Severity s={r.severity} /></Td>
                <Td><Verdict v={r.baseline_passed} /></Td>
                <Td><Verdict v={r.candidate_passed} /></Td>
                <Td><span className={"rounded px-1.5 py-0.5 text-xs font-medium " + cls}>{label}</span></Td>
                <Td>{r.candidate_failing_checks.map((x: string) => <span key={x} className="mr-1 font-mono text-[11px] text-red-700">{x}</span>)}</Td>
                <Td>{r.candidate_result_ids[0] && <a className="text-xs text-indigo-600 hover:underline" href={`#/results/${r.candidate_result_ids[0]}`}>Inspect →</a>}</Td>
              </tr>
            );
          })}
        </Table>
      </Card>
    </>
  );
}

function GatePanel({ cmp }: { cmp: any }) {
  const { data: policies } = useApi<any[]>("/api/policies");
  const [policyId, setPolicyId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = Object.values((policies || []).reduce((m: any, p: any) => (m[p.name] && m[p.name].version > p.version ? m : { ...m, [p.name]: p }), {})) as any[];

  async function gate() {
    setBusy(true);
    setError(null);
    try {
      const b = await api("/api/releases", { body: { candidate_run_id: cmp.candidate.id, baseline_run_id: cmp.baseline.id,
        policy_id: Number(policyId || latest[0]?.id), use_app_baseline: false } });
      navigate(`/releases/${b.id}`);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  }

  return (
    <Card title="Gate this release">
      <Field label="Release policy">
        <Select value={policyId || latest[0]?.id || ""} onChange={(e) => setPolicyId(e.target.value)}>
          {latest.map((p) => <option key={p.id} value={p.id}>{p.name} v{p.version}</option>)}
        </Select>
      </Field>
      <p className="mt-2 text-xs text-slate-500">Creates an immutable release bundle (candidate, baseline, dataset, evaluators, policy) and records the PASS / REVIEW / BLOCK decision with an evidence hash.</p>
      <ErrorBox error={error} />
      <Button kind="primary" className="mt-3 w-full" onClick={gate} disabled={busy || latest.length === 0}>{busy ? "Evaluating policy…" : "Gate release"}</Button>
    </Card>
  );
}
