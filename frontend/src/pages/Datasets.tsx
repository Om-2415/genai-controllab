import { useState, type ChangeEvent } from "react";
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ago } from "../lib/format";
import { Button, Card, Empty, ErrorBox, Field, Input, Loading, Modal, PageHeader, Select, Table, Td, TextArea } from "../components/ui";
import { can, useUser } from "../App";

export default function Datasets() {
  const { user } = useUser();
  const { data, error, loading } = useApi<any[]>("/api/datasets");
  const [open, setOpen] = useState(false);
  return (
    <>
      <PageHeader title="Datasets" subtitle="Versioned test suites. Every change creates a new immutable version that runs can pin."
        actions={can(user, "write") && <Button kind="primary" onClick={() => setOpen(true)}>Import dataset</Button>} />
      <ErrorBox error={error} />
      {loading ? <Loading /> : data && data.length === 0 ? (
        <Empty title="No datasets yet">Import <code>datasets/support_bot_suite.json</code> from the repository to get the 32-case demo suite.</Empty>
      ) : data && (
        <Card pad={false}>
          <Table head={["Dataset", "Latest version", "Cases", "Content hash", "Updated"]}>
            {data.map((d) => {
              const latest = d.versions[d.versions.length - 1];
              return (
                <tr key={d.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/datasets/${d.id}`)}>
                  <Td><div className="font-medium text-indigo-700">{d.name}</div><div className="text-xs text-slate-400">{d.description}</div></Td>
                  <Td>v{latest?.version}</Td>
                  <Td className="tabular">{latest?.case_count}</Td>
                  <Td mono>{latest?.content_hash.slice(0, 12)}</Td>
                  <Td className="text-xs text-slate-500">{ago(latest?.created_at)}</Td>
                </tr>
              );
            })}
          </Table>
        </Card>
      )}
      <ImportModal open={open} onClose={() => setOpen(false)} datasets={data || []} />
    </>
  );
}

export function ImportModal({ open, onClose, datasets, datasetId }: { open: boolean; onClose: () => void; datasets: any[]; datasetId?: number }) {
  const [format, setFormat] = useState<"json" | "csv">("json");
  const [content, setContent] = useState("");
  const [name, setName] = useState("");
  const [target, setTarget] = useState<string>(datasetId ? String(datasetId) : "new");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setFormat(file.name.toLowerCase().endsWith(".csv") ? "csv" : "json");
    file.text().then(setContent);
  }

  async function submit() {
    setError(null);
    setBusy(true);
    try {
      const body: any = { format, content, notes };
      if (target === "new") body.name = name || undefined;
      else body.dataset_id = Number(target);
      const r = await api("/api/datasets/import", { body });
      navigate(`/dataset-versions/${r.version.id}`);
      onClose();
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  }

  return (
    <Modal open={open} onClose={onClose} title="Import test cases" wide>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Target">
            <Select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="new">New dataset</option>
              {datasets.map((d) => <option key={d.id} value={d.id}>New version of “{d.name}”</option>)}
            </Select>
          </Field>
          {target === "new" ? (
            <Field label="Dataset name" hint="Optional for JSON files that include a name."><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          ) : <Field label="Version notes"><Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What changed?" /></Field>}
        </div>
        <Field label="File (JSON or CSV)"><input type="file" accept=".json,.csv" onChange={onFile} className="text-sm" /></Field>
        <Field label={`Or paste ${format.toUpperCase()}`} hint={format === "csv" ? "Columns: case_key, question | input_json, expected_output, context, tags (a;b), severity, checks (JSON array), enabled" : '{"name": "...", "cases": [{"case_key": "...", "input": {"question": "..."}, "severity": "high", "tags": [], "checks": [{"type": "contains", "values": ["30 days"]}]}]}'}>
          <div className="mb-2 flex gap-3 text-xs">
            {(["json", "csv"] as const).map((f) => <label key={f} className="flex items-center gap-1"><input type="radio" checked={format === f} onChange={() => setFormat(f)} />{f.toUpperCase()}</label>)}
          </div>
          <TextArea rows={10} value={content} onChange={(e) => setContent(e.target.value)} />
        </Field>
        <ErrorBox error={error} />
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={submit} disabled={!content || busy}>{busy ? "Importing…" : "Import"}</Button></div>
      </div>
    </Modal>
  );
}
