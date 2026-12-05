"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { correctionColumns } from "@/components/correction";
import { DocLink, Steps } from "@/components/leave";
import { Alert, PageHeader, Table, fmtDateTime, useLoad } from "@/components/ui";

export default function ApprovalsPage() {
  const leaves = useLoad(() => api("leaves?scope=approvals"));
  const corrections = useLoad(() => api("corrections?scope=approvals"));
  const [msg, setMsg] = useState({});

  const act = async (path, body, reload, label) => {
    try {
      await api(path, { method: "POST", body });
      setMsg({ ok: label });
      reload();
    } catch (e) { setMsg({ error: e.message }); }
  };
  const decideLeave = (a, approve) => {
    const comments = approve ? "" : prompt("Reason for rejection (shown to the employee):");
    if (!approve && comments === null) return;
    act(`leaves/${a.id}/decide`, { approve, comments }, leaves.reload, `Leave ${approve ? "approved" : "rejected"} for ${a.employee_name}.`);
  };
  const decideCorrection = (c, approve) => {
    if (!confirm(`${approve ? "Approve" : "Reject"} the correction for ${c.employee_name} on ${c.attendance_date}?`)) return;
    act(`corrections/${c.id}/decide`, { approve }, corrections.reload, `Correction ${approve ? "approved" : "rejected"}.`);
  };
  const buttons = (onYes, onNo) => (
    <span className="flex gap-2">
      <button className="btn-primary px-2 py-1 text-xs" onClick={onYes}>Approve</button>
      <button className="btn-ghost px-2 py-1 text-xs" onClick={onNo}>Reject</button>
    </span>
  );

  return (
    <div>
      <PageHeader eyebrow="Leave & corrections" title="Approvals" subtitle="Only items you are allowed to decide appear here. You can never approve your own requests." />
      <Alert kind="ok">{msg.ok}</Alert>
      <Alert>{msg.error || leaves.error || corrections.error}</Alert>
      <h2 className="mb-3 font-serif text-lg font-semibold">Leave applications</h2>
      <Table rows={leaves.data} empty="No leave applications waiting for you." columns={[
        { key: "employee_name", label: "Employee", render: (a) => `${a.emp_no} — ${a.employee_name}` },
        { key: "leave_type_name", label: "Type" },
        { key: "from_date", label: "From" },
        { key: "to_date", label: "To" },
        { key: "total_days", label: "Days" },
        { key: "reason", label: "Reason", render: (a) => <span className="block max-w-xs truncate" title={a.reason}>{a.reason}</span> },
        { key: "steps", label: "Progress", render: (a) => <Steps steps={a.steps} /> },
        { key: "submitted_at", label: "Submitted", render: (a) => fmtDateTime(a.submitted_at) },
        { key: "doc", label: "", render: (a) => a.has_document ? <DocLink id={a.id} /> : null },
        { key: "_", label: "", render: (a) => buttons(() => decideLeave(a, true), () => decideLeave(a, false)) },
      ]} />
      <h2 className="mb-3 mt-8 font-serif text-lg font-semibold">Attendance corrections</h2>
      <Table rows={corrections.data} empty="No corrections waiting for you." columns={[
        ...correctionColumns(true),
        { key: "_", label: "", render: (c) => buttons(() => decideCorrection(c, true), () => decideCorrection(c, false)) },
      ]} />
    </div>
  );
}
