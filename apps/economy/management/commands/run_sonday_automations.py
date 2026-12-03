"""Hourly: fire Sonday's date rules (due today, overdue) once per card per due date."""
from django.core.management.base import BaseCommand

from apps.economy.sonday_auto import sweep_dates


class Command(BaseCommand):
    help = "Fire Sonday date automations that are due."

    def handle(self, *args, **opts):
        n = sweep_dates()
        self.stdout.write(f"Sonday automations fired: {n}")
