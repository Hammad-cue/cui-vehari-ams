# AMS — Attendance Management System, CUI Vehari

Implements PPD v1.7: Django 4.2 + DRF backend, Next.js 14 + Tailwind frontend, MySQL/Redis/Celery in Docker.
The ZKTeco hardware is replaced by an in-app **machine simulator** (Devices & Simulator page) that builds a real
ADMS `ATTLOG` push, signs it with the device's HMAC secret, and feeds it through the same `/iclock/cdata` receiver
the uFace800 machines will use.

## Run locally (no Docker, no MySQL/Redis)

Locally the backend uses SQLite and runs Celery tasks inline.

```powershell
cd backend
python -m venv .venv   # on a very long Windows path, put the venv somewhere shorter
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed_demo
.venv\Scripts\python manage.py runserver 127.0.0.1:8000
```

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. Demo logins (password `Vehari@2026`):

| Email | Role |
|---|---|
| admin@cuivehari.edu.pk | Super Admin |
| hr@cuivehari.edu.pk | HR Admin |
| hod.cs@cuivehari.edu.pk | HOD, Computer Science |
| employee@cuivehari.edu.pk | Employee, Computer Science |

Admin, HR and HOD must set up 2FA on first login (scan the QR with an authenticator app). For local testing,
`python manage.py totp <email>` prints the current code.

Tests: `cd backend; .venv\Scripts\python -m pytest` (68 tests: engine edge cases, ADMS, auth/2FA/lockout,
permission matrix, leave + correction workflows, escalation, SMS→email fallback, CSV import, reports/export,
SDK pull recovery, leave calendar scoping, password reset, disk check, security hardening).

### Things to try in the demo

- **Devices & simulator** (HR/Admin): switch the machine to *Offline*, punch, and the punch stays on the machine
  ("1 waiting on machine"). *Pull now* runs the passive SDK pull, which recovers it into the raw log and recomputes
  attendance, the same way the 5-minute background pull recovers punches a real machine failed to push.
- **Leave calendar**: month grid with daily team availability, or a *Team* timeline (one row per person).
  HR sees the campus or one department, a HOD sees their department, an employee sees approved leave in their
  department plus their own pending requests.
- **Employees → Reset password** (HR/Admin): new temporary password, every session signed out, account unlocked.

## Deploy (Docker Compose)

```powershell
copy .env.example .env   # fill DJANGO_SECRET_KEY, FIELD_ENCRYPTION_KEY, MySQL passwords, SMTP/SMS
# put the TLS certificate in nginx/certs (see "TLS" below), then:
docker compose up -d --build
docker compose exec django python manage.py seed_demo   # optional demo data, empty DB only
```

Services: nginx (443 HTTPS app, 80 redirects to it, 8081 plain-HTTP ADMS push for the machines only), django (gunicorn ×4), celery_worker (high/low queues,
4 workers), celery_beat (escalations 08:00, ADMS silence check every 15 min, nightly attendance for yesterday),
mysql 8, redis, frontend.

Checked end to end on Docker Desktop: migrations (incl. the MySQL append-only triggers), `/health/` (db,
redis, celery workers), seed data, login + refresh cookie, nginx rate limit on login only, a signed ADMS push through
port 8081 (unsigned rejected), the attendance task running on the worker, and the logo.

The compose file forces `DJANGO_DEBUG=0` and `NUM_PROXIES=1`. Set `AMS_SIMULATOR=0` once real machines are
connected.

### TLS

nginx terminates HTTPS on 443 (TLS 1.2/1.3, HTTP/2) and reads `nginx/certs/server.crt` + `server.key`; it will not
start without them. The folder is git-ignored, so keep the key out of the repository.

- **Campus server**: use a certificate from university IT for the server's name (e.g. `ams.cuivehari.edu.pk`),
  or Let's Encrypt if the server is public. Put the full chain in `server.crt`.
- **Local testing**: make a self-signed one (browsers warn until you trust it):

  ```bash
  mkdir -p nginx/certs && openssl req -x509 -newkey rsa:2048 -nodes -days 825     -keyout nginx/certs/server.key -out nginx/certs/server.crt     -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"     -addext "basicConstraints=critical,CA:FALSE" -addext "extendedKeyUsage=serverAuth"
  ```
  `CA:FALSE` matters: if you trust this certificate on your PC, its key can't be used to vouch for other sites.
  (In Git Bash on Windows prefix it with `MSYS_NO_PATHCONV=1`.)

