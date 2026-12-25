"""Hourly: the BreathZ reminders that are due now, in each member's own time (breathz_mine.sweep). Safe to run often."""
from django.core.management.base import BaseCommand

from apps.economy.breathz_mine import sweep


class Command(BaseCommand):
    help = "Send the BreathZ reminders that are due."

    def handle(self, *args, **opts):
        self.stdout.write(f"Breath reminders sent: {sweep()}")
