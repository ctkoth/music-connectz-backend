"""Hourly: the JournalZ writing reminders that are due now, in each member's own time (journalz_remind.sweep). Safe to run often."""
from django.core.management.base import BaseCommand

from apps.economy.journalz_remind import sweep


class Command(BaseCommand):
    help = "Send the JournalZ reminders that are due."

    def handle(self, *args, **opts):
        self.stdout.write(f"Journal reminders sent: {sweep()}")
