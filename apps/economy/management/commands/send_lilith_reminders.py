"""Hourly: tell everybody whose Lilith task reminder is due (lilith_remind.sweep). Safe to run as often as you like."""
from django.core.management.base import BaseCommand

from apps.economy.lilith_remind import sweep


class Command(BaseCommand):
    help = "Send the Lilith task reminders that are due now, in each member's own local time."

    def handle(self, *args, **opts):
        n = sweep()
        self.stdout.write(f"Lilith reminders sent: {n}")
