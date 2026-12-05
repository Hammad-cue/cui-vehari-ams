"use client";
import Link from "next/link";
import { useState } from "react";
import { api, qs } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { Alert, Badge, Field, Modal, PageHeader, Stat, Table, fmtDateTime, useLoad } from "@/components/ui";
import { DocLink, Steps } from "@/components/leave";

export default function LeavePage() {
  const { user } = useAuth();
  const hr = is(user, "super_admin", "hr_admin");
  const [scope, setScope] = useState("mine");
  const [forEmp, setForEmp] = useState("");
  const balances = useLoad(() => api(`leave-balances?${qs({ employee: forEmp })}`), [forEmp]);
  const apps = useLoad(() => api(`leaves?scope=${scope}`), [scope]);
  const emps = useLoad(() => (hr ? api("employees?active=1") : Promise.resolve(null)), [hr]);
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");

  const cancel = async (id) => {
    if (!confirm("Cancel this leave application?")) return;
    try { await api(`leaves/${id}/cancel`, { method: "POST" }); apps.reload(); balances.reload(); } catch (e) { setMsg(e.message); }
  };

  return (
    <div>
      <PageHeader eyebrow="Leave & corrections" title="Leave" subtitle="Applications go to your HOD, then HR.">
        <Link href="/calendar" className="btn-ghost">Team calendar</Link>
        {(user.employee || hr) && <button className="btn-primary" onClick={() => setOpen(true)}>Apply for leave</button>}
      </PageHeader>
      <Alert kind="ok">{msg}</Alert>
      {hr && (
        <Field label="Show balances for" className="mb-3 max-w-sm">
          <select className="input" value={forEmp} onChange={(e) => setForEmp(e.target.value)}>
            <option value="">Me</option>{emps.data?.map((e) => <option key={e.id} value={e.id}>{e.emp_no} — {e.full_name}</option>)}
          </select>
        </Field>
      )}
      <div className="mb-6 grid grid-cols-[repeat(auto-fit,minmax(12rem,1fr))] gap-3">
        {balances.data?.map((b) => <Stat key={b.leave_type} label={`${b.name} available`} value={b.unlimited ? "Unlimited" : `${b.available} / ${Number(b.opening) + Number(b.accrued)}`} tone="sky" />)}
        {balances.data?.length === 0 && <p className="text-sm text-slate-500">No leave types apply.</p>}
      </div>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="font-serif text-lg font-semibold">Applications</h2>
        {!is(user, "employee") && (
          <select className="input w-auto" value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Scope">
            <option value="mine">Mine</option><option value="all">{is(user, "hod") ? "My department" : "Everyone"}</option>
          </select>
        )}
      </div>
      <Alert>{apps.error}</Alert>
      <Table rows={apps.data} empty="No leave applications." columns={[
        ...(scope === "all" ? [{ key: "employee_name", label: "Employee" }] : []),
        { key: "leave_type_name", label: "Type" },
        { key: "from_date", label: "From" },
        { key: "to_date", label: "To" },
        { key: "total_days", label: "Days" },
        { key: "reason", label: "Reason", render: (a) => <span className="block max-w-xs truncate" title={a.reason}>{a.reason}</span> },
        { key: "steps", label: "Approvals", render: (a) => <Steps steps={a.steps} /> },
        { key: "status", label: "Status", render: (a) => <Badge value={a.status} /> },
        { key: "submitted_at", label: "Submitted", render: (a) => fmtDateTime(a.submitted_at) },
        { key: "_", label: "", render: (a) => (
          <span className="flex gap-2">
            {a.has_document && <DocLink id={a.id} />}
            {a.status === "pending" && scope === "mine" && <button className="font-medium text-rose-700 underline-offset-4 hover:underline" onClick={() => cancel(a.id)}>Cancel</button>}
          </span>
        ) },
      ]} />
      <ApplyModal open={open} onClose={() => setOpen(false)} employees={hr ? emps.data : null}
        onDone={() => { apps.reload(); balances.reload(); setMsg("Leave application submitted."); }} />
    </div>
  );
}

function ApplyModal({ open, onClose, employees, onDone }) {
  const [f, setF] = useState({ employee: "", leave_type: "", from_date: "", to_date: "", reason: "" });
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const types = useLoad(() => (open ? api(`leave-balances?${qs({ employee: f.employee })}`) : Promise.resolve([])), [open, f.employee]);
  const chosen = types.data?.find((t) => String(t.leave_type) === f.leave_type);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => v && form.append(k, v));
    if (file) form.append("document", file);
    try {
      await api("leaves", { method: "POST", form });
      setF({ employee: "", leave_type: "", from_date: "", to_date: "", reason: "" });
      setFile(null);
      onClose();
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <Modal title="Apply for leave" open={open} onClose={onClose}>
      <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2"><Alert>{error}</Alert></div>
        {employees && (
          <Field label="On behalf of (HR)" className="sm:col-span-2">
            <select className="input" value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value, leave_type: "" })}>
              <option value="">Myself</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.emp_no} — {e.full_name}</option>)}
            </select>
          </Field>
        )}
        <Field label="Leave type" className="sm:col-span-2">
          <select className="input" required value={f.leave_type} onChange={(e) => setF({ ...f, leave_type: e.target.value })}>
            <option value="">Select…</option>
            {types.data?.map((t) => <option key={t.leave_type} value={t.leave_type}>{t.name} ({t.unlimited ? "unlimited" : `${t.available} days available`})</option>)}
          </select>
        </Field>
        <Field label="From"><input className="input" type="date" required value={f.from_date} onChange={(e) => setF({ ...f, from_date: e.target.value, to_date: f.to_date || e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" required value={f.to_date} onChange={(e) => setF({ ...f, to_date: e.target.value })} /></Field>
        <Field label="Reason" className="sm:col-span-2"><textarea className="input" rows={3} required value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        <Field label={`Supporting document (PDF/JPG/PNG, max 5 MB)${chosen?.requires_document ? " — required" : ""}`} className="sm:col-span-2">
          <input className="input" type="file" accept=".pdf,.jpg,.jpeg,.png" required={!!chosen?.requires_document} onChange={(e) => setFile(e.target.files[0] || null)} />
        </Field>
        <p className="text-xs text-slate-500 sm:col-span-2">Weekends and public holidays inside the range are not counted.</p>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>{busy ? "Submitting…" : "Submit"}</button>
        </div>
      </form>
    </Modal>
  );
}
