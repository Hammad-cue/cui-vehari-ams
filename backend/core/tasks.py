import json
import logging
import urllib.request
from datetime import date, timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

log = logging.getLogger("ams")


def maintenance_active():
    from .middleware import maintenance_state
    return maintenance_state()[0]


@shared_task(bind=True, max_retries=None)
def compute_attendance(self, biometric_id, day):
    """Triggered for each (employee, date) touched by an ADMS push. Paused while maintenance mode is on."""
    from . import engine
    from .models import Employee
    if not settings.CELERY_TASK_ALWAYS_EAGER and maintenance_active():
        raise self.retry(countdown=60)  # queued work drains automatically once maintenance ends
    emp = Employee.objects.filter(biometric_id=biometric_id, is_active=True).first()
    if emp:  # unmapped punches stay in the raw log until HR maps the biometric ID
        engine.compute_day(emp, date.fromisoformat(day))


@shared_task
def compute_yesterday():
    from . import engine
    from .models import Employee
    d = timezone.localdate() - timedelta(days=1)
    engine.compute_range(Employee.objects.filter(is_active=True).select_related("shift_timetable"), d, d)


@shared_task
def escalate_overdue_corrections():
    from .services import escalate_overdue_corrections as run
    return run()


@shared_task
def adms_silence_check():
    """Alert Super Admins when an active device has not pushed for 60 min during working hours (07:00-20:00)."""
    from .models import Device, Notification, Role, User
    from .services import notify
    now = timezone.localtime()
    if not 7 <= now.hour < 20:
        return
    for dev in Device.objects.filter(is_active=True):
        if dev.last_push_at and now - dev.last_push_at < timedelta(minutes=60):
            continue
        for admin in User.objects.filter(role=Role.SUPER_ADMIN, is_active=True):
            already = Notification.objects.filter(recipient=admin, type="DEVICE_SILENT", body__contains=dev.name,
                                                  created_at__gte=now - timedelta(hours=1)).exists()
            if not already:
                notify(admin, "DEVICE_SILENT", "Device not pushing",
                       f"{dev.name} ({dev.ip_address}) has not pushed since {dev.last_push_at or 'never'}.")


@shared_task
def sdk_pull():
    """Passive backup: read every machine's memory and recover punches the ADMS push missed (every 5 min)."""
    from . import sdk
    return [s.recovered for s in sdk.pull_all()]


@shared_task
def disk_check(path=None, limit=0.8):
    """Alert Super Admins when the database volume is more than 80% full (plan §12.9)."""
    import shutil
    from .models import Role, User
    from .services import notify
    usage = shutil.disk_usage(path or settings.DISK_CHECK_PATH)
    if usage.used / usage.total > limit:
        for admin in User.objects.filter(role=Role.SUPER_ADMIN, is_active=True):
            notify(admin, "DISK_SPACE", "Disk space low",
                   f"{usage.used / usage.total:.0%} of {usage.total // 2**30} GB used on the database volume.")
        return True
    return False


def send_sms(phone, text):
    """Returns 'sent', 'failed' or 'skipped'. Never raises."""
    from .models import SystemConfig
    if not phone or SystemConfig.get().sms_provider == "disabled":
        return "skipped"
    if not settings.SMS_API_URL:
        log.info("[SMS console] to %s: %s", phone, text)
        return "sent"
    try:
        # shortcut: generic JSON POST; adapt payload to the Jazz/Telenor API once credentials arrive (Open Item #1).
        req = urllib.request.Request(settings.SMS_API_URL, method="POST",
                                     data=json.dumps({"to": phone, "message": text}).encode(),
                                     headers={"Authorization": f"Bearer {settings.SMS_API_KEY}",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return "sent" if resp.status < 300 else "failed"
    except Exception:
        log.exception("SMS send failed")
        return "failed"


def send_email(to, subject, body):
    if not to:
        return "skipped"
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
        return "sent"
    except Exception:
        log.exception("Email send failed")
        return "failed"


@shared_task
def deliver_notification(notification_id):
    """SMS first; email only if SMS did not go out. The in-app row already exists, so nothing is ever lost."""
    from .models import Notification
    n = Notification.objects.select_related("recipient").get(id=notification_id)
    emp = getattr(n.recipient, "employee", None)
    n.sms_status = send_sms(emp.phone_number if emp else None, f"{n.title}: {n.body}")
    if n.sms_status == "sent":
        n.sms_sent_at, n.email_status = timezone.now(), "skipped"
    else:
        n.email_status = send_email(n.recipient.email, n.title, n.body)
        if n.email_status == "sent":
            n.email_sent_at = timezone.now()
    n.save(update_fields=["sms_status", "sms_sent_at", "email_status", "email_sent_at"])


@shared_task
def send_credentials(employee_id, token):
    from .models import Employee
    emp = Employee.objects.select_related("user").get(id=employee_id)
    text = f"CUI Vehari AMS login: {emp.user.email} / temporary password {token}. Change it on first login."
    if send_sms(emp.phone_number, text) != "sent":
        send_email(emp.user.email, "Your AMS login", text)
