"""Business workflows. Permission rules (self-approval, same-department) live here, not in the UI (plan §9.2)."""
import csv
import io
import json
import secrets
import string
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.forms.models import model_to_dict
from django.utils import timezone

from . import engine, tasks
from .models import (AttendanceRecord, AuditLog, CorrectionRequest, Department, Employee, EmployeeDepartmentHistory,
                     EmployeeType, LeaveApplication, LeaveApprovalStep, LeaveBalance, LeaveGroupType, Notification,
                     Role, Status, User, UserSession)

SECRET_FIELDS = {"cnic", "phone_number", "totp_secret", "shared_secret", "password"}


class WorkflowError(Exception):
    pass


# ---------- audit & notifications ----------

def snapshot(obj):
    if obj is None:
        return None
    data = {k: v for k, v in model_to_dict(obj).items() if k not in SECRET_FIELDS}
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


class ServiceRequest:
    """Request stand-in for calling services outside HTTP (seed data, tests, management commands)."""

    def __init__(self, user):
        self.user, self.META = user, {"REMOTE_ADDR": "127.0.0.1"}


def client_ip(request):
    """nginx sets X-Real-IP; without a trusted proxy in front the header is spoofable, so use the socket."""
    meta = request.META if request else {}
    return (settings.NUM_PROXIES and meta.get("HTTP_X_REAL_IP")) or meta.get("REMOTE_ADDR", "")


def audit(request, action, entity, before=None, after=None, actor=None):
    meta = request.META if request else {}
    AuditLog.objects.create(
        actor=actor or (request.user if request else None), action=action,
        entity_type=entity._meta.db_table if entity is not None else "", entity_id=getattr(entity, "pk", None),
        before_state=before, after_state=after,
        ip_address=client_ip(request),
        user_agent=meta.get("HTTP_USER_AGENT", "")[:500])


def notify(user, type_, title, body):
    if not user:
        return
    n = Notification.objects.create(recipient=user, type=type_, title=title, body=body)
    transaction.on_commit(lambda: tasks.deliver_notification.delay(n.id))


# ---------- scoping ----------

def visible_employees(user):
    qs = Employee.objects.select_related("current_department", "user")
    if user.role in (Role.SUPER_ADMIN, Role.HR_ADMIN):
        return qs
    if user.role == Role.HOD:
        return qs.filter(current_department__hod_user=user) | qs.filter(user=user)
    return qs.filter(user=user)


def same_department(user, employee):
    me = user.employee_or_none
    return bool(me and me.current_department_id and me.current_department_id == employee.current_department_id)


# ---------- accounts ----------

def random_token(n=12):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def create_login(employee, email, role=Role.EMPLOYEE):
    """Creates the user account with a random 12-char token. Token goes out by SMS when a phone is on file;
    otherwise it is returned so HR can deliver it on a printed slip."""
    if employee.user_id:
        raise WorkflowError("Employee already has a login")
    if role not in Role.values:
        raise WorkflowError("Unknown role")
    try:
        validate_email(email)
    except ValidationError:
        raise WorkflowError("Enter a valid email address")
    if User.objects.filter(email__iexact=email).exists():
        raise WorkflowError(f"Email {email} is already in use")
    token = random_token()
    user = User.objects.create_user(email, token, role=role, force_password_change=True)
    employee.user = user
    employee.save(update_fields=["user"])
    if employee.phone_number:
        transaction.on_commit(lambda: tasks.send_credentials.delay(employee.id, token))
        return None
    return token


def reset_password(employee):
    """Forgotten password: new random token, forced change on next login, every open session signed out.
    Delivered like a new login: SMS if a phone is on file, otherwise returned for a printed slip."""
    user = employee.user
    if not user:
        raise WorkflowError("This employee has no login yet")
    token = random_token()
    user.set_password(token)
    user.force_password_change, user.locked_until, user.failed_login_count = True, None, 0
    user.save(update_fields=["password", "force_password_change", "locked_until", "failed_login_count"])
    UserSession.objects.filter(user=user).delete()
    if employee.phone_number:
        transaction.on_commit(lambda: tasks.send_credentials.delay(employee.id, token))
        return None
    return token


# ---------- department transfer ----------

