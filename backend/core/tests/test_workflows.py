"""R12-R18, R24-R25: leave + correction workflows, escalation, notifications, bulk import."""
from datetime import datetime, time, timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from core import engine, services
from core.models import (AttendanceRecord, AuditLog, CorrectionRequest, Employee, LeaveBalance, Notification, Role,
                         Status, User)
from core.services import WorkflowError

from .helpers import MONDAY, Req, base, casual_leave, make_emp, punch


class LeaveTest(TestCase):
    def setUp(self):
        self.p = base()
        self.cl = casual_leave(quota=3)

    def test_hod_then_hr_approval_deducts_balance_and_marks_attendance(self):
        emp, hod, hr = self.p["emp"], self.p["hod"].user, self.p["hra"].user
        app = services.apply_leave(Req(hr), emp, self.cl, MONDAY, MONDAY + timedelta(days=1), "family")
        self.assertEqual([s.approver_role for s in app.steps.all()], ["hod", "hr_admin"])
        self.assertTrue(Notification.objects.filter(recipient=hod, type="LEAVE_PENDING").exists())
        self.assertFalse(services.can_decide_leave(hr, app))  # HR waits for HOD
        services.decide_leave(Req(hod), app.id, True)
        app = services.decide_leave(Req(hr), app.id, True)
        bal = LeaveBalance.objects.get(employee=emp, leave_type=self.cl, year=2026)
        self.assertEqual((app.status, bal.used, bal.pending), ("approved", 2, 0))
        self.assertEqual(AttendanceRecord.objects.get(employee=emp, date=MONDAY).status, Status.LEAVE)
        self.assertTrue(AuditLog.objects.filter(action="LEAVE_APPROVED", entity_id=app.id).exists())

    def test_rejection_releases_pending(self):
        app = services.apply_leave(Req(self.p["emp"].user), self.p["emp"], self.cl,
                                   timezone.localdate() + timedelta(days=30),
                                   timezone.localdate() + timedelta(days=30), "x")
        services.decide_leave(Req(self.p["hod"].user), app.id, False, "busy week")
        self.assertEqual(LeaveBalance.objects.get(employee=self.p["emp"]).pending, 0)

    def test_balance_cannot_be_double_spent(self):
        emp, hr = self.p["emp"], self.p["hra"].user
        services.apply_leave(Req(hr), emp, self.cl, MONDAY, MONDAY + timedelta(days=1), "a")
        with self.assertRaisesRegex(WorkflowError, "Insufficient"):
            services.apply_leave(Req(hr), emp, self.cl, MONDAY + timedelta(days=7), MONDAY + timedelta(days=8), "b")

    def test_self_approval_blocked(self):
        hr = self.p["hra"]
        soon = engine.working_days(timezone.localdate() + timedelta(days=10), timezone.localdate() + timedelta(days=20))[0]
        app = services.apply_leave(Req(hr.user), hr, self.cl, soon, soon, "x")
        self.assertFalse(services.can_decide_leave(hr.user, app))
        self.assertTrue(services.can_decide_leave(self.p["sa"].user, app))

    def test_hod_own_leave_skips_hod_step(self):
        app = services.apply_leave(Req(self.p["hod"].user), self.p["hod"], self.cl,
                                   timezone.localdate() + timedelta(days=10),
                                   timezone.localdate() + timedelta(days=10), "x")
        self.assertEqual([s.approver_role for s in app.steps.all()], ["hr_admin"])


