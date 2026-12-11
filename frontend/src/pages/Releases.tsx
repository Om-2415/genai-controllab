import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ago } from "../lib/format";
import { Card, DecisionBadge, Empty, ErrorBox, Loading, PageHeader, StatusPill, Table, Td } from "../components/ui";

export default function Releases() {
  const { data, error, loading } = useApi<any[]>("/api/releases");
  return (
    <>
      <PageHeader title="Releases" subtitle="Every gated candidate, its policy decision and the review trail." />
      <ErrorBox error={error} />
      {loading ? <Loading /> : data && data.length === 0 ? (
        <Empty title="No releases gated yet">Open <a className="text-indigo-600" href="#/compare">Compare & gate</a>, pick a baseline and a candidate run, then gate it.</Empty>
      ) : data && (
        <Card pad={false}>
          <Table head={["Release", "Candidate", "Baseline", "Policy", "Gate", "Status", "Final", "Reasons", ""]}>
            {data.map((b) => (
              <tr key={b.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/releases/${b.id}`)}>
                <Td><span className="font-medium text-indigo-700">#{b.id}</span><div className="text-xs text-slate-400">{b.application_name}</div></Td>
                <Td className="font-medium">{b.candidate_version}<div className="text-xs font-normal text-slate-400">run #{b.candidate_run_id}</div></Td>
                <Td>{b.baseline_version || <span className="text-slate-400">none</span>}</Td>
                <Td className="text-xs">{b.policy_name} v{b.policy_version}</Td>
                <Td><DecisionBadge decision={b.computed_decision} /></Td>
                <Td><StatusPill status={b.status} /></Td>
                <Td><DecisionBadge decision={b.final_decision} /></Td>
                <Td className="max-w-xs text-xs text-slate-500">{b.reason_codes.slice(0, 3).join(", ")}{b.reason_codes.length > 3 && ` +${b.reason_codes.length - 3}`}</Td>
                <Td className="text-xs text-slate-400">{ago(b.created_at)}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </>
  );
}
