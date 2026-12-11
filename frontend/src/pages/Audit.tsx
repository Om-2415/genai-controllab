import { useState } from "react";
import { useApi } from "../lib/useApi";
import { when } from "../lib/format";
import { Card, ErrorBox, Loading, PageHeader, Select, Table, Td } from "../components/ui";

const LINKS: Record<string, string> = { run: "runs", release_bundle: "releases", application: "apps", dataset: "datasets", dataset_version: "dataset-versions" };

export default function Audit() {
  const [type, setType] = useState("");
  const { data, error, loading } = useApi<any[]>(`/api/audit?limit=300${type ? `&entity_type=${type}` : ""}`);
  return (
    <>
      <PageHeader title="Audit log" subtitle="Append-only record of who did what: registrations, dataset versions, runs, gates, approvals and overrides." />
      <Card pad={false} title={<Select value={type} onChange={(e) => setType(e.target.value)} className="w-56">
        <option value="">All entities</option>{["application", "app_version", "dataset", "dataset_version", "run", "release_bundle", "policy", "user"].map((t) => <option key={t}>{t}</option>)}
      </Select>}>
        <ErrorBox error={error} />
        {loading ? <Loading /> : (
          <Table head={["When", "Actor", "Action", "Entity", "Details"]} dense>
            {(data || []).map((a) => (
              <tr key={a.id}>
                <Td className="whitespace-nowrap text-xs text-slate-500">{when(a.timestamp)}</Td>
                <Td className="font-medium">{a.actor}</Td>
                <Td mono>{a.action}</Td>
                <Td className="text-xs">{LINKS[a.entity_type] ? <a className="text-indigo-700 hover:underline" href={`#/${LINKS[a.entity_type]}/${a.entity_id}`}>{a.entity_type} #{a.entity_id}</a> : `${a.entity_type} #${a.entity_id ?? ""}`}</Td>
                <Td className="max-w-lg truncate font-mono text-[11px] text-slate-500" >{JSON.stringify(a.details)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}
