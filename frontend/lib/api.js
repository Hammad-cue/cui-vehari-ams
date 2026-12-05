// Access token lives in memory only; the refresh token is an HTTP-only cookie scoped to /api/auth/.
let token = null;
let handlers = { maintenance: () => {}, authLost: () => {} };

export const setToken = (t) => { token = t; };
export const setHandlers = (h) => { handlers = { ...handlers, ...h }; };

export class ApiError extends Error {
  constructor(message, status, data) { super(message); this.status = status; this.data = data; }
}

function messageOf(d) {
  if (!d) return "";
  if (typeof d === "string") return d;
  if (d.detail) return d.detail;
  return Object.entries(d).map(([k, v]) => `${k.replaceAll("_", " ")}: ${[].concat(v).join(" ")}`).join("; ");
}

export async function refreshSession() {
  const r = await fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" });
  if (!r.ok) return null;
  const data = await r.json();
  token = data.access;
  return data;
}

export async function api(path, { method = "GET", body, form, raw } = {}) {
  const go = () => fetch(`/api/${path}`, {
    method,
    credentials: "same-origin",
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body ? { "Content-Type": "application/json" } : {}) },
    body: form || (body ? JSON.stringify(body) : undefined),
  });
  let r = await go();
  if (r.status === 401 && !path.startsWith("auth/")) {
    if (await refreshSession()) r = await go();
    else { handlers.authLost(); throw new ApiError("Your session ended. Sign in again.", 401); }
  }
  if (r.status === 503) {
    const d = await r.json().catch(() => ({}));
    if (d.maintenance) handlers.maintenance(d.message);
    throw new ApiError(d.message || "Service unavailable", 503);
  }
  if (raw) {
    if (!r.ok) throw new ApiError(messageOf(await r.json().catch(() => null)) || `Request failed (${r.status})`, r.status);
    return r;
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(messageOf(data) || `Request failed (${r.status})`, r.status, data);
  return data;
}

export async function download(path) {
  const r = await api(path, { raw: true });
  const name = /filename="(.+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || "download";
  const url = URL.createObjectURL(await r.blob());
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null && v !== false)).toString();
