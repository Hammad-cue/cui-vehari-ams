"use client";
import { useState } from "react";
import { api, qs } from "@/lib/api";
import { Alert, Field, Modal, PageHeader, Table, fmtDateTime, useLoad } from "@/components/ui";

export default function AuditPage() {
  const [f, setF] = useState({ actor: "", action: "", from: "", to: "" });
  const [applied, setApplied] = useState(f);
  const { data, error } = useLoad(() => api(`audit?${qs(applied)}`), [applied]);
  const [show, setShow] = useState(null);
  return (
    <div>
      <PageHeader eyebrow="Administration" title="Audit log" subtitle="Append-only record of every privileged action (latest 500 shown)." />
      <form className="card mb-4 grid grid-cols-2 gap-3 md:grid-cols-5" onSubmit={(e) => { e.preventDefault(); setApplied(f); }}>
        <Field label="Actor email"><input className="input" value={f.actor} onChange={(e) => setF({ ...f, actor: e.target.value })} /></Field>
        <Field label="Action contains"><input className="input" placeholder="e.g. LEAVE, RULE" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} /></Field>
        <Field label="From"><input className="input" type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></Field>
        <div className="flex items-end"><button className="btn-primary w-full">Filter</button></div>
      </form>
      <Alert>{error}</Alert>
      <Table rows={data} columns={[
        { key: "created_at", label: "When", render: (r) => fmtDateTime(r.created_at) },
        { key: "actor_email", label: "Actor" },
        { key: "action", label: "Action", render: (r) => <code className="text-xs">{r.action}</code> },
        { key: "entity", label: "Entity", render: (r) => `${r.entity_type.replace("core_", "")} #${r.entity_id ?? "—"}` },
        { key: "ip_address", label: "IP" },
        { key: "_", label: "", render: (r) => (r.before_state || r.after_state) && <button className="link" onClick={() => setShow(r)}>Changes</button> },
      ]} />
      <Modal title={show ? `${show.action} — ${fmtDateTime(show.created_at)}` : ""} open={!!show} onClose={() => setShow(null)} wide>
        <div className="grid gap-3 md:grid-cols-2">
          {["before_state", "after_state"].map((k) => (
            <div key={k}>
              <div className="label">{k === "before_state" ? "Before" : "After"}</div>
              <pre className="max-h-96 overflow-auto rounded-md bg-slate-100 p-3 text-xs">{show?.[k] ? JSON.stringify(show[k], null, 2) : "—"}</pre>
            </div>
          ))}
        </div>
      </Modal>
    </div>
  );
}
