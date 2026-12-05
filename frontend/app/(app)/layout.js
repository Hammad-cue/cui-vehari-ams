"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ROLE_LABEL, is, useAuth } from "@/components/auth";
import { Brand, Seal } from "@/components/brand";
import { ago, useNow } from "@/components/ui";
import { ChangePassword } from "@/components/change-password";

const STAFF = ["super_admin", "hr_admin", "hod"];
const ADMIN = ["super_admin", "hr_admin"];
const NAV = [
  { group: "Overview", items: [
    { href: "/", label: "Dashboard" },
    { href: "/attendance", label: "Attendance" },
  ] },
  { group: "Leave & corrections", items: [
    { href: "/leave", label: "Leave" },
    { href: "/calendar", label: "Leave calendar" },
    { href: "/corrections", label: "Corrections" },
    { href: "/approvals", label: "Approvals", roles: STAFF },
  ] },
  { group: "Administration", items: [
    { href: "/employees", label: "Employees", roles: STAFF },
    { href: "/reports", label: "Reports", roles: STAFF },
    { href: "/devices", label: "Devices & simulator", roles: ADMIN },
    { href: "/settings", label: "Settings", roles: ADMIN },
    { href: "/audit", label: "Audit log", roles: ADMIN },
  ] },
];

/** Same role rules as the sidebar, so a typed-in URL can't open a page the role has no menu entry for. */
const canOpen = (user, path) => {
  const n = NAV.flatMap((g) => g.items).find((i) => i.href !== "/" && path.startsWith(i.href));
  return !n?.roles || n.roles.includes(user.role);
};

const initials = (name) => (name || "?").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

