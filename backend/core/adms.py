"""ZKTeco ADMS (iclock) push receiver. Each POST must carry X-AMS-Signature = HMAC-SHA256(device secret, body)."""
import hashlib
import hmac
import logging
from datetime import datetime

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import tasks
from .models import AttendanceRawLog, Device

log = logging.getLogger("ams")
DIRECTION = {"0": "in", "1": "out"}


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def parse_attlog(body: str):
    """ATTLOG lines: PIN \t YYYY-MM-DD HH:MM:SS \t STATUS \t VERIFY \t WORKCODE ... Returns (punches, bad_lines)."""
    punches, bad = [], []
    for line in body.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        try:
            pin = int(parts[0].strip())
            when = datetime.strptime(parts[1].strip(), "%Y-%m-%d %H:%M:%S")
        except (IndexError, ValueError):
            bad.append(line)
            continue
        state = parts[2].strip() if len(parts) > 2 else ""
        punches.append({"pin": pin, "time": when, "direction": DIRECTION.get(state, "unknown"), "line": line})
    return punches, bad


def ingest(serial, table, body: bytes, signature: str):
    """Returns (http_status, text). Shared by the HTTP endpoint and the in-app device simulator."""
    device = Device.objects.filter(serial_number=serial, is_active=True).first()
    if not device or not hmac.compare_digest(sign(device.shared_secret, body), signature or ""):
        log.warning("ADMS push rejected: serial=%s", serial)
        return 401, "UNAUTHORIZED"
    Device.objects.filter(pk=device.pk).update(last_push_at=timezone.now())
    if table != "ATTLOG":
        return 200, "OK"
    punches, bad = parse_attlog(body.decode("utf-8", errors="replace"))
    if bad:
        log.warning("ADMS %s: %d malformed line(s) skipped", serial, len(bad))
    saved = save_punches(device, [(p["pin"], timezone.make_aware(p["time"]), p["direction"], p["line"])
                                  for p in punches],  # device clock is PKT
                         "adms", f"SN={serial}&table={table}")
    return 200, f"OK: {saved}"


def save_punches(device, rows, source, header):
    """rows: (pin, aware datetime, direction, raw line). Skips punches already logged (devices resend on reconnect,
    and the SDK pull re-reads the whole buffer). Queues attendance compute per touched (employee, day)."""
    touched, saved = set(), 0
    with transaction.atomic():
        for pin, at, direction, line in rows:
            if AttendanceRawLog.objects.filter(biometric_id=pin, punch_time=at, device=device).exists():
                continue
            AttendanceRawLog.objects.create(biometric_id=pin, device=device, punch_time=at, punch_direction=direction,
                                            source=source, raw_payload=f"{header}\n{line}")
            touched.add((pin, timezone.localdate(at).isoformat()))
            saved += 1
        for pin, day in touched:
            transaction.on_commit(lambda pin=pin, day=day: tasks.compute_attendance.delay(pin, day))
    return saved


@csrf_exempt
def cdata(request):
    serial = request.GET.get("SN", "")
    if request.method == "GET":  # handshake: device asks for its options
        if not Device.objects.filter(serial_number=serial, is_active=True).exists():
            return HttpResponse("UNKNOWN DEVICE", status=401, content_type="text/plain")
        return HttpResponse(f"GET OPTION FROM: {serial}\nATTLOGStamp=None\nOPERLOGStamp=9999\nErrorDelay=30\n"
                            "Delay=10\nTransTimes=00:00;14:05\nTransInterval=1\nTransFlag=1111000000\nRealtime=1\n"
                            "Encrypt=0", content_type="text/plain")
    status, text = ingest(serial, request.GET.get("table", ""), request.body,
                          request.headers.get("X-AMS-Signature", ""))
    return HttpResponse(text, status=status, content_type="text/plain")


def getrequest(request):
    """Device heartbeat / command poll. No server-side commands in v1."""
    Device.objects.filter(serial_number=request.GET.get("SN", ""), is_active=True).update(last_push_at=timezone.now())
    return HttpResponse("OK", content_type="text/plain")
