import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { Button, ErrorBox, Field, Input } from "../components/ui";
import type { User } from "../App";

export default function Login({ onLogin }: { onLogin: (u: User, token: string) => void }) {
  const [username, setU] = useState("");
  const [password, setP] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ token: string; user: User }>("/api/auth/login", { body: { username, password } });
      onLogin(r.user, r.token);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-slate-50 to-indigo-50 px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-600 text-white shadow">
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round"><path d="M6 13l4 4 8-9" /></svg>
          </div>
          <h1 className="text-xl font-semibold">GenAI ControlLab</h1>
          <p className="mt-1 text-sm text-slate-500">Test it. Understand it. Trust the release.</p>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <Field label="Username"><Input value={username} onChange={(e) => setU(e.target.value)} autoFocus autoComplete="username" /></Field>
          <Field label="Password"><Input type="password" value={password} onChange={(e) => setP(e.target.value)} autoComplete="current-password" /></Field>
          <ErrorBox error={error} />
          <Button kind="primary" className="w-full" disabled={busy || !username || !password}>{busy ? "Signing in…" : "Sign in"}</Button>
        </form>
      </div>
    </div>
  );
}
