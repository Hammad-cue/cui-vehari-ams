"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

const TZ = "Asia/Karachi";
export const fmtTime = (iso) => (iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: TZ }) : "—");
export const fmtDateTime = (iso) => (iso ? new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: TZ }) : "—");
export const hours = (m) => (m ? (m / 60).toFixed(1) : "0");
export const today = () => new Date().toLocaleDateString("en-CA", { timeZone: TZ });
export const daysAgo = (n) => new Date(Date.now() - n * 864e5).toLocaleDateString("en-CA", { timeZone: TZ });
export const fmtLongDate = (d = new Date()) => new Date(d).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: TZ });
export const pktHour = () => Number(new Date().toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: TZ }));
export const greeting = () => { const h = pktHour(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
export function ago(iso) {
  if (!iso) return "never";
  const s = Math.round((Date.now() - new Date(iso)) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return fmtDateTime(iso);
}

/** Ticks every `ms`; used for live clocks and "x min ago" labels. */
export function useNow(ms = 1000) {
  const [now, setNow] = useState(null); // null on the server render, so markup matches
  useEffect(() => { setNow(new Date()); const t = setInterval(() => setNow(new Date()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}

/** Number that eases up from 0 on first render. */
export function CountUp({ value, duration = 700 }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const target = Number(value) || 0;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(target); return; }
    let raf; const t0 = performance.now();
    const step = (t) => { const k = Math.min(1, (t - t0) / duration); setShown(Math.round(target * (1 - (1 - k) ** 3))); if (k < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return <>{shown}</>;
}

// Muted, distinguishable leave-type colours (no purple); assigned by code order so a type keeps its colour.
const LEAVE_PALETTE = ["#1d4f91", "#0f766e", "#b45309", "#be123c", "#4d7c0f", "#475569", "#0e7490", "#92400e"];
export const leaveColor = (codes, code) => LEAVE_PALETTE[Math.max(0, [...codes].sort().indexOf(code)) % LEAVE_PALETTE.length];

export function useLoad(fn, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true }));
    return fn().then((data) => setState({ data, error: null, loading: false }))
      .catch((e) => setState({ data: null, error: e.message, loading: false }));
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload(); }, [reload]);
  return { ...state, reload };
}

export function PageHeader({ title, subtitle, eyebrow, children }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-slate-200/80 pb-5">
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-1.5">{eyebrow}</div>}
        <h1 className="display text-[26px] leading-tight">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

export function SectionTitle({ children, aside }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-3">
      <h2 className="font-serif text-lg font-semibold">{children}</h2>
      {aside && <div className="text-sm">{aside}</div>}
    </div>
  );
}

export function Alert({ kind = "error", children }) {
  if (!children) return null;
  const cls = { error: "border-rose-200 bg-rose-50 text-rose-800 border-l-rose-600", ok: "border-emerald-200 bg-emerald-50 text-emerald-900 border-l-emerald-600", info: "border-brand-100 bg-brand-50 text-brand-900 border-l-brand-600" }[kind];
  return <div role={kind === "error" ? "alert" : "status"} className={`mb-3 rounded-lg border border-l-[3px] px-3.5 py-2.5 text-sm animate-fade ${cls}`}>{children}</div>;
}

export function Field({ label, children, className = "" }) {
  return <label className={`block ${className}`}><span className="label">{label}</span>{children}</label>;
}

// [dot colour, chip colours]
const TONE = {
  green: ["bg-emerald-600", "text-emerald-800 bg-emerald-50 ring-emerald-600/15"],
  amber: ["bg-amber-500", "text-amber-800 bg-amber-50 ring-amber-600/20"],
  red: ["bg-rose-600", "text-rose-800 bg-rose-50 ring-rose-600/15"],
  deep: ["bg-rose-900", "text-rose-950 bg-rose-100 ring-rose-900/20"],
  blue: ["bg-sky-600", "text-sky-800 bg-sky-50 ring-sky-600/15"],
  navy: ["bg-brand-700", "text-brand-800 bg-brand-50 ring-brand-700/15"],
  grey: ["bg-slate-400", "text-slate-600 bg-slate-50 ring-slate-400/20"],
};
const BADGE = {
  present: "green", approved: "green", ok: "green", online: "green", active: "green",
  half_day: "amber", pending: "amber", partial: "amber",
  absent: "red", rejected: "red", error: "red", offline: "red",
  full_absent_override: "deep", escalated: "navy", leave: "blue",
  holiday: "grey", weekend: "grey", cancelled: "grey", inactive: "grey", skipped: "grey",
};
export const STATUS_LABEL = { half_day: "Half day", full_absent_override: "Full absent (2× half)" };
export const STATUS_DOT = Object.fromEntries(Object.entries(BADGE).map(([k, t]) => [k, TONE[t][0]]));
export function Badge({ value }) {
  if (!value) return <span className="text-slate-400">—</span>;
  const [dot, cls] = TONE[BADGE[value] || "grey"];
  const label = STATUS_LABEL[value] || value.replaceAll("_", " ");
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset ${cls}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden />{label}
    </span>
  );
}

const PAGE = 50;

export function Table({ columns, rows, empty = "Nothing to show.", rowKey = (r) => r.id }) {
  const [limit, setLimit] = useState(PAGE);
  useEffect(() => setLimit(PAGE), [rows]); // new filter results start at the top again
  const more = (rows?.length || 0) - limit;
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200/80 bg-white shadow-card">
      <table className="min-w-full divide-y divide-slate-200">
        <thead className="bg-slate-50/70"><tr>{columns.map((c) => <th key={c.key} className="th">{c.label}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows?.length ? rows.slice(0, limit).map((r, i) => (
            <tr key={rowKey(r) ?? i} className="transition-colors hover:bg-brand-50/40">
              {columns.map((c) => <td key={c.key} className="td">{c.render ? c.render(r) : (r[c.key] ?? "—")}</td>)}
            </tr>
          )) : <tr><td className="td py-12 text-center text-slate-400" colSpan={columns.length}>{rows ? empty : <span className="animate-pulse">Loading…</span>}</td></tr>}
        </tbody>
      </table>
      {more > 0 && (
        <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5 text-sm text-slate-500">
          <span>Showing {limit} of {rows.length}</span>
          <button className="btn-quiet py-1" onClick={() => setLimit(limit + PAGE)}>Show {Math.min(more, PAGE)} more</button>
        </div>
      )}
    </div>
  );
}

export function Modal({ title, open, onClose, children, wide }) {
  useEffect(() => {
    if (!open) return;
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-brand-950/40 p-4 pt-16 backdrop-blur-[2px] animate-fade" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} className={`w-full ${wide ? "max-w-4xl" : "max-w-lg"} rounded-xl bg-white shadow-pop animate-rise`} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <h2 className="font-serif text-lg font-semibold">{title}</h2>
          <button className="text-xl leading-none text-slate-400 hover:text-slate-700" onClick={onClose} aria-label="Close">×</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

/** Renders inputs from a field spec: {name, label, type: text|number|time|date|email|checkbox|select|checks|textarea, options}. */
export function FormFields({ fields, values, set }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {fields.map((f) => {
        const v = values[f.name];
        const onChange = (val) => set({ ...values, [f.name]: val });
        if (f.type === "checkbox") {
          return (
            <label key={f.name} className="flex items-center gap-2 text-sm sm:col-span-2">
              <input type="checkbox" checked={!!v} onChange={(e) => onChange(e.target.checked)} /> {f.label}
            </label>
          );
        }
        if (f.type === "checks") {
          return (
            <fieldset key={f.name} className="sm:col-span-2">
              <legend className="label">{f.label}</legend>
              <div className="flex flex-wrap gap-3">
                {f.options.map((o) => (
                  <label key={o.value} className="flex items-center gap-1.5 text-sm">
                    <input type="checkbox" checked={(v || []).includes(o.value)}
                      onChange={(e) => onChange(e.target.checked ? [...(v || []), o.value] : (v || []).filter((x) => x !== o.value))} />
                    {o.label}
                  </label>
                ))}
              </div>
            </fieldset>
          );
        }
        return (
          <Field key={f.name} label={f.label} className={f.wide || f.type === "textarea" ? "sm:col-span-2" : ""}>
            {f.type === "select" ? (
              <select className="input" value={v ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} required={f.required}>
                <option value="">{f.placeholder || "—"}</option>
                {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            ) : f.type === "textarea" ? (
              <textarea className="input" rows={3} value={v ?? ""} onChange={(e) => onChange(e.target.value)} required={f.required} />
            ) : (
              <input className="input" type={f.type || "text"} value={v ?? ""} required={f.required} step={f.type === "time" ? 60 : undefined}
                onChange={(e) => onChange(e.target.value)} disabled={f.disabled} />
            )}
          </Field>
        );
      })}
    </div>
  );
}

export function FormModal({ title, open, onClose, fields, initial, onSubmit, submitLabel = "Save" }) {
  const [values, setValues] = useState(initial || {});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Reset only when (re)opened, so inline `initial` objects don't wipe what the user is typing.
  useEffect(() => { if (open) { setValues(initial || {}); setError(""); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try { await onSubmit(values); onClose(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={title} open={open} onClose={onClose}>
      <form onSubmit={submit}>
        <Alert>{error}</Alert>
        <FormFields fields={fields} values={values} set={setValues} />
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** List + add/edit for a REST collection. */
export function Crud({ endpoint, columns, fields, canEdit, defaults = {}, toPayload = (v) => v, toForm = (r) => r, title = "item" }) {
  const { data, error, reload } = useLoad(() => api(endpoint), [endpoint]);
  const [editing, setEditing] = useState(null);
  const save = async (v) => {
    const body = toPayload(v);
    await (v.id ? api(`${endpoint}/${v.id}`, { method: "PATCH", body }) : api(endpoint, { method: "POST", body }));
    reload();
  };
  const cols = canEdit ? [...columns, { key: "_edit", label: "", render: (r) => <button className="link" onClick={() => setEditing(toForm(r))}>Edit</button> }] : columns;
  return (
    <div>
      <Alert>{error}</Alert>
      {canEdit && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setEditing(defaults)}>Add {title}</button></div>}
      <Table columns={cols} rows={data} />
      <FormModal title={editing?.id ? `Edit ${title}` : `Add ${title}`} open={!!editing} onClose={() => setEditing(null)}
        fields={fields} initial={editing} onSubmit={save} />
    </div>
  );
}

export function Tabs({ tabs, active, onChange }) {
  return (
    <div className="mb-5 flex flex-wrap gap-1 border-b border-slate-200" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)} role="tab" aria-selected={active === t.key}
          className={`-mb-px border-b-2 px-3.5 py-2.5 text-sm font-medium transition ${active === t.key ? "border-brand-900 text-brand-950" : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800"}`}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label, value, tone = "brand", href, hint }) {
  const tones = { brand: "text-brand-950", green: "text-emerald-700", amber: "text-amber-700", red: "text-rose-700", sky: "text-sky-700" };
  const body = (
    <>
      <div className="eyebrow">{label}</div>
      <div className={`mt-2 font-serif text-[30px] font-semibold leading-none tabular-nums ${tones[tone]}`}>
        {typeof value === "number" ? <CountUp value={value} /> : value ?? "—"}
      </div>
      {hint && <div className="mt-1.5 text-xs text-slate-500">{hint}</div>}
    </>
  );
  return href
    ? <a href={href} className="card block transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-pop">{body}</a>
    : <div className="card">{body}</div>;
}

/** Days of the month laid out Monday-first, padded with nulls. */
export function monthGrid(year, month) {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const pad = (first.getUTCDay() + 6) % 7;
  const cells = Array(pad).fill(null);
  for (let d = 1; d <= days; d++) cells.push(`${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`);
  while (cells.length % 7) cells.push(null);
  return cells;
}