@transaction.atomic
def transfer(request, employee, department, effective_from, reason=""):
    current = employee.department_history.filter(effective_to__isnull=True).first()
    if current:
        if current.department_id == department.id:
            raise WorkflowError("Employee is already in that department")
        if effective_from <= current.effective_from:
            raise WorkflowError("Transfer date must be after the current assignment started")
        current.effective_to = effective_from - timedelta(days=1)
        current.save()
    before = snapshot(employee)
    EmployeeDepartmentHistory.objects.create(employee=employee, department=department, effective_from=effective_from,
                                             transferred_by=request.user if request else None, reason=reason)
    employee.current_department = department
    employee.save(update_fields=["current_department"])
    audit(request, "EMPLOYEE_TRANSFERRED", employee, before, snapshot(employee))


def department_on(employee_id, d):
    h = (EmployeeDepartmentHistory.objects.filter(employee_id=employee_id, effective_from__lte=d)
         .order_by("-effective_from").first())
    return h.department if h else None


# ---------- leave ----------

def quota_for(employee, leave_type):
    if employee.leave_group_id:
        g = LeaveGroupType.objects.filter(leave_group_id=employee.leave_group_id, leave_type=leave_type).first()
        if g and g.override_quota is not None:
            return g.override_quota
    return leave_type.annual_quota or Decimal(0)


def balance(employee, leave_type, year, lock=False):
    qs = LeaveBalance.objects.select_for_update() if lock else LeaveBalance.objects
    return qs.get_or_create(employee=employee, leave_type=leave_type, year=year,
                            defaults={"accrued": quota_for(employee, leave_type)})[0]


