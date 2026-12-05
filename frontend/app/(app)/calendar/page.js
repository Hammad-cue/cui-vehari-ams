"use client";
import { useMemo, useState } from "react";
import { api, qs } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { Alert, Badge, Modal, PageHeader, leaveColor, monthGrid, today, useLoad } from "@/components/ui";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const monthName = (ym) => new Date(`${ym}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const shiftMonth = (ym, n) => { const [y, m] = ym.split("-").map(Number); const d = new Date(Date.UTC(y, m - 1 + n, 1)); return d.toISOString().slice(0, 7); };
const longDay = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const firstName = (n) => n.split(" ")[0];

function Chip({ leave, color, compact }) {
  const pending = leave.status === "pending";
  return (
    <div title={`${leave.name} · ${leave.type}${pending ? " (pending)" : ""}`}
      className={`flex items-center gap-1 truncate rounded px-1.5 py-[3px] text-[11px] leading-tight ${pending ? "border border-dashed bg-white" : "text-white"}`}
      style={pending ? { borderColor: color, color } : { background: color }}>
      <span className="hidden truncate font-medium sm:inline">{compact ? firstName(leave.name) : leave.name}</span>
      <span className="mx-auto shrink-0 font-mono text-[10px] opacity-80 sm:ml-auto sm:mr-0">{leave.code}</span>
    </div>
  );
}

function MonthView({ data, byDay, codes, onPick }) {
  const [y, m] = data.month.split("-").map(Number);
  const cells = monthGrid(y, m);
  const weekend = new Set(data.weekends);
  const holidays = Object.fromEntries(data.holidays.map((h) => [h.date, h]));
  const now = today();
  const size = data.team.length;
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200/80 bg-white shadow-card">
      <div className="grid grid-cols-7 border-b border-slate-200 bg-slate-50/70">
        {WEEKDAYS.map((d, i) => <div key={d} className={`px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.08em] ${i > 4 ? "text-slate-400" : "text-slate-500"}`}>{d}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {cells.map((iso, i) => {
          if (!iso) return <div key={`pad${i}`} className="min-h-[4.5rem] border-b border-r border-slate-100 bg-slate-50/40 sm:min-h-[7.5rem]" />;
          const away = byDay[iso] || [];
          const off = weekend.has(iso) || (holidays[iso] && !holidays[iso].optional);
          const approved = away.filter((l) => l.status === "approved").length;
          const available = size - approved;
          return (
            <button key={iso} onClick={() => onPick(iso)}
              className={`group relative flex min-h-[4.5rem] flex-col gap-1 border-b border-r border-slate-100 p-1 text-left sm:min-h-[7.5rem] sm:p-2 transition hover:bg-brand-50/40 focus-visible:z-10 ${off ? "bg-slate-50/80" : ""}`}
              style={off ? { backgroundImage: "repeating-linear-gradient(135deg, transparent 0 7px, rgba(148,163,184,.10) 7px 8px)" } : undefined}>
              <div className="flex items-center justify-between">
                <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs tabular-nums ${iso === now ? "bg-brand-900 font-semibold text-white ring-2 ring-gold-400 ring-offset-1" : off ? "text-slate-400" : "font-medium text-slate-700"}`}>{Number(iso.slice(8))}</span>
                {!off && size > 0 && away.length > 0 && <span className="hidden text-[10px] tabular-nums text-slate-400 sm:inline">{available}/{size} in</span>}
              </div>
              {holidays[iso] && <div className="hidden truncate text-[11px] font-medium text-slate-600 sm:block">{holidays[iso].name}</div>}
              <div className="flex flex-col gap-0.5">
                {away.slice(0, 3).map((l) => <Chip key={l.id} leave={l} color={leaveColor(codes, l.code)} compact />)}
                {away.length > 3 && <span className="px-1 text-[11px] font-medium text-brand-700">+{away.length - 3} more</span>}
              </div>
              {!off && size > 0 && away.length > 0 && (
                <div className="mt-auto h-1 overflow-hidden rounded-full bg-slate-100" aria-hidden>
                  <div className="h-full rounded-full" style={{ width: `${(available / size) * 100}%`, background: available / size < 0.7 ? "#d29b2c" : "#1f6f4a" }} />
                </div>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function TeamView({ data, codes, onPick, grouped }) {
  const [y, m] = data.month.split("-").map(Number);
  const days = monthGrid(y, m).filter(Boolean);
  const weekend = new Set(data.weekends);
  const holidays = new Set(data.holidays.filter((h) => !h.optional).map((h) => h.date));
  const now = today();
  const rows = data.team.map((e) => ({ ...e, leaves: data.leaves.filter((l) => l.employee === e.id) }));
  const away = rows.filter((r) => r.leaves.length);
  const [onlyAway, setOnlyAway] = useState(away.length > 0 && rows.length > 15);
  const shown = onlyAway ? away : rows;
  const col = (iso) => days.indexOf(iso);
  let lastDept = null;
  return (
    <div>
      <label className="mb-3 inline-flex items-center gap-2 text-sm text-slate-600">
        <input type="checkbox" checked={onlyAway} onChange={(e) => setOnlyAway(e.target.checked)} /> Only people with leave this month ({away.length})
      </label>
      <div className="overflow-x-auto rounded-xl border border-slate-200/80 bg-white shadow-card">
        <div className="min-w-max">
          <div className="sticky top-0 z-[1] flex border-b border-slate-200 bg-slate-50/90">
            <div className="sticky left-0 z-[2] w-52 shrink-0 border-r border-slate-200 bg-slate-50 px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">Employee</div>
            {days.map((iso) => (
              <button key={iso} onClick={() => onPick(iso)}
                className={`w-8 shrink-0 py-1.5 text-center text-[10px] leading-tight ${iso === now ? "bg-brand-900 text-white" : weekend.has(iso) || holidays.has(iso) ? "text-slate-300" : "text-slate-500"}`}>
                <div className="uppercase">{WEEKDAYS[(new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7].slice(0, 2)}</div>
                <div className="font-semibold tabular-nums">{Number(iso.slice(8))}</div>
              </button>
            ))}
          </div>
          {shown.map((r) => {
            const header = grouped && r.department !== lastDept;
            lastDept = r.department;
            return (
              <div key={r.id}>
                {header && <div className="sticky left-0 border-b border-slate-100 bg-white px-4 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-brand-700">{r.department || "No department"}</div>}
                <div className="group relative flex border-b border-slate-100 hover:bg-brand-50/30">
                  <div className="sticky left-0 z-[1] w-52 shrink-0 border-r border-slate-100 bg-white px-4 py-2 group-hover:bg-brand-50/60">
                    <div className="truncate text-sm text-slate-800">{r.name}</div>
                    <div className="font-mono text-[10px] text-slate-400">{r.emp_no}</div>
                  </div>
                  <div className="relative flex">
                    {days.map((iso) => <div key={iso} className={`h-12 w-8 shrink-0 border-r border-slate-50 ${weekend.has(iso) || holidays.has(iso) ? "bg-slate-50" : ""} ${iso === now ? "bg-brand-50" : ""}`} />)}
                    {r.leaves.map((l) => {
                      const s = Math.max(0, col(l.from < days[0] ? days[0] : l.from));
                      const e = col(l.to > days[days.length - 1] ? days[days.length - 1] : l.to);
                      const color = leaveColor(codes, l.code);
                      const pending = l.status === "pending";
                      return (
                        <div key={l.id} title={`${l.type} · ${l.from} → ${l.to}${pending ? " (pending)" : ""}`}
                          className={`absolute top-2.5 flex h-7 origin-left animate-growx items-center overflow-hidden rounded-md px-1.5 text-[10px] font-semibold ${pending ? "border border-dashed bg-white" : "text-white"}`}
                          style={{ left: s * 32 + 2, width: (e - s + 1) * 32 - 4, ...(pending ? { borderColor: color, color } : { background: color }) }}>
                          {l.code}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            );
          })}
          {!shown.length && <div className="px-4 py-10 text-center text-sm text-slate-500">Nobody in this view.</div>}
        </div>
      </div>
    </div>
  );
}

export default function CalendarPage() {
  const { user } = useAuth();
  const [month, setMonth] = useState(today().slice(0, 7));
  const [dept, setDept] = useState("");
  const [view, setView] = useState("month");
  const [picked, setPicked] = useState(null);
  const admin = is(user, "super_admin", "hr_admin");
  const depts = useLoad(() => (admin ? api("departments") : Promise.resolve([])), [admin]);
  const { data, error } = useLoad(() => api(`leaves/calendar?${qs({ month, department: dept })}`), [month, dept]);

  const { byDay, codes, stats } = useMemo(() => {
    const byDay = {}, codes = new Set();
    if (!data) return { byDay, codes, stats: null };
    const weekend = new Set(data.weekends), hol = new Set(data.holidays.filter((h) => !h.optional).map((h) => h.date));
    for (const l of data.leaves) {
      codes.add(l.code);
      for (let d = new Date(`${l.from}T00:00:00Z`); d <= new Date(`${l.to}T00:00:00Z`); d = new Date(d.getTime() + 864e5)) {
        const iso = d.toISOString().slice(0, 10);
        if (iso >= data.start && iso <= data.end && !weekend.has(iso) && !hol.has(iso)) (byDay[iso] ||= []).push(l);
      }
    }
    const busiest = Object.entries(byDay).sort((a, b) => b[1].length - a[1].length)[0];
    return { byDay, codes, stats: {
      people: new Set(data.leaves.filter((l) => l.status === "approved").map((l) => l.employee)).size,
      pending: data.leaves.filter((l) => l.status === "pending").length,
      busiest, holidays: data.holidays.length,
    } };
  }, [data]);

  const types = data ? [...new Map(data.leaves.map((l) => [l.code, l.type])).entries()] : [];
  const scope = admin ? (dept ? depts.data?.find((d) => String(d.id) === dept)?.name : "All departments") : user.employee?.department || "Your team";

  return (
    <div>
      <PageHeader eyebrow={`Leave calendar · ${scope || ""}`} title={monthName(month)}
        subtitle={is(user, "employee") ? "Approved leave in your department, plus your own pending requests." : "Who is away, and when. Dashed entries are still awaiting approval."}>
        <div className="segmented" role="group" aria-label="View">
          <button aria-pressed={view === "month"} onClick={() => setView("month")}>Month</button>
          <button aria-pressed={view === "team"} onClick={() => setView("team")}>Team</button>
        </div>
      </PageHeader>

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-lg border border-slate-300 bg-white">
          <button className="px-3 py-1.5 text-sm text-slate-600 hover:text-brand-900" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Previous month">‹ Prev</button>
          <button className="border-x border-slate-300 px-3 py-1.5 text-sm font-medium text-brand-900 hover:bg-brand-50" onClick={() => setMonth(today().slice(0, 7))}>Today</button>
          <button className="px-3 py-1.5 text-sm text-slate-600 hover:text-brand-900" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Next month">Next ›</button>
        </div>
        {admin && (
          <select className="input w-auto py-1.5" value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
            <option value="">All departments</option>
            {(depts.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
        <div className="ml-auto flex flex-wrap gap-3 text-xs text-slate-600">
          {types.map(([code, name]) => <span key={code} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: leaveColor(codes, code) }} />{name}</span>)}
          <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm border border-dashed border-slate-500" />Pending</span>
        </div>
      </div>

      <Alert>{error}</Alert>
      {stats && (
        <dl className="mb-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-slate-200/80 bg-slate-200/80 shadow-card md:grid-cols-4">
          {[
            ["Working days", data.working_days, `${data.team.length} people in view`],
            ["People on leave", stats.people, stats.pending ? `${stats.pending} request(s) pending` : "all requests decided"],
            ["Busiest day", stats.busiest ? stats.busiest[1].length : 0, stats.busiest ? longDay(stats.busiest[0]) : "nobody away"],
            ["Holidays", stats.holidays, data.holidays.map((h) => h.name).join(", ") || "none this month"],
          ].map(([l, v, hint]) => (
            <div key={l} className="bg-white px-5 py-4">
              <dt className="eyebrow">{l}</dt>
              <dd className="mt-1.5 font-serif text-[26px] font-semibold leading-none tabular-nums text-brand-950">{v}</dd>
              <dd className="mt-1 truncate text-xs text-slate-500" title={hint}>{hint}</dd>
            </div>
          ))}
        </dl>
      )}

      {!data ? <div className="card h-96 animate-pulse bg-slate-50" />
        : view === "month" ? <MonthView data={data} byDay={byDay} codes={codes} onPick={setPicked} />
          : <TeamView key={data.month + dept} data={data} codes={codes} onPick={setPicked} grouped={admin && !dept} />}

      <Modal title={picked ? longDay(picked) : ""} open={!!picked} onClose={() => setPicked(null)}>
        {picked && data && (() => {
          const away = byDay[picked] || [];
          const hol = data.holidays.find((h) => h.date === picked);
          const off = data.weekends.includes(picked);
          const approved = away.filter((l) => l.status === "approved").length;
          return (
            <div>
              {hol && <Alert kind="info">{hol.name}{hol.optional ? " (optional holiday)" : " — public holiday"}</Alert>}
              {off && !hol && <p className="mb-3 text-sm text-slate-500">Weekend.</p>}
              {!off && (!hol || hol.optional) && (
                <p className="mb-4 text-sm text-slate-600"><b className="font-serif text-lg text-brand-950">{data.team.length - approved}</b> of {data.team.length} available · {away.length} away</p>
              )}
              {away.length ? (
                <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
                  {away.map((l) => (
                    <li key={l.id} className="flex items-center gap-3 px-3 py-2.5">
                      <span className="h-8 w-1 rounded-full" style={{ background: leaveColor(codes, l.code) }} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-slate-800">{l.name}</span>
                        <span className="block text-xs text-slate-500">{l.type} · {l.from === l.to ? l.from : `${l.from} → ${l.to}`} · {l.days} day(s)</span>
                      </span>
                      <Badge value={l.status} />
                    </li>
                  ))}
                </ul>
              ) : !off && <p className="text-sm text-slate-500">Nobody is on leave.</p>}
            </div>
          );
        })()}
      </Modal>
    </div>
  );
}
