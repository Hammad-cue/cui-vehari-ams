"use client";
import { useState } from "react";
import { api, download, qs } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { Alert, Badge, Field, FormModal, Modal, PageHeader, Table, today, useLoad } from "@/components/ui";

const TYPES = ["faculty", "staff", "admin"].map((t) => ({ value: t, label: t }));

export default function EmployeesPage() {
  const { user } = useAuth();
  const admin = is(user, "super_admin", "hr_admin");
  const [f, setF] = useState({ q: "", department: "", active: "1" });
  const { data, error, reload } = useLoad(() => api(`employees?${qs(f)}`), [f]);
  const depts = useLoad(() => api("departments"));
  const shifts = useLoad(() => api("timetables"));
  const groups = useLoad(() => api("leave-groups"));
  const [edit, setEdit] = useState(null);
  const [transfer, setTransfer] = useState(null);
  const [login, setLogin] = useState(null);
  const [history, setHistory] = useState(null);
  const [importing, setImporting] = useState(false);
  const [reset, setReset] = useState(null);
  const [slip, setSlip] = useState(null);
  const [msg, setMsg] = useState("");

  const opts = (rows, label = (r) => r.name) => (rows || []).map((r) => ({ value: String(r.id), label: label(r) }));
  const fields = [
    { name: "emp_no", label: "Employee No.", required: true },
    { name: "biometric_id", label: "Biometric (device) ID", type: "number" },
    { name: "full_name", label: "Full name", required: true, wide: true },
    { name: "designation", label: "Designation" },
    { name: "employee_type", label: "Type", type: "select", options: TYPES, required: true },
    { name: "current_department", label: "Department", type: "select", required: true, options: opts(depts.data), disabled: !!edit?.id },
    { name: "date_joined", label: "Date joined", type: "date", required: true },
    { name: "cnic", label: "CNIC (encrypted)" },
    { name: "phone_number", label: "Phone for SMS (encrypted)" },
    ...(!edit?.id ? [{ name: "email", label: "Login email (account is created when phone + email are given)", type: "email", wide: true }] : []),
    { name: "shift_timetable", label: "Shift timetable", type: "select", options: opts(shifts.data), placeholder: "Campus rule (default)" },
    { name: "leave_group", label: "Leave group", type: "select", options: opts(groups.data) },
    ...(edit?.id ? [{ name: "is_active", label: "Active (untick to deactivate — records are kept)", type: "checkbox" }] : []),
  ];
  const save = async (v) => {
    const body = { ...v, biometric_id: v.biometric_id === "" ? null : v.biometric_id };
    if (v.id) { delete body.current_department; await api(`employees/${v.id}`, { method: "PATCH", body }); }
    else await api("employees", { method: "POST", body });
    reload();
  };
  const showHistory = async (e) => setHistory({ emp: e, rows: await api(`employees/${e.id}/history`) });

  return (
    <div>
      <PageHeader eyebrow="Administration" title="Employees" subtitle="The biometric ID links an employee to their punches on the machines.">
        {admin && <button className="btn-ghost" onClick={() => setImporting(true)}>Bulk import (CSV)</button>}
        {admin && <button className="btn-primary" onClick={() => setEdit({ employee_type: "staff", date_joined: today() })}>Add employee</button>}
      </PageHeader>
      <Alert kind="ok">{msg}</Alert>
      <div className="card mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="Search name / number"><input className="input" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></Field>
        <Field label="Department">
          <select className="input" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
            <option value="">All</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </Field>
        <Field label="Show">
          <select className="input" value={f.active} onChange={(e) => setF({ ...f, active: e.target.value })}>
            <option value="1">Active</option><option value="0">Deactivated</option><option value="">All</option>
          </select>
        </Field>
      </div>
      <Alert>{error}</Alert>
      <Table rows={data} empty="No employees match." columns={[
        { key: "emp_no", label: "Emp No" },
        { key: "full_name", label: "Name" },
        { key: "department_name", label: "Department" },
        { key: "designation", label: "Designation" },
        { key: "biometric_id", label: "Bio ID" },
        { key: "email", label: "Login", render: (e) => e.email ? <span>{e.email} <span className="text-xs text-slate-400">({e.role})</span></span> : <Badge value="no login" /> },
        { key: "_", label: "", render: (e) => (
          <span className="flex gap-3">
            <button className="link" onClick={() => showHistory(e)}>History</button>
            {admin && <button className="link" onClick={() => setEdit({ ...e, current_department: String(e.current_department), shift_timetable: e.shift_timetable && String(e.shift_timetable), leave_group: e.leave_group && String(e.leave_group) })}>Edit</button>}
            {admin && <button className="link" onClick={() => setTransfer(e)}>Transfer</button>}
            {admin && !e.email && <button className="link" onClick={() => setLogin(e)}>Create login</button>}
            {admin && e.email && (e.role === "employee" || is(user, "super_admin")) && <button className="link" onClick={() => setReset(e)}>Reset password</button>}
          </span>
        ) },
      ]} />

      <FormModal title={edit?.id ? `Edit ${edit.full_name}` : "Add employee"} open={!!edit} onClose={() => setEdit(null)} fields={fields} initial={edit} onSubmit={save} />

      <FormModal title={`Transfer ${transfer?.full_name || ""}`} open={!!transfer} onClose={() => setTransfer(null)} initial={{ effective_from: today() }}
        fields={[
          { name: "department", label: "New department", type: "select", required: true, wide: true, options: opts(depts.data?.filter((d) => d.id !== transfer?.current_department)) },
          { name: "effective_from", label: "Effective from", type: "date", required: true },
          { name: "reason", label: "Reason", type: "textarea" },
        ]}
        onSubmit={async (v) => { await api(`employees/${transfer.id}/transfer`, { method: "POST", body: v }); reload(); setMsg("Transferred. Earlier attendance stays under the old department."); }} />

      <CreateLogin emp={login} canGrantRoles={is(user, "super_admin")} onClose={() => setLogin(null)} onDone={reload} />

      <Modal title={`Department history — ${history?.emp.full_name || ""}`} open={!!history} onClose={() => setHistory(null)}>
        <Table rows={history?.rows} rowKey={(r) => r.effective_from} columns={[
          { key: "department", label: "Department" }, { key: "effective_from", label: "From" },
          { key: "effective_to", label: "To", render: (r) => r.effective_to || "current" }, { key: "reason", label: "Reason" },
        ]} />
      </Modal>

      <Modal title={`Reset password — ${reset?.full_name || ""}`} open={!!reset} onClose={() => setReset(null)}>
        <p className="text-sm text-slate-600">A new temporary password replaces the current one, every open session is signed out, and the account is unlocked. {reset?.full_name} must choose a new password at next sign-in.</p>
        <div className="mt-5 flex justify-end gap-2">
          <button className="btn-ghost" onClick={() => setReset(null)}>Cancel</button>
          <button className="btn-primary" onClick={async () => { const r = await api(`employees/${reset.id}/reset-password`, { method: "POST" }); setSlip({ ...r, name: reset.full_name, title: "Password reset" }); setReset(null); }}>Reset password</button>
        </div>
      </Modal>
      {slip && <CredentialSlip result={slip} onClose={() => setSlip(null)} />}

      <ImportModal open={importing} onClose={() => setImporting(false)} onDone={(s) => { reload(); setMsg(`Imported: ${s.ok} with login, ${s.partial} without login (manual credential delivery), ${s.error} rejected.`); }} />
    </div>
  );
}

