"use client";
import Link from "next/link";
import { useEffect } from "react";
import { api } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { Alert, Badge, CountUp, PageHeader, SectionTitle, ago, fmtLongDate, fmtTime, greeting, hours, useLoad, useNow } from "@/components/ui";
import { Bar, DayTimeline, HISTORY_LEGEND, HistoryGrid, Legend, Ring, SERIES, TrendChart } from "@/components/charts";

function LiveTag({ at }) {
  useNow(15000); // re-render so "x min ago" stays honest
  return (
    <span className="inline-flex items-center gap-2 text-xs text-slate-500">
      <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-40" /><span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-600" /></span>
      Live · updated {ago(at)}
    </span>
  );
}

function Attention({ items }) {
  return (
    <div className="card flex flex-col p-0">
      <div className="border-b border-slate-100 px-5 py-4"><h2 className="font-serif text-lg font-semibold">Needs attention</h2></div>
      <ul className="flex-1 divide-y divide-slate-100">
        {items.map((it) => (
          <li key={it.label}>
            <Link href={it.href} className="group flex items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-brand-50/50">
              <span>
                <span className="block text-sm font-medium text-slate-800">{it.label}</span>
                <span className="block text-xs text-slate-500">{it.hint}</span>
              </span>
              <span className={`font-serif text-2xl font-semibold tabular-nums ${it.value ? it.tone : "text-slate-300"}`}><CountUp value={it.value} /></span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PunchFeed({ punches }) {
  return (
    <div className="card p-0">
      <div className="flex items-baseline justify-between border-b border-slate-100 px-5 py-4">
        <h2 className="font-serif text-lg font-semibold">Latest punches</h2>
        <span className="text-xs text-slate-500">from the machines</span>
      </div>
      {punches.length ? (
        <ol className="divide-y divide-slate-100">
          {punches.map((p, i) => (
            <li key={p.id} className="flex items-center gap-3 px-5 py-2.5 animate-rise" style={{ animationDelay: `${i * 40}ms` }}>
              <span className="w-12 shrink-0 font-mono text-sm tabular-nums text-brand-950">{fmtTime(p.time)}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-slate-800">{p.employee}</span>
                <span className="block truncate text-xs text-slate-500">{p.device || "—"} · {new Date(p.time).toLocaleDateString("en-GB", { timeZone: "Asia/Karachi", day: "numeric", month: "short" })}</span>
              </span>
              <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${p.source === "sdk_pull" ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-slate-600"}`}>{p.source === "sdk_pull" ? "SDK" : p.source}</span>
            </li>
          ))}
        </ol>
      ) : <p className="px-5 py-10 text-center text-sm text-slate-500">No punches yet. Try the <Link className="link" href="/devices">machine simulator</Link>.</p>}
    </div>
  );
}

function Devices({ devices }) {
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {devices.map((d) => (
        <Link key={d.id} href="/devices" className="card block p-4 transition hover:border-brand-300">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate font-medium text-slate-900">{d.name}</div>
              <div className="font-mono text-xs text-slate-500">{d.ip_address || "no IP"}:{d.port}</div>
            </div>
            <Badge value={d.online ? "online" : "offline"} />
          </div>
          <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
            <div><dt className="text-slate-400">Last push</dt><dd className="text-slate-700">{ago(d.last_push_at)}</dd></div>
            <div><dt className="text-slate-400">Last SDK pull</dt><dd className="text-slate-700">{ago(d.last_sync_at)}</dd></div>
          </dl>
          {d.on_machine_only > 0 && <div className="mt-3 rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900">{d.on_machine_only} punch(es) waiting on the machine</div>}
        </Link>
      ))}
    </div>
  );
}

function StaffDashboard({ user, data }) {
  const c = data.counts;
  const expected = Math.max(0, c.employees - c.on_leave);
  const attention = [
    { label: "Leave awaiting your decision", hint: "HOD and HR steps", value: data.my_leave_approvals, href: "/approvals", tone: "text-amber-700" },
    { label: "Corrections awaiting you", hint: "Within the 5 working-day window", value: data.my_corrections, href: "/approvals", tone: "text-amber-700" },
    ...("overdue_corrections" in data ? [
      { label: "Overdue corrections", hint: "Past deadline, escalating to admin", value: data.overdue_corrections, href: "/corrections", tone: "text-rose-700" },
      { label: "Leave pending over 3 days", hint: "Across all approvers", value: data.stale_leaves, href: "/approvals", tone: "text-rose-700" },
    ] : []),
  ];
  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <div className="flex items-baseline justify-between">
            <h2 className="font-serif text-lg font-semibold">{is(user, "hod") ? "Your department today" : "Campus today"}</h2>
            <Link href="/attendance" className="link text-sm">Open attendance</Link>
          </div>
          {data.day_off && (
            <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-600">
              <b className="font-medium text-slate-800">{data.day_off}.</b> No attendance is expected today; anyone who punches in is shown below.
            </p>
          )}
          <div className="mt-5 flex flex-col items-center gap-8 sm:flex-row">
            <Ring value={c.checked_in} total={data.day_off ? c.employees : expected} />
            <dl className="grid w-full flex-1 grid-cols-2 gap-x-6 gap-y-5">
              {[
                ["Checked in", c.checked_in, "bg-brand-800"],
                ["Late arrivals", c.late, "bg-amber-500"],
                ["On leave", c.on_leave, "bg-sky-500"],
                ["Not in yet", data.day_off ? 0 : Math.max(0, c.not_in), "bg-rose-400"],
              ].map(([l, v, dot]) => (
                <div key={l} className="border-l-2 border-slate-100 pl-4">
                  <dt className="flex items-center gap-2 text-xs font-medium text-slate-500"><span className={`h-2 w-2 rounded-full ${dot}`} />{l}</dt>
                  <dd className="mt-1 font-serif text-[28px] font-semibold leading-none tabular-nums text-brand-950"><CountUp value={v} /></dd>
                </div>
              ))}
              <div className="col-span-2 text-xs text-slate-500">{c.employees} active employees · {data.day_off ? "none" : expected} expected today</div>
            </dl>
          </div>
        </div>
        <Attention items={attention} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="card flex flex-col lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
            <h2 className="font-serif text-lg font-semibold">Last 14 days</h2>
            <Legend items={SERIES} />
          </div>
          <TrendChart days={data.trend} />
        </div>
        <PunchFeed punches={data.recent_punches} />
      </div>

      {data.departments && (
        <div className="card">
          <h2 className="mb-4 font-serif text-lg font-semibold">By department</h2>
          <ul className="grid gap-x-8 gap-y-3.5 sm:grid-cols-2 lg:grid-cols-4">
            {data.departments.map((d) => (
              <li key={d.name}>
                <div className="mb-1 flex justify-between gap-2 text-sm"><span className="truncate text-slate-700">{d.name}</span><span className="tabular-nums text-slate-500">{d.in}/{d.total}</span></div>
                <Bar value={d.in} total={d.total} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.devices && (
        <div>
          <SectionTitle aside={<Link href="/devices" className="link">Simulator and sync</Link>}>Biometric machines</SectionTitle>
          <Devices devices={data.devices} />
        </div>
      )}
    </div>
  );
}

function EmployeeDashboard({ data }) {
  const balances = useLoad(() => api("leave-balances"));
  const t = data.today_record;
  const w = data.week || { minutes: 0, target_minutes: 0 };
  const left = Math.max(0, w.target_minutes - w.minutes);
  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="font-serif text-lg font-semibold">Today</h2>
              <p className="text-xs text-slate-500">Check-in window {data.rule.day_start}–{data.rule.late_after} · leave after {data.rule.early_before}</p>
            </div>
            {t ? <Badge value={t.status} /> : <span className="text-sm text-slate-500">No punch yet</span>}
          </div>
          <div className="mt-5 grid grid-cols-3 gap-4 border-b border-slate-100 pb-5">
            {[["Check-in", fmtTime(t?.check_in)], ["Check-out", fmtTime(t?.check_out)], ["Worked", `${hours(t?.worked_minutes)} h`]].map(([l, v]) => (
              <div key={l}><div className="eyebrow">{l}</div><div className="mt-1.5 font-mono text-2xl font-medium tabular-nums text-brand-950">{v}</div></div>
            ))}
          </div>
          <div className="mt-6"><DayTimeline rule={data.rule} record={t} punches={data.today_punches} /></div>
          {t?.late_flag && ["half_day", "full_absent_override"].includes(t.status) && <p className="mt-3 text-xs text-amber-800">Arrived after {data.rule.late_after}: this counts as a half day. Two half days in a week become a full absence.</p>}
        </div>
        <div className="card">
          <h2 className="font-serif text-lg font-semibold">This week</h2>
          <div className="mt-4 flex items-baseline gap-1.5">
            <span className="font-serif text-[40px] font-semibold leading-none tabular-nums text-brand-950">{hours(w.minutes)}</span>
            <span className="text-sm text-slate-500">of {hours(w.target_minutes)} h</span>
          </div>
          <div className="mt-4"><Bar value={w.minutes} total={w.target_minutes} height={8} /></div>
          <p className="mt-3 text-xs text-slate-500">{left ? `${hours(left)} h to reach this week’s target.` : "Weekly target reached."}</p>
          <dl className="mt-5 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-sm">
            {[["Present", "present"], ["Half day", "half_day"], ["On leave", "leave"], ["Absent", "absent"]].map(([l, k]) => (
              <div key={k}><dt className="text-xs text-slate-500">{l} this month</dt><dd className="font-serif text-xl font-semibold tabular-nums">{data.month?.[k] ?? 0}</dd></div>
            ))}
          </dl>
        </div>
      </div>

      <div className="card">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
          <h2 className="font-serif text-lg font-semibold">Last 16 weeks</h2>
          <Legend items={HISTORY_LEGEND} />
        </div>
        <HistoryGrid start={data.history_start} history={data.history} today={data.today} />
      </div>

      <div>
        <SectionTitle aside={<Link className="link" href="/leave">Apply for leave</Link>}>Leave balance</SectionTitle>
        <div className="grid gap-4 sm:grid-cols-3">
          {(balances.data || []).map((b) => {
            const quota = Number(b.opening) + Number(b.accrued);
            return (
              <div key={b.leave_type} className="card">
                <div className="flex items-baseline justify-between"><span className="eyebrow">{b.name}</span><span className="font-mono text-xs text-slate-400">{b.code}</span></div>
                <div className="mt-2 font-serif text-[30px] font-semibold leading-none tabular-nums text-brand-950">{b.unlimited ? "—" : Number(b.available)}<span className="ml-1 font-sans text-sm font-normal text-slate-500">{b.unlimited ? "no limit" : `of ${quota} days`}</span></div>
                {!b.unlimited && <div className="mt-3"><Bar value={Number(b.available)} total={quota} color="#3b8fc4" /></div>}
                {Number(b.pending) > 0 && <div className="mt-2 text-xs text-amber-800">{Number(b.pending)} day(s) awaiting approval</div>}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const { data, error, reload } = useLoad(() => api("dashboard").then((d) => ({ ...d, at: new Date().toISOString() })));
  useEffect(() => { const t = setInterval(reload, 30000); return () => clearInterval(t); }, [reload]);
  const name = (user.employee?.name || user.email).split(" ")[0];
  const scope = user.role === "employee" ? "Your attendance" : is(user, "hod") ? `${user.employee?.department || "Department"} overview` : "Campus overview";

  return (
    <div>
      <PageHeader eyebrow={`${scope} · ${fmtLongDate()}`} title={`${greeting()}, ${name}`}>
        {data && <LiveTag at={data.at} />}
      </PageHeader>
      <Alert>{error}</Alert>
      {!data ? <div className="grid gap-6 lg:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="card h-56 animate-pulse bg-slate-50" />)}</div>
        : user.role === "employee" ? (data.week ? <EmployeeDashboard data={data} /> : <Alert kind="info">Your login is not linked to an employee record yet. Ask HR to link it.</Alert>)
          : <StaffDashboard user={user} data={data} />}
    </div>
  );
}
