import base64
from datetime import date, datetime, timedelta
from pathlib import Path

import pyotp
import qrcode
import qrcode.image.svg
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import connection, transaction
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from . import adms, engine, reports, sdk, services
from .auth import perms, roles
from .models import (PRIVILEGED, AttendanceRawLog, AttendanceRecord, AttendanceRule, AuditLog, CorrectionRequest,
                     Department, Device, DeviceBufferPunch, DeviceSync, Employee, EmployeeDepartmentHistory,
                     LeaveApplication, LeaveGroup, LeaveType, Notification, PublicHoliday, Role, ShiftTimetable, Status, SystemConfig, User, UserSession)
from .serializers import (AttendanceRecordSerializer, AuditSerializer, CorrectionSerializer, DepartmentSerializer,
                          DeviceSerializer, EmployeeSerializer, HolidaySerializer, LeaveApplicationSerializer,
                          LeaveGroupSerializer, LeaveTypeSerializer, NotificationSerializer, RuleSerializer,
                          ShiftTimetableSerializer, SyncSerializer, UserSerializer)
from .services import WorkflowError, audit, client_ip, snapshot

SA, HR, HOD, EMP = Role.SUPER_ADMIN, Role.HR_ADMIN, Role.HOD, Role.EMPLOYEE
ADMINS = roles(SA, HR)
STAFF = perms(SA, HR)
COOKIE = "ams_refresh"


def exception_handler(exc, context):
    if isinstance(exc, (WorkflowError, PermissionError)):
        return Response({"detail": str(exc)}, status=400)
    if isinstance(exc, ObjectDoesNotExist):
        return Response({"detail": "Not found."}, status=404)
    if isinstance(exc, ValueError):  # bad ids, dates, numbers from the client; never echo internals
        return Response({"detail": "Invalid value in request."}, status=400)
    return drf_exception_handler(exc, context)


def bad(msg, code=400):
    return Response({"detail": str(msg)}, status=code)


def parse_date(value, default=None):
    try:
        return date.fromisoformat(value) if value else default
    except ValueError:
        raise WorkflowError(f"Invalid date: {value}")


def local_dt(d, hhmm):
    """'HH:MM' on date d (PKT) -> aware datetime, or None."""
    if not hhmm:
        return None
    return timezone.make_aware(datetime.combine(d, datetime.strptime(hhmm, "%H:%M").time()))


# ---------------- health ----------------

def health(request):
    """DB always; broker and workers only when Celery runs for real (docker-compose)."""
    checks = {}
    try:
        connection.ensure_connection()
        checks["db"] = True
    except Exception:
        checks["db"] = False
    if not settings.CELERY_TASK_ALWAYS_EAGER:
        from ams.celery import app
        try:
            app.connection_for_read().ensure_connection(max_retries=1, timeout=2)
            checks["redis"] = True
            checks["celery_workers"] = len(app.control.ping(timeout=1)) > 0
        except Exception:
            checks["redis"] = checks["celery_workers"] = False
    ok = all(checks.values())
    return JsonResponse({**checks, "status": "ok" if ok else "degraded"}, status=200 if ok else 503)


# ---------------- auth ----------------

def me_payload(user):
    emp = user.employee_or_none
    return {"id": user.id, "email": user.email, "role": user.role, "force_password_change": user.force_password_change,
            "simulator": settings.AMS_SIMULATOR,
            "employee": {"id": emp.id, "name": emp.full_name, "emp_no": emp.emp_no,
                         "department": emp.current_department.name if emp.current_department else None}
            if emp else None}


def issue_tokens(request, user):
    cfg = SystemConfig.get()
    limit = cfg.max_sessions_employee if user.role == EMP else cfg.max_sessions_privileged
    session = UserSession.objects.create(user=user)
    stale = UserSession.objects.filter(user=user).order_by("-created_at").values_list("id", flat=True)[limit:]
    UserSession.objects.filter(id__in=list(stale)).delete()  # oldest sessions are signed out
    refresh = RefreshToken.for_user(user)
    refresh["sid"] = str(session.sid)
    user.last_login = timezone.now()
    user.failed_login_count = 0
    user.save(update_fields=["last_login", "failed_login_count"])
    audit(request, "LOGIN", user, actor=user)
    resp = Response({"access": str(refresh.access_token), "user": me_payload(user)})
    resp.set_cookie(COOKIE, str(refresh), max_age=7 * 86400, httponly=True, samesite="Strict",
                    secure=not settings.DEBUG, path="/api/auth/")
    return resp


def register_failure(request, user):
    user.failed_login_count += 1
    audit(request, "LOGIN_FAILED", user, actor=user)
    if user.failed_login_count >= 5:
        user.locked_until = timezone.now() + timedelta(minutes=15)
        user.failed_login_count = 0
        audit(request, "ACCOUNT_LOCKED", user, actor=user)
        for admin in User.objects.filter(role=SA, is_active=True):
            services.notify(admin, "FAILED_LOGINS", "Account locked after failed logins",
                            f"{user.email} locked for 15 min. Last IP: {client_ip(request)}")
    user.save(update_fields=["failed_login_count", "locked_until"])


