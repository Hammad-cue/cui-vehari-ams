import os
from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent
env = os.environ.get

DEBUG = env("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me-in-production" if DEBUG else None)
# AES-256 key (64 hex chars) for CNIC / phone / device secrets at rest.
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", "0" * 64 if DEBUG else None)
if not SECRET_KEY or not FIELD_ENCRYPTION_KEY:
    raise RuntimeError("DJANGO_SECRET_KEY and FIELD_ENCRYPTION_KEY must be set in production")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "*" if DEBUG else "localhost").split(",")
# Number of reverse proxies in front of Django (nginx = 1). Client IPs for throttling and the audit log come
# from X-Forwarded-For / X-Real-IP only when this is set; otherwise those headers are client-controlled.
NUM_PROXIES = int(env("NUM_PROXIES", "0"))
# The machine simulator writes punches on demand. Leave it on until real ZKTeco machines are connected.
AMS_SIMULATOR = env("AMS_SIMULATOR", "1" if DEBUG else "0") == "1"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "core",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.MaintenanceMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "ams.urls"
WSGI_APPLICATION = "ams.wsgi.application"
AUTH_USER_MODEL = "core.User"

if env("MYSQL_HOST"):
    import pymysql

    pymysql.install_as_MySQLdb()
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.mysql",
        "HOST": env("MYSQL_HOST"), "PORT": env("MYSQL_PORT", "3306"),
        "NAME": env("MYSQL_DATABASE", "ams"), "USER": env("MYSQL_USER", "ams"),
        "PASSWORD": env("MYSQL_PASSWORD", ""), "CONN_MAX_AGE": 300,
        "OPTIONS": {"charset": "utf8mb4"},
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"  # stored in UTC, shown in PKT
USE_TZ = True
MEDIA_ROOT = Path(env("MEDIA_ROOT", BASE_DIR / "media"))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["core.auth.SessionJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated", "core.auth.PasswordChanged"],
    "EXCEPTION_HANDLER": "core.views.exception_handler",
    "DEFAULT_THROTTLE_RATES": {"auth": "10/min"},
    "UNAUTHENTICATED_USER": None,
    "NUM_PROXIES": NUM_PROXIES or None,
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "SIGNING_KEY": SECRET_KEY,
}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}} \
    if env("REDIS_URL") else {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Celery: without a broker, tasks run inline (dev). docker-compose sets CELERY_BROKER_URL.
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "memory://")
CELERY_TASK_ALWAYS_EAGER = not env("CELERY_BROKER_URL")
CELERY_TASK_ROUTES = {
    "core.tasks.compute_attendance": {"queue": "high"},
    "core.tasks.escalate_overdue_corrections": {"queue": "high"},
}
CELERY_TASK_DEFAULT_QUEUE = "low"
CELERY_BEAT_SCHEDULE = {
    "escalations": {"task": "core.tasks.escalate_overdue_corrections", "schedule": crontab(hour=8, minute=0)},
    "adms-silence": {"task": "core.tasks.adms_silence_check", "schedule": crontab(minute="*/15")},
    "daily-compute": {"task": "core.tasks.compute_yesterday", "schedule": crontab(hour=0, minute=30)},
    "sdk-pull": {"task": "core.tasks.sdk_pull", "schedule": crontab(minute="*/5")},
    "disk-check": {"task": "core.tasks.disk_check", "schedule": crontab(hour=6, minute=0)},
}
DISK_CHECK_PATH = env("DISK_CHECK_PATH", str(BASE_DIR))  # docker-compose points this at the MySQL volume

EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("SMTP_HOST", "localhost")
EMAIL_PORT = int(env("SMTP_PORT", "25"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "ams@cuivehari.edu.pk")
# SMS gateway (Jazz/Telenor). Empty URL = log to console in dev (Open Item #1).
SMS_API_URL = env("SMS_API_URL", "")
SMS_API_KEY = env("SMS_API_KEY", "")

# Keep Celery/gunicorn loggers alive (Django's default disables them, which hid worker crashes), and send Django's
# own errors (500 tracebacks) to the container log instead of the default email-to-ADMINS handler (none are set).
LOGGING = {"version": 1, "disable_existing_loggers": False, "handlers": {"console": {"class": "logging.StreamHandler"}},
           "loggers": {"ams": {"handlers": ["console"], "level": "INFO"},
                       "django": {"handlers": ["console"], "level": "ERROR", "propagate": False}}}
