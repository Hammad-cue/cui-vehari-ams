"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth";
import { Alert, Field, useNow } from "@/components/ui";
import { Seal } from "@/components/brand";

/** Fine concentric rings, echoing the university seal. Purely decorative. */
function Rings() {
  return (
    <svg className="pointer-events-none absolute -bottom-48 -right-48 h-[44rem] w-[44rem] text-white/[0.07]" viewBox="0 0 400 400" aria-hidden>
      {Array.from({ length: 14 }, (_, i) => <circle key={i} cx="200" cy="200" r={30 + i * 12.5} fill="none" stroke="currentColor" strokeWidth={i % 4 === 0 ? 1.1 : 0.5} />)}
      {Array.from({ length: 48 }, (_, i) => {
        const a = (i / 48) * Math.PI * 2;
        return <line key={i} x1={200 + Math.cos(a) * 188} y1={200 + Math.sin(a) * 188} x2={200 + Math.cos(a) * 196} y2={200 + Math.sin(a) * 196} stroke="currentColor" strokeWidth="0.8" />;
      })}
    </svg>
  );
}

function BigClock() {
  const now = useNow(1000);
  const opts = { timeZone: "Asia/Karachi" };
  return (
    <div className="min-h-[5.5rem]">
      {now && <>
        <div className="font-mono text-5xl font-medium tabular-nums tracking-tight text-white md:text-6xl">
          {now.toLocaleTimeString("en-GB", { ...opts, hour: "2-digit", minute: "2-digit" })}
          <span className="text-brand-300/70">:{now.toLocaleTimeString("en-GB", { ...opts, second: "2-digit" }).padStart(2, "0")}</span>
        </div>
        <div className="mt-2 text-sm text-brand-200">{now.toLocaleDateString("en-GB", { ...opts, weekday: "long", day: "numeric", month: "long", year: "numeric" })} · Pakistan Standard Time</div>
      </>}
    </div>
  );
}

export default function LoginPage() {
  const { user, signIn } = useAuth();
  const router = useRouter();
  const [form, setForm] = useState({ email: "", password: "", code: "" });
  const [step, setStep] = useState(null); // null | {twofa: "setup"|"verify", challenge, qr, secret}
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (user) router.replace("/"); }, [user, router]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = step
        ? await api("auth/2fa", { method: "POST", body: { challenge: step.challenge, code: form.code.trim() } })
        : await api("auth/login", { method: "POST", body: { email: form.email, password: form.password } });
      if (data.twofa) setStep(data);
      else signIn(data);
    } catch (err) {
      setError(err.status === 429 ? "Too many attempts. Wait a minute and try again." : err.message);
      if (err.status === 401 && step && /expired/i.test(err.message)) setStep(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-paper lg:flex-row">
      <section className="relative flex flex-col justify-between overflow-hidden bg-brand-950 px-8 py-8 text-white lg:w-[52%] lg:px-14 lg:py-12">
        <Rings />
        <div className="relative flex items-center gap-4">
          <Seal size={54} />
          <div className="leading-tight">
            <div className="font-serif text-lg font-semibold">COMSATS University Islamabad</div>
            <div className="text-sm text-brand-200">Vehari Campus</div>
          </div>
        </div>
        <div className="relative my-12 max-w-lg lg:my-0">
          <div className="mb-4 h-[3px] w-12 bg-gold-400" />
          <h1 className="font-serif text-[34px] font-semibold leading-[1.15] text-white md:text-[42px]">Attendance, leave and corrections, kept in one record.</h1>
          <p className="mt-4 max-w-md text-[15px] leading-relaxed text-brand-200">Punches arrive from the campus biometric machines as they happen. Leave and corrections move from department head to HR without paper.</p>
        </div>
        <div className="relative flex flex-wrap items-end justify-between gap-6">
          <BigClock />
          <p className="text-xs text-brand-300">Attendance Management System</p>
        </div>
      </section>

      <section className="flex flex-1 items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm animate-rise">
          <div className="eyebrow mb-2">{step ? "Step 2 of 2" : "Staff & faculty"}</div>
          <h2 className="display text-[28px]">{step ? "Verify it’s you" : "Sign in"}</h2>
          <p className="mb-6 mt-1.5 text-sm leading-relaxed text-slate-500">
            {!step && "Use your university email and password."}
            {step?.twofa === "setup" && "Your role requires two-factor authentication. Scan this code with Google or Microsoft Authenticator, then enter the 6-digit code it shows."}
            {step?.twofa === "verify" && "Enter the 6-digit code from your authenticator app."}
          </p>
          <Alert>{error}</Alert>
          {!step ? (
            <div className="space-y-4">
              <Field label="University email"><input className="input py-2.5" type="email" autoComplete="username" required placeholder="name@cuivehari.edu.pk" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              <Field label="Password"><input className="input py-2.5" type="password" autoComplete="current-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
            </div>
          ) : (
            <div className="space-y-4">
              {step.twofa === "setup" && (
                <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-3 shadow-card">
                  <img src={step.qr} alt="QR code for your authenticator app" className="h-32 w-32 shrink-0" />
                  <div className="min-w-0 text-xs text-slate-500">
                    <div className="eyebrow mb-1">Or enter this key</div>
                    <code className="break-all font-mono text-[11px] text-slate-700">{step.secret}</code>
                  </div>
                </div>
              )}
              <Field label="6-digit code">
                <input className="input py-3 text-center font-mono text-2xl tracking-[0.5em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} required autoFocus placeholder="······"
                  value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.replace(/\D/g, "") })} />
              </Field>
            </div>
          )}
          <button className="btn-primary mt-6 w-full py-2.5" disabled={busy}>{busy ? "Please wait…" : step ? "Verify and continue" : "Sign in"}</button>
          {step && <button type="button" className="btn-quiet mt-2 w-full" onClick={() => { setStep(null); setForm({ ...form, code: "" }); }}>Back to sign in</button>}
          <p className="mt-8 border-t border-slate-200 pt-4 text-xs leading-relaxed text-slate-400">Forgot your password? Ask HR to issue a new temporary password. Accounts lock for 15 minutes after five failed attempts.</p>
        </form>
      </section>
    </div>
  );
}
