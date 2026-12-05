"""Passive SDK pull + reconciliation, leave calendar scoping, dashboard data, disk check."""
from collections import namedtuple
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import engine, services, tasks
from core.models import AttendanceRawLog, AttendanceRecord, DeviceSync, LeaveApplication, Notification

from .helpers import MONDAY, Req, base, casual_leave, device, login, make_emp


def client_for(email):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {login(c, email)}")
    return c


class SdkPullTest(TestCase):
    def setUp(self):
        self.p = base()
        self.dev = device()
        self.hr = client_for("hr@x.pk")
        today = timezone.localdate()
        self.day = engine.working_days(today - timedelta(days=7), today - timedelta(days=1))[-1]

    def punch(self, hhmm, offline):
        with self.captureOnCommitCallbacks(execute=True):
            return self.hr.post(f"/api/devices/{self.dev.id}/simulate",
                                {"employee": self.p["emp"].id, "punch_time": f"{self.day}T{hhmm}", "offline": offline},
                                format="json")

    def test_offline_punch_is_recovered_by_sdk_pull_and_computed(self):
        self.punch("08:00", offline=False)
        r = self.punch("16:30", offline=True)
        self.assertEqual(r.data["result"], "STORED ON MACHINE")
        self.assertEqual(AttendanceRawLog.objects.count(), 1)
        self.assertEqual(self.hr.get("/api/devices").data[0]["on_machine_only"], 1)

        with self.captureOnCommitCallbacks(execute=True):
            sync = self.hr.post(f"/api/devices/{self.dev.id}/sync").data
        self.assertEqual((sync["fetched"], sync["recovered"]), (2, 1))
        self.assertEqual(AttendanceRawLog.objects.filter(source="sdk_pull").count(), 1)
        rec = AttendanceRecord.objects.get(employee=self.p["emp"], date=self.day)
        self.assertEqual((rec.status, rec.check_out is not None), ("present", True))
        self.assertTrue(Notification.objects.filter(type="SDK_RECOVERED").exists())
        self.assertEqual(self.hr.get("/api/devices").data[0]["on_machine_only"], 0)

        again = self.hr.post(f"/api/devices/{self.dev.id}/sync").data  # nothing left to reconcile
        self.assertEqual(again["recovered"], 0)
        self.assertEqual(DeviceSync.objects.count(), 2)


class LeaveCalendarTest(TestCase):
    def setUp(self):
        self.p = base()
        self.cl = casual_leave()
        hr = self.p["hra"].user
        self.cs_leave = services.apply_leave(Req(hr), self.p["emp"], self.cl, MONDAY, MONDAY + timedelta(days=1), "x")
        self.other = make_emp(9, self.p["hr"], "other@x.pk")
        self.hr_leave = services.apply_leave(Req(hr), self.other, self.cl, MONDAY, MONDAY, "y")

    def cal(self, email):
        return client_for(email).get(f"/api/leaves/calendar?month={MONDAY:%Y-%m}").data

    def test_scoping_by_role(self):
        hr = self.cal("hr@x.pk")
        self.assertEqual({l["id"] for l in hr["leaves"]}, {self.cs_leave.id, self.hr_leave.id})
        self.assertEqual(hr["working_days"], 21)  # Nov 2026: 21 weekdays, no seeded holidays
        self.assertIn(str(MONDAY - timedelta(days=1)), hr["weekends"])
        self.assertEqual([l["id"] for l in self.cal("hod@x.pk")["leaves"]], [self.cs_leave.id])  # pending shown
        self.assertNotIn("reason", self.cal("hod@x.pk")["leaves"][0])

    def test_employee_sees_team_approved_leave_and_own_pending_only(self):
        make_emp(10, self.p["cs"], "colleague@x.pk")
        self.assertEqual(self.cal("colleague@x.pk")["leaves"], [])  # CS leave is still pending
        LeaveApplication.objects.filter(id=self.cs_leave.id).update(status="approved")
        self.assertEqual([l["id"] for l in self.cal("colleague@x.pk")["leaves"]], [self.cs_leave.id])
        self.assertEqual(len(self.cal("colleague@x.pk")["team"]), 3)  # CS only: hod, emp, colleague


class DashboardTest(TestCase):
    def setUp(self):
        self.p = base()

    def test_staff_and_personal_payloads(self):
        hr = client_for("hr@x.pk").get("/api/dashboard").data
        self.assertEqual(len(hr["trend"]), 14)
        self.assertIn("departments", hr)
        self.assertEqual(hr["rule"]["late_after"], "10:05")
        emp = client_for("emp@x.pk").get("/api/dashboard").data
        self.assertIn("target_minutes", emp["week"])
        self.assertIn("history", emp)


class PasswordResetTest(TestCase):
    def test_hr_resets_employee_but_not_super_admin(self):
        p = base()
        hr = client_for("hr@x.pk")
        emp_client = APIClient()
        old = login(emp_client, "emp@x.pk")
        r = hr.post(f"/api/employees/{p['emp'].id}/reset-password")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["token"]), 12)  # no phone on file: shown once for a printed slip
        emp_client.credentials(HTTP_AUTHORIZATION=f"Bearer {old}")
        self.assertEqual(emp_client.get("/api/dashboard").status_code, 401)  # old sessions signed out
        fresh = APIClient()
        fresh.credentials(HTTP_AUTHORIZATION=f"Bearer {login(fresh, 'emp@x.pk', r.data['token'])}")
        self.assertEqual(fresh.get("/api/dashboard").status_code, 403)  # must change the temporary password first
        self.assertEqual(hr.post(f"/api/employees/{p['sa'].id}/reset-password").status_code, 403)


class DiskCheckTest(TestCase):
    def test_alerts_super_admin_over_80_percent(self):
        base()
        usage = namedtuple("u", "total used free")
        with mock.patch("shutil.disk_usage", return_value=usage(100, 85, 15)):
            self.assertTrue(tasks.disk_check(path="."))
        self.assertTrue(Notification.objects.filter(type="DISK_SPACE").exists())
        with mock.patch("shutil.disk_usage", return_value=usage(100, 50, 50)):
            self.assertFalse(tasks.disk_check(path="."))
