import React, { createContext, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./lib/api";
import { useRoute } from "./lib/router";
import { cx, Loading } from "./components/ui";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Applications from "./pages/Applications";
import ApplicationDetail from "./pages/ApplicationDetail";
import Datasets from "./pages/Datasets";
import DatasetDetail from "./pages/DatasetDetail";
import DatasetVersionView from "./pages/DatasetVersionView";
import RunDetail from "./pages/RunDetail";
import ResultDetail from "./pages/ResultDetail";
import Compare from "./pages/Compare";
import Releases from "./pages/Releases";
import ReleaseDetail from "./pages/ReleaseDetail";
import Policies from "./pages/Policies";
import Audit from "./pages/Audit";
import Users from "./pages/Users";

export interface User { id: number; username: string; role: "admin" | "developer" | "reviewer" }

const UserCtx = createContext<{ user: User | null; logout: () => void }>({ user: null, logout: () => {} });
export const useUser = () => useContext(UserCtx);

export function can(user: User | null, action: "write" | "review" | "admin" | "policy") {
  if (!user) return false;
  if (user.role === "admin") return true;
  if (action === "write") return user.role === "developer";
  if (action === "review" || action === "policy") return user.role === "reviewer";
  return false;
}

const NAV = [
  { href: "#/", label: "Overview", match: "" },
  { href: "#/apps", label: "Applications", match: "apps" },
  { href: "#/datasets", label: "Datasets", match: "datasets" },
  { href: "#/compare", label: "Compare", match: "compare" },
  { href: "#/releases", label: "Releases", match: "releases" },
  { href: "#/policies", label: "Policies", match: "policies" },
  { href: "#/audit", label: "Audit log", match: "audit" },
];

function Shell({ user, children, section }: { user: User; children: React.ReactNode; section: string }) {
  const { logout } = useUser();
  return (
    <div className="min-h-full">
      <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r border-slate-200 bg-white md:flex">
        <a href="#/" className="flex items-center gap-2.5 px-5 py-5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round"><path d="M6 13l4 4 8-9" /></svg>
          </span>
          <span>
            <span className="block text-sm font-semibold leading-tight">GenAI ControlLab</span>
            <span className="block text-[11px] text-slate-500">Release intelligence</span>
          </span>
        </a>
        <nav className="flex-1 space-y-0.5 px-3">
          {NAV.map((n) => (
            <a key={n.href} href={n.href}
              className={cx("block rounded-lg px-3 py-2 text-sm font-medium",
                section === n.match ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-50 hover:text-slate-900")}>
              {n.label}
            </a>
          ))}
          {user.role === "admin" && (
            <a href="#/users" className={cx("block rounded-lg px-3 py-2 text-sm font-medium", section === "users" ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-50")}>Users</a>
          )}
        </nav>
        <div className="border-t border-slate-100 px-5 py-4 text-xs text-slate-500">
          <div className="font-medium text-slate-700">{user.username}</div>
          <div className="capitalize">{user.role}</div>
          <button className="mt-2 text-indigo-600 hover:underline" onClick={logout}>Sign out</button>
        </div>
      </aside>
      <div className="border-b border-slate-200 bg-white px-4 py-3 md:hidden">
        <div className="flex items-center justify-between"><span className="font-semibold">GenAI ControlLab</span><button onClick={logout} className="text-xs text-indigo-600">Sign out</button></div>
        <div className="mt-2 flex gap-3 overflow-x-auto text-sm">{NAV.map((n) => <a key={n.href} href={n.href} className="whitespace-nowrap text-slate-600">{n.label}</a>)}</div>
      </div>
      <main className="md:pl-60">
        <div className="mx-auto max-w-7xl px-4 py-8 md:px-8">{children}</div>
      </main>
    </div>
  );
}

function Page() {
  const r = useRoute();
  const [a, b] = r.parts;
  const id = b ? Number(b) : NaN;
  switch (a) {
    case undefined: return <Dashboard />;
    case "apps": return b ? <ApplicationDetail id={id} /> : <Applications />;
    case "datasets": return b ? <DatasetDetail id={id} /> : <Datasets />;
    case "dataset-versions": return <DatasetVersionView id={id} />;
    case "runs": return <RunDetail id={id} query={r.query} />;
    case "results": return <ResultDetail id={id} />;
    case "compare": return <Compare query={r.query} />;
    case "releases": return b ? <ReleaseDetail id={id} /> : <Releases />;
    case "policies": return <Policies />;
    case "audit": return <Audit />;
    case "users": return <Users />;
    default: return <div className="text-slate-500">Page not found. <a className="text-indigo-600" href="#/">Go to overview</a></div>;
  }
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(!!getToken());
  const route = useRoute();

  useEffect(() => {
    if (!getToken()) return;
    api<User>("/api/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    const onLogout = () => setUser(null);
    window.addEventListener("controllab:logout", onLogout);
    return () => window.removeEventListener("controllab:logout", onLogout);
  }, []);

  const logout = () => { setToken(null); setUser(null); };

  if (checking) return <Loading />;
  if (!user) return <Login onLogin={(u, t) => { setToken(t); setUser(u); }} />;
  return (
    <UserCtx.Provider value={{ user, logout }}>
      <Shell user={user} section={route.parts[0] === "runs" || route.parts[0] === "results" ? "apps" : route.parts[0] === "dataset-versions" ? "datasets" : route.parts[0] || ""}>
        <Page />
      </Shell>
    </UserCtx.Provider>
  );
}
