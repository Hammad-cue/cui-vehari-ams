import pyotp
from django.core.management.base import BaseCommand, CommandError

from core.models import User


class Command(BaseCommand):
    help = "DEV ONLY: print the current 2FA code for a user (after they started 2FA setup)."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, email, **opts):
        user = User.objects.filter(email=email.lower()).first()
        if not user or not user.totp_secret:
            raise CommandError("No 2FA secret yet; sign in once to start setup.")
        self.stdout.write(pyotp.TOTP(user.totp_secret).now())
