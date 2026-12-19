"""Hourly: tick every verified Lilith task and routine the platform's own records prove, for every member, and tell them.
Safe to run as often as you like (each tick is one conditional update)."""
from django.core.management.base import BaseCommand

from apps.economy.lilith_taskz import sweep_for_everyone


class Command(BaseCommand):
    help = "Reward verified Lilith engagement the hour it happened, whether or not the member opened Lilith."

    def handle(self, *args, **opts):
        self.stdout.write(f"Members told Lilith ticked something: {sweep_for_everyone()}")
