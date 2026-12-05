"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ROLE_LABEL, is, useAuth } from "@/components/auth";
import { Alert, Badge, Crud, FormFields, PageHeader, Table, Tabs, fmtDateTime, today, useLoad } from "@/components/ui";

const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].map((d) => ({ value: d, label: d[0].toUpperCase() + d.slice(1, 3) }));
const EMP_TYPES = ["faculty", "staff", "admin"].map((t) => ({ value: t, label: t }));
const t5 = (t) => (t ? t.slice(0, 5) : "—");

function RulesTab() {
  const { data, error, reload } = useLoad(() => api("rules"));
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState({});
  useEffect(() => { if (data?.length) setForm({ ...data[0], effective_from: today() }); }, [data]);
  const fields = [
    { name: "effective_from", label: "Effective from (new version)", type: "date", required: true },
    { name: "workday_minutes", label: "One workday (minutes)", type: "number", required: true },
    { name: "checkin_window_start", label: "Check-in window opens", type: "time", required: true },
    { name: "checkin_window_end", label: "Late after (half-day trigger)", type: "time", required: true },
    { name: "checkout_window_start", label: "Check-out window opens", type: "time", required: true },
    { name: "checkout_window_end", label: "Off-duty time", type: "time", required: true },
    { name: "early_leave_threshold", label: "Early if out before (half-day trigger)", type: "time", required: true },
    { name: "no_checkin_action", label: "No check-in counts as", type: "select", options: [{ value: "absent", label: "Absent" }, { value: "half_day", label: "Half day" }], required: true },
    { name: "shift_interval_mins", label: "Ignore repeat punches within (min)", type: "number", required: true },
    { name: "correction_deadline_days", label: "Correction window (working days)", type: "number", required: true },
    { name: "weekend_days", label: "Weekend days", type: "checks", options: DAYS },
  ];
  const save = async (e) => {
    e.preventDefault();
    if (!confirm(`Save a new rule version effective ${form.effective_from}? Records before that date keep the old rule.`)) return;
    try { await api("rules", { method: "POST", body: form }); setMsg({ ok: "New rule version saved. Use Attendance → Recalculate to apply it to dates already computed." }); reload(); }
    catch (err) { setMsg({ error: err.message }); }
  };
  return (
    <div>
      <Alert>{error || msg.error}</Alert>
      <Alert kind="ok">{msg.ok}</Alert>
      {form && (
        <form className="card mb-6" onSubmit={save}>
          <p className="mb-3 text-sm text-slate-600">Rules are never edited in place: saving writes a new version. Half-day = late in, early out, or missing check-out; two half-days in a week = one full absent. Worked hours always count the actual minutes.</p>
          <FormFields fields={fields} values={form} set={setForm} />
          <div className="mt-4 flex justify-end"><button className="btn-primary">Save as new version</button></div>
        </form>
      )}
      <h3 className="mb-3 font-serif text-base font-semibold">Version history</h3>
      <Table rows={data} columns={[
        { key: "effective_from", label: "Effective from" },
        { key: "checkin_window_end", label: "Late after", render: (r) => t5(r.checkin_window_end) },
        { key: "early_leave_threshold", label: "Early before", render: (r) => t5(r.early_leave_threshold) },
        { key: "workday_minutes", label: "Workday" },
        { key: "weekend_days", label: "Weekend", render: (r) => r.weekend_days.map((d) => d.slice(0, 3)).join(", ") },
        { key: "correction_deadline_days", label: "Correction days" },
        { key: "created_by_email", label: "Set by", render: (r) => r.created_by_email || "seed" },
        { key: "created_at", label: "Saved", render: (r) => fmtDateTime(r.created_at) },
      ]} />
    </div>
  );
}

function SystemTab() {
  const { setMaintenance } = useAuth();
  const { data, error } = useLoad(() => api("system"));
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState({});
  useEffect(() => { if (data) setForm({ ...data, scheduled_maintenance_start: data.scheduled_maintenance_start?.slice(0, 16) || "", scheduled_maintenance_end: data.scheduled_maintenance_end?.slice(0, 16) || "" }); }, [data]);
  const save = async (e) => {
    e.preventDefault();
    try {
      const r = await api("system", { method: "PUT", body: form });
      setMaintenance(r.maintenance_mode ? r.maintenance_message || "AMS is under maintenance." : null);
      setMsg({ ok: "Saved." });
    } catch (err) { setMsg({ error: err.message }); }
  };
  if (!form) return <Alert>{error}</Alert>;
  return (
    <form className="card max-w-2xl" onSubmit={save}>
      <Alert>{msg.error}</Alert>
      <Alert kind="ok">{msg.ok}</Alert>
      <h3 className="mb-3 font-serif text-base font-semibold">Maintenance mode</h3>
      <p className="mb-3 text-sm text-slate-600">Users see a maintenance page. Biometric machines keep pushing and punches are stored; background processing resumes when maintenance ends.</p>
      <FormFields values={form} set={setForm} fields={[
        { name: "maintenance_mode", label: "Maintenance ON now", type: "checkbox" },
        { name: "maintenance_message", label: "Message shown to users", type: "textarea" },
        { name: "scheduled_maintenance_start", label: "Scheduled start (PKT)", type: "datetime-local" },
        { name: "scheduled_maintenance_end", label: "Scheduled end (auto-off)", type: "datetime-local" },
      ]} />
      <h3 className="mb-3 mt-8 font-serif text-base font-semibold">Notifications & sessions</h3>
      <FormFields values={form} set={setForm} fields={[
        { name: "sms_provider", label: "SMS provider (email is the fallback; in-app is always on)", type: "select", options: [{ value: "disabled", label: "Disabled" }, { value: "jazz", label: "Jazz" }, { value: "telenor", label: "Telenor" }], required: true },
        { name: "max_sessions_privileged", label: "Concurrent sessions — Admin/HR/HOD", type: "number" },
        { name: "max_sessions_employee", label: "Concurrent sessions — Employee", type: "number" },
      ]} />
      <div className="mt-4 flex justify-end"><button className="btn-primary">Save</button></div>
    </form>
  );
}

