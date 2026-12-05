"use client";
import { useEffect, useRef, useState } from "react";
import { CountUp, STATUS_LABEL, hours } from "@/components/ui";

const TZ = "Asia/Karachi";
export const SERIES = [
  { key: "present", label: "Present", color: "#153f7a" },
  { key: "half", label: "Half day", color: "#d29b2c" },
  { key: "leave", label: "On leave", color: "#3b8fc4" },
  { key: "absent", label: "Absent", color: "#d9546b" },
];
const short = (iso, opts) => new Date(`${iso}T00:00:00+05:00`).toLocaleDateString("en-GB", { timeZone: TZ, ...opts });
const toMin = (iso) => { const [h, m] = new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }).split(":"); return +h * 60 + +m; };
const hm = (s) => { const [h, m] = s.split(":"); return +h * 60 + +m; };
const label = (min) => `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;

export function Legend({ items }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
      {items.map((s) => <span key={s.label} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.label}</span>)}
    </div>
  );
}

/** Share of expected staff who have checked in today. */
export function Ring({ value, total, size = 148 }) {
  const r = 58, c = 2 * Math.PI * r;
  const pct = total ? value / total : 0;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 140 140" className="h-full w-full -rotate-90" role="img" aria-label={`${value} of ${total} checked in`}>
        <circle cx="70" cy="70" r={r} fill="none" stroke="#e8edf5" strokeWidth="10" />
        <circle cx="70" cy="70" r={r} fill="none" stroke="#153f7a" strokeWidth="10" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - pct)} style={{ transition: "stroke-dashoffset 1s cubic-bezier(.2,.7,.2,1)" }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <div className="font-serif text-[34px] font-semibold leading-none text-brand-950"><CountUp value={Math.round(pct * 100)} /><span className="text-xl">%</span></div>
        <div className="mt-1 text-xs text-slate-500 tabular-nums">{value} of {total}</div>
      </div>
    </div>
  );
}

/** 14-day stacked bars. Weekends and holidays are drawn as a short grey stub. */
export function TrendChart({ days }) {
  const [hover, setHover] = useState(null);
  const box = useRef(null);
  const [[W, H], setSize] = useState([680, 210]); // drawn at the real pixel size so labels never shrink
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setSize([Math.max(280, Math.round(e.contentRect.width)), Math.max(210, Math.round(e.contentRect.height))]));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  const top = 12, bottom = 34, left = 28;
  const max = Math.max(1, ...days.map((d) => SERIES.reduce((a, s) => a + d[s.key], 0)));
  const step = (W - left) / days.length, bw = Math.min(28, step * 0.58);
  const y = (v) => ((H - top - bottom) * v) / max;
  const ticks = [0, Math.round(max / 2), max];
  const h = hover != null ? days[hover] : null;
  return (
    // fills the space its card gives it (min 210px); the svg is absolute so it never props the box open
    <div className="relative min-h-[210px] flex-1" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="absolute inset-0 block max-w-full" role="img" aria-label="Attendance over the last 14 days" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={left} x2={W} y1={H - bottom - y(t)} y2={H - bottom - y(t)} stroke="#e2e8f0" strokeDasharray={t ? "3 4" : ""} />
            <text x={left - 8} y={H - bottom - y(t) + 4} textAnchor="end" className="fill-slate-400 text-[10px] tabular-nums">{t}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = left + i * step + (step - bw) / 2;
          let acc = 0;
          const isToday = i === days.length - 1;
          return (
            <g key={d.date} onMouseEnter={() => setHover(i)} className="cursor-default">
              <rect x={left + i * step} y={top} width={step} height={H - top - bottom} fill={hover === i ? "#f1f5fb" : "transparent"} />
              {d.off ? (
                <rect x={x} y={H - bottom - 4} width={bw} height={4} rx="1.5" fill="#cbd5e1" />
              ) : (
                // the whole stack grows from the baseline, so segments never separate mid-animation
                <g className="animate-grow" style={{ transformBox: "view-box", transformOrigin: `0 ${H - bottom}px`, animationDelay: `${i * 30}ms` }}>
                  {SERIES.map((s) => {
                    const hgt = y(d[s.key]);
                    const r = <rect key={s.key} x={x} y={H - bottom - acc - hgt} width={bw} height={Math.max(0, hgt - (hgt > 2 ? 1 : 0))} rx="2" fill={s.color} />;
                    acc += hgt;
                    return r;
                  })}
                </g>
              )}
              <text x={x + bw / 2} y={H - bottom + 15} textAnchor="middle" className={`text-[10px] ${isToday ? "fill-brand-900 font-semibold" : d.off ? "fill-slate-300" : "fill-slate-500"}`}>{short(d.date, { day: "numeric" })}</text>
              <text x={x + bw / 2} y={H - bottom + 27} textAnchor="middle" className={`text-[9px] uppercase ${d.off ? "fill-slate-300" : "fill-slate-400"}`}>{short(d.date, { weekday: "short" }).slice(0, 2)}</text>
            </g>
          );
        })}
      </svg>
      {h && (
        <div className="pointer-events-none absolute top-0 z-10 w-44 rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-pop animate-fade"
          style={{ left: `clamp(0px, calc(${((left + hover * step + step / 2) / W) * 100}% - 88px), calc(100% - 176px))` }}>
          <div className="mb-1.5 font-semibold text-slate-800">{short(h.date, { weekday: "long", day: "numeric", month: "short" })}</div>
          {h.off ? <div className="text-slate-500">Weekend or holiday</div> : SERIES.map((s) => (
            <div key={s.key} className="flex justify-between py-0.5"><span className="inline-flex items-center gap-1.5 text-slate-600"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span><b className="tabular-nums">{h[s.key]}</b></div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A single working day from the check-in window opening to the check-out window closing. */
export function DayTimeline({ rule, record, punches = [], isToday = true }) {
  const start = hm(rule.day_start), end = hm(rule.day_end), late = hm(rule.late_after), early = hm(rule.early_before);
  const pos = (m) => `${Math.min(100, Math.max(0, ((m - start) / (end - start)) * 100))}%`;
  const now = new Date();
  const nowMin = toMin(now.toISOString());
  const inMin = record?.check_in ? toMin(record.check_in) : null;
  const outMin = record?.check_out ? toMin(record.check_out) : (inMin != null && isToday ? Math.min(nowMin, end) : null);
  const hoursMarks = [];
  for (let m = Math.ceil(start / 60) * 60; m <= end; m += 120) hoursMarks.push(m);
  return (
    <div>
      <div className="relative h-14">
        <div className="absolute inset-x-0 top-5 h-4 overflow-hidden rounded-full bg-slate-100">
          <div className="absolute inset-y-0 bg-emerald-100" style={{ left: 0, width: pos(late) }} title="Check-in window" />
          <div className="absolute inset-y-0 bg-amber-50" style={{ left: pos(early), right: 0 }} />
          {inMin != null && outMin != null && (
            <div className={`absolute inset-y-0 origin-left animate-growx rounded-full ${record?.check_out ? "bg-brand-800" : "bg-brand-600/70"}`}
              style={{ left: pos(inMin), width: `calc(${pos(outMin)} - ${pos(inMin)})` }} />
          )}
        </div>
        {[["Late after", late], ["Early before", early]].map(([t, m]) => (
          <div key={t} className="absolute top-0 h-12 border-l border-dashed border-slate-400" style={{ left: pos(m) }}>
            <span className="absolute -top-0.5 left-1 whitespace-nowrap text-[10px] text-slate-500">{t} {label(m)}</span>
          </div>
        ))}
        {punches.map((p) => <div key={p} className="absolute top-[18px] h-[22px] w-[2px] rounded bg-brand-950" style={{ left: pos(toMin(p)) }} title={`Punch ${label(toMin(p))}`} />)}
        {isToday && nowMin > start && nowMin < end && (
          <div className="absolute top-3 h-8 w-[2px] bg-gold-500" style={{ left: pos(nowMin) }} title="Now"><span className="absolute -left-[3px] -top-1 h-2 w-2 rounded-full bg-gold-500" /></div>
        )}
      </div>
      <div className="relative h-4 text-[10px] text-slate-400 tabular-nums">
        {hoursMarks.map((m) => <span key={m} className="absolute -translate-x-1/2" style={{ left: pos(m) }}>{label(m)}</span>)}
      </div>
    </div>
  );
}

const CELL = {
  present: "#1f6f4a", half_day: "#e0b04a", full_absent_override: "#9f1239", absent: "#e26d80",
  leave: "#4a9bd0", holiday: "#dfe4ec", weekend: "#eef1f5",
};
export const HISTORY_LEGEND = [
  { label: "Present", color: CELL.present }, { label: "Half day", color: CELL.half_day },
  { label: "Full absent", color: CELL.full_absent_override }, { label: "Absent", color: CELL.absent },
  { label: "Leave", color: CELL.leave }, { label: "Off", color: CELL.weekend },
];

/** Sixteen weeks of personal attendance, one square per day (Mon at top). */
export function HistoryGrid({ start, history, today }) {
  const byDate = Object.fromEntries(history.map((h) => [h.date, h]));
  const first = new Date(`${start}T00:00:00Z`);
  const weeks = [];
  for (let w = 0; w < 16; w++) {
    const col = [];
    for (let d = 0; d < 7; d++) {
      const iso = new Date(first.getTime() + (w * 7 + d) * 864e5).toISOString().slice(0, 10);
      col.push(iso);
    }
    weeks.push(col);
  }
  return (
    <div className="overflow-x-auto">
      <div className="inline-flex gap-[3px]">
        <div className="mr-1 flex flex-col gap-[3px] pt-5 text-[10px] text-slate-400">
          {["Mon", "", "Wed", "", "Fri", "", ""].map((d, i) => <div key={i} className="h-[13px] leading-[13px]">{d}</div>)}
        </div>
        {weeks.map((col, w) => {
          const monthLabel = w === 0 || col[0].slice(8) <= "07" ? short(col[0], { month: "short" }) : "";
          return (
            <div key={w} className="flex flex-col gap-[3px]">
              <div className="h-4 text-[10px] text-slate-400">{monthLabel}</div>
              {col.map((iso, i) => {
                const h = byDate[iso];
                const future = iso > today;
                const bg = future ? "transparent" : h ? CELL[h.status] || "#e2e8f0" : "#f1f5f9";
                const tip = `${short(iso, { weekday: "short", day: "numeric", month: "short" })}${h ? ` · ${STATUS_LABEL[h.status] || h.status.replace("_", " ")} · ${hours(h.minutes)} h` : future ? "" : " · no record"}`;
                return <div key={iso} title={tip} className={`h-[13px] w-[13px] rounded-[3px] animate-fade ${iso === today ? "ring-2 ring-gold-400 ring-offset-1" : ""} ${future ? "border border-dashed border-slate-200" : ""}`}
                  style={{ background: bg, animationDelay: `${(w * 7 + i) * 4}ms` }} />;
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Thin horizontal bar, animates from the left. */
export function Bar({ value, total, color = "#153f7a", height = 6 }) {
  const pct = total ? Math.min(100, (value / total) * 100) : 0;
  return (
    <div className="w-full overflow-hidden rounded-full bg-slate-100" style={{ height }}>
      <div className="h-full origin-left animate-growx rounded-full" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}
