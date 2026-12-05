"use client";
import { api } from "@/lib/api";
import { Badge, FormModal, fmtDateTime, fmtTime } from "@/components/ui";

const STATUSES = ["present", "half_day", "absent", "leave"].map((s) => ({ value: s, label: s.replace("_", " ") }));

/** Request an attendance correction. `initial` may carry employee + attendance_date. */
export function CorrectionModal({ open, onClose, initial, employees, onDone }) {
  const fields = [
    ...(employees ? [{ name: "employee", label: "Employee", type: "select", required: true, wide: true, options: employees.map((e) => ({ value: String(e.id), label: `${e.emp_no} — ${e.full_name}` })) }] : []),
    { name: "attendance_date", label: "Date", type: "date", required: true },
    { name: "requested_status", label: "Correct status to (optional)", type: "select", options: STATUSES },
    { name: "requested_check_in", label: "Correct check-in to (optional)", type: "time" },
    { name: "requested_check_out", label: "Correct check-out to (optional)", type: "time" },
    { name: "reason", label: "Reason (required)", type: "textarea", required: true },
  ];
  const submit = async (v) => {
    await api("corrections", { method: "POST", body: v });
    onDone?.();
  };
  return <FormModal title="Request attendance correction" open={open} onClose={onClose} fields={fields} initial={initial} onSubmit={submit} submitLabel="Submit request" />;
}

export const correctionColumns = (withEmployee) => [
  ...(withEmployee ? [{ key: "employee_name", label: "Employee", render: (c) => `${c.emp_no} — ${c.employee_name}` }] : []),
  { key: "attendance_date", label: "Date" },
  { key: "change", label: "Requested change", render: (c) => (
    <span className="text-xs">
      {c.requested_status && <>status <Badge value={c.original_status} /> → <Badge value={c.requested_status} /> </>}
      {c.requested_check_in && <>in {fmtTime(c.original_check_in)} → {fmtTime(c.requested_check_in)} </>}
      {c.requested_check_out && <>out {fmtTime(c.original_check_out)} → {fmtTime(c.requested_check_out)}</>}
    </span>
  ) },
  { key: "reason", label: "Reason", render: (c) => <span className="block max-w-xs truncate" title={c.reason}>{c.reason}</span> },
  { key: "status", label: "Status", render: (c) => <Badge value={c.status} /> },
  { key: "assigned_to_email", label: "With" },
  { key: "deadline_date", label: "HR deadline" },
  { key: "created_at", label: "Submitted", render: (c) => fmtDateTime(c.created_at) },
];
