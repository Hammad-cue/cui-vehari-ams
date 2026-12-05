"use client";
import { useState } from "react";
import { api, qs } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { CorrectionModal } from "@/components/correction";
import { Alert, Badge, Field, Modal, PageHeader, Table, daysAgo, fmtTime, hours, today, useLoad } from "@/components/ui";

const STATUSES = ["present", "half_day", "full_absent_override", "absent", "leave", "holiday", "weekend"];

export default function AttendancePage() {
  const { user } = useAuth();
  const staff = is(user, "super_admin", "hr_admin", "hod");
  const [f, setF] = useState({ from: daysAgo(6), to: today(), department: "", employee: "", status: "" });
  const [applied, setApplied] = useState(f);
  const { data, error, reload } = useLoad(() => api(`attendance?${qs(applied)}`), [applied]);
  const emps = useLoad(() => (staff ? api("employees?active=1") : Promise.resolve(null)), [staff]);
  const depts = useLoad(() => (staff ? api("departments") : Promise.resolve(null)), [staff]);
  const [correct, setCorrect] = useState(null);
  const [recalc, setRecalc] = useState(false);
  const [msg, setMsg] = useState("");

  const columns = [
    { key: "date", label: "Date" },
    ...(staff ? [{ key: "emp_no", label: "Emp No" }, { key: "name", label: "Name" }, { key: "department", label: "Department" }] : []),
    { key: "check_in", label: "In", render: (r) => fmtTime(r.check_in) },
    { key: "check_out", label: "Out", render: (r) => fmtTime(r.check_out) },
    { key: "worked_minutes", label: "Hours", render: (r) => hours(r.worked_minutes) },
    { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
    { key: "flags", label: "Flags", render: (r) => [r.late_flag && "Late", r.early_flag && "Early", r.missing_checkout_flag && "No C/Out", r.is_manual_override && "Corrected"].filter(Boolean).join(", ") || "—" },
    { key: "_", label: "", render: (r) => <button className="link" onClick={() => setCorrect({ employee: String(r.employee), attendance_date: r.date })}>Request correction</button> },
  ];

  return (
    <div>
      <PageHeader eyebrow="Overview" title="Attendance" subtitle="Computed from biometric punches. Times in PKT.">
        <button className="btn-ghost" onClick={() => setCorrect({ attendance_date: today() })}>Request correction</button>
        {is(user, "super_admin", "hr_admin") && <button className="btn-ghost" onClick={() => setRecalc(true)}>Recalculate…</button>}
      </PageHeader>
      <Alert kind="ok">{msg}</Alert>
      <form className="card mb-4 grid grid-cols-2 gap-3 md:grid-cols-6" onSubmit={(e) => { e.preventDefault(); setApplied(f); }}>
        <Field label="From"><input className="input" type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></Field>
        {staff && (
          <>
            <Field label="Department">
              <select className="input" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
                <option value="">All</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </Field>
            <Field label="Employee">
              <select className="input" value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })}>
                <option value="">All</option>{emps.data?.map((e) => <option key={e.id} value={e.id}>{e.emp_no} — {e.full_name}</option>)}
              </select>
            </Field>
          </>
        )}
        <Field label="Status">
          <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
          </select>
        </Field>
        <div className="flex items-end"><button className="btn-primary w-full">Apply</button></div>
      </form>
      <Alert>{error}</Alert>
      <Table columns={columns} rows={data} empty="No attendance records for these filters." />
      <CorrectionModal open={!!correct} onClose={() => setCorrect(null)} initial={correct}
        employees={staff ? emps.data || [] : null} onDone={() => setMsg("Correction request submitted. Track it under Corrections.")} />
      <Recalculate open={recalc} onClose={() => setRecalc(false)} onDone={() => { reload(); setMsg("Recalculation finished."); }} />
    </div>
  );
}

function Recalculate({ open, onClose, onDone }) {
  const [r, setR] = useState({ from: daysAgo(7), to: today() });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const go = async () => {
    setBusy(true);
    setError("");
    try { await api("attendance/recalculate", { method: "POST", body: r }); onClose(); onDone(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Recalculate attendance" open={open} onClose={onClose}>
      <p className="mb-3 text-sm text-slate-600">Recomputes every active employee&apos;s records in this range from raw punches, using the rule version active on each date. Manually corrected days are not touched.</p>
      <Alert>{error}</Alert>
      <div className="grid grid-cols-2 gap-3">
        <Field label="From"><input className="input" type="date" value={r.from} onChange={(e) => setR({ ...r, from: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" value={r.to} onChange={(e) => setR({ ...r, to: e.target.value })} /></Field>
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy} onClick={go}>{busy ? "Working…" : "Confirm recalculation"}</button>
      </div>
    </Modal>
  );
}