class CorrectionTest(TestCase):
    def setUp(self):
        self.p = base()
        today = timezone.localdate()
        self.day = engine.working_days(today - timedelta(days=7), today - timedelta(days=1))[-1]

    def test_hr_approves_and_record_is_overridden_with_audit(self):
        emp, hr = self.p["emp"], self.p["hra"].user
        punch(emp, self.day, 10, 40)
        engine.compute_day(emp, self.day)
        when = timezone.make_aware(datetime.combine(self.day, time(8, 0)))
        cr = services.request_correction(Req(emp.user), emp, self.day, "forgot to punch", requested_check_in=when,
                                         requested_check_out=when + timedelta(hours=8))
        self.assertEqual(cr.assigned_to, hr)
        self.assertEqual(cr.deadline_date, engine.add_working_days(timezone.localdate(), 5))
        services.decide_correction(Req(hr), cr.id, True)
        rec = AttendanceRecord.objects.get(employee=emp, date=self.day)
        self.assertEqual((rec.status, rec.is_manual_override, rec.worked_minutes), (Status.PRESENT, True, 480))
        self.assertTrue(AuditLog.objects.filter(action="ATTENDANCE_CORRECTED", before_state__isnull=False).exists())

    def test_same_department_and_self_routed_away(self):
        hr_staff = self.p["hra"]  # HR admin's own correction: only other HR (none) -> Super Admin
        make_emp(9, self.p["hr"], "hr2@x.pk", Role.HR_ADMIN)  # same dept HR admin is also excluded
        cr = services.request_correction(Req(hr_staff.user), hr_staff, self.day, "x", requested_status="present")
        self.assertEqual(cr.assigned_to, self.p["sa"].user)
        self.assertFalse(services.can_decide_correction(hr_staff.user, cr))

    def test_window_closed_after_deadline(self):
        old = engine.working_days(timezone.localdate() - timedelta(days=40), timezone.localdate())[0]
        with self.assertRaisesRegex(WorkflowError, "window closed"):
            services.request_correction(Req(self.p["emp"].user), self.p["emp"], old, "x", requested_status="present")

    def test_escalates_to_admin_after_deadline(self):
        emp = self.p["emp"]
        cr = services.request_correction(Req(emp.user), emp, self.day, "x", requested_status="present")
        self.assertEqual(services.escalate_overdue_corrections(today=cr.deadline_date), 0)
        self.assertEqual(services.escalate_overdue_corrections(today=cr.deadline_date + timedelta(days=1)), 1)
        cr.refresh_from_db()
        self.assertEqual((cr.status, cr.assigned_to), ("escalated", self.p["sa"].user))
        self.assertFalse(services.can_decide_correction(self.p["hra"].user, cr))
        services.decide_correction(Req(self.p["sa"].user), cr.id, True)
        self.assertTrue(AttendanceRecord.objects.get(employee=emp, date=self.day).is_manual_override)


class NotificationTest(TestCase):
    def setUp(self):
        self.user = base()["emp"].user

    def test_sms_failure_falls_back_to_email(self):
        with mock.patch("core.tasks.send_sms", return_value="failed"), self.captureOnCommitCallbacks(execute=True):
            services.notify(self.user, "T", "Title", "Body")
        n = Notification.objects.get()
        self.assertEqual((n.sms_status, n.email_status, len(mail.outbox)), ("failed", "sent", 1))

    def test_double_failure_keeps_in_app(self):
        with mock.patch("core.tasks.send_sms", return_value="failed"), \
                mock.patch("core.tasks.send_mail", side_effect=OSError("smtp down")):
            with self.captureOnCommitCallbacks(execute=True):
                services.notify(self.user, "T", "Title", "Body")
        n = Notification.objects.get()
        self.assertEqual((n.sms_status, n.email_status, n.is_read), ("failed", "failed", False))


class ImportTest(TestCase):
    def setUp(self):
        self.p = base()

    def test_phone_present_gets_account_missing_is_partial_errors_skipped(self):
        head = ",".join(services.IMPORT_COLUMNS)
        good = [f"N{i},Name {i},n{i}@x.pk,0300{i:07d},,Lecturer,faculty,CS,{500 + i},2024-01-01" for i in range(5)]
        nophone = [f"P{i},Name P{i},,,,Clerk,staff,HR,{600 + i},2024-01-01" for i in range(3)]
        bad = ["VE-4,Dup emp_no,,,,,staff,CS,,2024-01-01", ",No name,,,,,staff,CS,,2024-01-01",
               "B1,Bad dept,,,,,staff,NOPE,,2024-01-01", "B2,Bad date,,,,,staff,CS,,01/01/2024"]
        text = "\n".join([head, *good, *nophone, *bad]) + "\n"
        preview = services.import_preview(text)
        self.assertFalse(Employee.objects.filter(emp_no="N0").exists())  # preview writes nothing
        self.assertEqual([r["status"] for r in preview].count("error"), 4)
        with self.captureOnCommitCallbacks(execute=True):
            rows = services.import_commit(Req(self.p["hra"].user), text)
        self.assertEqual({s: [r["status"] for r in rows].count(s) for s in ("ok", "partial", "error")},
                         {"ok": 5, "partial": 3, "error": 4})
        self.assertEqual(User.objects.filter(email__startswith="n").count(), 5)
        self.assertTrue(User.objects.get(email="n0@x.pk").force_password_change)
        self.assertIsNone(Employee.objects.get(emp_no="P0").user)
        self.assertEqual(len(mail.outbox), 5)  # SMS disabled -> credential tokens fall back to email
