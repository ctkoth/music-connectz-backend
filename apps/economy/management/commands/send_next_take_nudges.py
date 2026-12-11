"""Hourly: send the opt-in "your next take" notes that have come due. See apps/economy/nexttake.py."""
from django.core.management.base import BaseCommand

from apps.economy import nexttake


class Command(BaseCommand):
    help = "Send next-take notes that are due."

    def handle(self, *args, **opts):
        self.stdout.write(f"next-take notes: {nexttake.run_due()} sent")
