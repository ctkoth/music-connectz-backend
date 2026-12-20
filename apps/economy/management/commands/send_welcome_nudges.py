"""Hourly: remind new members, in their first two weeks, of the next step they have not done. See apps/economy/welcome_nudges.py."""
from django.core.management.base import BaseCommand

from apps.economy import vote_nudges, welcome_nudges


class Command(BaseCommand):
    help = "Send the new-member reminders that are due."

    def handle(self, *args, **opts):
        self.stdout.write(f"welcome reminders sent: {welcome_nudges.run_due()}; owner notes: {welcome_nudges.tell_owner_of_new_members()}; members told: {welcome_nudges.tell_members_of_new_members()}; greet reminders: {welcome_nudges.remind_owner_to_greet()}; vote reminders: {vote_nudges.run_due()}")
