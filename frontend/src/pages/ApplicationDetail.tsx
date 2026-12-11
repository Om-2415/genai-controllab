import { useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ago, ms, pct } from "../lib/format";
import { Button, Card, Code, ErrorBox, Field, Input, Loading, Modal, PageHeader, Select, StatusPill, Table, Td, TextArea } from "../components/ui";
import { can, useUser } from "../App";

export default function ApplicationDetail({ id }: { id: number }) {
  const { user } = useUser();
  const { data: app, error, loading, reload } = useApi<any>(`/api/applications/${id}`, {
    pollWhile: (d) => d.runs.some((r: any) => r.status === "queued" || r.status === "running"),
  });
  const [versionOpen, setVersionOpen] = useState(false);
  const [runOpen, setRunOpen] = useState(false);
  const [conn, setConn] = useState<any>(null);
  const [connBusy, setConnBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  if (loading) return <Loading />;
  if (error || !app) return <ErrorBox error={error} />;

  async function testConnection() {
    setConnBusy(true);
    try { setConn(await api(`/api/applications/${id}/test-connection`, { body: {} })); }
    catch (e: any) { setConn({ ok: false, error: e.message }); }
    finally { setConnBusy(false); }
  }

  async function setBaseline(runId: number) {
    try { await api(`/api/applications/${id}/baseline`, { body: { run_id: runId } }); setMsg(`Run #${runId} is now the baseline.`); reload(); }
    catch (e: any) { setMsg(e.message); }
  }

  const writable = can(user, "write");
  return (
    <>
      <PageHeader title={app.name} subtitle={app.description || undefined}
        crumbs={[{ label: "Applications", href: "#/apps" }, { label: app.name }]}
        actions={writable && <>
          <Button onClick={testConnection} disabled={connBusy}>{connBusy ? "Testing…" : "Test connection"}</Button>
          <Button onClick={() => setVersionOpen(true)}>New version</Button>
          <Button kind="primary" onClick={() => setRunOpen(true)} disabled={app.versions.length === 0}>Run tests</Button>
        </>} />
      {msg && <div className="mb-4 rounded-lg bg-indigo-50 px-4 py-2 text-sm text-indigo-800">{msg}</div>}

      {conn && (
        <Card className="mb-6" title={conn.ok ? "Connection OK" : "Connection failed"} actions={<Button kind="ghost" onClick={() => setConn(null)}>Dismiss</Button>}>
          {conn.ok ? (
            <div className="grid gap-4 text-sm md:grid-cols-2">
              <div><div className="text-xs text-slate-500">Output</div><p className="mt-1">{conn.output}</p></div>
              <div className="space-y-1 text-xs text-slate-600">
                <div>Latency: <b>{ms(conn.latency_ms)}</b> · model <Code>{conn.model || "—"}</Code> · prompt <Code>{conn.prompt_version || "—"}</Code></div>
                <div>Tokens: {conn.input_tokens ?? "—"} in / {conn.output_tokens ?? "—"} out · events: {conn.event_count}</div>
                {conn.unavailable_fields.length > 0 && <div className="text-amber-700">Not reported by the app (recorded as unavailable): {conn.unavailable_fields.join(", ")}</div>}
              </div>
            </div>
          ) : <p className="text-sm text-red-700">{conn.error}</p>}
        </Card>
      )}

      <div className="mb-6 grid gap-4 md:grid-cols-4">
        <Info label="Endpoint" value={<span className="break-all font-mono text-xs">{app.endpoint_url}</span>} />
        <Info label="Environment" value={app.environment} />
        <Info label="Auth secret ref" value={app.auth_secret_ref ? <Code>{app.auth_secret_ref}</Code> : "none"} />
        <Info label="Baseline" value={app.baseline_run_id ? <a className="text-indigo-700 hover:underline" href={`#/runs/${app.baseline_run_id}`}>run #{app.baseline_run_id}</a> : "not set"} />
      </div>

      <Card title="Runs" className="mb-6" pad={false}>
        {app.runs.length === 0 ? <p className="p-5 text-sm text-slate-500">No runs yet. Create a version, then click <b>Run tests</b>.</p> : (
          <Table head={["Run", "Version", "Dataset", "Status", "Pass rate", "Critical", "p95", "", ""]}>
            {app.runs.map((r: any) => {
              const isBase = r.id === app.baseline_run_id;
              return (
                <tr key={r.id} className="hover:bg-slate-50">
                  <Td><a className="font-medium text-indigo-700 hover:underline" href={`#/runs/${r.id}`}>#{r.id}</a>{isBase && <span className="ml-2 rounded bg-indigo-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">BASELINE</span>}
                    <div className="text-xs text-slate-400">{ago(r.created_at)} · {r.created_by}</div></Td>
                  <Td className="font-medium">{r.version_label}</Td>
                  <Td className="text-xs">{r.dataset_name} v{r.dataset_version}{r.case_keys && <div className="text-slate-400">{r.case_keys.length} selected case(s)</div>}</Td>
                  <Td><StatusPill status={r.status} />{r.status === "running" && <div className="mt-1 text-xs text-slate-400">{r.progress_done}/{r.progress_total}</div>}</Td>
                  <Td className="tabular">{pct(r.totals?.pass_rate)}</Td>
                  <Td className="tabular">{r.totals ? (r.totals.critical_failures.length > 0 ? <span className="font-semibold text-red-600">{r.totals.critical_failures.length}</span> : "0") : "—"}</Td>
                  <Td className="tabular">{ms(r.totals?.latency_p95_ms)}</Td>
                  <Td>{r.status === "completed" && app.baseline_run_id && !isBase && <a className="text-xs text-indigo-700 hover:underline" href={`#/compare?app=${id}&baseline=${app.baseline_run_id}&candidate=${r.id}`}>Compare & gate →</a>}</Td>
                  <Td>{writable && r.status === "completed" && !isBase && <button className="text-xs text-slate-500 hover:text-indigo-700" onClick={() => setBaseline(r.id)}>Set as baseline</button>}</Td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>

      <Card title="Versions" pad={false}>
        {app.versions.length === 0 ? <p className="p-5 text-sm text-slate-500">No versions yet. A version pins the prompt, model, retrieval, tool schema and build being tested.</p> : (
          <Table head={["Label", "Prompt", "Model", "Commit", "Config hash", "Created"]}>
            {app.versions.map((v: any) => (
              <tr key={v.id}>
                <Td className="font-medium">{v.version_label}{v.notes && <div className="text-xs font-normal text-slate-400">{v.notes}</div>}</Td>
                <Td mono>{v.prompt_ref || "—"}</Td><Td mono>{v.model_ref || "—"}</Td><Td mono>{v.code_commit || "—"}</Td>
                <Td mono>{v.config_hash}</Td><Td className="text-xs text-slate-500">{ago(v.created_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <VersionModal open={versionOpen} appId={id} onClose={() => setVersionOpen(false)} onSaved={() => { setVersionOpen(false); reload(); }} />
      <RunModal open={runOpen} app={app} onClose={() => setRunOpen(false)} />
    </>
  );
}

function Info({ label, value }: { label: string; value: ReactNode }) {
  return <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"><div className="text-xs text-slate-500">{label}</div><div className="mt-1 text-sm font-medium">{value}</div></div>;
}

function VersionModal({ open, appId, onClose, onSaved }: { open: boolean; appId: number; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ version_label: "", prompt_ref: "", model_ref: "", retrieval_ref: "", tool_schema_ref: "", code_commit: "", notes: "", config_json: "{}" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setError(null);
    let config: any;
    try { config = JSON.parse(f.config_json || "{}"); } catch { setError("Config JSON is not valid JSON."); return; }
    const body: any = { ...f, config_json: config };
    for (const k of ["prompt_ref", "model_ref", "retrieval_ref", "tool_schema_ref", "code_commit"]) if (!body[k]) body[k] = null;
    try { await api(`/api/applications/${appId}/versions`, { body }); onSaved(); } catch (e: any) { setError(e.message); }
  }
  return (
    <Modal open={open} onClose={onClose} title="New version (immutable)">
      <div className="space-y-3">
        <Field label="Version label" hint="For the demo app use v1, v2 or v3 — the label is sent to the app as metadata.version."><Input value={f.version_label} onChange={set("version_label")} placeholder="v2" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Prompt ref"><Input value={f.prompt_ref} onChange={set("prompt_ref")} placeholder="support-v5" /></Field>
          <Field label="Model ref"><Input value={f.model_ref} onChange={set("model_ref")} placeholder="provider/model" /></Field>
          <Field label="Retrieval ref"><Input value={f.retrieval_ref} onChange={set("retrieval_ref")} /></Field>
          <Field label="Tool schema ref"><Input value={f.tool_schema_ref} onChange={set("tool_schema_ref")} /></Field>
        </div>
        <Field label="Code commit"><Input value={f.code_commit} onChange={set("code_commit")} /></Field>
        <Field label="Config JSON" hint='Optional. Add {"pricing": {"input_per_1m": 0.15, "output_per_1m": 0.6}} for this model’s token prices.'>
          <TextArea rows={3} value={f.config_json} onChange={set("config_json")} /></Field>
        <Field label="Notes"><Input value={f.notes} onChange={set("notes")} /></Field>
        <ErrorBox error={error} />
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={save} disabled={!f.version_label}>Create version</Button></div>
      </div>
    </Modal>
  );
}

function RunModal({ open, app, onClose }: { open: boolean; app: any; onClose: () => void }) {
  const { data: datasets } = useApi<any[]>(open ? "/api/datasets" : null);
  const { data: evals } = useApi<any>(open ? "/api/evaluators" : null);
  const [versionId, setVersionId] = useState<string>("");
  const [dvId, setDvId] = useState<string>("");
  const [repeats, setRepeats] = useState("1");
  const [judge, setJudge] = useState(false);
  const [caseKeys, setCaseKeys] = useState("");
  const [error, setError] = useState<string | null>(null);
  const allVersions = (datasets || []).flatMap((d: any) => d.versions.map((v: any) => ({ ...v, dataset_name: d.name })));

  async function start() {
    setError(null);
    try {
      const r = await api("/api/runs", { body: {
        app_version_id: Number(versionId || app.versions[0]?.id), dataset_version_id: Number(dvId || allVersions[allVersions.length - 1]?.id),
        repeats: Number(repeats) || 1, judge_enabled: judge,
        case_keys: caseKeys.trim() ? caseKeys.split(",").map((s) => s.trim()).filter(Boolean) : null } });
      navigate(`/runs/${r.id}`);
    } catch (e: any) { setError(e.message); }
  }

  return (
    <Modal open={open} onClose={onClose} title="Run tests">
      <div className="space-y-3">
        <Field label="Candidate version">
          <Select value={versionId || app.versions[0]?.id || ""} onChange={(e) => setVersionId(e.target.value)}>
            {app.versions.map((v: any) => <option key={v.id} value={v.id}>{v.version_label} {v.prompt_ref ? `(${v.prompt_ref})` : ""}</option>)}
          </Select>
        </Field>
        <Field label="Dataset version (pinned)">
          <Select value={dvId || allVersions[allVersions.length - 1]?.id || ""} onChange={(e) => setDvId(e.target.value)}>
            {allVersions.map((v: any) => <option key={v.id} value={v.id}>{v.dataset_name} v{v.version} · {v.case_count} cases</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Repeats per case" hint="Use 3+ to measure stability (flaky cases)."><Input type="number" min={1} max={10} value={repeats} onChange={(e) => setRepeats(e.target.value)} /></Field>
          <Field label="LLM judge" hint={evals?.judge_configured ? `Uses ${evals.judge_model}` : "Not configured (set JUDGE_API_KEY). Judge checks will be recorded as unavailable."}>
            <label className="mt-1.5 flex items-center gap-2 text-sm"><input type="checkbox" checked={judge} disabled={!evals?.judge_configured} onChange={(e) => setJudge(e.target.checked)} /> Enable judge checks</label>
          </Field>
        </div>
        <Field label="Only these case keys (optional)" hint="Comma-separated. Leave empty to run the whole dataset."><Input value={caseKeys} onChange={(e) => setCaseKeys(e.target.value)} /></Field>
        <ErrorBox error={error} />
        {allVersions.length === 0 && <p className="text-sm text-amber-700">Import a dataset first (Datasets → Import).</p>}
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={start} disabled={allVersions.length === 0}>Start run</Button></div>
      </div>
    </Modal>
  );
}

