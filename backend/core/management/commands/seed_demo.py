"""Demo data for local development. Names are fictional; quotas and holidays are placeholders until HR
confirms them (Open Items #6, #11)."""
import random
import secrets
from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import engine, services
from core.models import (AttendanceRawLog, AttendanceRule, Department, Device, Employee, EmployeeDepartmentHistory,
                         LeaveGroup, LeaveGroupType, LeaveType, PublicHoliday, Role, ShiftTimetable, User)

DEMO_PASSWORD = "Vehari@2026"
DEPARTMENTS = [
    ("Academics Office", "ACAD"), ("Accounts Section", "ACCT"), ("Admission Office", "ADMS"), ("CDC", "CDC"),
    ("Coordination", "COORD"), ("CU Online", "CUO"), ("Director Office", "DIR"), ("Examination", "EXAM"),
    ("Horticulture & Janitorials", "HORT"), ("Hostel", "HOST"), ("HR", "HR"), ("Library", "LIB"),
    ("Network", "NET"), ("Planning & Development Office", "PDO"), ("Purchase Section", "PUR"), ("QEC", "QEC"),
    ("SFAO", "SFAO"), ("Sports", "SPRT"), ("Student Affair Office", "SAO"), ("Transport", "TRNS"),
    ("Biotechnology", "BIO"), ("Computer Science", "CS"), ("Economics", "ECO"), ("English", "ENG"),
    ("Environmental Sciences", "ENV"), ("Humanities", "HUM"), ("Management Sciences", "MS"),
    ("Mathematics", "MATH"),
]
FIRST = ["Ahmed", "Ayesha", "Bilal", "Fatima", "Hassan", "Hina", "Imran", "Kiran", "Usman", "Maryam", "Nadeem",
         "Sana", "Tariq", "Zainab", "Faisal", "Rabia", "Saad", "Mehwish", "Kamran", "Amna"]
LAST = ["Raza", "Iqbal", "Khan", "Malik", "Shah", "Butt", "Qureshi", "Javed", "Aslam", "Siddiqui"]


