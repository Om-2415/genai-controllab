import { useMemo, useState } from "react";
import { downloadUrl } from "../lib/api";
import { useApi } from "../lib/useApi";
import { Card, ErrorBox, Input, LinkButton, Loading, PageHeader, Select, Severity, Table, Tag, Td } from "../components/ui";

export default function DatasetVersionView({ id }: { id: number }) {
  const { data: dv, error, loading } = useApi<any>(`/api/dataset-versions/${id}`);
  const [q, setQ] = useState("");
  const [sev, setSev] = useState("");
  const cases = useMemo(() => (dv?.cases || []).filter((c: any) =>
    (!sev || c.severity === sev) &&
    (!q || JSON.stringify([c.case_key, c.input, c.tags]).toLowerCase().includes(q.toLowerCase()))), [dv, q, sev]);
  if (loading) return <Loading />;
  if (error || !dv) return <ErrorBox error={error} />;
  const sevCounts = dv.cases.reduce((m: any, c: any) => ({ ...m, [c.severity]: (m[c.severity] || 0) + 1 }), {});
  return (
    <>
      <PageHeader title={`${dv.dataset_name} · v${dv.version}`} subtitle={`${dv.case_count} cases · content hash ${dv.content_hash.slice(0, 16)} · immutable`}
        crumbs={[{ label: "Datasets", href: "#/datasets" }, { label: dv.dataset_name, href: `#/datasets/${dv.dataset_id}` }, { label: `v${dv.version}` }]}
        actions={<>
          <LinkButton href={downloadUrl(`/api/dataset-versions/${id}/export?format=json`)} target="_blank">Export JSON</LinkButton>
          <LinkButton href={downloadUrl(`/api/dataset-versions/${id}/export?format=csv`)}>Export CSV</LinkButton>
        </>} />
      <div className="mb-4 flex flex-wrap gap-2 text-xs">
        {["critical", "high", "medium", "low"].map((s) => sevCounts[s] ? <span key={s} className="flex items-center gap-1"><Severity s={s} /> {sevCounts[s]}</span> : null)}
      </div>
      <Card pad={false} title={<div className="flex gap-2"><Input placeholder="Search cases…" value={q} onChange={(e) => setQ(e.target.value)} className="w-64" />
        <Select value={sev} onChange={(e) => setSev(e.target.value)} className="w-36"><option value="">All severities</option>{["critical", "high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}</Select></div>}>
        <Table head={["Case", "Input", "Severity", "Tags", "Checks"]}>
          {cases.map((c: any) => (
            <tr key={c.id}>
              <Td mono>{c.case_key}{!c.enabled && <div className="text-slate-400">disabled</div>}</Td>
              <Td className="max-w-md">{c.input.question || JSON.stringify(c.input)}{c.input.format && <span className="ml-1 text-xs text-slate-400">(format: {c.input.format})</span>}</Td>
              <Td><Severity s={c.severity} /></Td>
              <Td><div className="flex flex-wrap gap-1">{c.tags.map((t: string) => <Tag key={t} t={t} />)}</div></Td>
              <Td><div className="flex flex-wrap gap-1">{c.checks.map((k: any, i: number) => <span key={i} className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px]" title={JSON.stringify(k)}>{k.type}</span>)}</div></Td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}