class AuthView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class Login(AuthView):
    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        user = User.objects.filter(email=email).first()
        if not user:
            User().set_password(request.data.get("password") or "")  # equalise timing for unknown emails
        if user and user.locked_until and user.locked_until > timezone.now():
            return bad(f"Account locked until {timezone.localtime(user.locked_until):%H:%M}", 423)
        if not user or not user.is_active or not user.check_password(request.data.get("password") or ""):
            if user:
                register_failure(request, user)
            return bad("Invalid email or password", 401)
        if user.role not in PRIVILEGED:
            return issue_tokens(request, user)
        challenge = signing.dumps({"uid": user.id}, salt="2fa")
        if user.totp_enabled:
            return Response({"twofa": "verify", "challenge": challenge})
        if not user.totp_secret:
            user.totp_secret = pyotp.random_base32()
            user.save(update_fields=["totp_secret"])
        uri = pyotp.TOTP(user.totp_secret).provisioning_uri(user.email, issuer_name="CUI Vehari AMS")
        svg = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage).to_string()
        return Response({"twofa": "setup", "challenge": challenge, "secret": user.totp_secret,
                         "qr": "data:image/svg+xml;base64," + base64.b64encode(svg).decode()})


class TwoFactor(AuthView):
    def post(self, request):
        try:
            uid = signing.loads(request.data.get("challenge") or "", salt="2fa", max_age=300)["uid"]
        except signing.BadSignature:
            return bad("Login expired, sign in again", 401)
        user = User.objects.filter(id=uid, is_active=True).first()
        if not user or not user.totp_secret:  # deactivated or 2FA reset since the password step
            return bad("Login expired, sign in again", 401)
        if user.locked_until and user.locked_until > timezone.now():
            return bad("Account locked", 423)
        code = str(request.data.get("code") or "")
        if not pyotp.TOTP(user.totp_secret).verify(code, valid_window=1):
            register_failure(request, user)
            return bad("Invalid code", 401)
        if not cache.add(f"totp-used:{user.id}:{code}", 1, timeout=120):  # a code works once
            return bad("That code was already used. Wait for the next one.", 401)
        if not user.totp_enabled:
            user.totp_enabled = True
            user.save(update_fields=["totp_enabled"])
            audit(request, "2FA_ENABLED", user, actor=user)
        return issue_tokens(request, user)


class Refresh(AuthView):
    throttle_classes = []

    def post(self, request):
        try:
            token = RefreshToken(request.COOKIES.get(COOKIE, ""))
            user = User.objects.get(id=token["user_id"], is_active=True)
        except (TokenError, User.DoesNotExist, KeyError):
            return bad("Not signed in", 401)
        if not UserSession.objects.filter(user=user, sid=token.get("sid")).exists():
            return bad("Session ended", 401)
        return Response({"access": str(token.access_token), "user": me_payload(user)})


class Logout(AuthView):
    throttle_classes = []

    def post(self, request):
        try:
            UserSession.objects.filter(sid=RefreshToken(request.COOKIES.get(COOKIE, "")).get("sid")).delete()
        except TokenError:
            pass
        resp = Response({"ok": True})
        resp.delete_cookie(COOKIE, path="/api/auth/")
        return resp


@api_view(["POST"])
def change_password(request):
    user = request.user
    if not user.check_password(request.data.get("old_password") or ""):
        return bad("Current password is wrong")
    new = request.data.get("new_password") or ""
    if user.check_password(new):
        return bad("Choose a password different from the current one")
    try:
        validate_password(new, user)
    except ValidationError as e:
        return bad(" ".join(e.messages))
    user.set_password(new)
    user.force_password_change = False
    user.save()
    UserSession.objects.filter(user=user).exclude(sid=request.auth.get("sid")).delete()  # sign out elsewhere
    audit(request, "PASSWORD_CHANGED", user)
    return Response(me_payload(user))


change_password.cls.allow_before_password_change = True


@api_view(["GET"])
def me(request):
    return Response(me_payload(request.user))


me.cls.allow_before_password_change = True


# ---------------- CRUD ----------------

class AuditedViewSet(viewsets.ModelViewSet):
    label = ""
    write_roles = (SA, HR)

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [p() for p in perms(*self.write_roles)]
        return super().get_permissions()

    def perform_create(self, serializer):
        obj = serializer.save()
        audit(self.request, f"{self.label}_CREATED", obj, None, snapshot(obj))

    def perform_update(self, serializer):
        before = snapshot(serializer.instance)
        obj = serializer.save()
        audit(self.request, f"{self.label}_UPDATED", obj, before, snapshot(obj))

    def perform_destroy(self, obj):
        audit(self.request, f"{self.label}_DELETED", obj, snapshot(obj), None)
        obj.delete()


