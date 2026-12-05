"""Hardening from the security review: sessions, 2FA replay, self-lockout, data masking, input validation."""
from datetime import timedelta

import pyotp
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import engine
from core.models import CorrectionRequest, User, UserSession
from core.reports import safe_cell

from .helpers import PASSWORD, base, device, login


def client_for(email):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {login(c, email)}")
    return c


class AuthHardeningTest(TestCase):
    def setUp(self):
        self.p = base()

    def two_fa(self, code=None):
        c = APIClient()
        r = c.post("/api/auth/login", {"email": "hr@x.pk", "password": PASSWORD}, format="json")
        user = User.objects.get(email="hr@x.pk")
        return c.post("/api/auth/2fa", {"challenge": r.data["challenge"],
                                        "code": code or pyotp.TOTP(user.totp_secret).now()}, format="json")

    def test_totp_code_cannot_be_replayed(self):
        self.assertEqual(self.two_fa().status_code, 200)
        r = self.two_fa()
        self.assertEqual(r.status_code, 401)
        self.assertIn("already used", r.data["detail"])

    def test_2fa_step_fails_once_account_is_deactivated(self):
        c = APIClient()
        r = c.post("/api/auth/login", {"email": "hr@x.pk", "password": PASSWORD}, format="json")
        User.objects.filter(email="hr@x.pk").update(is_active=False)
        r = c.post("/api/auth/2fa", {"challenge": r.data["challenge"], "code": "000000"}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_password_change_signs_out_other_sessions_and_rejects_reuse(self):
        other, me = client_for("emp@x.pk"), client_for("emp@x.pk")
        r = me.post("/api/auth/change-password", {"old_password": PASSWORD, "new_password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 400)
        r = me.post("/api/auth/change-password", {"old_password": PASSWORD, "new_password": "Brand-new#Pass77"},
                    format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(me.get("/api/auth/me").status_code, 200)
        self.assertEqual(other.get("/api/auth/me").status_code, 401)


class AccountManagementTest(TestCase):
    def setUp(self):
        self.p = base()

    def test_deactivating_employee_disables_login(self):
        client_for("emp@x.pk")
        r = client_for("hr@x.pk").patch(f"/api/employees/{self.p['emp'].id}", {"is_active": False}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.get(email="emp@x.pk").is_active)
        self.assertFalse(UserSession.objects.filter(user__email="emp@x.pk").exists())

    def test_super_admin_cannot_demote_self_and_role_change_ends_sessions(self):
        sa = client_for("sa@x.pk")
        me = User.objects.get(email="sa@x.pk")
        self.assertEqual(sa.patch(f"/api/users/{me.id}", {"role": "employee"}, format="json").status_code, 400)
        self.assertEqual(sa.patch(f"/api/users/{me.id}", {"is_active": False}, format="json").status_code, 400)
        client_for("hod@x.pk")
        hod = User.objects.get(email="hod@x.pk")
        self.assertEqual(sa.patch(f"/api/users/{hod.id}", {"role": "employee"}, format="json").status_code, 200)
        self.assertFalse(UserSession.objects.filter(user=hod).exists())

    def test_create_login_validates_role_and_email(self):
        from .helpers import make_emp
        new = make_emp(9, self.p["cs"])
        sa = client_for("sa@x.pk")
        url = f"/api/employees/{new.id}/create-login"
        self.assertEqual(sa.post(url, {"email": "x@x.pk", "role": "root"}, format="json").status_code, 400)
        self.assertEqual(sa.post(url, {"email": "not-an-email"}, format="json").status_code, 400)
        self.assertEqual(sa.post(url, {"email": "new@x.pk"}, format="json").status_code, 200)


class DataExposureTest(TestCase):
    def setUp(self):
        self.p = base()
        emp = self.p["emp"]
        emp.cnic, emp.phone_number = "36603-1234567-1", "03001234567"
        emp.save()

    def test_cnic_and_phone_masked_below_hr(self):
        url = f"/api/employees/{self.p['emp'].id}"
        self.assertEqual(client_for("hr@x.pk").get(url).data["cnic"], "36603-1234567-1")
        hod_view = client_for("hod@x.pk").get(url).data
        self.assertTrue(hod_view["cnic"].endswith("67-1") and "36603" not in hod_view["cnic"])
        self.assertNotIn("0300", hod_view["phone_number"])

    def test_hr_cannot_be_assigned_their_own_filed_correction(self):
        today = timezone.localdate()
        day = engine.working_days(today - timedelta(days=7), today - timedelta(days=1))[-1]
        r = client_for("hr@x.pk").post("/api/corrections", {"employee": self.p["emp"].id, "attendance_date": str(day),
                                                            "reason": "Forgot", "requested_status": "present"},
                                       format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(CorrectionRequest.objects.get().assigned_to, self.p["sa"].user)

    def test_spreadsheet_formulas_are_neutralised(self):
        self.assertEqual(safe_cell("=HYPERLINK(\"x\")"), "'=HYPERLINK(\"x\")")
        self.assertEqual(safe_cell("Ali"), "Ali")
        self.assertEqual(safe_cell(-3), -3)


class InputValidationTest(TestCase):
    def setUp(self):
        self.p = base()

    def test_system_config_rejects_lockout_and_bad_choices(self):
        sa = client_for("sa@x.pk")
        self.assertEqual(sa.put("/api/system", {"max_sessions_employee": 0}, format="json").status_code, 400)
        self.assertEqual(sa.put("/api/system", {"sms_provider": "evil"}, format="json").status_code, 400)
        self.assertEqual(sa.put("/api/system", {"max_sessions_employee": 2}, format="json").status_code, 200)

    def test_bad_values_are_400_not_500(self):
        emp = client_for("emp@x.pk")
        self.assertEqual(emp.get("/api/leave-balances?year=abc").status_code, 400)

    def test_simulator_rejects_future_punch_and_can_be_switched_off(self):
        dev, hr = device(), client_for("hr@x.pk")
        future = (timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        r = hr.post(f"/api/devices/{dev.id}/simulate", {"employee": self.p["emp"].id, "punch_time": future},
                    format="json")
        self.assertEqual(r.status_code, 400)
        with override_settings(AMS_SIMULATOR=False):
            r = hr.post(f"/api/devices/{dev.id}/simulate", {"employee": self.p["emp"].id}, format="json")
        self.assertEqual(r.status_code, 404)
