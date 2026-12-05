from datetime import date, datetime, time

import pyotp
from django.core.cache import cache
from django.utils import timezone

from core.services import ServiceRequest

from core.models import (AttendanceRawLog, AttendanceRule, Department, Device, Employee, EmployeeDepartmentHistory,
                         LeaveType, Role, User)

MONDAY = date(2026, 11, 2)  # a past Mon-Fri week with no seeded holidays
PASSWORD = "Str0ng!Pass#1"


def base():
    """Rule + CS/HR/DIR departments + SA, HR, HOD(CS), employee(CS) accounts."""
    cache.clear()  # auth throttle + maintenance flag live in the cache
    AttendanceRule.objects.create(effective_from=date(2020, 1, 1), weekend_days=["saturday", "sunday"])
    cs = Department.objects.create(name="Computer Science", code="CS")
    hr = Department.objects.create(name="HR", code="HR")
    dr = Department.objects.create(name="Director Office", code="DIR")
    sa = make_emp(1, dr, "sa@x.pk", Role.SUPER_ADMIN)
    hra = make_emp(2, hr, "hr@x.pk", Role.HR_ADMIN)
    hod = make_emp(3, cs, "hod@x.pk", Role.HOD)
    emp = make_emp(4, cs, "emp@x.pk")
    cs.hod_user = hod.user
    cs.save()
    return {"cs": cs, "hr": hr, "dir": dr, "sa": sa, "hra": hra, "hod": hod, "emp": emp}


def make_emp(n, dept, email=None, role=Role.EMPLOYEE, etype="faculty"):
    user = User.objects.create_user(email, PASSWORD, role=role, force_password_change=False) if email else None
    emp = Employee.objects.create(user=user, emp_no=f"VE-{n}", biometric_id=n, full_name=f"Person {n}",
                                  employee_type=etype, current_department=dept, date_joined=date(2020, 1, 1))
    EmployeeDepartmentHistory.objects.create(employee=emp, department=dept, effective_from=emp.date_joined)
    return emp


def punch(emp, d, hh, mm, direction="unknown"):
    at = timezone.make_aware(datetime.combine(d, time(hh, mm)))
    return AttendanceRawLog.objects.create(biometric_id=emp.biometric_id, punch_time=at, punch_direction=direction)


def device(serial="SN1", secret="s3cret"):
    return Device.objects.create(name="New Building", serial_number=serial, shared_secret=secret)


def casual_leave(quota=10):
    return LeaveType.objects.create(name="Casual", code="CL", annual_quota=quota,
                                    applicable_to=["faculty", "staff", "admin"])


def login(client, email, password=PASSWORD):
    """Full login incl. 2FA for privileged roles; returns the access token."""
    r = client.post("/api/auth/login", {"email": email, "password": password}, format="json")
    assert r.status_code == 200, r.content
    if "twofa" in r.data:
        user = User.objects.get(email=email)
        cache.clear()  # tests log the same user in many times inside one 30 s TOTP window
        r = client.post("/api/auth/2fa", {"challenge": r.data["challenge"],
                                          "code": pyotp.TOTP(user.totp_secret).now()}, format="json")
        assert r.status_code == 200, r.content
    return r.data["access"]


Req = ServiceRequest
