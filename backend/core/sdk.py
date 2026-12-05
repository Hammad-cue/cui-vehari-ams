"""Passive SDK backup (plan §6.1, Phase 2): every 5 min read each machine's punch memory and reconcile it against
the ADMS raw log. Punches the push missed (network down, server restarted) are inserted with source='sdk_pull'."""
from datetime import timedelta

from django.utils import timezone

from .adms import save_punches
from .models import Device, DeviceSync, Role, User

DIRECTION = {"0": "in", "1": "out"}
LOOKBACK_DAYS = 31  # a month covers any realistic outage; older punches come from the legacy import


def read_machine(device):
    """(pin, aware datetime, state) for every punch the machine holds in the look-back window.
    shortcut: reads the in-app simulator's buffer; on the campus LAN swap in pyzk —
    ZK(device.ip_address, port=device.port).connect().get_attendance() — and keep the rest of this module."""
    since = timezone.now() - timedelta(days=LOOKBACK_DAYS)
    return list(device.buffer.filter(punch_time__gte=since).values_list("biometric_id", "punch_time", "state"))


def pull(device):
    from .services import notify
    try:
        rows = read_machine(device)
    except Exception as e:  # unreachable machine: record it, the next run retries
        return DeviceSync.objects.create(device=device, status="error", message=str(e)[:300])
    recovered = save_punches(device, [(pin, at, DIRECTION.get(state, "unknown"),
                                       f"{pin}\t{timezone.localtime(at):%Y-%m-%d %H:%M:%S}\t{state}")
                                      for pin, at, state in rows],
                             "sdk_pull", f"SN={device.serial_number}&source=sdk_pull")
    Device.objects.filter(pk=device.pk).update(last_sync_at=timezone.now())
    sync = DeviceSync.objects.create(device=device, fetched=len(rows), recovered=recovered,
                                     message=f"Recovered {recovered} punch(es) the ADMS push missed" if recovered else "")
    if recovered:
        for admin in User.objects.filter(role=Role.SUPER_ADMIN, is_active=True):
            notify(admin, "SDK_RECOVERED", f"{device.name}: {recovered} punch(es) recovered",
                   f"The 5-minute SDK pull found {recovered} punch(es) on {device.name} that never arrived by ADMS push.")
    return sync


def pull_all():
    return [pull(d) for d in Device.objects.filter(is_active=True)]


def discrepancies(device):
    """Punches still on the machine but not in the raw log (0 right after a pull)."""
    since = timezone.now() - timedelta(days=LOOKBACK_DAYS)
    logged = set(device.attendancerawlog_set.filter(punch_time__gte=since).values_list("biometric_id", "punch_time"))
    return sum((pin, at) not in logged for pin, at, _ in read_machine(device))
