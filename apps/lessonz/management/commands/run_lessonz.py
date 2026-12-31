"""Hourly: pay and give back what is due on live lessons, and remind both people (sweep.py). Safe to run as often as you like."""
from django.core.management.base import BaseCommand

from apps.lessonz.sweep import run


class Command(BaseCommand):
    help = "Settle live lessons that are due and send lesson reminders."

    def handle(self, *args, **opts):
        self.stdout.write("LessonZ: " + ", ".join(f"{k} {v}" for k, v in run().items()))