function CreateLogin({ emp, canGrantRoles, onClose, onDone }) {
  const [result, setResult] = useState(null);
  const close = () => { setResult(null); onClose(); };
  const roles = [{ value: "employee", label: "Employee" }, ...(canGrantRoles ? [{ value: "hod", label: "HOD" }, { value: "hr_admin", label: "HR Admin" }, { value: "super_admin", label: "Super Admin" }] : [])];
  if (result) return <CredentialSlip result={{ ...result, title: "Login created" }} onClose={close} />;
  return (
    <FormModal title={`Create login — ${emp?.full_name || ""}`} open={!!emp} onClose={onClose} initial={{ role: "employee" }} submitLabel="Create login"
      fields={[{ name: "email", label: "Email", type: "email", required: true, wide: true }, { name: "role", label: "Role", type: "select", required: true, options: roles }]}
      onSubmit={async (v) => { setResult({ ...(await api(`employees/${emp.id}/create-login`, { method: "POST", body: v })), name: emp.full_name }); onDone(); }} />
  );
}

function ImportModal({ open, onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const close = () => { setFile(null); setPreview(null); setError(""); onClose(); };
  const send = async (step) => {
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const r = await api(`employees/import/${step}`, { method: "POST", form });
      if (step === "preview") setPreview(r);
      else { close(); onDone(r.summary); }
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Bulk import employees" open={open} onClose={close} wide>
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm text-slate-600">
        <li><button className="link underline" onClick={() => download("employees/import/template")}>Download the CSV template</button> and fill one row per employee. <code>department_code</code> must match a department code; dates are YYYY-MM-DD.</li>
        <li>Rows with phone + email get a login; the temporary password is sent by SMS. Rows without a phone are imported without a login.</li>
        <li>Preview checks every row. Nothing is saved until you confirm; rows with errors are skipped.</li>
      </ol>
      <Alert>{error}</Alert>
      <div className="flex flex-wrap items-end gap-2">
        <input className="input max-w-sm" type="file" accept=".csv" onChange={(e) => { setFile(e.target.files[0] || null); setPreview(null); }} />
        <button className="btn-ghost" disabled={!file || busy} onClick={() => send("preview")}>Preview</button>
        {preview && <button className="btn-primary" disabled={busy || !(preview.summary.ok + preview.summary.partial)} onClick={() => send("commit")}>Confirm import ({preview.summary.ok + preview.summary.partial} rows)</button>}
      </div>
      {preview && (
        <div className="mt-4 max-h-96 overflow-y-auto">
          <p className="mb-2 text-sm">{preview.summary.ok} ready · {preview.summary.partial} without login · {preview.summary.error} with errors</p>
          <Table rows={preview.rows} rowKey={(r) => r.row} columns={[
            { key: "row", label: "Row" },
            { key: "status", label: "Result", render: (r) => <Badge value={r.status} /> },
            { key: "emp_no", label: "Emp No", render: (r) => r.data.emp_no },
            { key: "name", label: "Name", render: (r) => r.data.full_name },
            { key: "dept", label: "Dept", render: (r) => r.data.department_code },
            { key: "errors", label: "Notes", render: (r) => <span className="text-xs text-rose-700">{r.errors.join("; ") || <span className="text-amber-700">{r.note}</span>}</span> },
          ]} />
        </div>
      )}
    </Modal>
  );
}

/** One-time credentials: shown once, for a printed slip, when no phone is on file. */
function CredentialSlip({ result, onClose }) {
  return (
    <Modal title={result.title} open onClose={onClose}>
      {result.sent_by_sms ? <p className="text-sm">The temporary password was sent to {result.name} by SMS.</p> : (
        <div className="text-sm">
          <p>No phone on file. Deliver this temporary password on a printed slip; it is shown only once.</p>
          <div className="my-4 rounded-lg border border-dashed border-brand-300 bg-brand-50/60 p-4 font-mono">
            <div className="text-xs text-slate-500">{result.email}</div>
            <div className="mt-1 select-all text-xl tracking-wider text-brand-950">{result.token}</div>
          </div>
          <p className="text-slate-500">They must change it at first sign-in.</p>
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        {!result.sent_by_sms && <button className="btn-ghost" onClick={() => window.print()}>Print</button>}
        <button className="btn-primary" onClick={onClose}>Done</button>
      </div>
    </Modal>
  );
}
