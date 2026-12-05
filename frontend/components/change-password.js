"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth";
import { Alert, Field } from "@/components/ui";

export function ChangePassword() {
  const { setUser } = useAuth();
  const [f, setF] = useState({ old_password: "", new_password: "", confirm: "" });
  const [msg, setMsg] = useState({});
  const submit = async (e) => {
    e.preventDefault();
    if (f.new_password !== f.confirm) return setMsg({ error: "New passwords do not match." });
    try {
      const me = await api("auth/change-password", { method: "POST", body: { old_password: f.old_password, new_password: f.new_password } });
      setF({ old_password: "", new_password: "", confirm: "" });
      setMsg({ ok: "Password changed." });
      setUser(me);
    } catch (err) { setMsg({ error: err.message }); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <Alert>{msg.error}</Alert>
      <Alert kind="ok">{msg.ok}</Alert>
      <Field label="Current password"><input className="input" type="password" autoComplete="current-password" required value={f.old_password} onChange={(e) => setF({ ...f, old_password: e.target.value })} /></Field>
      <Field label="New password (min 8 characters, not all numbers)"><input className="input" type="password" autoComplete="new-password" required value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
      <Field label="Confirm new password"><input className="input" type="password" autoComplete="new-password" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
      <button className="btn-primary">Change password</button>
    </form>
  );
}
