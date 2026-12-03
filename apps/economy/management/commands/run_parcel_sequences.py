"""Hourly: enroll new followers onto Parcel Primate sequences and send the steps that are due. Safe to run twice."""
from django.core.management.base import BaseCommand

from apps.economy.parcel_sequences import sweep


class Command(BaseCommand):
    help = "Send Parcel Primate sequence steps that are due."

    def handle(self, *args, **opts):
        n = sweep()
        self.stdout.write(f"Parcel sequence steps sent: {n}")
