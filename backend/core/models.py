import uuid
from datetime import time
from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models

from .fields import EncryptedCharField


class Role(models.TextChoices):
    SUPER_ADMIN = "super_admin", "Super Admin"
    HR_ADMIN = "hr_admin", "HR Admin"
    HOD = "hod", "HOD"
    EMPLOYEE = "employee", "Employee"


PRIVILEGED = {Role.SUPER_ADMIN, Role.HR_ADMIN, Role.HOD}  # 2FA mandatory (plan §9.1)


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save()
        return user


class User(AbstractBaseUser):
    email = models.EmailField(max_length=254, unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    is_active = models.BooleanField(default=True)
    totp_secret = EncryptedCharField(null=True, blank=True)
    totp_enabled = models.BooleanField(default=False)
    force_password_change = models.BooleanField(default=True)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    objects = UserManager()

    def __str__(self):
        return self.email

    @property
    def employee_or_none(self):
        return getattr(self, "employee", None)


class UserSession(models.Model):
    """Token family per login; enforces concurrent-session limits (plan §13.6)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    sid = models.UUIDField(default=uuid.uuid4, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=20, unique=True)
    hod_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="hod_of")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class ShiftTimetable(models.Model):
    name = models.CharField(max_length=100, unique=True)
    on_duty_time = models.TimeField()
    off_duty_time = models.TimeField()
    checkin_window_start = models.TimeField()
    checkin_window_end = models.TimeField()
    checkout_window_start = models.TimeField()
    checkout_window_end = models.TimeField()
    early_leave_before = models.TimeField()
    late_threshold_mins = models.IntegerField(default=180)
    early_leave_mins = models.IntegerField(default=240)
    must_checkin = models.BooleanField(default=True)
    must_checkout = models.BooleanField(default=True)
    count_as_workday = models.DecimalField(max_digits=3, decimal_places=1, default=Decimal("1.0"))
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class EmployeeType(models.TextChoices):
    FACULTY = "faculty"
    STAFF = "staff"
    ADMIN = "admin"


class LeaveType(models.Model):
    ACCRUAL = [("fixed_quota", "Fixed quota"), ("based_on_service", "Based on service"),
               ("unlimited", "Unlimited"), ("one_time", "One time")]
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    accrual_type = models.CharField(max_length=20, choices=ACCRUAL, default="fixed_quota")
    annual_quota = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    max_carry_forward = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    carry_forward_expiry_days = models.IntegerField(null=True, blank=True)
    applicable_to = models.JSONField(default=list)  # ["faculty","staff","admin"]
    requires_document = models.BooleanField(default=False)
    min_advance_days = models.IntegerField(default=0)
    max_consecutive_days = models.IntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class LeaveGroup(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class LeaveGroupType(models.Model):
    leave_group = models.ForeignKey(LeaveGroup, on_delete=models.CASCADE, related_name="types")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE)
    override_quota = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        unique_together = [("leave_group", "leave_type")]


class Employee(models.Model):
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="employee")
    emp_no = models.CharField(max_length=20, unique=True)
    biometric_id = models.IntegerField(unique=True, null=True, blank=True)
    full_name = models.CharField(max_length=150)
    cnic = EncryptedCharField(null=True, blank=True)
    phone_number = EncryptedCharField(null=True, blank=True)
    designation = models.CharField(max_length=100, blank=True, default="")
    employee_type = models.CharField(max_length=10, choices=EmployeeType.choices, default=EmployeeType.STAFF)
    current_department = models.ForeignKey(Department, null=True, on_delete=models.PROTECT, related_name="employees")
    shift_timetable = models.ForeignKey(ShiftTimetable, null=True, blank=True, on_delete=models.SET_NULL)
    leave_group = models.ForeignKey(LeaveGroup, null=True, blank=True, on_delete=models.SET_NULL)
    date_joined = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.emp_no} {self.full_name}"


class EmployeeDepartmentHistory(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="department_history")
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    transferred_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["employee", "effective_from"])]


class Device(models.Model):
    name = models.CharField(max_length=100)
    serial_number = models.CharField(max_length=64, unique=True)
    # Encrypted, not hashed: the server must know the secret to verify an HMAC.
    shared_secret = EncryptedCharField()
    ip_address = models.CharField(max_length=45, blank=True, default="")
    port = models.IntegerField(default=4370)
    location = models.CharField(max_length=150, blank=True, default="")
    last_push_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)  # last passive SDK pull
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AppendOnly(models.Model):
    """Rows are immutable; DB triggers (migration 0002) enforce the same at SQL level."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError(f"{type(self).__name__} is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError(f"{type(self).__name__} is append-only")


class AttendanceRawLog(AppendOnly):
    DIRECTION = [("in", "In"), ("out", "Out"), ("unknown", "Unknown")]
    SOURCE = [("adms", "ADMS"), ("sdk_pull", "SDK pull"), ("manual", "Manual")]
    biometric_id = models.IntegerField()
    device = models.ForeignKey(Device, null=True, on_delete=models.PROTECT)
    punch_time = models.DateTimeField()
    punch_direction = models.CharField(max_length=10, choices=DIRECTION, default="unknown")
    source = models.CharField(max_length=10, choices=SOURCE, default="adms")
    raw_payload = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["biometric_id", "punch_time"]), models.Index(fields=["device", "created_at"])]
        constraints = [models.UniqueConstraint(fields=["biometric_id", "punch_time", "device"], name="uniq_punch")]


