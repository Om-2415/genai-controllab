import { useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/useApi";
import { ago } from "../lib/format";
import { Button, Card, ErrorBox, Field, Input, Loading, PageHeader, Select, Table, Td } from "../components/ui";

export default function Users() {
  const { data, error, loading, reload } = useApi<any[]>("/api/users");
  const [f, setF] = useState({ username: "", password: "", role: "developer" });
  const [err, setErr] = useState<string | null>(null);
  async function add() {
    setErr(null);
    try { await api("/api/users", { body: f }); setF({ username: "", password: "", role: "developer" }); reload(); }
    catch (e: any) { setErr(e.message); }
  }
  return (
    <>
      <PageHeader title="Users" subtitle="Developers run tests and gate releases; reviewers approve releases and edit policies; admins can override a BLOCK." />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card pad={false} className="lg:col-span-2">
          <ErrorBox error={error} />
          {loading ? <Loading /> : (
            <Table head={["User", "Role", "Created"]}>
              {(data || []).map((u) => <tr key={u.id}><Td className="font-medium">{u.username}</Td><Td className="capitalize">{u.role}</Td><Td className="text-xs text-slate-500">{ago(u.created_at)}</Td></tr>)}
            </Table>
          )}
        </Card>
        <Card title="Add user">
          <div className="space-y-3">
            <Field label="Username"><Input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
            <Field label="Password" hint="At least 6 characters."><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
            <Field label="Role"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option>developer</option><option>reviewer</option><option>admin</option></Select></Field>
            <ErrorBox error={err} />
            <Button kind="primary" onClick={add} disabled={!f.username || f.password.length < 6}>Add user</Button>
          </div>
        </Card>
      </div>
    </>
  );
}
