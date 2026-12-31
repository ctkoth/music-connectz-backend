"""Post every scheduled PostZ post whose time has come. Runs on the hourly cron; the feed also does it, and twice is safe."""
from django.core.management.base import BaseCommand

from apps.economy.postdrafts import send_due


class Command(BaseCommand):
    help = "Post scheduled PostZ posts that are due."

    def handle(self, *args, **opts):
        n = send_due()
        self.stdout.write(f"{n} scheduled post{'s' if n != 1 else ''} sent")
