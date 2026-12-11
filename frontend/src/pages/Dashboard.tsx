import { useApi } from "../lib/useApi";
import { ago, pct } from "../lib/format";
import { Card, DecisionBadge, ErrorBox, Loading, PageHeader, StatusPill, Table, Td } from "../components/ui";
import { useUser } from "../App";

const STEPS = [
  { n: 1, title: "Connect", text: "Register your GenAI app's HTTP endpoint and test the connection.", href: "#/apps" },
  { n: 2, title: "Test", text: "Import a versioned dataset and run it against a candidate version.", href: "#/datasets" },
  { n: 3, title: "Inspect", text: "Open failed cases: input, output, evaluator explanations, trace.", href: "#/apps" },
  { n: 4, title: "Decide", text: "Gate the candidate against the baseline and a release policy.", href: "#/releases" },
];

export default function Dashboard() {
  const { user } = useUser();
  const { data, error, loading } = useApi<any>("/api/overview");
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const c = data.counts;
  return (
    <>
      <PageHeader title={`Welcome, ${user?.username}`} subtitle="Every meaningful change to a GenAI application is a candidate release." />

      <div className="mb-8 grid gap-3 md:grid-cols-4">
        {STEPS.map((s) => (
          <a key={s.n} href={s.href} className="group rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-indigo-300">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-600 text-xs font-semibold text-white">{s.n}</span>
              <span className="font-semibold group-hover:text-indigo-700">{s.title}</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">{s.text}</p>
          </a>
        ))}
      </div>

      <div className="mb-8 grid grid-cols-2 gap-3 md:grid-cols-5">
        {[["Applications", c.applications, "#/apps"], ["Datasets", c.datasets, "#/datasets"], ["Runs", c.runs, "#/apps"], ["Releases gated", c.releases, "#/releases"], ["Awaiting review", data.pending_reviews, "#/releases"]].map(([l, v, h]) => (
          <a key={l as string} href={h as string} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <div className="text-xs text-slate-500">{l}</div>
            <div className={"mt-1 text-2xl font-semibold " + (l === "Awaiting review" && (v as number) > 0 ? "text-amber-600" : "")}>{v as number}</div>
          </a>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Recent release decisions" pad={false}>
          {data.recent_releases.length === 0 ? <p className="p-5 text-sm text-slate-500">No releases gated yet.</p> : (
            <Table head={["Release", "Decision", "Status", ""]}>
              {data.recent_releases.map((b: any) => (
                <tr key={b.id} className="hover:bg-slate-50">
                  <Td><a className="font-medium text-indigo-700 hover:underline" href={`#/releases/${b.id}`}>{b.application_name} · {b.candidate_version}</a>
                    <div className="text-xs text-slate-400">vs {b.baseline_version || "no baseline"}</div></Td>
                  <Td><DecisionBadge decision={b.final_decision} /></Td>
                  <Td><StatusPill status={b.status} /></Td>
                  <Td className="text-xs text-slate-400">{ago(b.created_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <Card title="Recent runs" pad={false}>
          {data.recent_runs.length === 0 ? <p className="p-5 text-sm text-slate-500">No runs yet.</p> : (
            <Table head={["Run", "Status", "Pass rate", ""]}>
              {data.recent_runs.map((r: any) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <Td><a className="font-medium text-indigo-700 hover:underline" href={`#/runs/${r.id}`}>#{r.id} {r.application_name} · {r.version_label}</a>
                    <div className="text-xs text-slate-400">{r.dataset_name} v{r.dataset_version}</div></Td>
                  <Td><StatusPill status={r.status} /></Td>
                  <Td className="tabular">{r.totals ? <>{pct(r.totals.pass_rate)} {r.totals.critical_failures?.length > 0 && <span className="ml-1 text-xs font-semibold text-red-600">{r.totals.critical_failures.length} critical</span>}</> : "—"}</Td>
                  <Td className="text-xs text-slate-400">{ago(r.created_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}
