"""Habit reminders on each habit's own days and times, and their own push allowance."""
from datetime import datetime, timedelta, timezone as dt_tz
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from .habits import MAX_TIMES, clean_times, clean_weekdays
from .models import Habit, Notification, PushLog, UserPreferences
from .push import DAILY_CAP, HABIT_DAILY_CAP, should_send

User = get_user_model()


class CleanTests(TestCase):
    def test_weekdays_are_unique_sorted_and_bounded(self):
        self.assertEqual(clean_weekdays([4, 0, 2, 0]), [0, 2, 4])
        self.assertEqual(clean_weekdays([]), [])
        self.assertIsNone(clean_weekdays([7]))
        self.assertIsNone(clean_weekdays([True]))
        self.assertIsNone(clean_weekdays("mon"))

    def test_times_need_hours_and_a_bounded_count(self):
        self.assertEqual(clean_times([23, 7, 15]), [7, 15, 23])
        self.assertIsNone(clean_times([]))
        self.assertIsNone(clean_times([24]))
        self.assertIsNone(clean_times([1.5]))
        self.assertIsNone(clean_times(list(range(MAX_TIMES + 1))))


class ApiTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("sched", "s@e.com", "pw-Long-enough-1")
        self.other = User.objects.create_user("nosy", "n@e.com", "pw-Long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def test_create_takes_days_and_times(self):
        r = self.c.post("/api/economy/habits/", {
            "title": "Warm up", "weekdays": [0, 2, 4], "reminder_times": [23, 7, 15],
        }, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["reminder_times"], [7, 15, 23])
        self.assertEqual(r.data["weekdays"], [0, 2, 4])

    def test_create_without_schedule_keeps_the_6pm_default(self):
        r = self.c.post("/api/economy/habits/", {"title": "Old way"}, format="json")
        self.assertEqual(r.data["reminder_times"], [18])
        self.assertEqual(r.data["weekdays"], [])

    def test_malformed_schedule_is_refused_and_nothing_is_created(self):
        r = self.c.post("/api/economy/habits/", {"title": "x", "reminder_times": [25]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Habit.objects.filter(user=self.me).exists())

    def test_patch_changes_only_the_schedule_and_only_your_own(self):
        h = Habit.objects.create(user=self.me, title="t")
        r = self.c.patch(f"/api/economy/habits/{h.id}/schedule/", {"reminder_times": [9]}, format="json")
        self.assertEqual(r.status_code, 200)
        h.refresh_from_db()
        self.assertEqual(h.reminder_times, [9])
        theirs = Habit.objects.create(user=self.other, title="not mine")
        r = self.c.patch(f"/api/economy/habits/{theirs.id}/schedule/", {"reminder_times": [9]}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_list_shows_only_my_habits_with_their_schedule(self):
        Habit.objects.create(user=self.me, title="mine", reminder_times=[7, 15], weekdays=[0])
        Habit.objects.create(user=self.other, title="theirs")
        rows = self.c.get("/api/economy/habits/list/").data["habits"]
        self.assertEqual([h["title"] for h in rows], ["mine"])
        self.assertEqual(rows[0]["reminder_times"], [7, 15])


def _at(local_hour, weekday_monday_0, tz="America/New_York"):
    """A UTC instant that is `local_hour` on the given weekday in `tz`."""
    # 2026-12-07 is a Monday.
    from zoneinfo import ZoneInfo
    day = 7 + weekday_monday_0
    local = datetime(2026, 12, day, local_hour, 0, tzinfo=ZoneInfo(tz))
    return local.astimezone(dt_tz.utc)


class ReminderCommandTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("remind", "r@e.com", "pw-Long-enough-1")
        UserPreferences.objects.create(user=self.u, notifications_enabled=True)
        self.h = Habit.objects.create(user=self.u, title="Vocal warmup", reminder_times=[7, 15, 23], weekdays=[0, 2, 4])

    def run_at(self, when):
        out = StringIO()
        with patch("apps.economy.management.commands.check_habits_and_notify.timezone.now", return_value=when):
            call_command("check_habits_and_notify", stdout=out)
        return Notification.objects.filter(user=self.u, kind="habit_reminder").count()

    def test_sends_at_each_chosen_hour_on_a_chosen_day(self):
        self.assertEqual(self.run_at(_at(7, 0)), 1)      # Monday 7am
        self.assertEqual(self.run_at(_at(15, 2)), 2)     # Wednesday 3pm
        self.assertEqual(self.run_at(_at(23, 4)), 3)     # Friday 11pm

    def test_skips_a_wrong_hour_or_a_wrong_day(self):
        self.assertEqual(self.run_at(_at(9, 0)), 0)      # right day, not a chosen hour
        self.assertEqual(self.run_at(_at(7, 1)), 0)      # Tuesday is not chosen

    def test_one_reminder_per_slot_even_if_the_cron_fires_twice(self):
        self.run_at(_at(7, 0))
        self.assertEqual(self.run_at(_at(7, 0) + timedelta(minutes=5)), 1)

    def test_done_today_means_no_more_reminders_today(self):
        self.h.last_completed = _at(8, 0)  # done at 8am Monday, before the 3pm slot
        self.h.save()
        self.assertEqual(self.run_at(_at(15, 0)), 0)

    def test_empty_weekdays_means_every_day(self):
        self.h.weekdays = []
        self.h.save()
        self.assertEqual(self.run_at(_at(7, 5)), 1)  # Saturday

    def test_habit_reminders_have_their_own_allowance(self):
        now = _at(12, 0)
        for _ in range(DAILY_CAP):
            PushLog.objects.create(user=self.u, kind="rate")
        # Everything-else cap is full, but a habit reminder still gets through.
        self.assertIsNone(should_send(self.u, "habit_reminder", now))
        self.assertEqual(should_send(self.u, "rate", now), "daily cap")
        for _ in range(HABIT_DAILY_CAP):
            PushLog.objects.create(user=self.u, kind="habit_reminder")
        self.assertEqual(should_send(self.u, "habit_reminder", now), "daily cap")

    def test_a_full_day_of_habit_pushes_does_not_count_against_other_kinds(self):
        now = _at(12, 0)
        for _ in range(HABIT_DAILY_CAP):
            PushLog.objects.create(user=self.u, kind="habit_reminder")
        self.assertIsNone(should_send(self.u, "message", now))