function Notifications() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState({ unread: 0, items: [] });
  const ref = useRef(null);
  const load = () => api("notifications").then(setData).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, []);
  useEffect(() => {
    if (!open) return;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  const toggle = async () => {
    setOpen(!open);
    if (!open && data.unread) { await api("notifications/read", { method: "POST" }).catch(() => {}); setData((d) => ({ ...d, unread: 0 })); }
  };
  return (
    <div className="relative" ref={ref}>
      <button onClick={toggle} aria-expanded={open} aria-label={`Notifications, ${data.unread} unread`}
        className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
        Notifications
        <span className={`min-w-[1.25rem] rounded-full px-1.5 text-center text-xs font-semibold tabular-nums ${data.unread ? "bg-brand-900 text-white" : "bg-slate-100 text-slate-500"}`}>{data.unread}</span>
      </button>
      {open && (
        <div className="absolute right-0 z-30 mt-2 w-[22rem] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-pop animate-rise">
          <div className="border-b border-slate-100 px-4 py-2.5 eyebrow">Recent</div>
          <div className="max-h-[26rem] overflow-y-auto">
            {data.items.length ? data.items.map((n) => (
              <div key={n.id} className="border-b border-slate-100 px-4 py-3 last:border-0">
                <div className="flex items-start justify-between gap-3">
                  <div className="text-sm font-medium text-slate-900">{n.title}</div>
                  <div className="shrink-0 text-[11px] text-slate-400">{ago(n.created_at)}</div>
                </div>
                <div className="mt-0.5 text-xs leading-relaxed text-slate-600">{n.body}</div>
              </div>
            )) : <div className="px-4 py-8 text-center text-sm text-slate-500">You are all caught up.</div>}
          </div>
        </div>
      )}
    </div>
  );
}

function Clock() {
  const now = useNow(1000);
  if (!now) return <div className="h-9" />;
  const time = now.toLocaleTimeString("en-GB", { timeZone: "Asia/Karachi", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const day = now.toLocaleDateString("en-GB", { timeZone: "Asia/Karachi", weekday: "long", day: "numeric", month: "long" });
  return (
    <div className="leading-tight">
      <div className="font-mono text-[15px] font-medium tabular-nums text-brand-950">{time} <span className="text-[11px] font-sans font-medium tracking-wide text-slate-400">PKT</span></div>
      <div className="text-xs text-slate-500">{day}</div>
    </div>
  );
}

function Sidebar({ user, path, signOut }) {
  return (
    <div className="flex h-full flex-col bg-brand-950 text-brand-100">
      <div className="border-b border-white/10 px-5 py-5"><Brand light /></div>
      <nav className="scroll-dark flex-1 overflow-y-auto px-3 py-3" aria-label="Main">
        {NAV.map((g) => {
          const items = g.items.filter((n) => !n.roles || n.roles.includes(user.role));
          if (!items.length) return null;
          return (
            <div key={g.group} className="mb-4 last:mb-0">
              <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-300/70">{g.group}</div>
              {items.map((n) => {
                const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
                return (
                  <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
                    className={`relative mb-px block rounded-md px-3 py-1.5 text-[13.5px] transition ${active ? "bg-white/[0.08] font-medium text-white" : "text-brand-200/80 hover:bg-white/[0.04] hover:text-white"}`}>
                    {active && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-gold-400" aria-hidden />}
                    {n.label}
                  </Link>
                );
              })}
            </div>
          );
        })}
      </nav>
      <div className="flex items-center gap-1 border-t border-white/10 p-3">
        <Link href="/account" title="Your account" className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-1.5 transition hover:bg-white/[0.05]">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand-800 font-serif text-sm font-semibold text-white ring-1 ring-white/15">{initials(user.employee?.name || user.email)}</span>
          <span className="min-w-0 leading-tight">
            <span className="block truncate text-sm font-medium text-white">{user.employee?.name || user.email}</span>
            <span className="block truncate text-xs text-brand-300">{ROLE_LABEL[user.role]}{user.employee?.department ? ` · ${user.employee.department}` : ""}</span>
          </span>
        </Link>
        <button onClick={signOut} className="shrink-0 rounded-md px-2 py-1.5 text-xs font-medium text-brand-300 transition hover:bg-white/[0.05] hover:text-white">Sign out</button>
      </div>
    </div>
  );
}

function Centered({ children }) {
  return <div className="flex min-h-screen items-center justify-center bg-paper p-6">{children}</div>;
}

export default function AppLayout({ children }) {
  const { user, signOut, maintenance } = useAuth();
  const router = useRouter();
  const path = usePathname();
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    if (user === null) router.replace("/login");
    else if (user && !canOpen(user, path)) router.replace("/");
  }, [user, path, router]);
  useEffect(() => setMenu(false), [path]);

  if (!user || !canOpen(user, path)) return <Centered><div className="flex flex-col items-center gap-3 text-sm text-slate-500"><Seal size={48} className="animate-pulse" />Loading…</div></Centered>;

  if (user.force_password_change) {
    return (
      <Centered>
        <div className="card w-full max-w-md animate-rise p-7">
          <Seal size={44} />
          <h1 className="display mt-4 text-2xl">Set your password</h1>
          <p className="mb-5 mt-1 text-sm text-slate-500">You signed in with a temporary password. Choose a new one to continue.</p>
          <ChangePassword />
        </div>
      </Centered>
    );
  }

  if (maintenance && !is(user, "super_admin")) {
    return (
      <Centered>
        <div className="max-w-md text-center animate-rise">
          <Seal size={56} className="mx-auto" />
          <div className="mx-auto mt-6 h-[3px] w-12 bg-brand-900" />
          <h1 className="display mt-5 text-2xl">Under maintenance</h1>
          <p className="mt-2 text-sm text-slate-600">{maintenance}</p>
          <p className="mt-1 text-xs text-slate-400">Biometric punches are still being recorded by the machines.</p>
          <button className="btn-ghost mt-5" onClick={() => window.location.reload()}>Try again</button>
        </div>
      </Centered>
    );
  }

  return (
    <div className="min-h-screen md:flex">
      <aside className="hidden md:sticky md:top-0 md:block md:h-screen md:w-64 md:shrink-0">
        <Sidebar user={user} path={path} signOut={signOut} />
      </aside>
      {menu && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-brand-950/50 animate-fade" onClick={() => setMenu(false)} />
          <div className="absolute inset-y-0 left-0 w-72 animate-rise"><Sidebar user={user} path={path} signOut={signOut} /></div>
        </div>
      )}
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur md:px-8">
          <div className="flex items-center gap-3">
            <button className="btn-ghost px-2.5 py-1.5 md:hidden" onClick={() => setMenu(true)} aria-label="Open menu">Menu</button>
            <Clock />
          </div>
          <Notifications />
        </header>
        {maintenance && (
          <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-900 md:px-8">
            <b className="font-semibold">Maintenance mode is on.</b> Other users see the maintenance page. Turn it off under <Link href="/settings" className="underline underline-offset-2">Settings → System</Link>.
          </div>
        )}
        <main className="mx-auto max-w-[1280px] px-4 py-6 animate-fade md:px-8 md:py-8">{children}</main>
      </div>
    </div>
  );
}
