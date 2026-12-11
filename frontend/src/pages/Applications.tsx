import { useState } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ago, pct } from "../lib/format";
import { Button, Card, Empty, ErrorBox, Field, Input, Loading, Modal, PageHeader, StatusPill, Table, Td } from "../components/ui";
import { can, useUser } from "../App";

export default function Applications() {
  const { user } = useUser();
  const { data, error, loading } = useApi<any[]>("/api/applications");
  const [open, setOpen] = useState(false);

  return (
    <>
      <PageHeader title="Applications" subtitle="GenAI applications under test. ControlLab calls each one through its HTTP contract."
        actions={can(user, "write") && <Button kind="primary" onClick={() => setOpen(true)}>Register application</Button>} />
      <ErrorBox error={error} />
      {loading ? <Loading /> : data && data.length === 0 ? (
        <Empty title="No applications yet">Register your app's endpoint to start testing. The demo support bot runs at <code>http://demo-app:9000/invoke</code> in Docker.</Empty>
      ) : data && (
        <Card pad={false}>
          <Table head={["Application", "Environment", "Versions", "Last run", "Baseline"]}>
            {data.map((a) => (
              <tr key={a.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/apps/${a.id}`)}>
                <Td><div className="font-medium text-indigo-700">{a.name}</div><div className="font-mono text-xs text-slate-400">{a.endpoint_url}</div></Td>
                <Td>{a.environment}</Td>
                <Td className="tabular">{a.version_count}</Td>
                <Td>{a.last_run ? <span className="flex items-center gap-2"><StatusPill status={a.last_run.status} /><span className="text-xs text-slate-500">{a.last_run.version_label} · {pct(a.last_run.totals?.pass_rate)} · {ago(a.last_run.created_at)}</span></span> : <span className="text-slate-400">never</span>}</Td>
                <Td>{a.baseline_run_id ? <a className="text-indigo-700 hover:underline" href={`#/runs/${a.baseline_run_id}`} onClick={(e) => e.stopPropagation()}>run #{a.baseline_run_id}</a> : <span className="text-slate-400">not set</span>}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      <RegisterModal open={open} onClose={() => setOpen(false)} />
    </>
  );
}

function RegisterModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ name: "", description: "", endpoint_url: "http://demo-app:9000/invoke", environment: "staging",
    auth_secret_ref: "", timeout_s: "30", redaction_allow_list: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });

  async function save() {
    setError(null);
    try {
      const a = await api("/api/applications", { body: {
        ...f, timeout_s: Number(f.timeout_s) || 30, auth_secret_ref: f.auth_secret_ref || null,
        redaction_allow_list: f.redaction_allow_list.split(",").map((s) => s.trim()).filter(Boolean) } });
      navigate(`/apps/${a.id}`);
    } catch (e: any) { setError(e.message); }
  }

  return (
    <Modal open={open} onClose={onClose} title="Register application">
      <div className="space-y-3">
        <Field label="Name"><Input value={f.name} onChange={set("name")} placeholder="ShopEase Support Bot" /></Field>
        <Field label="Description"><Input value={f.description} onChange={set("description")} /></Field>
        <Field label="Endpoint URL" hint="POST {input, metadata} → {output, metadata, trace_id, events}. See docs/API.md."><Input value={f.endpoint_url} onChange={set("endpoint_url")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Environment"><Input value={f.environment} onChange={set("environment")} /></Field>
          <Field label="Timeout (seconds)"><Input type="number" value={f.timeout_s} onChange={set("timeout_s")} /></Field>
        </div>
        <Field label="Auth secret reference (optional)" hint="Name of an environment variable on the worker, e.g. SUPPORT_BOT_TOKEN. Never paste the secret itself.">
          <Input value={f.auth_secret_ref} onChange={set("auth_secret_ref")} placeholder="SUPPORT_BOT_TOKEN" /></Field>
        <Field label="Redaction allow-list" hint="Comma-separated values that may stay unredacted in stored outputs (e.g. your public support e-mail).">
          <Input value={f.redaction_allow_list} onChange={set("redaction_allow_list")} placeholder="support@example.com" /></Field>
        <ErrorBox error={error} />
        <div className="flex justify-end gap-2 pt-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={save} disabled={!f.name || !f.endpoint_url}>Register</Button></div>
      </div>
    </Modal>
  );
}