class AttendanceRule(models.Model):
    """Versioned. A new row is written on every change; the engine picks by effective_from."""
    workday_minutes = models.IntegerField(default=480)
    checkin_window_start = models.TimeField(default=time(7, 0))
    checkin_window_end = models.TimeField(default=time(10, 5))
    checkout_window_start = models.TimeField(default=time(10, 30))
    checkout_window_end = models.TimeField(default=time(19, 30))
    early_leave_threshold = models.TimeField(default=time(15, 30))
    late_threshold_mins = models.IntegerField(default=180)
    early_leave_mins = models.IntegerField(default=240)
    no_checkin_action = models.CharField(max_length=10, choices=[("absent", "Absent"), ("half_day", "Half day")],
                                         default="absent")
    weekend_days = models.JSONField(default=list)  # ["saturday","sunday"]
    shift_interval_mins = models.IntegerField(default=5)
    correction_deadline_days = models.IntegerField(default=5)
    effective_from = models.DateField()
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_from", "-id"]


class Status(models.TextChoices):
    PRESENT = "present"
    ABSENT = "absent"
    HALF_DAY = "half_day"
    FULL_ABSENT_OVERRIDE = "full_absent_override"
    LEAVE = "leave"
    HOLIDAY = "holiday"
    WEEKEND = "weekend"


class AttendanceRecord(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="records")
    date = models.DateField()
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    worked_minutes = models.IntegerField(default=0)
    status = models.CharField(max_length=25, choices=Status.choices)
    late_flag = models.BooleanField(default=False)
    early_flag = models.BooleanField(default=False)
    missing_checkout_flag = models.BooleanField(default=False)
    rule_version = models.ForeignKey(AttendanceRule, null=True, on_delete=models.PROTECT)
    is_manual_override = models.BooleanField(default=False)
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("employee", "date")]
        indexes = [models.Index(fields=["date", "status"]), models.Index(fields=["employee", "status", "date"])]


class PublicHoliday(models.Model):
    name = models.CharField(max_length=150)
    date = models.DateField()
    academic_year = models.IntegerField()
    is_optional = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)


class LeaveApplication(models.Model):
    STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leaves")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    from_date = models.DateField()
    to_date = models.DateField()
    total_days = models.DecimalField(max_digits=4, decimal_places=1)
    reason = models.TextField()
    supporting_doc = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["employee", "status"]), models.Index(fields=["status", "submitted_at"])]


class LeaveApprovalStep(models.Model):
    application = models.ForeignKey(LeaveApplication, on_delete=models.CASCADE, related_name="steps")
    step_order = models.PositiveSmallIntegerField()
    approver_role = models.CharField(max_length=20, choices=[(r, r) for r in ("hod", "hr_admin", "super_admin")])
    approver_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=10, default="pending",
                              choices=[(s, s) for s in ("pending", "approved", "rejected", "skipped")])
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    comments = models.TextField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["step_order"]


class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE)
    year = models.IntegerField()
    opening_balance = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    accrued = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    used = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    pending = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("employee", "leave_type", "year")]

    @property
    def closing_balance(self):
        return self.opening_balance + self.accrued - self.used


class CorrectionRequest(models.Model):
    STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("escalated", "Escalated")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="corrections")
    attendance_date = models.DateField()
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    original_status = models.CharField(max_length=25, blank=True, default="")
    requested_status = models.CharField(max_length=25, blank=True, default="", choices=Status.choices)
    original_check_in = models.DateTimeField(null=True, blank=True)
    original_check_out = models.DateTimeField(null=True, blank=True)
    requested_check_in = models.DateTimeField(null=True, blank=True)
    requested_check_out = models.DateTimeField(null=True, blank=True)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    deadline_date = models.DateField()
    assigned_to = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    escalated_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["assigned_to", "status", "deadline_date"])]


class AuditLog(AppendOnly):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=50)
    entity_id = models.BigIntegerField(null=True)
    before_state = models.JSONField(null=True)
    after_state = models.JSONField(null=True)
    ip_address = models.CharField(max_length=45, blank=True, default="")
    user_agent = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["entity_type", "entity_id"]), models.Index(fields=["actor", "created_at"])]


class Notification(models.Model):
    DELIVERY = [(s, s) for s in ("pending", "sent", "failed", "skipped")]
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    sms_status = models.CharField(max_length=10, choices=DELIVERY, default="pending")
    sms_sent_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(max_length=10, choices=DELIVERY, default="pending")
    email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read", "created_at"])]


class SystemConfig(models.Model):
    """Single row, id=1."""
    maintenance_mode = models.BooleanField(default=False)
    maintenance_message = models.TextField(null=True, blank=True)
    scheduled_maintenance_start = models.DateTimeField(null=True, blank=True)
    scheduled_maintenance_end = models.DateTimeField(null=True, blank=True)
    sms_provider = models.CharField(max_length=10, default="disabled",
                                    choices=[(s, s) for s in ("jazz", "telenor", "disabled")])
    max_sessions_privileged = models.PositiveSmallIntegerField(default=2)
    max_sessions_employee = models.PositiveSmallIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(id=1)[0]


class DeviceBufferPunch(models.Model):
    """The simulated machine's own memory. A real uFace800 keeps every punch locally (100k buffer), whether or not
    its ADMS push got through; the passive SDK pull reads this to recover punches the push missed."""
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="buffer")
    biometric_id = models.IntegerField()
    punch_time = models.DateTimeField()
    state = models.CharField(max_length=3, default="255")
    pushed = models.BooleanField(default=True)  # False = machine was offline, the push never left
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["device", "biometric_id", "punch_time"], name="uniq_buffer")]


class DeviceSync(models.Model):
    """One passive SDK pull + reconciliation run against the ADMS raw log."""
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="syncs")
    at = models.DateTimeField(auto_now_add=True)
    fetched = models.IntegerField(default=0)
    recovered = models.IntegerField(default=0)  # on the machine but missing from the raw log
    status = models.CharField(max_length=10, default="ok", choices=[("ok", "ok"), ("error", "error")])
    message = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["-at"]