function UsersTab() {
  const { user: me } = useAuth();
  const { data, error, reload } = useLoad(() => api("users"));
  const [msg, setMsg] = useState("");
  const patch = async (u, body, note) => {
    try { await api(`users/${u.id}`, { method: "PATCH", body }); reload(); setMsg(note); } catch (e) { setMsg(e.message); }
  };
  const reset = async (u) => {
    if (!confirm(`Reset 2FA for ${u.email}? They set it up again at next sign-in.`)) return;
    await api(`users/${u.id}/reset-2fa`, { method: "POST" });
    reload();
    setMsg("2FA reset and sessions signed out.");
  };
  return (
    <div>
      <Alert kind="info">{msg}</Alert>
      <Alert>{error}</Alert>
      <Table rows={data} columns={[
        { key: "email", label: "Email" },
        { key: "name", label: "Name" },
        { key: "role", label: "Role", render: (u) => (
          <select className="input py-1" value={u.role} disabled={u.id === me.id} title={u.id === me.id ? "You cannot change your own role" : undefined} onChange={(e) => patch(u, { role: e.target.value }, `Role changed to ${ROLE_LABEL[e.target.value]}.`)}>
            {Object.entries(ROLE_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        ) },
        { key: "totp_enabled", label: "2FA", render: (u) => (u.totp_enabled ? "On" : "—") },
        { key: "locked_until", label: "Locked until", render: (u) => fmtDateTime(u.locked_until) },
        { key: "last_login", label: "Last login", render: (u) => fmtDateTime(u.last_login) },
        { key: "is_active", label: "Status", render: (u) => <Badge value={u.is_active ? "active" : "inactive"} /> },
        { key: "_", label: "", render: (u) => (
          <span className="flex gap-3">
            {u.id !== me.id && <button className="link" onClick={() => patch(u, { is_active: !u.is_active }, u.is_active ? "Deactivated and signed out." : "Reactivated.")}>{u.is_active ? "Deactivate" : "Activate"}</button>}
            <button className="link" onClick={() => reset(u)}>Reset 2FA</button>
          </span>
        ) },
      ]} />
    </div>
  );
}

export default function SettingsPage() {
  const { user } = useAuth();
  const sa = is(user, "super_admin");
  const [tab, setTab] = useState("rules");
  const leaveTypes = useLoad(() => api("leave-types"));
  const users = useLoad(() => (sa ? api("users") : Promise.resolve([])), [sa]);
  const opts = (rows, label = (r) => r.name) => (rows || []).map((r) => ({ value: String(r.id), label: label(r) }));
  const tabs = [
    { key: "rules", label: "Attendance rules" }, { key: "timetables", label: "Shift timetables" }, { key: "holidays", label: "Public holidays" },
    { key: "leave-types", label: "Leave types" }, { key: "leave-groups", label: "Leave groups" }, { key: "departments", label: "Departments" },
    ...(sa ? [{ key: "system", label: "System" }, { key: "users", label: "Users & roles" }] : []),
  ];
  const timeCol = (k, label) => ({ key: k, label, render: (r) => t5(r[k]) });
  return (
    <div>
      <PageHeader eyebrow="Administration" title="Settings" subtitle="All thresholds are admin-controlled; every change is written to the audit log." />
      <Tabs tabs={tabs} active={tab} onChange={setTab} />
      {tab === "rules" && <RulesTab />}
      {tab === "timetables" && (
        <Crud endpoint="timetables" title="timetable" canEdit defaults={{ is_active: true, must_checkin: true, must_checkout: true, count_as_workday: "1.0", late_threshold_mins: 180, early_leave_mins: 240 }}
          columns={[{ key: "name", label: "Name" }, timeCol("on_duty_time", "On duty"), timeCol("off_duty_time", "Off duty"), timeCol("checkin_window_end", "Late after"), timeCol("early_leave_before", "Early before"), { key: "is_active", label: "Active", render: (r) => (r.is_active ? "Yes" : "No") }]}
          fields={[
            { name: "name", label: "Name", required: true, wide: true },
            { name: "on_duty_time", label: "On duty", type: "time", required: true }, { name: "off_duty_time", label: "Off duty", type: "time", required: true },
            { name: "checkin_window_start", label: "Check-in opens", type: "time", required: true }, { name: "checkin_window_end", label: "Late after", type: "time", required: true },
            { name: "checkout_window_start", label: "Check-out opens", type: "time", required: true }, { name: "checkout_window_end", label: "Check-out closes", type: "time", required: true },
            { name: "early_leave_before", label: "Early if out before", type: "time", required: true }, { name: "count_as_workday", label: "Counts as workday", type: "number" },
            { name: "is_active", label: "Active", type: "checkbox" },
          ]} />
      )}
      {tab === "holidays" && (
        <Crud endpoint="holidays" title="holiday" canEdit defaults={{ is_optional: false }}
          columns={[{ key: "date", label: "Date" }, { key: "name", label: "Holiday" }, { key: "is_optional", label: "Optional", render: (r) => (r.is_optional ? "Yes" : "No") }]}
          fields={[{ name: "name", label: "Name", required: true }, { name: "date", label: "Date", type: "date", required: true }, { name: "is_optional", label: "Optional holiday (not applied to everyone)", type: "checkbox" }]} />
      )}
      {tab === "leave-types" && (
        <Crud endpoint="leave-types" title="leave type" canEdit defaults={{ accrual_type: "fixed_quota", applicable_to: ["faculty", "staff", "admin"], is_active: true, max_carry_forward: 0, min_advance_days: 0 }}
          columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "annual_quota", label: "Quota" }, { key: "max_carry_forward", label: "Carry fwd" }, { key: "applicable_to", label: "For", render: (r) => r.applicable_to.join(", ") }, { key: "requires_document", label: "Doc", render: (r) => (r.requires_document ? "Required" : "—") }, { key: "is_active", label: "Active", render: (r) => (r.is_active ? "Yes" : "No") }]}
          fields={[
            { name: "name", label: "Name", required: true }, { name: "code", label: "Code", required: true },
            { name: "accrual_type", label: "Accrual", type: "select", required: true, options: [{ value: "fixed_quota", label: "Fixed quota" }, { value: "unlimited", label: "Unlimited" }, { value: "one_time", label: "One time" }, { value: "based_on_service", label: "Based on service" }] },
            { name: "annual_quota", label: "Annual quota (days)", type: "number" }, { name: "max_carry_forward", label: "Max carry forward (days)", type: "number" },
            { name: "min_advance_days", label: "Notice required (days)", type: "number" }, { name: "max_consecutive_days", label: "Max days per application", type: "number" },
            { name: "applicable_to", label: "Applies to", type: "checks", options: EMP_TYPES },
            { name: "requires_document", label: "Supporting document required", type: "checkbox" }, { name: "is_active", label: "Active", type: "checkbox" },
          ]}
          toPayload={(v) => ({ ...v, annual_quota: v.annual_quota === "" ? null : v.annual_quota, max_consecutive_days: v.max_consecutive_days === "" ? null : v.max_consecutive_days })} />
      )}
      {tab === "leave-groups" && (
        <Crud endpoint="leave-groups" title="leave group" canEdit defaults={{ is_active: true, type_ids: [] }}
          columns={[{ key: "name", label: "Group" }, { key: "types", label: "Leave types", render: (r) => r.types.map((t) => t.leave_type_name).join(", ") || "—" }, { key: "description", label: "Description" }]}
          fields={[
            { name: "name", label: "Name", required: true, wide: true }, { name: "description", label: "Description", type: "textarea" },
            { name: "type_ids", label: "Leave types in this group", type: "checks", options: opts(leaveTypes.data) }, { name: "is_active", label: "Active", type: "checkbox" },
          ]}
          toForm={(r) => ({ ...r, type_ids: r.types.map((t) => String(t.leave_type)) })}
          toPayload={(v) => ({ name: v.name, description: v.description, is_active: v.is_active, types: (v.type_ids || []).map((id) => ({ leave_type: id })) })} />
      )}
      {tab === "departments" && (
        <Crud endpoint="departments" title="department" canEdit defaults={{ is_active: true }}
          columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "hod_email", label: "HOD" }, { key: "is_active", label: "Active", render: (r) => (r.is_active ? "Yes" : "No") }]}
          fields={[
            { name: "name", label: "Name", required: true }, { name: "code", label: "Code (used in CSV import)", required: true },
            ...(sa ? [{ name: "hod_user", label: "HOD (Super Admin only; 2FA becomes mandatory)", type: "select", wide: true, options: opts(users.data, (u) => `${u.name || u.email} (${ROLE_LABEL[u.role]})`) }] : []),
            { name: "is_active", label: "Active", type: "checkbox" },
          ]}
          toPayload={(v) => { const b = { name: v.name, code: v.code, is_active: v.is_active }; if (sa) b.hod_user = v.hod_user || null; return b; }} />
      )}
      {tab === "system" && <SystemTab />}
      {tab === "users" && <UsersTab />}
    </div>
  );
}
