import { useState } from "react";
import { useApi } from "../lib/useApi";
import { ago } from "../lib/format";
import { Button, Card, ErrorBox, Loading, PageHeader, Table, Td } from "../components/ui";
import { ImportModal } from "./Datasets";
import { can, useUser } from "../App";

export default function DatasetDetail({ id }: { id: number }) {
  const { user } = useUser();
  const { data: ds, error, loading } = useApi<any>(`/api/datasets/${id}`);
  const [open, setOpen] = useState(false);
  if (loading) return <Loading />;
  if (error || !ds) return <ErrorBox error={error} />;
  return (
    <>
      <PageHeader title={ds.name} subtitle={ds.description} crumbs={[{ label: "Datasets", href: "#/datasets" }, { label: ds.name }]}
        actions={can(user, "write") && <Button kind="primary" onClick={() => setOpen(true)}>Import new version</Button>} />
      <Card title="Versions" pad={false}>
        <Table head={["Version", "Cases", "Content hash", "Notes", "Created"]}>
          {[...ds.versions].reverse().map((v: any) => (
            <tr key={v.id} className="hover:bg-slate-50">
              <Td><a className="font-medium text-indigo-700 hover:underline" href={`#/dataset-versions/${v.id}`}>v{v.version}</a></Td>
              <Td className="tabular">{v.case_count}</Td>
              <Td mono>{v.content_hash.slice(0, 16)}</Td>
              <Td className="text-slate-600">{v.notes}</Td>
              <Td className="text-xs text-slate-500">{ago(v.created_at)} · {v.created_by}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      <ImportModal open={open} onClose={() => setOpen(false)} datasets={[ds]} datasetId={ds.id} />
    </>
  );
}
