from django.core.management.base import BaseCommand

from core.services import carry_forward


class Command(BaseCommand):
    help = "Year-end leave carry-forward: next year's opening = min(closing, max_carry_forward)."

    def add_arguments(self, parser):
        parser.add_argument("year", type=int)

    def handle(self, year, **opts):
        carry_forward(year)
        self.stdout.write(f"Carried {year} balances into {year + 1}.")
