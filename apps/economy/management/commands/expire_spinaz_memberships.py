from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.economy.models import Membership, lapse_spinaz_period


class Command(BaseCommand):
    help = ("Put members whose 🍥-bought membership period has ended back on Free. `membership_for` already does "
            "this for anyone who opens the app; this covers every reader that does not go through it.")

    def handle(self, *args, **opts):
        n = 0
        for m in Membership.objects.filter(tier_until__lte=timezone.now(), lifetime=False).iterator():
            n += 1 if lapse_spinaz_period(m) else 0
        self.stdout.write(f"{n} membership period(s) ended.")
