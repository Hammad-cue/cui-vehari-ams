from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views as v

router = SimpleRouter(trailing_slash=False)
router.register("departments", v.DepartmentViewSet, basename="department")
router.register("timetables", v.TimetableViewSet, basename="timetable")
router.register("leave-types", v.LeaveTypeViewSet, basename="leavetype")
router.register("leave-groups", v.LeaveGroupViewSet, basename="leavegroup")
router.register("holidays", v.HolidayViewSet, basename="holiday")
router.register("devices", v.DeviceViewSet, basename="device")
router.register("employees", v.EmployeeViewSet, basename="employee")
router.register("users", v.UserViewSet, basename="user")

urlpatterns = [
    path("auth/login", v.Login.as_view()),
    path("auth/2fa", v.TwoFactor.as_view()),
    path("auth/refresh", v.Refresh.as_view()),
    path("auth/logout", v.Logout.as_view()),
    path("auth/me", v.me),
    path("auth/change-password", v.change_password),
    path("dashboard", v.dashboard),
    path("attendance", v.attendance),
    path("attendance/recalculate", v.recalculate),
    path("leaves", v.LeaveList.as_view()),
    path("leaves/calendar", v.leave_calendar),
    path("leaves/<int:pk>/decide", v.leave_decide),
    path("leaves/<int:pk>/cancel", v.leave_cancel),
    path("leaves/<int:pk>/document", v.leave_document),
    path("leave-balances", v.leave_balances),
    path("corrections", v.CorrectionList.as_view()),
    path("corrections/<int:pk>/decide", v.correction_decide),
    path("rules", v.Rules.as_view()),
    path("system", v.System.as_view()),
    path("notifications", v.notifications),
    path("notifications/read", v.notifications_read),
    path("audit", v.audit_log),
    path("reports/<slug:kind>", v.report),
    *router.urls,
]