class Command(BaseCommand):
    help = "Seed demo departments, rules, devices, users, employees and 30 days of punches."

    def handle(self, *args, **opts):
        if User.objects.exists():
            raise CommandError("Database already has users; seed only an empty database.")
        rnd = random.Random(42)
        depts = {code: Department.objects.create(name=n, code=code) for n, code in DEPARTMENTS}
        AttendanceRule.objects.create(effective_from=date(2020, 1, 1), weekend_days=["saturday", "sunday"])
        ShiftTimetable.objects.create(name="Normal", on_duty_time=time(7), off_duty_time=time(19, 30),
                                      checkin_window_start=time(7), checkin_window_end=time(10, 5),
                                      checkout_window_start=time(10, 30), checkout_window_end=time(19, 30),
                                      early_leave_before=time(15, 30))
        cl = LeaveType.objects.create(name="Casual Leave", code="CL", annual_quota=20, max_carry_forward=0,
                                      applicable_to=["faculty", "staff", "admin"], max_consecutive_days=4)
        el = LeaveType.objects.create(name="Earned Leave", code="EL", annual_quota=30, max_carry_forward=15,
                                      applicable_to=["staff", "admin"], min_advance_days=3)
        sl = LeaveType.objects.create(name="Sick Leave", code="SL", annual_quota=10, max_carry_forward=0,
                                      applicable_to=["faculty", "staff", "admin"], requires_document=True)
        fac, stf = LeaveGroup.objects.create(name="Faculty Group"), LeaveGroup.objects.create(name="Staff Group")
        for g, types in ((fac, [cl, sl]), (stf, [cl, el, sl])):
            LeaveGroupType.objects.bulk_create([LeaveGroupType(leave_group=g, leave_type=t) for t in types])
        year = timezone.localdate().year
        for name, m, d in [("Kashmir Day", 2, 5), ("Pakistan Day", 3, 23), ("Labour Day", 5, 1),
                           ("Independence Day", 8, 14), ("Iqbal Day", 11, 9), ("Quaid-e-Azam Day", 12, 25)]:
            PublicHoliday.objects.create(name=name, date=date(year, m, d), academic_year=year)
        devices = [Device.objects.create(name=n, serial_number=sn, shared_secret=secrets.token_hex(16),
                                         ip_address=ip, location=n)
                   for n, sn, ip in [("New Building", "AF4C201260228", "10.10.8.7"),
                                     ("Admin Block", "CUIVADM00002", "10.10.8.9"),
                                     ("Admin Block 2", "CUIVADM00003", "10.10.8.8")]]

        today = timezone.localdate()
        joined = today - timedelta(days=400)

        def employee(i, name, dept, etype, designation, email=None, role=Role.EMPLOYEE):
            user = None
            if email:
                user = User.objects.create_user(email, DEMO_PASSWORD, role=role, force_password_change=False)
            emp = Employee.objects.create(
                user=user, emp_no=f"VE-{100 + i}", biometric_id=100 + i, full_name=name, designation=designation,
                employee_type=etype, current_department=depts[dept], date_joined=joined,
                leave_group=fac if etype == "faculty" else stf, phone_number=f"0300{1000000 + i}")
            EmployeeDepartmentHistory.objects.create(employee=emp, department=depts[dept], effective_from=joined)
            return emp

        staff = [
            employee(0, "Admin Officer", "DIR", "admin", "System Administrator", "admin@cuivehari.edu.pk",
                     Role.SUPER_ADMIN),
            employee(1, "HR Officer", "HR", "admin", "Deputy Registrar HR", "hr@cuivehari.edu.pk", Role.HR_ADMIN),
            employee(2, "CS Head", "CS", "faculty", "Associate Professor", "hod.cs@cuivehari.edu.pk", Role.HOD),
            employee(3, "Demo Employee", "CS", "faculty", "Lecturer", "employee@cuivehari.edu.pk"),
        ]
        depts["CS"].hod_user = staff[2].user
        depts["CS"].save()
        pool = ["CS", "CS", "MATH", "MS", "ACCT", "LIB", "EXAM", "HR"]
        for i in range(4, 28):
            dept = pool[i % len(pool)]
            etype = "faculty" if dept in ("CS", "MATH", "MS") else "staff"
            employee(i, f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", dept, etype,
                     "Lecturer" if etype == "faculty" else "Assistant")

        # 30 days of realistic punches, written as ADMS logs, then computed by the engine.
        start = today - timedelta(days=30)
        tz = timezone.get_current_timezone()
        rows = []
        for emp in Employee.objects.all():
            for d in engine.daterange(start, today):
                if d.weekday() >= 5:
                    continue
                roll = rnd.random()
                if roll < 0.05:
                    continue  # absent
                cin = time(rnd.randint(7, 9), rnd.randint(0, 59)) if roll > 0.15 else time(10, rnd.randint(6, 50))
                punches = [cin]
                if d < today:
                    if roll < 0.92:
                        punches.append(time(rnd.randint(15, 17), rnd.randint(0, 59)) if roll > 0.25
                                       else time(14, rnd.randint(0, 59)))
                elif datetime.now(tz).time() < cin:
                    continue
                for t in punches:
                    rows.append(AttendanceRawLog(biometric_id=emp.biometric_id, device=rnd.choice(devices),
                                                 punch_time=timezone.make_aware(datetime.combine(d, t), tz),
                                                 source="adms", raw_payload="seed_demo"))
        AttendanceRawLog.objects.bulk_create(rows)
        engine.compute_range(Employee.objects.select_related("shift_timetable"), start, today)
        seed_leaves(today, rnd)

        self.stdout.write(self.style.SUCCESS(f"Seeded {Employee.objects.count()} employees, {len(rows)} punches."))
        self.stdout.write(f"Logins (password {DEMO_PASSWORD}): admin@ / hr@ / hod.cs@ / employee@cuivehari.edu.pk")
        self.stdout.write("Admin, HR and HOD set up 2FA on first login; `manage.py totp <email>` prints a code.")


def seed_leaves(today, rnd):
    """A month of leave around today, run through the real workflow so balances and attendance agree.
    Roughly two in three get approved (HOD step first where the department has one), the rest stay pending."""
    hr = User.objects.get(role=Role.HR_ADMIN)
    cl, el = LeaveType.objects.get(code="CL"), LeaveType.objects.get(code="EL")
    first = today.replace(day=1)
    days = [d for d in engine.working_days(first - timedelta(days=7), first + timedelta(days=45))]
    made = 0
    for emp in Employee.objects.exclude(user__role__in=[Role.SUPER_ADMIN, Role.HR_ADMIN]).order_by("id"):
        for _ in range(rnd.choice([0, 1, 1, 2])):
            start = rnd.choice(days)
            lt = el if emp.employee_type != "faculty" and rnd.random() < 0.4 else cl
            span = engine.working_days(start, start + timedelta(days=6))[:rnd.choice([1, 1, 2, 3])]
            try:
                app = services.apply_leave(services.ServiceRequest(hr), emp, lt, span[0], span[-1], "Personal work")
                if rnd.random() < 0.66:
                    while app.status == "pending":
                        step = services.current_step(app)
                        approver = step.approver_user if step.approver_role == "hod" else hr
                        services.decide_leave(services.ServiceRequest(approver), app.id, True)
                        app.refresh_from_db()
                made += 1
            except services.WorkflowError:
                continue  # overlaps or balance limits: skip, demo data only
    return made