NO_DELETE = ["get", "post", "put", "patch", "head", "options"]  # soft delete via is_active


class DepartmentViewSet(AuditedViewSet):
    queryset = Department.objects.select_related("hod_user").order_by("name")
    serializer_class = DepartmentSerializer
    label = "DEPARTMENT"
    http_method_names = NO_DELETE

    def perform_update(self, serializer):
        hod = serializer.validated_data.get("hod_user")
        if hod and self.request.user.role != SA:
            raise PermissionDenied("Only a Super Admin assigns HODs")
        super().perform_update(serializer)
        if hod and hod.role == EMP:
            hod.role = HOD  # 2FA becomes mandatory on their next login
            hod.save(update_fields=["role"])


class TimetableViewSet(AuditedViewSet):
    queryset = ShiftTimetable.objects.order_by("name")
    serializer_class = ShiftTimetableSerializer
    label = "TIMETABLE"
    http_method_names = NO_DELETE


class LeaveTypeViewSet(AuditedViewSet):
    queryset = LeaveType.objects.order_by("name")
    serializer_class = LeaveTypeSerializer
    label = "LEAVE_TYPE"
    http_method_names = NO_DELETE


class LeaveGroupViewSet(AuditedViewSet):
    queryset = LeaveGroup.objects.prefetch_related("types__leave_type").order_by("name")
    serializer_class = LeaveGroupSerializer
    label = "LEAVE_GROUP"
    http_method_names = NO_DELETE


class HolidayViewSet(AuditedViewSet):
    serializer_class = HolidaySerializer
    label = "HOLIDAY"

    def get_queryset(self):
        qs = PublicHoliday.objects.order_by("date")
        year = self.request.query_params.get("year")
        return qs.filter(academic_year=year) if year else qs

    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)
        audit(self.request, "HOLIDAY_CREATED", obj, None, snapshot(obj))


class DeviceViewSet(AuditedViewSet):
    queryset = Device.objects.order_by("name")
    serializer_class = DeviceSerializer
    label = "DEVICE"
    write_roles = (SA,)
    http_method_names = NO_DELETE

    def get_permissions(self):
        return [*super().get_permissions(), ADMINS()]

    @action(detail=True, methods=["post"], permission_classes=STAFF)
    def simulate(self, request, pk=None):
        """Stand-in for the physical machine: builds a real ATTLOG push, signs it with the device secret and
        feeds it through the same ADMS ingest path a ZKTeco device uses."""
        if not settings.AMS_SIMULATOR:
            raise NotFound("The machine simulator is turned off")
        device = self.get_object()
        emp = Employee.objects.filter(id=request.data.get("employee")).first()
        if not emp or emp.biometric_id is None:
            return bad("Pick an employee with a biometric ID")
        when = request.data.get("punch_time")
        when = datetime.strptime(when, "%Y-%m-%dT%H:%M") if when else timezone.localtime().replace(tzinfo=None, microsecond=0)
        if timezone.make_aware(when) > timezone.now() + timedelta(minutes=1):
            return bad("A punch cannot be in the future")
        state = {"in": "0", "out": "1"}.get(request.data.get("direction"), "255")
        offline = bool(request.data.get("offline"))
        # The machine always keeps the punch in its own memory; the push only goes out while it is online.
        DeviceBufferPunch.objects.get_or_create(device=device, biometric_id=emp.biometric_id,
                                                punch_time=timezone.make_aware(when),
                                                defaults={"state": state, "pushed": not offline})
        if offline:
            code, text = 200, "STORED ON MACHINE"
        else:
            body = f"{emp.biometric_id}\t{when:%Y-%m-%d %H:%M:%S}\t{state}\t1\t0\t0\t0\n".encode()
            code, text = adms.ingest(device.serial_number, "ATTLOG", body, adms.sign(device.shared_secret, body))
        audit(request, "SIMULATED_PUNCH", device, None,
              {"employee": emp.emp_no, "time": str(when), "result": text, "offline": offline})
        return Response({"result": text, "employee": emp.full_name, "time": f"{when:%Y-%m-%d %H:%M:%S}",
                         "offline": offline}, status=code)

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        """Run the passive SDK pull for this machine now (beat runs it every 5 minutes)."""
        result = sdk.pull(self.get_object())
        audit(request, "SDK_PULL", result.device, None, {"fetched": result.fetched, "recovered": result.recovered})
        return Response(SyncSerializer(result).data)

    @action(detail=False, methods=["get"])
    def syncs(self, request):
        return Response(SyncSerializer(DeviceSync.objects.select_related("device")[:20], many=True).data)


