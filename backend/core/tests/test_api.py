"""R01 ADMS, R04/R23 auth + lockout, permission matrix, session limits, maintenance mode (R20)."""
from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from core.adms import parse_attlog, sign
from core.models import AttendanceRawLog, AttendanceRecord, AuditLog, Employee, SystemConfig, User

from .helpers import MONDAY, PASSWORD, base, device, login


class AdmsTest(TestCase):
    def setUp(self):
        self.p = base()
        self.dev = device()
        self.c = APIClient()

    def push(self, body, secret="s3cret", serial="SN1"):
        body = body.encode()
        return self.c.generic("POST", f"/iclock/cdata?SN={serial}&table=ATTLOG", body, content_type="text/plain",
                              HTTP_X_AMS_SIGNATURE=sign(secret, body) if secret else "")

    def test_valid_push_writes_raw_log_and_computes(self):
        with self.captureOnCommitCallbacks(execute=True):  # compute task is queued on commit
            r = self.push(f"4\t{MONDAY} 08:01:00\t0\t1\t0\t0\t0\n4\t{MONDAY} 16:30:00\t1\t1\t0\t0\t0\n")
        self.assertEqual((r.status_code, r.content), (200, b"OK: 2"))
        self.assertEqual(AttendanceRawLog.objects.filter(source="adms").count(), 2)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.p["emp"], date=MONDAY).status, "present")

    def test_bad_or_missing_signature_or_unknown_device_rejected(self):
        line = f"4\t{MONDAY} 08:01:00\t0\t1\t0\n"
        for kwargs in ({"secret": "wrong"}, {"secret": None}, {"serial": "NOPE"}):
            self.assertEqual(self.push(line, **kwargs).status_code, 401)
        self.assertFalse(AttendanceRawLog.objects.exists())

    def test_resend_is_deduplicated(self):
        line = f"4\t{MONDAY} 08:01:00\t0\t1\t0\n"
        self.push(line)
        self.assertEqual(self.push(line).content, b"OK: 0")

    def test_malformed_lines_skipped(self):
        punches, bad = parse_attlog(f"garbage\n4\tnot-a-date\t0\n4\t{MONDAY} 08:00:00\t0\t1\n\n")
        self.assertEqual((len(punches), len(bad), punches[0]["direction"]), (1, 2, "in"))

    def test_handshake(self):
        r = self.c.get("/iclock/cdata?SN=SN1&options=all")
        self.assertIn(b"GET OPTION FROM: SN1", r.content)

    def test_raw_log_is_append_only(self):
        self.push(f"4\t{MONDAY} 08:01:00\t0\t1\t0\n")
        log = AttendanceRawLog.objects.get()
        with self.assertRaises(PermissionError):
            log.save()
        with self.assertRaises(DatabaseError), transaction.atomic():
            AttendanceRawLog.objects.update(biometric_id=99)  # DB trigger
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditLog.objects.create(action="X", entity_type="t")
            AuditLog.objects.all().delete()

    def test_maintenance_blocks_users_but_not_adms(self):
        token = login(self.c, "emp@x.pk")
        SystemConfig.objects.update_or_create(id=1, defaults={"maintenance_mode": True})
        cache.clear()
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.c.get("/api/dashboard").status_code, 503)
        self.assertEqual(self.push(f"4\t{MONDAY} 08:01:00\t0\t1\t0\n").status_code, 200)
        cache.clear()


