"use client";
import { createContext, useContext, useEffect, useState } from "react";
import { refreshSession, setHandlers, setToken } from "@/lib/api";

const Ctx = createContext(null);

export const ROLE_LABEL = { super_admin: "Super Admin", hr_admin: "HR Admin", hod: "HOD", employee: "Employee" };

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = still checking, null = signed out
  const [maintenance, setMaintenance] = useState(null);

  useEffect(() => {
    setHandlers({ maintenance: (m) => setMaintenance(m || "AMS is under maintenance."), authLost: () => setUser(null) });
    refreshSession().then((d) => setUser(d ? d.user : null)).catch(() => setUser(null));
  }, []);

  const signIn = (data) => { setToken(data.access); setUser(data.user); setMaintenance(null); };
  const signOut = async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
    setToken(null);
    setUser(null);
  };

  return <Ctx.Provider value={{ user, setUser, signIn, signOut, maintenance, setMaintenance }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
export const is = (user, ...roles) => !!user && roles.includes(user.role);
