"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { CorrectionModal, correctionColumns } from "@/components/correction";
import { Alert, PageHeader, Table, today, useLoad } from "@/components/ui";

export default function CorrectionsPage() {
  const { user } = useAuth();
  const staff = is(user, "super_admin", "hr_admin", "hod");
  const [scope, setScope] = useState("mine");
  const { data, error, reload } = useLoad(() => api(`corrections?scope=${scope}`), [scope]);
  const emps = useLoad(() => (staff ? api("employees?active=1") : Promise.resolve(null)), [staff]);
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  return (
    <div>
      <PageHeader eyebrow="Leave & corrections" title="Attendance corrections" subtitle="Must be requested within 5 working days of the date. HR decides; overdue requests escalate to the Super Admin.">
        {staff && (
          <select className="input w-auto" value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Scope">
            <option value="mine">Mine</option><option value="all">{is(user, "hod") ? "My department" : "Everyone"}</option>
          </select>
        )}
        <button className="btn-primary" onClick={() => setOpen(true)}>New request</button>
      </PageHeader>
      <Alert kind="ok">{msg}</Alert>
      <Alert>{error}</Alert>
      <Table rows={data} columns={correctionColumns(scope === "all" || staff)} empty="No correction requests." />
      <CorrectionModal open={open} onClose={() => setOpen(false)} initial={{ attendance_date: today() }}
        employees={staff ? emps.data || [] : null} onDone={() => { reload(); setMsg("Correction request submitted."); }} />
    </div>
  );
}
