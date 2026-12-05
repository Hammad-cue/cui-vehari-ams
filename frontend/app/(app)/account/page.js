"use client";
import { ROLE_LABEL, useAuth } from "@/components/auth";
import { ChangePassword } from "@/components/change-password";
import { PageHeader } from "@/components/ui";

export default function AccountPage() {
  const { user } = useAuth();
  return (
    <div>
      <PageHeader eyebrow="Your account" title="My Account" subtitle={`${user.email} · ${ROLE_LABEL[user.role]}`} />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <div className="card">
          <h2 className="mb-3 font-serif text-lg font-semibold">Profile</h2>
          <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2.5 text-sm">
            <dt className="text-slate-500">Email</dt><dd className="truncate">{user.email}</dd>
            <dt className="text-slate-500">Role</dt><dd>{ROLE_LABEL[user.role]}</dd>
            {user.employee && <>
              <dt className="text-slate-500">Name</dt><dd>{user.employee.name}</dd>
              <dt className="text-slate-500">Employee No.</dt><dd>{user.employee.emp_no}</dd>
              <dt className="text-slate-500">Department</dt><dd>{user.employee.department || "—"}</dd>
            </>}
          </dl>
        </div>
        <div className="card"><h2 className="mb-3 font-serif text-lg font-semibold">Change password</h2><ChangePassword /></div>
      </div>
    </div>
  );
}
