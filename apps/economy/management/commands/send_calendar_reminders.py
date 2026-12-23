"""Hourly: tell everybody whose CalendarZ event reminder is due (calendarz_remind.sweep). Safe to run as often as you like."""
from django.core.management.base import BaseCommand

from apps.economy.calendarz_remind import sweep


class Command(BaseCommand):
    help = "Send the calendar event reminders that are due now, in each member's own local time."

    def handle(self, *args, **opts):
        n = sweep()
        self.stdout.write(f"Calendar reminders sent: {n}")
