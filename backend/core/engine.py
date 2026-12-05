"""Attendance calculation engine (plan §3, §8 Phase 2).

- Status flags and worked minutes are independent: a half-day still counts the actual minutes.
- Half-day trigger: late in (> check-in window end) OR early out (< early-leave threshold) OR missing checkout.
- Every 2nd half-day in a Monday-starting week becomes full_absent_override (hours are not zeroed).
- The rule version is picked by date, so old records keep the rule that was active then.
"""
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from .models import (AttendanceRawLog, AttendanceRecord, AttendanceRule, LeaveApplication, PublicHoliday,
                     Status)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
HALF = {Status.HALF_DAY, Status.FULL_ABSENT_OVERRIDE}


def daterange(start, end):
    for i in range((end - start).days + 1):
        yield start + timedelta(days=i)


class Rules:
    """All rule versions loaded once; `on(d)` returns the version active on date d."""

    def __init__(self):
        self.versions = list(AttendanceRule.objects.order_by("effective_from", "id"))
        if not self.versions:
            raise RuntimeError("No attendance rule configured")

    def on(self, d):
        active = self.versions[0]
        for r in self.versions:
            if r.effective_from <= d:
                active = r
        return active


def rule_for(d):
    return Rules().on(d)


def holiday_dates(start, end):
    return set(PublicHoliday.objects.filter(date__range=(start, end), is_optional=False)
               .values_list("date", flat=True))


def working_days(start, end):
    rules, hols = Rules(), holiday_dates(start, end)
    return [d for d in daterange(start, end) if WEEKDAYS[d.weekday()] not in rules.on(d).weekend_days
            and d not in hols]


def add_working_days(start, n):
    """The date n working days after `start` (weekends and public holidays skipped)."""
    span = working_days(start + timedelta(days=1), start + timedelta(days=n * 3 + 14))
    return span[n - 1]


def _windows(rule, shift):
    src = shift or rule
    return {
        "checkin_end": src.checkin_window_end,
        "early_before": shift.early_leave_before if shift else rule.early_leave_threshold,
    }


def local_time(dt):
    return timezone.localtime(dt).time()


def evaluate(rule, shift, d, check_in, check_out, today=None):
    """Pure function: flags + status + minutes for one day's matched punches."""
    today = today or timezone.localdate()
    w = _windows(rule, shift)
    late = bool(check_in and local_time(check_in) > w["checkin_end"])
    early = bool(check_out and local_time(check_out) < w["early_before"])
    # Today's checkout may still happen; only flag it once the day is over.
    missing_out = bool(check_in and not check_out and d < today)
    worked = 0
    if check_in and check_out:
        worked = max(0, min(int((check_out - check_in).total_seconds() // 60), rule.workday_minutes))
    if not check_in and not check_out:
        status = Status.ABSENT
    elif not check_in:
        status = Status.HALF_DAY if rule.no_checkin_action == "half_day" else Status.ABSENT
    elif late or early or missing_out:
        status = Status.HALF_DAY
    else:
        status = Status.PRESENT
    return {"check_in": check_in, "check_out": check_out, "worked_minutes": worked, "status": status,
            "late_flag": late, "early_flag": early, "missing_checkout_flag": missing_out}


def match_punches(punches, rule):
    """First punch = in, last = out. Punches closer than shift_interval_mins to the previous one are bounces."""
    kept = []
    for p in punches:
        if not kept or (p.punch_time - kept[-1].punch_time) >= timedelta(minutes=rule.shift_interval_mins):
            kept.append(p)
    if not kept:
        return None, None
    if len(kept) == 1:
        p = kept[0]
        return (None, p.punch_time) if p.punch_direction == "out" else (p.punch_time, None)
    return kept[0].punch_time, kept[-1].punch_time


def compute_range(employees, start, end):
    """(Re)compute attendance_records for employees over [start, end]. Manual overrides are left untouched."""
    today = timezone.localdate()
    end = min(end, today)
    if end < start:
        return
    rules = Rules()
    hols = holiday_dates(start, end)
    tz = timezone.get_current_timezone()
    lo = timezone.make_aware(datetime.combine(start, time.min), tz)
    hi = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)
    for emp in employees:
        by_day = {}
        if emp.biometric_id is not None:
            for p in AttendanceRawLog.objects.filter(biometric_id=emp.biometric_id, punch_time__gte=lo,
                                                     punch_time__lt=hi).order_by("punch_time"):
                by_day.setdefault(timezone.localdate(p.punch_time), []).append(p)
        leave_days = set()
        for lv in LeaveApplication.objects.filter(employee=emp, status="approved", from_date__lte=end,
                                                  to_date__gte=start):
            leave_days.update(daterange(lv.from_date, lv.to_date))
        existing = {r.date: r for r in AttendanceRecord.objects.filter(employee=emp, date__range=(start, end))}
        weeks = set()
        for d in daterange(max(start, emp.date_joined), end):
            rec = existing.get(d)
            if rec and rec.is_manual_override:
                continue
            punches = by_day.get(d, [])
            if d == today and not punches and d not in leave_days:
                continue  # not absent yet; the nightly job settles today
            rule = rules.on(d)
            vals = evaluate(rule, emp.shift_timetable, d, *match_punches(punches, rule), today=today)
            if d in hols:
                vals["status"] = Status.HOLIDAY
            elif WEEKDAYS[d.weekday()] in rule.weekend_days:
                vals["status"] = Status.WEEKEND
            elif d in leave_days:
                vals["status"] = Status.LEAVE
            vals["rule_version"] = rule
            AttendanceRecord.objects.update_or_create(employee=emp, date=d, defaults=vals)
            weeks.add(d - timedelta(days=d.weekday()))
        for monday in weeks:
            apply_week_override(emp, monday)


def apply_week_override(emp, monday):
    """Two half-days in the same week = one full absent (every 2nd half-day is overridden)."""
    recs = AttendanceRecord.objects.filter(employee=emp, date__range=(monday, monday + timedelta(days=6)),
                                           status__in=HALF, is_manual_override=False).order_by("date")
    for i, rec in enumerate(recs, start=1):
        want = Status.FULL_ABSENT_OVERRIDE if i % 2 == 0 else Status.HALF_DAY
        if rec.status != want:
            AttendanceRecord.objects.filter(pk=rec.pk).update(status=want)


def compute_day(emp, d: date):
    compute_range([emp], d, d)
