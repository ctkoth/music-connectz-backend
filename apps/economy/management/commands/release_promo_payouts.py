"""Pay (or return) promoted-post comments whose hold has ended. Idempotent; safe to run as often as you like."""
from django.core.management.base import BaseCommand

from apps.economy.promoz import release_due


class Command(BaseCommand):
    help = "Release Promote comment payouts whose hold ended: paid if the comment stands, returned if not."

    def handle(self, *args, **opts):
        total = 0
        while True:
            n = release_due()
            total += n
            if n < 200:
                break
        self.stdout.write(f"released {total}")
