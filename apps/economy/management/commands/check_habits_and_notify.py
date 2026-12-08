"""Habit reminders, on each habit's own days and times.

Runs HOURLY (render.yaml's cron). A habit carries `reminder_times` (local
hours) and `weekdays` (0=Mon..6=Sun, empty = every day). Each run reminds a
member once for every hour that matches their own clock right now, and only
while the habit is not already done today. Times and days are the member's
own, so a reminder lands at their chosen hour wherever they are.

A member with no timezone on file is treated as US Eastern (push.DEFAULT_TZ),
rather than UTC, which put reminders in the American middle of the night.

Each reminder is an in-app Notification. push.py's signal turns it into a
push for anybody who allowed one, under its own daily allowance
(push.HABIT_DAILY_CAP), so this command never talks to a push service.

Usage: python manage.py check_habits_and_notify [--dry-run] [--hour N]
  --hour N   remind at hour N for every habit, ignoring its own times (testing)
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.economy.models import Habit, Notification, UserPreferences
from apps.economy.push import tz_of

# A slot's reminder is never repeated inside this window, even if the cron
# fires twice in an hour. Shorter than an hour, so the next slot is never blocked.
SLOT_WINDOW = timedelta(minutes=50)


def _local_now(prefs, now):
    return now.astimezone(tz_of(prefs))


class Command(BaseCommand):
    help = "Remind members of unfinished habits at the hours and days they chose (run hourly)"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Show what would be sent without creating notifications")
        parser.add_argument("--hour", type=int, default=None,
                            help="Remind at this local hour for every habit, ignoring each habit's times")

    def handle(self, *args, **options):
        dry = options["dry_run"]
        forced_hour = options["hour"]
        now = timezone.now()
        sent = skipped = 0

        habits = Habit.objects.filter(frequency="daily").select_related("user")
        prefs_by_user = {p.user_id: p for p in UserPreferences.objects.filter(
            user_id__in=habits.values_list("user_id", flat=True))}

        for habit in habits:
            prefs = prefs_by_user.get(habit.user_id)
            if prefs is None or not prefs.notifications_enabled:
                skipped += 1
                continue
            local = _local_now(prefs, now)
            times = [forced_hour] if forced_hour is not None else (habit.reminder_times or [])
            if local.hour not in times:
                skipped += 1
                continue
            if habit.weekdays and local.weekday() not in habit.weekdays:
                skipped += 1
                continue
            local_midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
            if habit.last_completed and habit.last_completed >= local_midnight:
                skipped += 1
                continue
            item = f"habit:{habit.id}"
            # One reminder per slot: a repeat inside the slot window is the same slot.
            if Notification.objects.filter(user=habit.user, kind="habit_reminder", item_id=item,
                                           created_at__gte=now - SLOT_WINDOW).exists():
                skipped += 1
                continue
            text = f"Still on for today: {habit.title}"
            if dry:
                self.stdout.write(f"[DRY RUN] would remind @{habit.user.username}: {text}")
            else:
                Notification.objects.create(user=habit.user, kind="habit_reminder", text=text, item_id=item)
            sent += 1

        self.stdout.write(self.style.SUCCESS(f"Reminded {sent}, skipped {skipped}"))
