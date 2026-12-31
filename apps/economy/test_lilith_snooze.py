"""Lilith wave 14: snooze a reminder that has gone off. See lilith_remind.py's docstring for the rules these hold."""
import inspect
from datetime import datetime, timezone as dt_tz

from django.test import TestCase
from django.urls import reverse

from . import lilith_remind as R
from .models import LilithTask, Notification
from .test_lilith_remind import TASK, api, member, mk, utc

SNOOZE = "economy-lilith-snooze"


class Base(TestCase):
    def setUp(self):
        self.u = member("s", tz="America/New_York")
        self.c = api(self.u)
        # a task due Dec 20 at 09:00 New York (14:00 UTC), reminded on the day
        self.t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")

    def fire(self):
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 1)
        self.t.refresh_from_db()

    def post(self, key, tid=None):
        return self.c.post(reverse(SNOOZE, args=[tid or self.t.pk]), {"for": key}, format="json")


class WhatCanBeSnoozed(Base):
    def test_a_reminder_that_has_not_gone_off_cannot_be_snoozed(self):
        r = self.post("hour")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], R.NOT_YET)
        self.t.refresh_from_db()
        self.assertIsNone(self.t.snoozed_until)

    def test_after_it_fires_it_can(self):
        self.fire()
        r = self.post("hour")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["snoozed_until"])
        self.t.refresh_from_db()
        self.assertIsNotNone(self.t.snoozed_until)

    def test_junk_and_unknown_lengths_are_refused_with_a_sentence(self):
        self.fire()
        for bad in ("soon", "15", "next week", None):
            r = self.c.post(reverse(SNOOZE, args=[self.t.pk]), {"for": bad} if bad is not None else {"for": "x"}, format="json")
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn("hour", r.data["detail"])

    def test_a_task_with_no_reminder_a_done_one_and_a_trashed_one_cannot(self):
        plain = mk(self.u, title="plain")
        self.assertEqual(self.post("hour", plain.pk).status_code, 400)
        self.fire()
        LilithTask.objects.filter(pk=self.t.pk).update(bucket="trash")
        self.assertEqual(self.post("hour").status_code, 400)
        LilithTask.objects.filter(pk=self.t.pk).update(bucket="upcoming", done_at=utc(2026, 12, 20, 15))
        self.assertEqual(self.post("hour").status_code, 400)

    def test_somebody_elses_task_is_a_404(self):
        other = member("o")
        theirs = mk(other, remind="start", start=utc(2026, 12, 20, 0).date(), remind_hour=9)
        self.assertEqual(self.post("hour", theirs.pk).status_code, 404)