class AuthTest(TestCase):
    def setUp(self):
        self.p = base()
        self.c = APIClient()

    def test_employee_logs_in_without_2fa(self):
        r = self.c.post("/api/auth/login", {"email": "emp@x.pk", "password": PASSWORD}, format="json")
        self.assertIn("access", r.data)
        self.assertIn("ams_refresh", r.cookies)

    def test_privileged_roles_require_2fa(self):
        for email in ("sa@x.pk", "hr@x.pk", "hod@x.pk"):
            r = self.c.post("/api/auth/login", {"email": email, "password": PASSWORD}, format="json")
            self.assertEqual(r.data["twofa"], "setup")
            self.assertNotIn("access", r.data)
            bad = self.c.post("/api/auth/2fa", {"challenge": r.data["challenge"], "code": "000000"}, format="json")
            self.assertEqual(bad.status_code, 401)
        login(self.c, "hr@x.pk")
        self.assertTrue(User.objects.get(email="hr@x.pk").totp_enabled)

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.c.post("/api/auth/login", {"email": "emp@x.pk", "password": "nope"}, format="json")
        r = self.c.post("/api/auth/login", {"email": "emp@x.pk", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 423)
        self.assertTrue(AuditLog.objects.filter(action="ACCOUNT_LOCKED").exists())

    def test_employee_single_session(self):
        first = login(self.c, "emp@x.pk")
        login(APIClient(), "emp@x.pk")
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {first}")
        self.assertEqual(self.c.get("/api/dashboard").status_code, 401)

    def test_refresh_cookie_issues_access(self):
        login(self.c, "emp@x.pk")
        self.assertIn("access", self.c.post("/api/auth/refresh").data)

    def test_forced_password_change_blocks_until_changed(self):
        User.objects.filter(email="emp@x.pk").update(force_password_change=True)
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {login(self.c, 'emp@x.pk')}")
        self.assertEqual(self.c.get("/api/dashboard").status_code, 403)
        r = self.c.post("/api/auth/change-password", {"old_password": PASSWORD, "new_password": "An0ther!Pass#2"},
                        format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.get("/api/dashboard").status_code, 200)

    def test_permission_matrix(self):
        self.assertEqual(self.c.get("/api/dashboard").status_code, 401)
        expect = {  # path: {email: status}
            "/api/rules": {"emp@x.pk": 403, "hod@x.pk": 403, "hr@x.pk": 200, "sa@x.pk": 200},
            "/api/system": {"emp@x.pk": 403, "hr@x.pk": 403, "sa@x.pk": 200},
            "/api/reports/daily-sheet": {"emp@x.pk": 403, "hod@x.pk": 200, "hr@x.pk": 200},
            "/api/audit": {"emp@x.pk": 403, "hod@x.pk": 403, "sa@x.pk": 200},
            "/api/users": {"hr@x.pk": 403, "sa@x.pk": 200},
            "/api/devices": {"emp@x.pk": 403, "hr@x.pk": 200},
        }
        tokens = {e: login(APIClient(), e) for e in ("emp@x.pk", "hod@x.pk", "hr@x.pk", "sa@x.pk")}
        for path, by_user in expect.items():
            for email, code in by_user.items():
                self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens[email]}")
                self.assertEqual(self.c.get(path).status_code, code, f"{email} {path}")
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['emp@x.pk']}")
        self.assertEqual([e["emp_no"] for e in self.c.get("/api/employees").data], ["VE-4"])
        self.assertEqual(self.c.post("/api/departments", {"name": "X", "code": "X"}).status_code, 403)


class ReportsAndSimulatorTest(TestCase):
    def setUp(self):
        self.p = base()
        self.dev = device()
        self.c = APIClient()
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {login(self.c, 'hr@x.pk')}")

    def test_simulator_punch_goes_through_adms(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.c.post(f"/api/devices/{self.dev.id}/simulate",
                            {"employee": self.p["emp"].id, "punch_time": f"{MONDAY}T08:05"}, format="json")
        self.assertEqual(r.data["result"], "OK: 1")
        self.assertEqual(AttendanceRawLog.objects.get().raw_payload.split("\n")[0], "SN=SN1&table=ATTLOG")
        self.assertTrue(AttendanceRecord.objects.filter(employee=self.p["emp"], date=MONDAY).exists())

    def test_reports_json_csv_xlsx_with_column_selection(self):
        from core import engine
        engine.compute_range(Employee.objects.all(), MONDAY, MONDAY)  # all absent; filter must keep CS only
        q = f"from={MONDAY}&to={MONDAY}"
        for kind in ("monthly-summary", "daily-sheet", "late-arrivals", "early-departures", "absentees",
                     "leave-balances", "correction-history"):
            self.assertEqual(self.c.get(f"/api/reports/{kind}?{q}").status_code, 200, kind)
        data = self.c.get(f"/api/reports/absentees?{q}&department={self.p['cs'].id}").data
        self.assertEqual([r["emp_no"] for r in data["rows"]], ["VE-3", "VE-4"])
        csv_body = self.c.get(f"/api/reports/absentees?{q}&export=csv&columns=emp_no,status").content.decode()
        self.assertEqual(csv_body.splitlines()[0], "Emp No,Status")
        xlsx = self.c.get(f"/api/reports/monthly-summary?{q}&export=xlsx")
        self.assertTrue(xlsx.content.startswith(b"PK"))  # zip container
