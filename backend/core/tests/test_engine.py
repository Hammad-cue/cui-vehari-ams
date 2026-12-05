"""R07-R11: calculation engine edge cases."""
from datetime import date, time, timedelta

from django.test import TestCase

from core import engine
from core.models import (AttendanceRecord, AttendanceRule, LeaveApplication, LeaveType, PublicHoliday,
                         ShiftTimetable, Status)

from .helpers import MONDAY, base, punch


class EngineTest(TestCase):
    def setUp(self):
        self.emp = base()["emp"]

    def day(self, d, *punches):
        for hh, mm, *direction in punches:
            punch(self.emp, d, hh, mm, *direction)
        engine.compute_day(self.emp, d)
        return AttendanceRecord.objects.get(employee=self.emp, date=d)

    def test_on_time_is_present_with_actual_minutes(self):
        r = self.day(MONDAY, (8, 0), (16, 0))
        self.assertEqual((r.status, r.worked_minutes, r.late_flag, r.early_flag), (Status.PRESENT, 480, False, False))

    def test_late_after_1005_is_half_day(self):
        r = self.day(MONDAY, (10, 6), (17, 0))
        self.assertEqual((r.status, r.late_flag), (Status.HALF_DAY, True))

    def test_exactly_1005_is_not_late(self):
        self.assertEqual(self.day(MONDAY, (10, 5), (17, 0)).status, Status.PRESENT)

    def test_early_out_before_1530_is_half_day(self):
        r = self.day(MONDAY, (8, 0), (15, 29))
        self.assertEqual((r.status, r.early_flag), (Status.HALF_DAY, True))

    def test_out_at_1530_is_not_early(self):
        self.assertEqual(self.day(MONDAY, (8, 0), (15, 30)).status, Status.PRESENT)

    def test_missing_checkout_on_past_day(self):
        r = self.day(MONDAY, (8, 0))
        self.assertEqual((r.status, r.missing_checkout_flag, r.worked_minutes), (Status.HALF_DAY, True, 0))

    def test_missing_checkout_today_not_flagged_yet(self):
        rule = AttendanceRule.objects.get()
        vals = engine.evaluate(rule, None, MONDAY, *engine.match_punches([punch(self.emp, MONDAY, 8, 0)], rule),
                               today=MONDAY)
        self.assertEqual((vals["status"], vals["missing_checkout_flag"]), (Status.PRESENT, False))

    def test_no_punches_is_absent(self):
        engine.compute_range([self.emp], MONDAY, MONDAY)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emp, date=MONDAY).status, Status.ABSENT)

    def test_only_checkout_follows_no_checkin_action(self):
        self.assertEqual(self.day(MONDAY, (16, 0, "out")).status, Status.ABSENT)
        AttendanceRule.objects.update(no_checkin_action="half_day")
        engine.compute_day(self.emp, MONDAY)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emp, date=MONDAY).status, Status.HALF_DAY)

    def test_worked_minutes_capped_at_workday(self):
        self.assertEqual(self.day(MONDAY, (7, 0), (19, 0)).worked_minutes, 480)

    def test_half_day_still_counts_actual_minutes(self):
        r = self.day(MONDAY, (10, 30), (17, 30))
        self.assertEqual((r.status, r.worked_minutes), (Status.HALF_DAY, 420))

    def test_second_half_day_in_week_is_full_absent_override_hours_kept(self):
        self.day(MONDAY, (10, 30), (17, 0))
        r = self.day(MONDAY + timedelta(days=2), (8, 0), (14, 0))
        self.assertEqual((r.status, r.worked_minutes), (Status.FULL_ABSENT_OVERRIDE, 360))

    def test_every_second_half_day_is_overridden(self):
        for i in range(4):
            self.day(MONDAY + timedelta(days=i), (10, 30), (17, 0))
        got = list(AttendanceRecord.objects.filter(employee=self.emp).order_by("date").values_list("status", flat=True))
        self.assertEqual(got, [Status.HALF_DAY, Status.FULL_ABSENT_OVERRIDE] * 2)

    def test_half_days_in_different_weeks_not_combined(self):
        self.day(MONDAY + timedelta(days=4), (10, 30), (17, 0))
        r = self.day(MONDAY + timedelta(days=7), (10, 30), (17, 0))
        self.assertEqual(r.status, Status.HALF_DAY)

    def test_weekend(self):
        self.assertEqual(self.day(MONDAY + timedelta(days=5), (9, 0), (13, 0)).status, Status.WEEKEND)

    def test_holiday(self):
        PublicHoliday.objects.create(name="Iqbal Day", date=MONDAY, academic_year=2026)
        engine.compute_range([self.emp], MONDAY, MONDAY)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emp, date=MONDAY).status, Status.HOLIDAY)

    def test_approved_leave(self):
        lt = LeaveType.objects.create(name="Casual", code="CL", annual_quota=10)
        LeaveApplication.objects.create(employee=self.emp, leave_type=lt, from_date=MONDAY, to_date=MONDAY,
                                        total_days=1, reason="x", status="approved")
        engine.compute_range([self.emp], MONDAY, MONDAY)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emp, date=MONDAY).status, Status.LEAVE)

    def test_rule_versioning_keeps_old_records_on_old_rule(self):
        AttendanceRule.objects.create(effective_from=MONDAY + timedelta(days=1), checkin_window_end=time(10, 30),
                                      weekend_days=["saturday", "sunday"])
        old = self.day(MONDAY, (10, 10), (17, 0))
        new = self.day(MONDAY + timedelta(days=1), (10, 10), (17, 0))
        self.assertEqual((old.late_flag, new.late_flag), (True, False))
        self.assertNotEqual(old.rule_version_id, new.rule_version_id)

    def test_bounce_punches_within_interval_ignored(self):
        r = self.day(MONDAY, (8, 0), (8, 3))
        self.assertTrue(r.missing_checkout_flag)

    def test_manual_override_not_recomputed(self):
        r = self.day(MONDAY, (10, 30), (17, 0))
        AttendanceRecord.objects.filter(pk=r.pk).update(status=Status.PRESENT, is_manual_override=True)
        engine.compute_day(self.emp, MONDAY)
        self.assertEqual(AttendanceRecord.objects.get(pk=r.pk).status, Status.PRESENT)

    def test_shift_timetable_overrides_windows(self):
        self.emp.shift_timetable = ShiftTimetable.objects.create(
            name="Flex", on_duty_time=time(9), off_duty_time=time(18), checkin_window_start=time(8),
            checkin_window_end=time(11), checkout_window_start=time(12), checkout_window_end=time(20),
            early_leave_before=time(16))
        self.emp.save()
        self.assertEqual(self.day(MONDAY, (10, 30), (16, 30)).status, Status.PRESENT)

    def test_working_days_skip_weekends_and_holidays(self):
        PublicHoliday.objects.create(name="H", date=MONDAY + timedelta(days=7), academic_year=2026)
        # Fri + 1 working day jumps the weekend and the Monday holiday to Tuesday.
        self.assertEqual(engine.add_working_days(MONDAY + timedelta(days=4), 1), date(2026, 11, 10))
        self.assertEqual(len(engine.working_days(MONDAY, MONDAY + timedelta(days=13))), 9)