ALLOWED_DOCS = {".pdf": b"%PDF", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG"}


def save_document(upload):
    """PDF/JPG/PNG only, 5 MB max, extension + magic bytes both checked, stored under a UUID name (plan §13.5)."""
    ext = Path(upload.name).suffix.lower()
    if ext not in ALLOWED_DOCS:
        raise WorkflowError("Only PDF, JPG or PNG documents are allowed")
    if upload.size > 5 * 1024 * 1024:
        raise WorkflowError("Document must be 5 MB or smaller")
    head = upload.read(8)
    upload.seek(0)
    if not head.startswith(ALLOWED_DOCS[ext]):
        raise WorkflowError("File content does not match its extension")
    folder = Path(settings.MEDIA_ROOT) / "leave_docs"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    with open(folder / name, "wb") as f:
        for chunk in upload.chunks():
            f.write(chunk)
    return f"leave_docs/{name}"


@transaction.atomic
def apply_leave(request, employee, leave_type, from_date, to_date, reason, document=None):
    today = timezone.localdate()
    if to_date < from_date:
        raise WorkflowError("End date is before start date")
    if not leave_type.is_active:
        raise WorkflowError("Leave type is inactive")
    if leave_type.applicable_to and employee.employee_type not in leave_type.applicable_to:
        raise WorkflowError(f"{leave_type.name} does not apply to {employee.employee_type} employees")
    if employee.leave_group_id and not LeaveGroupType.objects.filter(
            leave_group_id=employee.leave_group_id, leave_type=leave_type).exists():
        raise WorkflowError(f"{leave_type.name} is not in this employee's leave group")
    if leave_type.requires_document and not document:
        raise WorkflowError(f"{leave_type.name} requires a supporting document")
    # Notice period binds self-service only; HR records after-the-fact leave (e.g. sick) on an employee's behalf.
    if request.user.id == employee.user_id and (from_date - today).days < leave_type.min_advance_days:
        raise WorkflowError(f"{leave_type.name} needs {leave_type.min_advance_days} days notice")
    days = Decimal(len(engine.working_days(from_date, to_date)))
    if days == 0:
        raise WorkflowError("The selected range has no working days")
    if leave_type.max_consecutive_days and days > leave_type.max_consecutive_days:
        raise WorkflowError(f"At most {leave_type.max_consecutive_days} days per application")
    if LeaveApplication.objects.filter(employee=employee, status__in=["pending", "approved"],
                                       from_date__lte=to_date, to_date__gte=from_date).exists():
        raise WorkflowError("Overlaps an existing leave application")
    # shortcut: a range crossing year-end is charged to the start year; split per year if HR needs it.
    bal = balance(employee, leave_type, from_date.year, lock=True)
    if leave_type.accrual_type != "unlimited" and bal.closing_balance - bal.pending < days:
        raise WorkflowError(f"Insufficient balance: {bal.closing_balance - bal.pending} days available")
    bal.pending += days
    bal.save()
    app = LeaveApplication.objects.create(employee=employee, leave_type=leave_type, from_date=from_date,
                                          to_date=to_date, total_days=days, reason=reason,
                                          supporting_doc=save_document(document) if document else "")
    order = 1
    dept = employee.current_department
    if dept and dept.hod_user_id and dept.hod_user_id != employee.user_id:
        LeaveApprovalStep.objects.create(application=app, step_order=order, approver_role="hod",
                                         approver_user_id=dept.hod_user_id)
        order += 1
    LeaveApprovalStep.objects.create(application=app, step_order=order, approver_role="hr_admin")
    _notify_step(app)
    audit(request, "LEAVE_SUBMITTED", app, None, snapshot(app))
    return app


def current_step(app):
    return next((s for s in app.steps.all() if s.status == "pending"), None)


def step_approvers(app, step):
    if step.approver_role == "hod":
        return User.objects.filter(id=step.approver_user_id)
    return User.objects.filter(role=Role.HR_ADMIN, is_active=True).exclude(id=app.employee.user_id)


def _notify_step(app):
    step = current_step(app)
    for u in step_approvers(app, step):
        notify(u, "LEAVE_PENDING", "Leave awaiting your approval",
               f"{app.employee.full_name}: {app.leave_type.name}, {app.from_date} to {app.to_date} "
               f"({app.total_days} days).")
    step.notified_at = timezone.now()
    step.save(update_fields=["notified_at"])


def can_decide_leave(user, app):
    step = current_step(app)
    if app.status != "pending" or not step or app.employee.user_id == user.id:
        return False
    if step.approver_role == "hod":
        return user.id == step.approver_user_id
    return user.role in (Role.HR_ADMIN, Role.SUPER_ADMIN)


@transaction.atomic
def decide_leave(request, app_id, approve, comments=""):
    app = LeaveApplication.objects.select_for_update().get(id=app_id)
    user = request.user
    if not can_decide_leave(user, app):
        raise WorkflowError("You cannot act on this leave application")
    before = snapshot(app)
    step = current_step(app)
    step.status = "approved" if approve else "rejected"
    step.decided_by, step.decided_at, step.comments = user, timezone.now(), comments
    step.save()
    bal = balance(app.employee, app.leave_type, app.from_date.year, lock=True)
    emp_user = app.employee.user
    if not approve:
        app.status = "rejected"
        bal.pending -= app.total_days
        notify(emp_user, "LEAVE_REJECTED", "Leave rejected",
               f"Your {app.leave_type.name} leave ({app.from_date} to {app.to_date}) was rejected. {comments}".strip())
    elif current_step(app):
        _notify_step(app)
    else:
        app.status = "approved"
        bal.pending -= app.total_days
        bal.used += app.total_days
        notify(emp_user, "LEAVE_APPROVED", "Leave approved",
               f"Your {app.leave_type.name} leave ({app.from_date} to {app.to_date}) was approved.")
    bal.save()
    app.save()
    if app.status == "approved":
        engine.compute_range([app.employee], app.from_date, app.to_date)
    audit(request, f"LEAVE_{step.status.upper()}", app, before, snapshot(app))
    return app


@transaction.atomic
def cancel_leave(request, app_id):
    app = LeaveApplication.objects.select_for_update().get(id=app_id)
    if app.employee.user_id != request.user.id or app.status != "pending":
        raise WorkflowError("Only your own pending applications can be cancelled")
    bal = balance(app.employee, app.leave_type, app.from_date.year, lock=True)
    bal.pending -= app.total_days
    bal.save()
    app.status = "cancelled"
    app.save()
    audit(request, "LEAVE_CANCELLED", app, None, snapshot(app))


def carry_forward(year):
    """Year-end: next year's opening = min(closing, max_carry_forward)."""
    for bal in LeaveBalance.objects.filter(year=year).select_related("leave_type", "employee"):
        nxt = balance(bal.employee, bal.leave_type, year + 1)
        nxt.opening_balance = max(Decimal(0), min(bal.closing_balance, bal.leave_type.max_carry_forward))
        nxt.save()


# ---------- attendance correction ----------

def correction_approver(employee, role, requester=None):
    """First active user of `role` who is not the employee, not the requester, and not in the employee's
    department (HR filing on someone's behalf must not approve their own request)."""
    users = User.objects.filter(role=role, is_active=True).exclude(id=employee.user_id)
    if requester:
        users = users.exclude(id=requester.id)
    for u in users.order_by("id"):
        if not same_department(u, employee):
            return u
    return None


def can_decide_correction(user, cr):
    return (cr.status in ("pending", "escalated") and cr.assigned_to_id == user.id
            and cr.employee.user_id != user.id and cr.requested_by_id != user.id
            and not same_department(user, cr.employee))


@transaction.atomic
def request_correction(request, employee, attendance_date, reason, requested_status="", requested_check_in=None,
                       requested_check_out=None):
    today = timezone.localdate()
    rule = engine.rule_for(attendance_date)
    if attendance_date > today:
        raise WorkflowError("Cannot correct a future date")
    if today > engine.add_working_days(attendance_date, rule.correction_deadline_days):
        raise WorkflowError(f"Correction window closed ({rule.correction_deadline_days} working days)")
    if not (requested_status or requested_check_in or requested_check_out):
        raise WorkflowError("Request a new status or new check-in / check-out time")
    if CorrectionRequest.objects.filter(employee=employee, attendance_date=attendance_date,
                                        status__in=["pending", "escalated"]).exists():
        raise WorkflowError("A correction for this date is already open")
    assignee = (correction_approver(employee, Role.HR_ADMIN, request.user)
                or correction_approver(employee, Role.SUPER_ADMIN, request.user))
    if not assignee:
        raise WorkflowError("No eligible approver outside this department")
    rec = AttendanceRecord.objects.filter(employee=employee, date=attendance_date).first()
    cr = CorrectionRequest.objects.create(
        employee=employee, attendance_date=attendance_date, requested_by=request.user,
        original_status=rec.status if rec else "", original_check_in=rec.check_in if rec else None,
        original_check_out=rec.check_out if rec else None, requested_status=requested_status,
        requested_check_in=requested_check_in, requested_check_out=requested_check_out, reason=reason,
        deadline_date=engine.add_working_days(today, rule.correction_deadline_days), assigned_to=assignee)
    notify(assignee, "CORRECTION_PENDING", "Attendance correction awaiting approval",
           f"{employee.full_name}, {attendance_date}: {reason}")
    audit(request, "CORRECTION_SUBMITTED", cr, None, snapshot(cr))
    return cr


@transaction.atomic
def decide_correction(request, cr_id, approve):
    cr = CorrectionRequest.objects.select_for_update().select_related("employee").get(id=cr_id)
    user = request.user
    if not can_decide_correction(user, cr):
        raise WorkflowError("You cannot act on this correction request")
    before = snapshot(cr)
    if approve:
        emp, d = cr.employee, cr.attendance_date
        rule = engine.rule_for(d)
        rec = AttendanceRecord.objects.filter(employee=emp, date=d).first()
        rec_before = snapshot(rec)
        ci = cr.requested_check_in or (rec.check_in if rec else None)
        co = cr.requested_check_out or (rec.check_out if rec else None)
        vals = engine.evaluate(rule, emp.shift_timetable, d, ci, co)
        if cr.requested_status:
            vals["status"] = cr.requested_status
        vals.update(rule_version=rule, is_manual_override=True)
        rec, _ = AttendanceRecord.objects.update_or_create(employee=emp, date=d, defaults=vals)
        audit(request, "ATTENDANCE_CORRECTED", rec, rec_before, snapshot(rec))
    cr.status = "approved" if approve else "rejected"
    cr.resolved_at, cr.resolved_by = timezone.now(), user
    cr.save()
    for u in {cr.requested_by, cr.employee.user} - {None}:
        notify(u, f"CORRECTION_{cr.status.upper()}", f"Correction {cr.status}",
               f"Attendance correction for {cr.employee.full_name} on {cr.attendance_date} was {cr.status}.")
    audit(request, f"CORRECTION_{cr.status.upper()}", cr, before, snapshot(cr))
    return cr


def escalate_overdue_corrections(today=None):
    """HR did not act within the deadline -> reassign to a Super Admin (never the employee themself)."""
    today = today or timezone.localdate()
    count = 0
    for cr in CorrectionRequest.objects.filter(status="pending", deadline_date__lt=today).select_related("employee"):
        admin = correction_approver(cr.employee, Role.SUPER_ADMIN, cr.requested_by)
        if not admin:
            continue
        with transaction.atomic():
            before = snapshot(cr)
            cr.status, cr.assigned_to, cr.escalated_at = "escalated", admin, timezone.now()
            cr.save()
            notify(admin, "CORRECTION_ESCALATED", "Correction escalated to you",
                   f"HR did not act by {cr.deadline_date}: {cr.employee.full_name}, {cr.attendance_date}.")
            audit(None, "CORRECTION_ESCALATED", cr, before, snapshot(cr))
        count += 1
    return count


# ---------- bulk CSV import ----------

IMPORT_COLUMNS = ["emp_no", "full_name", "email", "phone_number", "cnic", "designation", "employee_type",
                  "department_code", "biometric_id", "date_joined"]


def _validate_rows(text):
    reader = csv.DictReader(io.StringIO(text))
    missing = set(IMPORT_COLUMNS) - set(reader.fieldnames or [])
    if missing:
        raise WorkflowError(f"Missing columns: {', '.join(sorted(missing))}")
    depts = {d.code.upper(): d for d in Department.objects.filter(is_active=True)}
    seen_no, seen_bio, seen_email = set(), set(), set()
    rows = []
    for i, raw in enumerate(reader, start=2):
        r = {k: (raw.get(k) or "").strip() for k in IMPORT_COLUMNS}
        errors = []
        if not r["emp_no"] or not r["full_name"]:
            errors.append("emp_no and full_name are required")
        elif r["emp_no"] in seen_no or Employee.objects.filter(emp_no=r["emp_no"]).exists():
            errors.append("emp_no already exists")
        if r["biometric_id"]:
            if not r["biometric_id"].isdigit():
                errors.append("biometric_id must be a number")
            elif r["biometric_id"] in seen_bio or Employee.objects.filter(biometric_id=int(r["biometric_id"])).exists():
                errors.append("biometric_id already mapped")
        if r["employee_type"] not in EmployeeType.values:
            errors.append("employee_type must be faculty, staff or admin")
        if r["department_code"].upper() not in depts:
            errors.append(f"unknown department_code '{r['department_code']}'")
        try:
            r["date_joined"] = date.fromisoformat(r["date_joined"]).isoformat()
        except ValueError:
            errors.append("date_joined must be YYYY-MM-DD")
        if r["email"]:
            try:
                validate_email(r["email"])
                if r["email"].lower() in seen_email or User.objects.filter(email__iexact=r["email"]).exists():
                    errors.append("email already in use")
            except Exception:
                errors.append("invalid email")
        status, note = ("error", "") if errors else ("ok", "")
        if not errors and not (r["phone_number"] and r["email"]):
            status, note = "partial", "partial import — manual credential delivery required"
        seen_no.add(r["emp_no"]); seen_bio.add(r["biometric_id"]); seen_email.add(r["email"].lower())
        rows.append({"row": i, "data": r, "status": status, "errors": errors, "note": note})
    return rows, depts


def import_preview(text):
    return _validate_rows(text)[0]


def import_commit(request, text):
    """Valid rows commit individually; rows with errors are skipped and reported. Never blocks on missing phone."""
    rows, depts = _validate_rows(text)
    for row in rows:
        if row["status"] == "error":
            continue
        r = row["data"]
        with transaction.atomic():
            emp = Employee.objects.create(
                emp_no=r["emp_no"], full_name=r["full_name"], cnic=r["cnic"] or None,
                phone_number=r["phone_number"] or None, designation=r["designation"],
                employee_type=r["employee_type"], current_department=depts[r["department_code"].upper()],
                biometric_id=int(r["biometric_id"]) if r["biometric_id"] else None,
                date_joined=date.fromisoformat(r["date_joined"]))
            EmployeeDepartmentHistory.objects.create(employee=emp, department=emp.current_department,
                                                     effective_from=emp.date_joined, transferred_by=request.user)
            if row["status"] == "ok":
                create_login(emp, r["email"])  # token queued for SMS via Celery, never in the HTTP cycle
            audit(request, "EMPLOYEE_IMPORTED", emp, None, snapshot(emp))
        row["employee_id"] = emp.id
    return rows
