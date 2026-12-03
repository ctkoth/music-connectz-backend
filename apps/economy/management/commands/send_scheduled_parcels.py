"""Send every Parcel Primate campaign whose scheduled time has come. Runs on the hourly cron; safe to run twice."""
from django.core.management.base import BaseCommand

from apps.economy.parcel import send_due


class Command(BaseCommand):
    help = "Send scheduled Parcel Primate campaigns that are due."

    def handle(self, *args, **opts):
        n = send_due()
        self.stdout.write(f"{n} scheduled campaign{'s' if n != 1 else ''} sent")
