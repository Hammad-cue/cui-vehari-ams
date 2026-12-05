from django.core.management.base import BaseCommand

from core.services import escalate_overdue_corrections


class Command(BaseCommand):
    help = "Escalate correction requests HR has not acted on by their deadline (Celery beat runs this daily)."

    def handle(self, *args, **opts):
        self.stdout.write(f"Escalated {escalate_overdue_corrections()} request(s).")
