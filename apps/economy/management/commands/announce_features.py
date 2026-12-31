"""Hourly: tell members about a new app or feature, at most one a day. See apps/economy/whatsnew.py."""
from django.core.management.base import BaseCommand

from apps.economy import whatsnew


class Command(BaseCommand):
    help = "Announce the next new feature, if one is due."

    def handle(self, *args, **opts):
        key, told = whatsnew.run_due()
        self.stdout.write(f"announced {key} to {told} members" if key else "nothing new to announce")