class EmployeeViewSet(AuditedViewSet):
    serializer_class = EmployeeSerializer
    label = "EMPLOYEE"
    http_method_names = NO_DELETE

    def get_queryset(self):
        qs = services.visible_employees(self.request.user).order_by("emp_no")
        p = self.request.query_params
        if p.get("q"):
            qs = qs.filter(Q(full_name__icontains=p["q"]) | Q(emp_no__icontains=p["q"]))
        if p.get("department"):
            qs = qs.filter(current_department_id=p["department"])
        if p.get("active") in ("0", "1"):
            qs = qs.filter(is_active=p["active"] == "1")
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        emp = serializer.save()
        EmployeeDepartmentHistory.objects.create(employee=emp, department=emp.current_department,
                                                 effective_from=emp.date_joined, transferred_by=self.request.user)
        audit(self.request, "EMPLOYEE_CREATED", emp, None, snapshot(emp))
        email = self.request.data.get("email")
        if email and emp.phone_number:
            services.create_login(emp, email)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        user = serializer.instance.user
        if not serializer.instance.is_active and user and user.is_active:  # leaving staff lose their login
            user.is_active = False
            user.save(update_fields=["is_active"])
            UserSession.objects.filter(user=user).delete()
            audit(self.request, "USER_DEACTIVATED", user)

    @action(detail=True, methods=["post"], permission_classes=STAFF)
    def transfer(self, request, pk=None):
        emp = self.get_object()
        dept = Department.objects.filter(id=request.data.get("department"), is_active=True).first()
        if not dept:
            return bad("Pick a department")
        services.transfer(request, emp, dept, parse_date(request.data.get("effective_from")) or timezone.localdate(),
                          request.data.get("reason", ""))
        return Response(EmployeeSerializer(emp, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="create-login", permission_classes=STAFF)
    def create_login(self, request, pk=None):
        emp = self.get_object()
        role = request.data.get("role") or EMP
        if role != EMP and request.user.role != SA:
            return bad("Only a Super Admin can grant privileged roles", 403)
        token = services.create_login(emp, (request.data.get("email") or "").strip(), role)
        audit(request, "LOGIN_CREATED", emp.user, None, snapshot(emp.user))
        return Response({"email": emp.user.email, "token": token, "sent_by_sms": token is None})

    @action(detail=True, methods=["post"], url_path="reset-password", permission_classes=STAFF)
    def reset_password(self, request, pk=None):
        emp = self.get_object()
        if emp.user and emp.user.role != EMP and request.user.role != SA:
            return bad("Only a Super Admin can reset a privileged account's password", 403)
        token = services.reset_password(emp)
        audit(request, "PASSWORD_RESET", emp.user)
        return Response({"email": emp.user.email, "token": token, "sent_by_sms": token is None})

    @action(detail=True)
    def history(self, request, pk=None):
        emp = self.get_object()
        return Response([{"department": h.department.name, "effective_from": h.effective_from,
                          "effective_to": h.effective_to, "reason": h.reason}
                         for h in emp.department_history.select_related("department").order_by("effective_from")])

    @action(detail=False, url_path="import/template", permission_classes=STAFF)
    def import_template(self, request):
        resp = HttpResponse(",".join(services.IMPORT_COLUMNS) + "\n", content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="employee_import_template.csv"'
        return resp

    @action(detail=False, methods=["post"], url_path="import/(?P<step>preview|commit)", permission_classes=STAFF)
    def bulk_import(self, request, step):
        f = request.FILES.get("file")
        if not f:
            return bad("Upload a CSV file")
        text = f.read().decode("utf-8-sig", errors="replace")
        rows = services.import_preview(text) if step == "preview" else services.import_commit(request, text)
        return Response({"rows": rows, "summary": {s: sum(r["status"] == s for r in rows)
                                                   for s in ("ok", "partial", "error")}})


class UserViewSet(AuditedViewSet):
    queryset = User.objects.select_related("employee").order_by("email")
    serializer_class = UserSerializer
    label = "USER"
    write_roles = (SA,)
    http_method_names = ["get", "patch", "post", "head", "options"]

    def get_permissions(self):
        return [p() for p in perms(SA)]

    def create(self, request, *args, **kwargs):
        return bad("Create logins from the Employees page", 405)

    def perform_update(self, serializer):
        user, d = serializer.instance, serializer.validated_data
        old_role = user.role
        # Only Super Admins edit users and none can demote or disable themself, so one always remains.
        if user == self.request.user and (d.get("role", old_role) != old_role or d.get("is_active") is False):
            raise WorkflowError("You cannot change your own role or deactivate your own account")
        super().perform_update(serializer)
        if not user.is_active or user.role != old_role:
            UserSession.objects.filter(user=user).delete()

    @action(detail=True, methods=["post"], url_path="reset-2fa")
    def reset_2fa(self, request, pk=None):
        user = self.get_object()
        user.totp_enabled, user.totp_secret, user.locked_until = False, None, None
        user.save()
        UserSession.objects.filter(user=user).delete()
        audit(request, "2FA_RESET", user)
        return Response(UserSerializer(user).data)


# ---------------- attendance ----------------

@api_view(["GET"])
def attendance(request):
    p = request.query_params
    today = timezone.localdate()
    start, end = parse_date(p.get("from"), today - timedelta(days=6)), parse_date(p.get("to"), today)
    if (end - start).days > 92:
        return bad("Pick a range of at most 3 months")
    qs = AttendanceRecord.objects.filter(employee__in=services.visible_employees(request.user),
                                         date__range=(start, end)).select_related("employee__current_department")
    if p.get("employee"):
        qs = qs.filter(employee_id=p["employee"])
    if p.get("department"):
        qs = qs.filter(employee__current_department_id=p["department"])
    if p.get("status"):
        qs = qs.filter(status=p["status"])
    return Response(AttendanceRecordSerializer(qs.order_by("-date", "employee__emp_no"), many=True).data)


@api_view(["POST"])
@permission_classes(STAFF)
def recalculate(request):
    start, end = parse_date(request.data.get("from")), parse_date(request.data.get("to"))
    if not start or not end or end < start or (end - start).days > 92:
        return bad("Pick a valid date range of at most 3 months")
    emps = Employee.objects.filter(is_active=True).select_related("shift_timetable")
    if request.data.get("employee"):
        emps = emps.filter(id=request.data["employee"])
    engine.compute_range(emps, start, end)
    audit(request, "ATTENDANCE_RECALCULATED", None, None, {"from": str(start), "to": str(end)})
    return Response({"ok": True})


def hhmm(t):
    return t.strftime("%H:%M") if t else None


@api_view(["GET"])
def dashboard(request):
    user, today = request.user, timezone.localdate()
    emps = services.visible_employees(user).filter(is_active=True)
    rule = engine.rule_for(today)
    data = {"today": str(today), "rule": {
        "day_start": hhmm(rule.checkin_window_start), "late_after": hhmm(rule.checkin_window_end),
        "early_before": hhmm(rule.early_leave_threshold), "day_end": hhmm(rule.checkout_window_end)}}
    if user.role == EMP:
        emp = user.employee_or_none
        if emp:
            data.update(personal_dashboard(emp, today, rule))
        return Response(data)

    recs = AttendanceRecord.objects.filter(employee__in=emps, date=today)
    data["counts"] = {"employees": emps.count(), "checked_in": recs.exclude(check_in=None).count(),
                      "late": recs.filter(late_flag=True).count(), "on_leave": recs.filter(status=Status.LEAVE).count()}
    data["counts"]["not_in"] = data["counts"]["employees"] - data["counts"]["checked_in"] - data["counts"]["on_leave"]
    holiday = PublicHoliday.objects.filter(date=today, is_optional=False).first()
    data["day_off"] = holiday.name if holiday else ("Weekend" if today not in engine.working_days(today, today) else None)
    pending_leaves = LeaveApplication.objects.filter(status="pending").select_related("employee")
    data["my_leave_approvals"] = sum(services.can_decide_leave(user, a) for a in pending_leaves)
    data["my_corrections"] = CorrectionRequest.objects.filter(assigned_to=user,
                                                              status__in=["pending", "escalated"]).count()
    data["trend"] = attendance_trend(emps, today - timedelta(days=13), today)
    ids = list(emps.exclude(biometric_id=None).values_list("biometric_id", "full_name"))
    names = dict(ids)
    punches = (AttendanceRawLog.objects.filter(biometric_id__in=names).select_related("device")
               .order_by("-punch_time")[:8])
    data["recent_punches"] = [{"id": p.id, "employee": names[p.biometric_id], "time": p.punch_time,
                               "device": p.device.name if p.device else None, "source": p.source} for p in punches]
    if user.role in (SA, HR):
        data["devices"] = DeviceSerializer(Device.objects.filter(is_active=True), many=True).data
        data["overdue_corrections"] = CorrectionRequest.objects.filter(status="pending",
                                                                       deadline_date__lt=today).count()
        data["stale_leaves"] = pending_leaves.filter(submitted_at__lt=timezone.now() - timedelta(days=3)).count()
        checked = dict(recs.exclude(check_in=None).values_list("employee__current_department__name")
                       .annotate(n=Count("id")))
        data["departments"] = sorted(
            [{"name": d["current_department__name"], "total": d["n"], "in": checked.get(d["current_department__name"], 0)}
             for d in emps.values("current_department__name").annotate(n=Count("id"))],
            key=lambda d: -d["total"])[:8]
    return Response(data)


def personal_dashboard(emp, today, rule):
    week_start = today - timedelta(days=today.weekday())
    since = week_start - timedelta(weeks=15)  # 16 weeks, Monday-aligned, for the history grid
    recs = {r.date: r for r in AttendanceRecord.objects.filter(employee=emp, date__range=(since, today))}
    rec = recs.get(today)
    week_days = engine.working_days(week_start, week_start + timedelta(days=6))
    punches = (AttendanceRawLog.objects.filter(biometric_id=emp.biometric_id, punch_time__date=today)
               .order_by("punch_time").values_list("punch_time", flat=True)) if emp.biometric_id is not None else []
    month = [r for d, r in recs.items() if d >= today.replace(day=1)]
    return {
        "today_record": AttendanceRecordSerializer(rec).data if rec else None,
        "today_punches": list(punches),
        "week": {"minutes": sum(r.worked_minutes for d, r in recs.items() if d >= week_start),
                 "target_minutes": len(week_days) * rule.workday_minutes},
        "month": {s: sum(r.status == s for r in month) for s in Status.values},
        "history": [{"date": str(d), "status": r.status, "late": r.late_flag, "early": r.early_flag,
                     "minutes": r.worked_minutes} for d, r in sorted(recs.items())],
        "history_start": str(since),
    }


def attendance_trend(emps, start, end):
    """Per-day status counts for the dashboard chart. Weekends/holidays are flagged so the chart can grey them."""
    counts = {}
    for row in (AttendanceRecord.objects.filter(employee__in=emps, date__range=(start, end))
                .values("date", "status").annotate(n=Count("id"))):
        counts.setdefault(row["date"], {})[row["status"]] = row["n"]
    working = set(engine.working_days(start, end))
    out = []
    for d in engine.daterange(start, end):
        c = counts.get(d, {})
        out.append({"date": str(d), "off": d not in working, "present": c.get(Status.PRESENT, 0),
                    "half": c.get(Status.HALF_DAY, 0) + c.get(Status.FULL_ABSENT_OVERRIDE, 0),
                    "absent": c.get(Status.ABSENT, 0), "leave": c.get(Status.LEAVE, 0)})
    return out


@api_view(["GET"])
def leave_calendar(request):
    """Team availability for one month. HR/Admin: campus or one department. HOD: their department.
    Employee: their own department, approved leave only (no reasons are ever sent)."""
    user = request.user
    try:
        first = datetime.strptime(request.query_params.get("month", ""), "%Y-%m").date()
    except ValueError:
        first = timezone.localdate().replace(day=1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    team = Employee.objects.filter(is_active=True).select_related("current_department")
    me = user.employee_or_none
    if user.role in (SA, HR):
        if request.query_params.get("department"):
            team = team.filter(current_department_id=request.query_params["department"])
    elif user.role == HOD:
        team = team.filter(Q(current_department__hod_user=user) | Q(user=user))
    else:
        team = team.filter(current_department_id=me.current_department_id) if me and me.current_department_id \
            else team.filter(user=user)
    statuses = ["approved"] if user.role == EMP else ["approved", "pending"]
    leaves = (LeaveApplication.objects.filter(employee__in=team, status__in=statuses, from_date__lte=last,
                                              to_date__gte=first)
              .select_related("leave_type", "employee").order_by("from_date"))
    if user.role == EMP and me:  # an employee also sees their own pending requests
        leaves = leaves | LeaveApplication.objects.filter(employee=me, status="pending", from_date__lte=last,
                                                          to_date__gte=first).select_related("leave_type", "employee")
    rules, working = engine.Rules(), set(engine.working_days(first, last))
    return Response({
        "month": f"{first:%Y-%m}", "start": str(first), "end": str(last),
        "weekends": [str(d) for d in engine.daterange(first, last)
                     if engine.WEEKDAYS[d.weekday()] in rules.on(d).weekend_days],
        "holidays": [{"date": str(h.date), "name": h.name, "optional": h.is_optional}
                     for h in PublicHoliday.objects.filter(date__range=(first, last)).order_by("date")],
        "working_days": len(working),
        "team": [{"id": e.id, "name": e.full_name, "emp_no": e.emp_no,
                  "department": e.current_department.name if e.current_department else None}
                 for e in team.order_by("current_department__name", "full_name")],
        "leaves": [{"id": a.id, "employee": a.employee_id, "name": a.employee.full_name, "type": a.leave_type.name,
                    "code": a.leave_type.code, "from": str(a.from_date), "to": str(a.to_date), "status": a.status,
                    "days": float(a.total_days)} for a in leaves.distinct()],
    })


# ---------------- leave ----------------

class LeaveList(APIView):
    def get(self, request):
        scope, user = request.query_params.get("scope", "mine"), request.user
        qs = LeaveApplication.objects.select_related("employee", "leave_type").prefetch_related("steps__decided_by")
        if scope == "mine":
            qs = qs.filter(employee__user=user)
        elif scope == "approvals":
            qs = [a for a in qs.filter(status="pending") if services.can_decide_leave(user, a)]
        else:
            qs = qs.filter(employee__in=services.visible_employees(user))
        return Response(LeaveApplicationSerializer(qs if isinstance(qs, list) else qs.order_by("-submitted_at")[:500],
                                                   many=True, context={"request": request}).data)

    def post(self, request):
        d = request.data
        emp = request.user.employee_or_none
        if d.get("employee") and request.user.role in (SA, HR):  # HR may apply on an employee's behalf
            emp = Employee.objects.filter(id=d["employee"]).first()
        if not emp:
            return bad("No employee profile linked to this account")
        lt = LeaveType.objects.filter(id=d.get("leave_type")).first()
        if not lt or not (d.get("reason") or "").strip():
            return bad("Leave type and reason are required")
        app = services.apply_leave(request, emp, lt, parse_date(d.get("from_date")), parse_date(d.get("to_date")),
                                   d["reason"].strip(), request.FILES.get("document"))
        return Response(LeaveApplicationSerializer(app, context={"request": request}).data, status=201)


@api_view(["POST"])
def leave_decide(request, pk):
    app = services.decide_leave(request, pk, bool(request.data.get("approve")), request.data.get("comments", ""))
    return Response(LeaveApplicationSerializer(app, context={"request": request}).data)


@api_view(["POST"])
def leave_cancel(request, pk):
    services.cancel_leave(request, pk)
    return Response({"ok": True})


@api_view(["GET"])
def leave_document(request, pk):
    app = LeaveApplication.objects.filter(pk=pk).select_related("employee").first()
    if not app or not app.supporting_doc:
        raise NotFound()
    user = request.user
    allowed = (app.employee.user_id == user.id or user.role in (SA, HR)
               or app.steps.filter(approver_user=user).exists())
    if not allowed:
        raise PermissionDenied()
    path = Path(settings.MEDIA_ROOT) / app.supporting_doc
    return FileResponse(open(path, "rb"), as_attachment=True, filename=f"leave-{app.id}{path.suffix}")


@api_view(["GET"])
def leave_balances(request):
    emp = request.user.employee_or_none
    if request.query_params.get("employee"):
        emp = services.visible_employees(request.user).filter(id=request.query_params["employee"]).first()
    if not emp:
        return Response([])
    year = int(request.query_params.get("year") or timezone.localdate().year)
    types = LeaveType.objects.filter(is_active=True)
    if emp.leave_group_id:
        types = types.filter(leavegrouptype__leave_group_id=emp.leave_group_id)
    out = []
    for lt in types:
        if lt.applicable_to and emp.employee_type not in lt.applicable_to:
            continue
        b = services.balance(emp, lt, year)
        out.append({"leave_type": lt.id, "name": lt.name, "code": lt.code, "opening": b.opening_balance,
                    "accrued": b.accrued, "used": b.used, "pending": b.pending, "closing": b.closing_balance,
                    "available": b.closing_balance - b.pending, "unlimited": lt.accrual_type == "unlimited",
                    "requires_document": lt.requires_document})
    return Response(out)


# ---------------- corrections ----------------

class CorrectionList(APIView):
    def get(self, request):
        scope, user = request.query_params.get("scope", "mine"), request.user
        qs = CorrectionRequest.objects.select_related("employee", "assigned_to").order_by("-created_at")
        if scope == "mine":
            qs = qs.filter(Q(employee__user=user) | Q(requested_by=user))
        elif scope == "approvals":
            qs = qs.filter(assigned_to=user, status__in=["pending", "escalated"])
        else:
            qs = qs.filter(employee__in=services.visible_employees(user))
        return Response(CorrectionSerializer(qs[:500], many=True, context={"request": request}).data)

    def post(self, request):
        d = request.data
        emp = request.user.employee_or_none
        if d.get("employee") and request.user.role != EMP:  # HR / HOD submit on behalf of their visible staff
            emp = services.visible_employees(request.user).filter(id=d["employee"]).first()
        if not emp:
            return bad("No employee selected")
        day = parse_date(d.get("attendance_date"))
        if not day or not (d.get("reason") or "").strip():
            return bad("Date and reason are required")
        if d.get("requested_status") and d["requested_status"] not in Status.values:
            return bad("Invalid status")
        cr = services.request_correction(request, emp, day, d["reason"].strip(), d.get("requested_status") or "",
                                         local_dt(day, d.get("requested_check_in")),
                                         local_dt(day, d.get("requested_check_out")))
        return Response(CorrectionSerializer(cr, context={"request": request}).data, status=201)


@api_view(["POST"])
def correction_decide(request, pk):
    cr = services.decide_correction(request, pk, bool(request.data.get("approve")))
    return Response(CorrectionSerializer(cr, context={"request": request}).data)


# ---------------- rules & system ----------------

RULE_FIELDS = ["workday_minutes", "checkin_window_start", "checkin_window_end", "checkout_window_start",
               "checkout_window_end", "early_leave_threshold", "late_threshold_mins", "early_leave_mins",
               "no_checkin_action", "weekend_days", "shift_interval_mins", "correction_deadline_days",
               "effective_from"]


class Rules(APIView):
    def get_permissions(self):
        return [p() for p in STAFF]

    def get(self, request):
        return Response(RuleSerializer(AttendanceRule.objects.select_related("created_by"), many=True).data)

    def post(self, request):
        """Never edits a row: every change is a new version effective from the given date."""
        s = RuleSerializer(data={k: request.data.get(k) for k in RULE_FIELDS})
        s.is_valid(raise_exception=True)
        rule = s.save(created_by=request.user)
        prev = AttendanceRule.objects.exclude(id=rule.id).filter(effective_from__lte=rule.effective_from).first()
        audit(request, "RULE_UPDATED", rule, snapshot(prev), snapshot(rule))
        return Response(RuleSerializer(rule).data, status=201)


SYSTEM_FIELDS = ["maintenance_mode", "maintenance_message", "scheduled_maintenance_start",
                 "scheduled_maintenance_end", "sms_provider", "max_sessions_privileged", "max_sessions_employee"]


class System(APIView):
    def get_permissions(self):
        return [p() for p in perms(SA)]

    @staticmethod
    def payload(c):
        data = {f: getattr(c, f) for f in SYSTEM_FIELDS}
        for k in ("scheduled_maintenance_start", "scheduled_maintenance_end"):
            data[k] = timezone.localtime(data[k]).strftime("%Y-%m-%dT%H:%M") if data[k] else None  # PKT for the form
        return data

    def get(self, request):
        return Response(self.payload(SystemConfig.get()))

    def put(self, request):
        c = SystemConfig.get()
        before = snapshot(c)
        for f in SYSTEM_FIELDS:
            if f in request.data:
                value = request.data[f]
                if f.startswith("scheduled"):  # form sends PKT "YYYY-MM-DDTHH:MM"
                    value = timezone.make_aware(datetime.strptime(value, "%Y-%m-%dT%H:%M")) if value else None
                setattr(c, f, value)
        try:
            c.full_clean(exclude=["updated_by"])  # choices, lengths, booleans; updated_by is set below
        except ValidationError as e:
            return bad("; ".join(f"{k}: {' '.join(v)}" for k, v in e.message_dict.items()))
        if c.max_sessions_privileged < 1 or c.max_sessions_employee < 1:
            return bad("Session limits must be at least 1")
        if bool(c.scheduled_maintenance_start) != bool(c.scheduled_maintenance_end) or (
                c.scheduled_maintenance_start and c.scheduled_maintenance_end <= c.scheduled_maintenance_start):
            return bad("Scheduled maintenance needs a start and a later end")
        c.updated_by = request.user
        c.save()
        cache.delete("maintenance_state")
        c.refresh_from_db()
        audit(request, "SYSTEM_CONFIG_UPDATED", c, before, snapshot(c))
        return Response(self.payload(c))


# ---------------- notifications, audit, reports ----------------

@api_view(["GET"])
def notifications(request):
    qs = Notification.objects.filter(recipient=request.user)
    return Response({"unread": qs.filter(is_read=False).count(),
                     "items": NotificationSerializer(qs[:30], many=True).data})


notifications.cls.allow_before_password_change = True


@api_view(["POST"])
def notifications_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes(STAFF)
def audit_log(request):
    p = request.query_params
    qs = AuditLog.objects.select_related("actor").order_by("-created_at")
    if p.get("actor"):
        qs = qs.filter(actor__email__icontains=p["actor"])
    if p.get("action"):
        qs = qs.filter(action__icontains=p["action"])
    if p.get("from"):
        qs = qs.filter(created_at__date__gte=parse_date(p["from"]))
    if p.get("to"):
        qs = qs.filter(created_at__date__lte=parse_date(p["to"]))
    return Response(AuditSerializer(qs[:500], many=True).data)


@api_view(["GET"])
@permission_classes(perms(SA, HR, HOD))
def report(request, kind):
    if kind not in reports.REPORTS:
        raise NotFound()
    p = request.query_params
    today = timezone.localdate()
    start, end = parse_date(p.get("from"), today.replace(day=1)), parse_date(p.get("to"), today)
    if end < start or (end - start).days > 366:
        return bad("Pick a range of at most one year")
    title, fn = reports.REPORTS[kind]
    cols, rows = fn(services.visible_employees(request.user), start, end, p.get("department") or None)
    if p.get("columns"):
        wanted = p["columns"].split(",")
        cols = [c for c in cols if c[0] in wanted] or cols
    if p.get("export") in ("csv", "xlsx"):  # not "format": DRF reserves it for content negotiation
        return reports.export(f"{title} {start} to {end}", cols, rows, p["export"])
    return Response({"title": title, "columns": [{"key": k, "label": lbl} for k, lbl in cols], "rows": rows})
