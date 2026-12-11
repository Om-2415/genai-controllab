import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/useApi";
import { ago } from "../lib/format";
import { Button, Card, DecisionBadge, ErrorBox, Field, Input, Loading, PageHeader, Table, Td, TextArea } from "../components/ui";
import { can, useUser } from "../App";

export default function Policies() {
  const { user } = useUser();
  const { data: policies, error, loading, reload } = useApi<any[]>("/api/policies");
  const { data: meta } = useApi<any>("/api/policy-meta");
  const [selected, setSelected] = useState<number | null>(null);
  const current = useMemo(() => (policies || []).find((p) => p.id === selected) || (policies || [])[0], [policies, selected]);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [text, setText] = useState("");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [validation, setValidation] = useState<string | null>(null);

  useEffect(() => {
    if (current && !editing) { setName(current.name); setDescription(current.description); setText(JSON.stringify(current.doc, null, 2)); }
  }, [current, editing]);

  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;

  async function validate() {
    try {
      const r = await api("/api/policies/validate", { body: JSON.parse(text) });
      setValidation(r.valid ? "Valid policy." : r.error);
    } catch (e: any) { setValidation(`Not valid JSON: ${e.message}`); }
  }

  async function save() {
    setSaveError(null);
    try {
      const p = await api("/api/policies", { body: { name, description, doc: JSON.parse(text) } });
      setEditing(false);
      await reload();
      setSelected(p.id);
    } catch (e: any) { setSaveError(e.message); }
  }

  return (
    <>
      <PageHeader title="Release policies" subtitle="Rules that turn test evidence into PASS / REVIEW / BLOCK. Policies are versioned; editing creates a new version."
        actions={can(user, "policy") && !editing && <Button kind="primary" onClick={() => setEditing(true)}>Edit as new version</Button>} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Versions" pad={false}>
          <ul className="divide-y divide-slate-100">
            {(policies || []).map((p) => (
              <li key={p.id}><button onClick={() => { setSelected(p.id); setEditing(false); }}
                className={"w-full px-5 py-3 text-left hover:bg-slate-50 " + (current?.id === p.id ? "bg-indigo-50" : "")}>
                <div className="text-sm font-medium">{p.name} <span className="text-slate-400">v{p.version}</span></div>
                <div className="text-xs text-slate-500">{p.created_by} · {ago(p.created_at)}</div>
              </button></li>
            ))}
          </ul>
        </Card>
        <div className="space-y-6 lg:col-span-2">
          {current && !editing && (
            <Card title={`${current.name} v${current.version}`}>
              {current.description && <p className="mb-4 text-sm text-slate-600">{current.description}</p>}
              <div className="mb-4 flex flex-wrap gap-4 text-xs text-slate-600">
                <span>Human approval on PASS: <b>{current.doc.require_approval_on_pass ? "required" : "not required"}</b></span>
                <span>Reviewer must differ from gater: <b>{current.doc.separate_reviewer ? "yes" : "no"}</b></span>
              </div>
              <Table head={["Rule", "Type", "Condition", "Action"]} dense>
                {current.doc.rules.map((r: any) => (
                  <tr key={r.id}>
                    <Td><span className="font-mono text-xs font-medium">{r.id}</span>{r.optional && <span className="ml-1 text-[10px] text-slate-400">optional</span>}<div className="text-xs text-slate-500">{r.description}</div></Td>
                    <Td mono>{r.type}</Td>
                    <Td className="text-xs text-slate-600">{condition(r)}</Td>
                    <Td><DecisionBadge decision={r.action} /></Td>
                  </tr>
                ))}
              </Table>
              <p className="mt-4 text-xs text-slate-500">Missing evidence for a non-optional rule yields <b>REVIEW</b> — the gate never passes silently.</p>
            </Card>
          )}
          {editing && (
            <Card title="New policy version">
              <div className="mb-3 grid gap-3 md:grid-cols-2">
                <Field label="Name" hint="Same name → new version. New name → new policy."><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <Field label="Description"><Input value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
              </div>
              <TextArea rows={22} value={text} onChange={(e) => { setText(e.target.value); setValidation(null); }} />
              {validation && <p className={"mt-2 text-sm " + (validation === "Valid policy." ? "text-emerald-700" : "text-red-700")}>{validation}</p>}
              <ErrorBox error={saveError} />
              <div className="mt-3 flex flex-wrap gap-2">
                <Button onClick={validate}>Validate</Button>
                <Button onClick={() => setText(JSON.stringify(meta?.default, null, 2))}>Load default template</Button>
                <span className="flex-1" />
                <Button onClick={() => setEditing(false)}>Cancel</Button>
                <Button kind="primary" onClick={save}>Save version</Button>
              </div>
            </Card>
          )}
          {meta && (
            <Card title="Rule types">
              <dl className="grid gap-2 text-xs md:grid-cols-2">
                {Object.entries(meta.rule_types).map(([k, v]: any) => <div key={k}><dt className="font-mono font-medium">{k}</dt><dd className="text-slate-500">{v}</dd></div>)}
              </dl>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function condition(r: any) {
  const parts: string[] = [];
  if (r.min !== undefined && r.min !== null) parts.push(`min ${r.min}`);
  if (r.max !== undefined && r.max !== null) parts.push(`max ${r.max}`);
  if (r.max_pct !== undefined && r.max_pct !== null) parts.push(`max +${r.max_pct}%`);
  if (r.max_ms !== undefined && r.max_ms !== null) parts.push(`max ${r.max_ms} ms`);
  if (r.evaluator) parts.push(`evaluator ${r.evaluator}`);
  if (r.severities?.length) parts.push(`severity ${r.severities.join("/")}`);
  if (r.tags?.length) parts.push(`tags ${r.tags.join(", ")}`);
  return parts.join(" · ") || "—";
}

