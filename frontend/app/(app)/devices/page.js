"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { is, useAuth } from "@/components/auth";
import { Alert, Badge, Crud, Field, PageHeader, SectionTitle, Table, ago, fmtDateTime, useLoad, useNow } from "@/components/ui";

/** The machine's own screen, styled after the uFace800 idle display. */
function Screen({ device, last, offline }) {
  const now = useNow(1000);
  const opts = { timeZone: "Asia/Karachi" };
  return (
    <div className="rounded-2xl bg-slate-800 p-3 shadow-pop">
      <div className="relative overflow-hidden rounded-lg bg-gradient-to-b from-brand-950 to-[#04112a] px-5 py-4 text-white ring-1 ring-black/40">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-[0.14em] text-brand-300">
          <span>{device?.name || "No machine"}</span>
          <span className={offline ? "text-amber-300" : "text-emerald-300"}>{offline ? "● Offline" : "● Online"}</span>
        </div>
        <div className="mt-4 text-center font-mono text-5xl font-medium tabular-nums tracking-tight">
          {now ? now.toLocaleTimeString("en-GB", { ...opts, hour: "2-digit", minute: "2-digit" }) : "--:--"}
        </div>
        <div className="mt-1 text-center text-xs text-brand-200">{now?.toLocaleDateString("en-GB", { ...opts, weekday: "long", day: "numeric", month: "long" })}</div>
        <div className="mt-5 min-h-[3.25rem] rounded-md border border-white/10 bg-white/[0.04] px-3 py-2 text-center">
          {last ? (
            <div key={last.at} className="animate-rise">
              <div className={`text-xs font-semibold uppercase tracking-[0.12em] ${last.offline ? "text-amber-300" : "text-emerald-300"}`}>{last.offline ? "Saved on machine" : "Verified"}</div>
              <div className="truncate text-sm">{last.employee} · {last.time.slice(11, 16)}</div>
            </div>
          ) : <div className="pt-2 text-xs text-brand-300">Place finger or look at the camera</div>}
        </div>
      </div>
      <div className="mt-2 flex justify-between px-1 font-mono text-[9px] uppercase tracking-[0.2em] text-slate-400"><span>ZKTeco uFace800</span><span>{device?.serial_number}</span></div>
    </div>
  );
}

function Simulator({ devices, onPunched }) {
  const emps = useLoad(() => api("employees?active=1"));
  const [f, setF] = useState({ device: "", employee: "", direction: "auto", custom: false, punch_time: "", offline: false });
  const [log, setLog] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const withBio = (emps.data || []).filter((e) => e.biometric_id != null);
  const device = f.device || (devices?.[0] && String(devices[0].id));
  const dev = devices?.find((d) => String(d.id) === String(device));

  const punch = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api(`devices/${device}/simulate`, { method: "POST", body: {
        employee: f.employee, direction: f.direction, punch_time: f.custom ? f.punch_time : undefined, offline: f.offline } });
      setLog((l) => [{ ...r, device: dev?.name, at: Date.now() }, ...l].slice(0, 8));
      onPunched();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <div className="space-y-4 lg:col-span-2">
        <Screen device={dev} last={log[0]} offline={f.offline} />
        <div>
          <SectionTitle>Punches sent</SectionTitle>
          {log.length ? (
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white text-sm">
              {log.map((l) => (
                <li key={l.at} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 animate-rise">
                  <span><span className="font-mono tabular-nums text-slate-500">{l.time.slice(11, 16)}</span> <b className="font-medium">{l.employee}</b> <span className="text-slate-500">on {l.device}</span></span>
                  <span className={`font-mono text-xs ${l.offline ? "text-amber-700" : l.result === "OK: 0" ? "text-slate-500" : "text-emerald-700"}`}>{l.offline ? "stored on machine" : l.result === "OK: 0" ? "duplicate (ignored)" : l.result}</span>
                </li>
              ))}
            </ul>
          ) : <p className="rounded-lg border border-dashed border-slate-300 px-3 py-4 text-center text-sm text-slate-500">Punches you send from this page appear here.</p>}
        </div>
      </div>
      <div className="card self-start lg:col-span-3">
        <h2 className="font-serif text-lg font-semibold">Machine simulator</h2>
        <p className="mt-1 text-sm text-slate-500">Stands in for the biometric machine until the hardware is connected. An online punch goes out as a signed ADMS push through the same receiver the real machines use. An offline punch stays in the machine’s memory until the SDK pull recovers it.</p>
        <Alert>{error}</Alert>
        <form onSubmit={punch} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Machine">
            <select className="input" value={device || ""} onChange={(e) => setF({ ...f, device: e.target.value })}>
              {devices?.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.ip_address})</option>)}
            </select>
          </Field>
          <Field label="Network">
            <div className="segmented w-full" role="group" aria-label="Machine network">
              <button type="button" className="flex-1" aria-pressed={!f.offline} onClick={() => setF({ ...f, offline: false })}>Online</button>
              <button type="button" className="flex-1" aria-pressed={f.offline} onClick={() => setF({ ...f, offline: true })}>Offline</button>
            </div>
          </Field>
          <Field label="Employee (finger / face)" className="sm:col-span-2">
            <select className="input" required value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })}>
              <option value="">Select…</option>
              {withBio.map((e) => <option key={e.id} value={e.id}>#{e.biometric_id} — {e.full_name} ({e.emp_no})</option>)}
            </select>
          </Field>
          <Field label="State key">
            <select className="input" value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value })}>
              <option value="auto">None (campus ignores state)</option><option value="in">Check-in</option><option value="out">Check-out</option>
            </select>
          </Field>
          <Field label="Time">
            <div className="segmented w-full" role="group" aria-label="Punch time">
              <button type="button" className="flex-1" aria-pressed={!f.custom} onClick={() => setF({ ...f, custom: false })}>Now</button>
              <button type="button" className="flex-1" aria-pressed={f.custom} onClick={() => setF({ ...f, custom: true })}>Pick a time</button>
            </div>
          </Field>
          {f.custom && <Field label="Punch time (PKT) — to demo late, early or past punches" className="sm:col-span-2"><input className="input" type="datetime-local" required value={f.punch_time} onChange={(e) => setF({ ...f, punch_time: e.target.value })} /></Field>}
          <div className="sm:col-span-2">
            <button className="btn-primary w-full py-2.5" disabled={busy || !device}>{busy ? "Sending…" : f.offline ? "Punch (store on machine)" : "Punch"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}

