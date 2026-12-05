"use client";
import { useState } from "react";
import { api, download, qs } from "@/lib/api";
import { Alert, Field, PageHeader, Table, today, useLoad } from "@/components/ui";

const REPORTS = [
  ["monthly-summary", "Monthly attendance summary"], ["daily-sheet", "Daily attendance sheet (uses 'From' date)"],
  ["late-arrivals", "Late arrivals"], ["early-departures", "Early departures"], ["absentees", "Absent employees"],
  ["leave-balances", "Leave balances (year of 'From')"], ["correction-history", "Correction request history"],
];

export default function ReportsPage() {
  const depts = useLoad(() => api("departments"));
  const [f, setF] = useState({ kind: "monthly-summary", from: today().slice(0, 8) + "01", to: today(), department: "" });
  const [result, setResult] = useState(null);
  const [hidden, setHidden] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const params = (extra = {}) => qs({ from: f.from, to: f.to, department: f.department, ...extra });

  const run = async (e) => {
    e?.preventDefault();
    setBusy(true);
    setError("");
    try { setResult(await api(`reports/${f.kind}?${params()}`)); setHidden([]); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  const visible = result?.columns.filter((c) => !hidden.includes(c.key)) || [];
  const exportAs = (format) => download(`reports/${f.kind}?${params({ export: format, columns: visible.map((c) => c.key).join(",") })}`).catch((e) => setError(e.message));

  return (
    <div>
      <PageHeader eyebrow="Administration" title="Reports" subtitle="Department filter uses the department each employee was in on the record's date." />
      <form className="card mb-4 grid grid-cols-1 gap-3 md:grid-cols-5" onSubmit={run}>
        <Field label="Report" className="md:col-span-2">
          <select className="input" value={f.kind} onChange={(e) => { setF({ ...f, kind: e.target.value }); setResult(null); }}>
            {REPORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label="From"><input className="input" type="date" required value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" required value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></Field>
        <Field label="Department">
          <select className="input" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
            <option value="">All</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </Field>
        <div className="flex flex-wrap gap-2 md:col-span-5">
          <button className="btn-primary" disabled={busy}>{busy ? "Running…" : "Run report"}</button>
          {result && <><button type="button" className="btn-ghost" onClick={() => exportAs("xlsx")}>Export Excel</button><button type="button" className="btn-ghost" onClick={() => exportAs("csv")}>Export CSV</button></>}
        </div>
      </form>
      <Alert>{error}</Alert>
      {result && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
            <span className="font-serif text-base font-semibold text-brand-950">{result.title} · {result.rows.length} rows</span>
            <span className="text-slate-500">Columns:</span>
            {result.columns.map((c) => (
              <label key={c.key} className="flex items-center gap-1">
                <input type="checkbox" checked={!hidden.includes(c.key)} onChange={(e) => setHidden(e.target.checked ? hidden.filter((h) => h !== c.key) : [...hidden, c.key])} />{c.label}
              </label>
            ))}
          </div>
          <Table columns={visible} rows={result.rows} rowKey={(r) => JSON.stringify(r)} empty="No rows for these filters." />
        </>
      )}
    </div>
  );
}
