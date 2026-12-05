"""One-time migration from the BioTime / ZKTeco Access database (att2000.mdb).

Export the three tables to CSV first, e.g. with mdbtools:
    mdb-export att2000.mdb DEPARTMENTS > DEPARTMENTS.csv
    mdb-export att2000.mdb USERINFO    > USERINFO.csv
    mdb-export att2000.mdb CHECKINOUT  > CHECKINOUT.csv
Then: manage.py import_legacy <folder>            (dry run, prints validation report)
      manage.py import_legacy <folder> --commit   (writes, then computes attendance)
"""
import csv
from datetime import date, datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core import engine
from core.models import AttendanceRawLog, Department, Employee, EmployeeDepartmentHistory


class DryRun(Exception):
    pass


def rows(path):
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        return list(csv.DictReader(f))


def parse_time(s):
    for fmt in ("%m/%d/%y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            pass
    return None


class Command(BaseCommand):
    help = "Import DEPARTMENTS/USERINFO/CHECKINOUT CSVs exported from att2000.mdb."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--commit", action="store_true")

    def handle(self, folder, commit, **opts):
        folder = Path(folder)
        for name in ("DEPARTMENTS", "USERINFO", "CHECKINOUT"):
            if not (folder / f"{name}.csv").exists():
                raise CommandError(f"Missing {name}.csv in {folder}")
        report = {"departments": 0, "employees": 0, "employees_skipped": 0, "punches": 0, "punch_duplicates": 0,
                  "punch_unmapped_user": 0, "punch_bad_time": 0}
        try:
            with transaction.atomic():
                depts = {}
                for r in rows(folder / "DEPARTMENTS.csv"):
                    depts[r["DEPTID"]], created = Department.objects.get_or_create(
                        name=r["DEPTNAME"].strip(), defaults={"code": f"D{r['DEPTID']}"})
                    report["departments"] += created
                badge_of = {}
                for r in rows(folder / "USERINFO.csv"):
                    badge = r.get("Badgenumber", "").strip()
                    if not badge.isdigit():
                        report["employees_skipped"] += 1
                        continue
                    badge_of[r["USERID"]] = int(badge)
                    emp_no = (r.get("SSN") or "").strip() or f"VE-{badge}"
                    if Employee.objects.filter(biometric_id=int(badge)).exists():
                        continue
                    dept = depts.get(r.get("DEFAULTDEPTID", ""))
                    emp = Employee.objects.create(emp_no=emp_no, biometric_id=int(badge),
                                                  full_name=(r.get("Name") or emp_no).strip(),
                                                  designation=(r.get("TITLE") or "").strip(),
                                                  current_department=dept, date_joined=date(2000, 1, 1))
                    if dept:
                        EmployeeDepartmentHistory.objects.create(employee=emp, department=dept,
                                                                 effective_from=emp.date_joined)
                    report["employees"] += 1
                seen, batch, lo, hi = set(), [], None, None
                existing = set(AttendanceRawLog.objects.values_list("biometric_id", "punch_time"))
                for r in rows(folder / "CHECKINOUT.csv"):
                    badge = badge_of.get(r["USERID"])
                    when = parse_time(r["CHECKTIME"])
                    if badge is None:
                        report["punch_unmapped_user"] += 1
                        continue
                    if not when:
                        report["punch_bad_time"] += 1
                        continue
                    at = timezone.make_aware(when)
                    if (badge, at) in seen or (badge, at) in existing:
                        report["punch_duplicates"] += 1
                        continue
                    seen.add((badge, at))
                    batch.append(AttendanceRawLog(biometric_id=badge, punch_time=at, source="sdk_pull",
                                                  punch_direction={"I": "in", "O": "out"}.get(r.get("CHECKTYPE"),
                                                                                               "unknown"),
                                                  raw_payload=f"att2000.mdb CHECKINOUT {r}"))
                    lo, hi = min(lo or when.date(), when.date()), max(hi or when.date(), when.date())
                AttendanceRawLog.objects.bulk_create(batch, batch_size=2000)
                report["punches"] = len(batch)
                if not commit:
                    raise DryRun()
                if lo:
                    engine.compute_range(Employee.objects.select_related("shift_timetable"), lo, hi)
        except DryRun:
            self.stdout.write("DRY RUN - nothing written.")
        for k, v in report.items():
            self.stdout.write(f"{k:>22}: {v}")