Once browsers trust the certificate, uncomment the `Strict-Transport-Security` line in `nginx/nginx.conf`. It is
off by default because with HSTS on, a certificate warning can't be clicked through. The machines keep pushing
plain HTTP on 8081 (stock ZKTeco firmware has no HTTPS); that port serves only `/iclock/`, so firewall it to the
machines' VLAN.

## Security

- Short-lived access JWT (15 min) in memory; refresh token in an `HttpOnly`, `SameSite=Strict` cookie scoped to
  `/api/auth/`. Every token carries a session id, so logout, session limits, password changes, password resets,
  role changes and deactivation revoke it server-side at once.
- 2FA (TOTP) is mandatory for Super Admin, HR and HOD; each code works once. 5 bad passwords or codes lock the
  account for 15 min and alert the Super Admins. Unknown emails take as long as wrong passwords.
- Login and 2FA are rate limited in nginx (per client IP) and DRF. Behind nginx the real client IP is used for
  throttling and the audit log; without a proxy, `X-Real-IP` / `X-Forwarded-For` are ignored.
- Role checks on every endpoint (the UI also sends a role away from pages it has no menu entry for); HOD and
  employees see CNIC and phone as last-4 only. A Super Admin cannot demote or
  disable themself, so the system always keeps one. Nobody approves a correction they filed or that is their own.
- CNIC, phone and device secrets are AES-GCM encrypted at rest; raw punches and the audit log are append-only
  (DB triggers). Report exports neutralise spreadsheet formulas; leave documents always download.

## Where things live

| Plan item | Code |
|---|---|
| ADMS receiver + HMAC check | `backend/core/adms.py` |
| Attendance engine (half-day, 2×half = full absent, rule versions) | `backend/core/engine.py` |
| Leave HOD→HR, corrections, escalation, CSV import, audit | `backend/core/services.py` |
| Reports (7) + Excel/CSV | `backend/core/reports.py` |
| Celery tasks, SMS→email fallback | `backend/core/tasks.py` |
| Append-only raw log + audit log (DB triggers) | `backend/core/migrations/0002_append_only_triggers.py` |
| Legacy `att2000.mdb` migration | `manage.py import_legacy <folder> [--commit]` |
| Year-end carry forward | `manage.py carry_forward <year>` |
| Passive SDK pull + reconciliation | `backend/core/sdk.py` (reads the simulator's machine memory; swap in pyzk on campus) |
| Leave calendar, dashboards | `leave_calendar` / `dashboard` in `backend/core/views.py`; `frontend/components/charts.js` |

## Not built yet / needs a decision

- **Real machines**: the plan's HMAC header (`X-AMS-Signature`) is not something stock ZKTeco firmware sends.
  Test against a real uFace800 in week 1 (Risk #1); a per-device IP allow-list may be needed instead.
- **SDK pull against real machines**: the pull and reconciliation run, but `read_machine()` reads the simulator's
  memory. On the campus LAN, replace it with a pyzk `get_attendance()` call (one function).
- **Load test** (Locust) and **Nginx TLS** are not implemented. Leave approval order is fixed (HOD → HR), not
  configurable per leave type.
- **SMS**: provider call is a generic JSON POST until Jazz/Telenor credentials and API docs arrive (Open Item #1).
  With SMS disabled, notifications and login tokens go by email.
- **Placeholders pending HR** (Open Items): leave quotas, leave-year reset (calendar year used), whether
  full-absent override deducts leave (it does not), Islamic holidays (add yearly in Settings).
- CNIC uniqueness is not enforced in the DB because the field is encrypted with a random nonce.
- Device shared secrets are encrypted, not hashed as §7.3 says: a hashed secret cannot verify an HMAC.
- The ADMS heartbeat (`/iclock/getrequest`) carries no signature, so anyone who can reach port 8081 and knows a
  serial number can make that machine look online. It cannot add punches. Restrict 8081 to the machines' VLAN.
- `backend/core/views.py` is long (~900 lines) but split into sections and no function is over ~45 lines; split it
  into modules if it keeps growing.
