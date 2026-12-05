"use client";
import { api } from "@/lib/api";

const STEP = { approved: "bg-emerald-600 border-emerald-600", rejected: "bg-rose-600 border-rose-600", pending: "bg-white border-amber-500", skipped: "bg-slate-300 border-slate-300" };

/** HOD → HR approval chain as a small stepper. */
export function Steps({ steps }) {
  return (
    <ol className="flex items-center" aria-label="Approval steps">
      {steps.map((s, i) => (
        <li key={s.order} className="flex items-center" title={`${s.role === "hod" ? "HOD" : "HR"}: ${s.status}${s.comments ? ` — ${s.comments}` : ""}`}>
          {i > 0 && <span className={`mx-1.5 h-px w-5 ${steps[i - 1].status === "approved" ? "bg-emerald-600" : "bg-slate-300"}`} />}
          <span className={`h-2.5 w-2.5 rounded-full border-2 ${STEP[s.status] || STEP.skipped}`} />
          <span className="ml-1.5 text-xs text-slate-600">{s.role === "hod" ? "HOD" : "HR"}</span>
        </li>
      ))}
    </ol>
  );
}

export function DocLink({ id }) {
  const open = async () => {
    const r = await api(`leaves/${id}/document`, { raw: true });
    window.open(URL.createObjectURL(await r.blob()), "_blank", "noopener");
  };
  return <button className="link" onClick={open}>Document</button>;
}