function SyncPanel({ devices, onSynced, version }) {
  const syncs = useLoad(() => api("devices/syncs"), [version]);
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState("");
  const run = async (d) => {
    setBusy(d.id);
    try {
      const r = await api(`devices/${d.id}/sync`, { method: "POST" });
      setMsg(`${d.name}: read ${r.fetched} punch(es) from the machine, recovered ${r.recovered}.`);
      onSynced();
    } catch (e) { setMsg(e.message); } finally { setBusy(null); }
  };
  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <div className="lg:col-span-2">
        <SectionTitle>Passive SDK pull</SectionTitle>
        <p className="mb-3 text-sm text-slate-500">Every 5 minutes the server reads each machine’s memory and adds any punch the ADMS push missed. Run it now to see a recovery.</p>
        <Alert kind="ok">{msg}</Alert>
        <ul className="space-y-2">
          {devices?.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2.5">
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium">{d.name}</span>
                <span className="block text-xs text-slate-500">{d.on_machine_only ? <span className="text-amber-800">{d.on_machine_only} waiting on machine</span> : "in sync"} · pulled {ago(d.last_sync_at)}</span>
              </span>
              <button className="btn-ghost py-1.5" disabled={busy === d.id} onClick={() => run(d)}>{busy === d.id ? "Pulling…" : "Pull now"}</button>
            </li>
          ))}
        </ul>
      </div>
      <div className="lg:col-span-3">
        <SectionTitle>Recent sync runs</SectionTitle>
        <Table rows={syncs.data?.slice(0, 5)} empty="No SDK pulls yet." columns={[
          { key: "at", label: "When", render: (s) => fmtDateTime(s.at) },
          { key: "device_name", label: "Machine" },
          { key: "fetched", label: "Read" },
          { key: "recovered", label: "Recovered", render: (s) => s.recovered ? <b className="text-amber-800">{s.recovered}</b> : 0 },
          { key: "status", label: "Result", render: (s) => <Badge value={s.status} /> },
        ]} />
      </div>
    </div>
  );
}

export default function DevicesPage() {
  const { user } = useAuth();
  const devices = useLoad(() => api("devices"));
  const [version, setVersion] = useState(0);
  const bump = () => { setVersion((n) => n + 1); devices.reload(); };
  useEffect(() => { const t = setInterval(devices.reload, 15000); return () => clearInterval(t); }, [devices.reload]);
  const active = devices.data?.filter((d) => d.is_active);
  return (
    <div>
      <PageHeader eyebrow="Administration" title="Devices & simulator" subtitle="Machines push punches to /iclock/cdata (ADMS). A machine counts as online if it pushed in the last 15 minutes." />
      <div className="space-y-10">
      {user?.simulator && <Simulator devices={active} onPunched={bump} />}
      <SyncPanel devices={active} onSynced={bump} version={version} />
      <div>
        <SectionTitle>Registered machines</SectionTitle>
        <Crud key={version} endpoint="devices" title="machine" canEdit={is(user, "super_admin")} defaults={{ port: 4370, is_active: true }}
          columns={[
            { key: "name", label: "Name" },
            { key: "serial_number", label: "Serial No.", render: (d) => <span className="font-mono text-xs">{d.serial_number}</span> },
            { key: "ip_address", label: "IP", render: (d) => <span className="font-mono text-xs">{d.ip_address}:{d.port}</span> },
            { key: "online", label: "Status", render: (d) => <Badge value={d.is_active ? (d.online ? "online" : "offline") : "inactive"} /> },
            { key: "last_push_at", label: "Last push", render: (d) => ago(d.last_push_at) },
            { key: "last_sync_at", label: "Last SDK pull", render: (d) => ago(d.last_sync_at) },
          ]}
          fields={[
            { name: "name", label: "Name", required: true },
            { name: "serial_number", label: "Serial number", required: true },
            { name: "ip_address", label: "IP address" },
            { name: "port", label: "Port", type: "number" },
            { name: "location", label: "Location", wide: true },
            { name: "shared_secret", label: "HMAC shared secret (write-only; leave blank to keep)", wide: true },
            { name: "is_active", label: "Active", type: "checkbox" },
          ]}
          toPayload={(v) => { const b = { ...v }; if (!b.shared_secret) delete b.shared_secret; return b; }} />
      </div>
      </div>
    </div>
  );
}
