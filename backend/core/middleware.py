from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone

# ADMS must never be blocked; auth + system endpoints stay up so a Super Admin can switch maintenance off.
EXEMPT = ("/iclock/", "/health/", "/api/auth/", "/api/system")


def maintenance_state():
    state = cache.get("maintenance_state")
    if state is None:
        from .models import SystemConfig
        c = SystemConfig.get()
        now = timezone.now()
        scheduled = bool(c.scheduled_maintenance_start and c.scheduled_maintenance_end
                         and c.scheduled_maintenance_start <= now < c.scheduled_maintenance_end)
        state = (c.maintenance_mode or scheduled, c.maintenance_message or "")
        cache.set("maintenance_state", state, 15)
    return state


class MaintenanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(EXEMPT):
            on, message = maintenance_state()
            if on:
                return JsonResponse({"maintenance": True, "message": message or "AMS is under maintenance."},
                                    status=503)
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resp = self.get_response(request)
        resp.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        resp.setdefault("X-Frame-Options", "DENY")
        resp.setdefault("Referrer-Policy", "same-origin")
        return resp
