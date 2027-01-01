"""Hourly: ask the members who fit to answer what nobody has answered yet. See apps/economy/unanswered.py."""
from django.core.management.base import BaseCommand

from apps.economy import unanswered


class Command(BaseCommand):
    help = "Ask a few fitting members to answer what nobody has answered yet, and tell the owner after a day."

    def handle(self, *args, **opts):
        self.stdout.write(f"answers: {unanswered.run_due()}")
