"""Shared collab storage that has ended: start its 30 days, warn before they are up, and free it when they are."""
from django.core.management.base import BaseCommand

from apps.economy.collabspace import sweep


class Command(BaseCommand):
    help = "Close shared collab storage whose collab ended, warn three days before, and remove what ran out."

    def handle(self, *args, **opts):
        self.stdout.write("collab spaces: %(closing)s closing, %(warned)s warned, %(freed)s freed" % sweep())