class WhenItEnds(Base):
    def test_hour_and_three_hours_are_exact(self):
        self.fire()
        now = utc(2026, 12, 20, 14)
        _, until = R.snooze(self.u, self.t, "hour", now)
        self.assertEqual(until, utc(2026, 12, 20, 15))
        _, until = R.snooze(self.u, self.t, "hours3", now)
        self.assertEqual(until, utc(2026, 12, 20, 17))

    def test_tomorrow_is_the_next_local_day_at_the_tasks_own_hour_in_the_members_zone(self):
        self.fire()
        _, until = R.snooze(self.u, self.t, "tomorrow", utc(2026, 12, 20, 22))     # 17:00 in New York on the 20th
        self.assertEqual(until, utc(2026, 12, 21, 14))                              # 09:00 New York on the 21st
        LilithTask.objects.filter(pk=self.t.pk).update(remind_hour=7)
        self.t.refresh_from_db()
        _, until = R.snooze(self.u, self.t, "tomorrow", utc(2026, 12, 20, 22))
        self.assertEqual(until, utc(2026, 12, 21, 12))

    def test_tomorrow_across_a_clock_change_keeps_the_local_hour(self):
        # New York leaves daylight time on 1 Nov 2026: 09:00 on the 2nd is 14:00 UTC, on the 1st it was 13:00 UTC.
        u = member("dst", tz="America/New_York")
        t = mk(u, start=utc(2026, 11, 1, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        LilithTask.objects.filter(pk=t.pk).update(reminded_for=t.start)
        t.refresh_from_db()
        _, until = R.snooze(u, t, "tomorrow", utc(2026, 11, 1, 20))
        self.assertEqual(until, utc(2026, 11, 2, 14))


class TheSweep(Base):
    def test_it_tells_once_when_the_snooze_runs_out_and_not_before(self):
        self.fire()
        R.snooze(self.u, self.t, "hour", utc(2026, 12, 20, 14))
        before = Notification.objects.filter(user=self.u).count()
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 0)             # nothing due yet; the day's own reminder was already told
        self.assertEqual(R.sweep(utc(2026, 12, 20, 15)), 1)
        self.assertEqual(R.sweep(utc(2026, 12, 20, 15)), 0, "a second run finds it claimed")
        n = Notification.objects.filter(user=self.u).latest("id")
        self.assertEqual(Notification.objects.filter(user=self.u).count(), before + 1)
        self.assertEqual((n.kind, n.item_id), ("task_reminder", f"lilith:{self.t.pk}"))
        self.assertTrue(n.text.startswith("Snoozed reminder:"))
        self.t.refresh_from_db()
        self.assertIsNone(self.t.snoozed_until)

    def test_it_may_come_after_the_day_the_reminder_named(self):
        self.fire()
        R.snooze(self.u, self.t, "tomorrow", utc(2026, 12, 20, 22))
        self.assertEqual(R.sweep(utc(2026, 12, 21, 14)), 1)

    def test_it_can_be_snoozed_again_once_it_has_come_back(self):
        self.fire()
        R.snooze(self.u, self.t, "hour", utc(2026, 12, 20, 14))
        R.sweep(utc(2026, 12, 20, 15))
        self.t.refresh_from_db()
        why, until = R.snooze(self.u, self.t, "hour", utc(2026, 12, 20, 15))
        self.assertIsNone(why)
        self.assertEqual(until, utc(2026, 12, 20, 16))

    def test_a_task_finished_or_trashed_or_with_its_reminder_off_is_not_told(self):
        for change in ({"done_at": utc(2026, 12, 20, 14)}, {"bucket": "trash"}, {"remind": ""}):
            LilithTask.objects.all().delete()
            t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
            LilithTask.objects.filter(pk=t.pk).update(reminded_for=t.start, snoozed_until=utc(2026, 12, 20, 15), **change)
            self.assertEqual(R.sweep(utc(2026, 12, 20, 16)), 0, change)

    def test_one_outstanding_snooze_the_latest_wins(self):
        self.fire()
        R.snooze(self.u, self.t, "hours3", utc(2026, 12, 20, 14))
        R.snooze(self.u, self.t, "hour", utc(2026, 12, 20, 14))
        self.t.refresh_from_db()
        self.assertEqual(self.t.snoozed_until, utc(2026, 12, 20, 15))

    def test_off_cancels_and_is_always_allowed(self):
        self.fire()
        self.post("hour")
        r = self.post("off")
        self.assertEqual((r.status_code, r.data["snoozed_until"]), (200, None))
        self.assertEqual(R.sweep(utc(2026, 12, 20, 18)), 0)
        self.assertEqual(self.post("off").status_code, 200)             # nothing to cancel is not an error


class ChangingTheReminderClearsIt(Base):
    def test_a_new_hour_or_mode_or_turning_it_off_clears_the_snooze(self):
        for body in ({"remind_hour": 11}, {"remind": "due", "due": "2026-12-22T12:00:00Z"}, {"remind": ""}):
            LilithTask.objects.all().delete()
            t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
            LilithTask.objects.filter(pk=t.pk).update(reminded_for=t.start, snoozed_until=utc(2026, 12, 20, 15))
            r = self.c.patch(reverse(TASK, args=[t.pk]), body, format="json")
            self.assertEqual(r.status_code, 200, (body, r.data))
            t.refresh_from_db()
            self.assertIsNone(t.snoozed_until, body)

    def test_a_save_that_leaves_the_reminder_alone_keeps_it(self):
        self.fire()
        self.post("hour")
        self.c.patch(reverse(TASK, args=[self.t.pk]), {"title": "renamed"}, format="json")
        self.t.refresh_from_db()
        self.assertIsNotNone(self.t.snoozed_until)


class Served(Base):
    def board(self):
        return self.c.get(reverse("economy-lilith")).data

    def row(self):
        d = self.board()
        for tasks in d["buckets"].values() if isinstance(d.get("buckets"), dict) else []:
            for t in tasks:
                if t["id"] == self.t.pk:
                    return t
        for v in d.values():
            if isinstance(v, list):
                for t in v:
                    if isinstance(t, dict) and t.get("id") == self.t.pk:
                        return t
        self.fail("task not on the board")

    def test_the_row_and_the_board_say_what_can_be_done_before_it_is_pressed(self):
        w = self.board()["when"]
        self.assertEqual([s["key"] for s in w["snoozes"]], ["hour", "hours3", "tomorrow"])
        self.assertIn("pays nothing", w["snooze_note"])
        self.assertFalse(self.row()["can_snooze"])
        self.fire()
        self.assertTrue(self.row()["can_snooze"])
        self.post("hours3")
        r = self.row()
        self.assertTrue(r["snoozed_until"] and r["can_snooze"])


class FreeAndQuiet(TestCase):
    def test_it_spends_and_earns_nothing(self):
        src = inspect.getsource(R)
        for name in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bill("):
            self.assertNotIn(name, src)
