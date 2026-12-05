/* eslint-disable @next/next/no-img-element */
export function Seal({ size = 40, className = "" }) {
  // The seal is blue on transparent, so it sits on a white disc to stay legible on navy.
  return (
    <span className={`inline-flex shrink-0 items-center justify-center rounded-full bg-white ring-1 ring-black/5 ${className}`}
      style={{ width: size, height: size }}>
      <img src="/cui-logo.png" alt="COMSATS University Islamabad" width={size - 4} height={size - 4} />
    </span>
  );
}

export function Brand({ light, compact }) {
  return (
    <div className="flex items-center gap-3">
      <Seal size={compact ? 34 : 42} />
      <div className="leading-tight">
        <div className={`font-serif text-[15px] font-semibold ${light ? "text-white" : "text-brand-950"}`}>COMSATS University</div>
        <div className={`text-[11px] tracking-wide ${light ? "text-brand-200" : "text-slate-500"}`}>Islamabad · Vehari Campus</div>
      </div>
    </div>
  );
}
