import React from "react";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

export function Card({ title, actions, children, className, pad = true }: {
  title?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={cx("rounded-xl border border-slate-200 bg-white shadow-sm", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-4 border-b border-slate-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions, crumbs }: {
  title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; crumbs?: { label: string; href?: string }[];
}) {
  return (
    <div className="mb-6">
      {crumbs && (
        <nav className="mb-1 text-xs text-slate-500">
          {crumbs.map((c, i) => (
            <span key={i}>
              {c.href ? <a className="hover:text-indigo-600" href={c.href}>{c.label}</a> : c.label}
              {i < crumbs.length - 1 && <span className="mx-1.5 text-slate-300">/</span>}
            </span>
          ))}
        </nav>
      )}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

type BtnKind = "primary" | "secondary" | "danger" | "ghost" | "success";
export function Button({ kind = "secondary", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind }) {
  const styles: Record<BtnKind, string> = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-700 shadow-sm",
    success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
    danger: "bg-red-600 text-white hover:bg-red-700 shadow-sm",
    secondary: "bg-white text-slate-700 border border-slate-300 hover:bg-slate-50 shadow-sm",
    ghost: "text-slate-600 hover:bg-slate-100",
  };
  return (
    <button
      {...p}
      className={cx("inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50", styles[kind], className)}
    />
  );
}

export function LinkButton({ href, children, kind = "secondary", target }: { href: string; children: React.ReactNode; kind?: BtnKind; target?: string }) {
  const styles: Record<BtnKind, string> = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-700",
    success: "bg-emerald-600 text-white hover:bg-emerald-700",
    danger: "bg-red-600 text-white hover:bg-red-700",
    secondary: "bg-white text-slate-700 border border-slate-300 hover:bg-slate-50",
    ghost: "text-slate-600 hover:bg-slate-100",
  };
  return (
    <a href={href} target={target} rel={target ? "noreferrer" : undefined}
      className={cx("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium shadow-sm transition", styles[kind])}>
      {children}
    </a>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: React.ReactNode; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

const inputCls = "w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100";
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(inputCls, p.className)} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(inputCls, p.className)} />;
export const TextArea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx(inputCls, "font-mono text-xs", p.className)} />;

const DECISION: Record<string, string> = {
  PASS: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  REVIEW: "bg-amber-50 text-amber-800 ring-amber-600/20",
  BLOCK: "bg-red-50 text-red-700 ring-red-600/20",
};
export function DecisionBadge({ decision, size = "sm" }: { decision: string; size?: "sm" | "lg" }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-full font-semibold ring-1 ring-inset", DECISION[decision] || "bg-slate-100 text-slate-700 ring-slate-300",
      size === "lg" ? "px-4 py-1.5 text-lg" : "px-2 py-0.5 text-xs")}>
      <span className={cx("rounded-full", size === "lg" ? "h-2.5 w-2.5" : "h-1.5 w-1.5",
        decision === "PASS" ? "bg-emerald-500" : decision === "REVIEW" ? "bg-amber-500" : decision === "BLOCK" ? "bg-red-500" : "bg-slate-400")} />
      {decision}
    </span>
  );
}

const STATUS: Record<string, string> = {
  queued: "bg-slate-100 text-slate-600", running: "bg-blue-50 text-blue-700", completed: "bg-emerald-50 text-emerald-700",
  failed: "bg-red-50 text-red-700", AUTO_APPROVED: "bg-emerald-50 text-emerald-700", APPROVED: "bg-emerald-50 text-emerald-700",
  OVERRIDDEN: "bg-purple-50 text-purple-700", PENDING_REVIEW: "bg-amber-50 text-amber-800", BLOCKED: "bg-red-50 text-red-700",
  REJECTED: "bg-red-50 text-red-700",
};
export function StatusPill({ status }: { status: string }) {
  return <span className={cx("inline-flex rounded-md px-2 py-0.5 text-xs font-medium", STATUS[status] || "bg-slate-100 text-slate-600")}>{status.replace(/_/g, " ").toLowerCase()}</span>;
}

const SEV: Record<string, string> = {
  critical: "bg-red-600 text-white", high: "bg-orange-100 text-orange-800", medium: "bg-slate-100 text-slate-700", low: "bg-slate-50 text-slate-500",
};
export const Severity = ({ s }: { s: string }) => <span className={cx("rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide", SEV[s])}>{s}</span>;

export function Verdict({ v }: { v: boolean | null | undefined }) {
  if (v === true) return <span className="font-medium text-emerald-600">pass</span>;
  if (v === false) return <span className="font-semibold text-red-600">FAIL</span>;
  return <span className="text-slate-400">—</span>;
}

export const Tag = ({ t }: { t: string }) => <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] text-indigo-700">{t}</span>;

export function Stat({ label, value, sub, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "good" | "bad" | "warn" }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={cx("mt-1 text-2xl font-semibold tabular", tone === "bad" && "text-red-600", tone === "good" && "text-emerald-600", tone === "warn" && "text-amber-600")}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      <div className="text-sm font-medium text-slate-700">{title}</div>
      {children && <div className="mt-2 text-sm text-slate-500">{children}</div>}
    </div>
  );
}

export function Loading() {
  return <div className="py-16 text-center text-sm text-slate-400">Loading…</div>;
}

export function ErrorBox({ error }: { error: string | null | undefined }) {
  if (!error) return null;
  return <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>;
}

export function Table({ head, children, dense }: { head: React.ReactNode[]; children: React.ReactNode; dense?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
            {head.map((h, i) => <th key={i} className={cx("whitespace-nowrap font-medium", dense ? "px-3 py-2" : "px-4 py-2.5")}>{h}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
}

export function Td({ children, className, mono }: { children?: React.ReactNode; className?: string; mono?: boolean }) {
  return <td className={cx("px-4 py-2.5 align-top", mono && "font-mono text-xs", className)}>{children}</td>;
}

export function Modal({ open, title, onClose, children, wide }: { open: boolean; title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-16" onMouseDown={onClose}>
      <div className={cx("w-full rounded-xl bg-white shadow-xl", wide ? "max-w-3xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <h3 className="font-semibold">{title}</h3>
          <button className="text-slate-400 hover:text-slate-600" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Code({ children }: { children: React.ReactNode }) {
  return <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[12px] text-slate-700">{children}</code>;
}

export function Pre({ value }: { value: unknown }) {
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-900 p-3 font-mono text-xs leading-relaxed text-slate-100">{text}</pre>;
}
