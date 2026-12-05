"""The 7 predefined reports (plan §8 Phase 4). Department filter uses the department the employee was in
on each record's date, so transfers never move history."""
import csv
import io

from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook

from .models import AttendanceRecord, CorrectionRequest, EmployeeDepartmentHistory, LeaveBalance, Status


def _dept_at(field="date"):
    return EmployeeDepartmentHistory.objects.filter(
        employee=OuterRef("employee"), effective_from__lte=OuterRef(field)
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=OuterRef(field)))


def _records(employees, start, end, dept):
    qs = AttendanceRecord.objects.filter(employee__in=employees, date__range=(start, end))
    if dept:
        qs = qs.filter(Exists(_dept_at().filter(department_id=dept)))
    return qs.annotate(dept_name=Subquery(_dept_at().order_by("-effective_from").values("department__name")[:1]))


def _t(dt):
    return timezone.localtime(dt).strftime("%H:%M") if dt else ""


def _record_rows(qs):
    return [{"emp_no": r.employee.emp_no, "name": r.employee.full_name, "department": r.dept_name or "",
             "date": r.date.isoformat(), "check_in": _t(r.check_in), "check_out": _t(r.check_out),
             "worked_hours": round(r.worked_minutes / 60, 2), "status": r.get_status_display(),
             "late": "Yes" if r.late_flag else "", "early": "Yes" if r.early_flag else "",
             "missing_checkout": "Yes" if r.missing_checkout_flag else ""}
            for r in qs.select_related("employee").order_by("date", "employee__emp_no")]


RECORD_COLS = [("emp_no", "Emp No"), ("name", "Name"), ("department", "Department"), ("date", "Date"),
               ("check_in", "Check In"), ("check_out", "Check Out"), ("worked_hours", "Worked Hours"),
               ("status", "Status"), ("late", "Late"), ("early", "Early"), ("missing_checkout", "Missing C/Out")]


def monthly_summary(emps, start, end, dept):
    qs = (_records(emps, start, end, dept).values("employee__emp_no", "employee__full_name")
          .annotate(present=Count("id", filter=Q(status=Status.PRESENT)),
                    half_day=Count("id", filter=Q(status=Status.HALF_DAY)),
                    absent=Count("id", filter=Q(status__in=[Status.ABSENT, Status.FULL_ABSENT_OVERRIDE])),
                    leave=Count("id", filter=Q(status=Status.LEAVE)),
                    late=Count("id", filter=Q(late_flag=True)), early=Count("id", filter=Q(early_flag=True)),
                    minutes=Sum("worked_minutes"))
          .order_by("employee__emp_no"))
    cols = [("emp_no", "Emp No"), ("name", "Name"), ("present", "Present"), ("half_day", "Half Day"),
            ("absent", "Absent"), ("leave", "Leave"), ("late", "Late"), ("early", "Early"),
            ("worked_hours", "Worked Hours")]
    rows = [{"emp_no": r["employee__emp_no"], "name": r["employee__full_name"], "present": r["present"],
             "half_day": r["half_day"], "absent": r["absent"], "leave": r["leave"], "late": r["late"],
             "early": r["early"], "worked_hours": round((r["minutes"] or 0) / 60, 2)} for r in qs]
    return cols, rows


def daily_sheet(emps, start, end, dept):
    return RECORD_COLS, _record_rows(_records(emps, start, start, dept))


def late_arrivals(emps, start, end, dept):
    return RECORD_COLS, _record_rows(_records(emps, start, end, dept).filter(late_flag=True))


def early_departures(emps, start, end, dept):
    return RECORD_COLS, _record_rows(_records(emps, start, end, dept).filter(early_flag=True))


def absentees(emps, start, end, dept):
    qs = _records(emps, start, end, dept).filter(status__in=[Status.ABSENT, Status.FULL_ABSENT_OVERRIDE])
    return RECORD_COLS, _record_rows(qs)


def leave_balances(emps, start, end, dept):
    qs = LeaveBalance.objects.filter(employee__in=emps, year=start.year).select_related("employee", "leave_type")
    if dept:
        qs = qs.filter(employee__current_department_id=dept)
    cols = [("emp_no", "Emp No"), ("name", "Name"), ("leave_type", "Leave Type"), ("opening", "Opening"),
            ("accrued", "Accrued"), ("used", "Used"), ("pending", "Pending"), ("closing", "Closing")]
    rows = [{"emp_no": b.employee.emp_no, "name": b.employee.full_name, "leave_type": b.leave_type.name,
             "opening": float(b.opening_balance), "accrued": float(b.accrued), "used": float(b.used),
             "pending": float(b.pending), "closing": float(b.closing_balance)}
            for b in qs.order_by("employee__emp_no", "leave_type__name")]
    return cols, rows


def correction_history(emps, start, end, dept):
    qs = CorrectionRequest.objects.filter(employee__in=emps, attendance_date__range=(start, end)).select_related(
        "employee", "requested_by", "assigned_to", "resolved_by")
    if dept:
        qs = qs.filter(Exists(_dept_at("attendance_date").filter(department_id=dept)))
    cols = [("emp_no", "Emp No"), ("name", "Name"), ("date", "Date"), ("original_status", "Original Status"),
            ("requested_status", "Requested Status"), ("requested_in", "Requested In"),
            ("requested_out", "Requested Out"), ("reason", "Reason"), ("status", "Status"),
            ("requested_by", "Requested By"), ("assigned_to", "Assigned To"), ("resolved_by", "Resolved By"),
            ("resolved_at", "Resolved At")]
    rows = [{"emp_no": c.employee.emp_no, "name": c.employee.full_name, "date": c.attendance_date.isoformat(),
             "original_status": c.original_status, "requested_status": c.requested_status,
             "requested_in": _t(c.requested_check_in), "requested_out": _t(c.requested_check_out),
             "reason": c.reason, "status": c.status, "requested_by": c.requested_by.email,
             "assigned_to": c.assigned_to.email if c.assigned_to else "",
             "resolved_by": c.resolved_by.email if c.resolved_by else "",
             "resolved_at": timezone.localtime(c.resolved_at).strftime("%Y-%m-%d %H:%M") if c.resolved_at else ""}
            for c in qs.order_by("attendance_date")]
    return cols, rows


REPORTS = {
    "monthly-summary": ("Monthly Attendance Summary", monthly_summary),
    "daily-sheet": ("Daily Attendance Sheet", daily_sheet),
    "late-arrivals": ("Late Arrivals", late_arrivals),
    "early-departures": ("Early Departures", early_departures),
    "absentees": ("Absent Employees", absentees),
    "leave-balances": ("Leave Balance", leave_balances),
    "correction-history": ("Correction Request History", correction_history),
}


def safe_cell(v):
    """Names and reasons are user input; Excel would run a leading = + - @ as a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def export(title, cols, rows, fmt):
    filename = f"{title.replace(' ', '_')}.{fmt}"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([label for _, label in cols])
        w.writerows([[safe_cell(r[k]) for k, _ in cols] for r in rows])
        resp = HttpResponse(buf.getvalue(), content_type="text/csv")
    else:
        wb = Workbook(write_only=True)
        ws = wb.create_sheet(title[:31])
        ws.append([label for _, label in cols])
        for r in rows:
            ws.append([safe_cell(r[k]) for k, _ in cols])
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(buf.getvalue(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp
