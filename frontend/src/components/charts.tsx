// Small, dependency-free SVG charts.
import { cx } from "./ui";

/** Horizontal stacked bar per row: passed / failed / unknown counts. */
export function PassFailBars({ rows }: { rows: { label: string; passed: number; failed: number; unknown?: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.passed + r.failed + (r.unknown || 0)));
  return (
    <div className="space-y-2">
      {rows.map((r) => {
        const total = r.passed + r.failed + (r.unknown || 0);
        return (
          <div key={r.label} className="grid grid-cols-[9rem_1fr_4.5rem] items-center gap-3 text-xs">
            <div className="truncate font-medium text-slate-600" title={r.label}>{r.label}</div>
            <div className="flex h-3 overflow-hidden rounded-full bg-slate-100" style={{ width: `${(total / max) * 100}%`, minWidth: "8px" }}>
              <div className="bg-emerald-500" style={{ width: `${(r.passed / Math.max(total, 1)) * 100}%` }} />
              <div className="bg-red-500" style={{ width: `${(r.failed / Math.max(total, 1)) * 100}%` }} />
              <div className="bg-slate-300" style={{ width: `${((r.unknown || 0) / Math.max(total, 1)) * 100}%` }} />
            </div>
            <div className="tabular text-right text-slate-500">
              {r.failed > 0 ? <span className="font-semibold text-red-600">{r.failed} fail</span> : <span>{r.passed}/{total}</span>}
            </div>
          </div>
        );
      })}
      <div className="flex gap-4 pt-1 text-[11px] text-slate-500">
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-500" />passed</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-red-500" />failed</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-slate-300" />no verdict</span>
      </div>
    </div>
  );
}

/** Paired bars: baseline vs candidate for one metric. */
export function PairBar({ baseline, candidate, better, format }: { baseline: number | null; candidate: number | null; better: "higher" | "lower"; format: (v: number | null) => string }) {
  const max = Math.max(1e-9, Math.abs(baseline ?? 0), Math.abs(candidate ?? 0));
  const regressed = baseline !== null && candidate !== null && (better === "higher" ? candidate < baseline : candidate > baseline);
  const improved = baseline !== null && candidate !== null && (better === "higher" ? candidate > baseline : candidate < baseline);
  return (
    <div className="space-y-1 text-xs">
      <div className="flex items-center gap-2">
        <span className="w-16 text-slate-400">baseline</span>
        <div className="h-2 flex-1 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-slate-400" style={{ width: `${((baseline ?? 0) / max) * 100}%` }} /></div>
        <span className="tabular w-20 text-right text-slate-600">{format(baseline)}</span>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-16 text-slate-400">candidate</span>
        <div className="h-2 flex-1 rounded-full bg-slate-100">
          <div className={cx("h-2 rounded-full", regressed ? "bg-red-500" : improved ? "bg-emerald-500" : "bg-indigo-500")} style={{ width: `${((candidate ?? 0) / max) * 100}%` }} />
        </div>
        <span className={cx("tabular w-20 text-right font-medium", regressed ? "text-red-600" : improved ? "text-emerald-600" : "text-slate-700")}>{format(candidate)}</span>
      </div>
    </div>
  );
}

const EVENT_COLORS: Record<string, string> = { retrieval: "#0ea5e9", llm: "#6366f1", tool: "#f59e0b" };

/** Trace/event timeline (Gantt-style) from the app's reported events. */
export function Timeline({ events }: { events: { name: string; type?: string; start_ms?: number; duration_ms?: number; attributes?: any }[] }) {
  if (!events?.length) return <p className="text-sm text-slate-400">The application did not report execution events for this call.</p>;
  const end = Math.max(...events.map((e) => (e.start_ms || 0) + (e.duration_ms || 0)), 1);
  const W = 640, row = 30, labelW = 130;
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${events.length * row + 24}`} className="w-full min-w-[520px]" role="img" aria-label="Execution timeline">
        {events.map((e, i) => {
          const x = labelW + ((e.start_ms || 0) / end) * (W - labelW - 70);
          const w = Math.max(3, ((e.duration_ms || 0) / end) * (W - labelW - 70));
          const color = EVENT_COLORS[e.type || ""] || "#64748b";
          return (
            <g key={i} transform={`translate(0, ${i * row + 4})`}>
              <text x={0} y={16} fontSize={12} fill="#334155">{e.name}</text>
              <rect x={x} y={4} width={w} height={16} rx={4} fill={color} opacity={0.9}>
                <title>{`${e.name} (${e.type || "event"}) ${Math.round(e.duration_ms || 0)} ms ${e.attributes ? JSON.stringify(e.attributes) : ""}`}</title>
              </rect>
              <text x={x + w + 6} y={16} fontSize={11} fill="#64748b">{Math.round(e.duration_ms || 0)} ms</text>
            </g>
          );
        })}
        <line x1={labelW} x2={W - 70} y1={events.length * row + 10} y2={events.length * row + 10} stroke="#e2e8f0" />
        <text x={labelW} y={events.length * row + 22} fontSize={10} fill="#94a3b8">0 ms</text>
        <text x={W - 70} y={events.length * row + 22} fontSize={10} fill="#94a3b8" textAnchor="end">{Math.round(end)} ms</text>
      </svg>
      <div className="mt-1 flex gap-4 text-[11px] text-slate-500">
        {Object.entries(EVENT_COLORS).map(([k, c]) => <span key={k} className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: c }} />{k}</span>)}
      </div>
    </div>
  );
}

/** Pass-rate gauge with a 95% confidence band. */
export function PassRateBand({ rate, lo, hi }: { rate: number | null; lo: number | null; hi: number | null }) {
  if (rate === null) return <span className="text-slate-400">—</span>;
  return (
    <div className="mt-2">
      <div className="relative h-2 rounded-full bg-slate-100">
        {lo !== null && hi !== null && (
          <div className="absolute h-2 rounded-full bg-indigo-200" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />
        )}
        <div className="absolute -top-1 h-4 w-1 rounded bg-indigo-600" style={{ left: `calc(${rate * 100}% - 2px)` }} />
      </div>
      <div className="mt-1 flex justify-between text-[10px] text-slate-400"><span>0%</span><span>95% CI shaded</span><span>100%</span></div>
    </div>
  );
}
