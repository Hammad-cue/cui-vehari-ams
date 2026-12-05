from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import (Role, AttendanceRecord, AttendanceRule, AuditLog, CorrectionRequest, Department, Device, DeviceSync,
                     Employee,
                     LeaveApplication, LeaveGroup, LeaveGroupType, LeaveType, Notification, PublicHoliday,
                     ShiftTimetable, User)


class DepartmentSerializer(serializers.ModelSerializer):
    hod_email = serializers.EmailField(source="hod_user.email", read_only=True, default=None)

    class Meta:
        model = Department
        fields = ["id", "name", "code", "hod_user", "hod_email", "is_active"]


class ShiftTimetableSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShiftTimetable
        exclude = ["created_at", "updated_at"]


class LeaveTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveType
        exclude = ["created_at", "updated_at"]


class LeaveGroupTypeSerializer(serializers.ModelSerializer):
    leave_type_name = serializers.CharField(source="leave_type.name", read_only=True)

    class Meta:
        model = LeaveGroupType
        fields = ["leave_type", "leave_type_name", "override_quota"]


class LeaveGroupSerializer(serializers.ModelSerializer):
    types = LeaveGroupTypeSerializer(many=True, required=False)

    class Meta:
        model = LeaveGroup
        fields = ["id", "name", "description", "is_active", "types"]

    @transaction.atomic
    def save(self, **kwargs):
        types = self.validated_data.pop("types", None)
        group = super().save(**kwargs)
        if types is not None:
            group.types.all().delete()
            LeaveGroupType.objects.bulk_create([LeaveGroupType(leave_group=group, **t) for t in types])
        return group


class HolidaySerializer(serializers.ModelSerializer):
    class Meta:
        model = PublicHoliday
        fields = ["id", "name", "date", "is_optional", "academic_year"]
        read_only_fields = ["academic_year"]

    def validate(self, attrs):
        attrs["academic_year"] = attrs["date"].year
        return attrs


class DeviceSerializer(serializers.ModelSerializer):
    online = serializers.SerializerMethodField()
    on_machine_only = serializers.SerializerMethodField()

    class Meta:
        model = Device
        fields = ["id", "name", "serial_number", "shared_secret", "ip_address", "port", "location", "last_push_at",
                  "last_sync_at", "is_active", "online", "on_machine_only"]
        read_only_fields = ["last_push_at", "last_sync_at"]
        extra_kwargs = {"shared_secret": {"write_only": True}}

    def get_online(self, d):
        return bool(d.last_push_at and timezone.now() - d.last_push_at < timedelta(minutes=15))

    def get_on_machine_only(self, d):
        """Punches held by the machine that the server has not received yet (the next SDK pull recovers them)."""
        from .sdk import discrepancies
        return discrepancies(d)


class SyncSerializer(serializers.ModelSerializer):
    device_name = serializers.CharField(source="device.name", read_only=True)

    class Meta:
        model = DeviceSync
        fields = ["id", "device", "device_name", "at", "fetched", "recovered", "status", "message"]


class EmployeeSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="current_department.name", read_only=True, default=None)
    email = serializers.EmailField(source="user.email", read_only=True, default=None)
    role = serializers.CharField(source="user.role", read_only=True, default=None)
    cnic = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    phone_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Employee
        fields = ["id", "emp_no", "biometric_id", "full_name", "cnic", "phone_number", "designation",
                  "employee_type", "current_department", "department_name", "shift_timetable", "leave_group",
                  "date_joined", "is_active", "email", "role"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        req = self.context.get("request")
        if not req or req.user.role not in (Role.SUPER_ADMIN, Role.HR_ADMIN):  # HOD / employee: last 4 only
            for k in ("cnic", "phone_number"):
                if data.get(k):
                    data[k] = "•" * (len(data[k]) - 4) + data[k][-4:]
        return data

    def validate_current_department(self, value):
        if self.instance and value != self.instance.current_department:
            raise serializers.ValidationError("Use the Transfer action to change department (keeps history).")
        return value


class AttendanceRecordSerializer(serializers.ModelSerializer):
    emp_no = serializers.CharField(source="employee.emp_no")
    name = serializers.CharField(source="employee.full_name")
    department = serializers.CharField(source="employee.current_department.name", default=None)

    class Meta:
        model = AttendanceRecord
        fields = ["id", "employee", "emp_no", "name", "department", "date", "check_in", "check_out",
                  "worked_minutes", "status", "late_flag", "early_flag", "missing_checkout_flag",
                  "is_manual_override", "rule_version"]


class LeaveApplicationSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name")
    emp_no = serializers.CharField(source="employee.emp_no")
    leave_type_name = serializers.CharField(source="leave_type.name")
    has_document = serializers.SerializerMethodField()
    steps = serializers.SerializerMethodField()
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = LeaveApplication
        fields = ["id", "employee", "employee_name", "emp_no", "leave_type", "leave_type_name", "from_date",
                  "to_date", "total_days", "reason", "status", "submitted_at", "has_document", "steps", "can_decide"]

    def get_has_document(self, a):
        return bool(a.supporting_doc)

    def get_steps(self, a):
        return [{"order": s.step_order, "role": s.approver_role, "status": s.status, "comments": s.comments,
                 "decided_by": s.decided_by.email if s.decided_by else None, "decided_at": s.decided_at}
                for s in a.steps.all()]

    def get_can_decide(self, a):
        from .services import can_decide_leave
        return can_decide_leave(self.context["request"].user, a)


class CorrectionSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name")
    emp_no = serializers.CharField(source="employee.emp_no")
    assigned_to_email = serializers.CharField(source="assigned_to.email", default=None)
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = CorrectionRequest
        fields = ["id", "employee", "employee_name", "emp_no", "attendance_date", "original_status",
                  "requested_status", "original_check_in", "original_check_out", "requested_check_in",
                  "requested_check_out", "reason", "status", "deadline_date", "assigned_to_email", "escalated_at",
                  "resolved_at", "created_at", "can_decide"]

    def get_can_decide(self, c):
        from .services import can_decide_correction
        return can_decide_correction(self.context["request"].user, c)


class RuleSerializer(serializers.ModelSerializer):
    created_by_email = serializers.CharField(source="created_by.email", read_only=True, default=None)

    class Meta:
        model = AttendanceRule
        exclude = ["created_by"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "type", "title", "body", "is_read", "sms_status", "email_status", "created_at"]


class AuditSerializer(serializers.ModelSerializer):
    actor_email = serializers.CharField(source="actor.email", default="system")

    class Meta:
        model = AuditLog
        fields = ["id", "actor_email", "action", "entity_type", "entity_id", "before_state", "after_state",
                  "ip_address", "created_at"]


class UserSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="employee.full_name", default=None, read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "name", "role", "is_active", "totp_enabled", "last_login", "locked_until"]
        read_only_fields = ["email", "totp_enabled", "last_login", "locked_until"]
