"""Hourly: give back what was never sent and pay what arrived in MerchZ (merch_orders.py). Safe to run as often as you like."""
from django.core.management.base import BaseCommand

from apps.economy.merch_orders import run


class Command(BaseCommand):
    help = "Settle MerchZ orders that are due."

    def handle(self, *args, **opts):
        self.stdout.write("MerchZ: " + ", ".join(f"{k} {v}" for k, v in run().items()))
