"""attendance_raw_log and audit_log are append-only at the database level (plan §13.3)."""
from django.db import migrations

TABLES = ["core_attendancerawlog", "core_auditlog"]


def create(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    for t in TABLES:
        for op in ("UPDATE", "DELETE"):
            name = f"{t}_no_{op.lower()}"
            if vendor == "mysql":
                sql = (f"CREATE TRIGGER {name} BEFORE {op} ON {t} FOR EACH ROW "
                       f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{t} is append-only'")
            elif vendor == "sqlite":
                sql = f"CREATE TRIGGER {name} BEFORE {op} ON {t} BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END"
            else:
                return
            schema_editor.execute(sql)


def drop(apps, schema_editor):
    for t in TABLES:
        for op in ("update", "delete"):
            schema_editor.execute(f"DROP TRIGGER IF EXISTS {t}_no_{op}")


class Migration(migrations.Migration):
    atomic = False  # MySQL cannot run CREATE TRIGGER inside a transaction
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(create, drop)]
