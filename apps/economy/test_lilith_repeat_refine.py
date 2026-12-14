"""Lilith wave 4: a repeat can end, and can be counted from the day it was ticked. Neither makes a second copy or pays."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_when as W
from .models import LilithTask

User = get_user_model()
TASKS, TASK, DONE = "economy-lilith-tasks", "economy-lilith-task", "economy-lilith-task-complete"


def day(n):
    return W.today() + timedelta(days=n)


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("r4", "r4@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def mk(self, **kw):
        kw.setdefault("title", "Water the plants")
        kw.setdefault("repeat", "weekly")
        return LilithTask.objects.create(user=self.u, **kw)

    def tick(self, t):
        return self.c.post(reverse(DONE, args=[t.pk]), {}, format="json")


class AfterCompletionTests(Base):
    def test_the_next_one_counts_from_the_tick_not_the_schedule(self):
        t = self.mk(start=day(-10), bucket="today", repeat_after=True)
        r = self.tick(t)
        self.assertEqual(r.data["next"]["start"], day(7).isoformat())

    def test_on_schedule_still_lands_on_its_own_weekday(self):
        t = self.mk(start=day(-10), bucket="today")
        r = self.tick(t)
        nxt = W.parse_date(r.data["next"]["start"])
        self.assertEqual(nxt.weekday(), day(-10).weekday())
        self.assertGreater(nxt, W.today())

    def test_the_copy_carries_both_settings_and_still_pays_no_coin(self):
        t = self.mk(start=day(0), bucket="today", repeat_after=True, repeat_until=day(60))
        self.tick(t)
        copy = LilithTask.objects.get(from_repeat=True)
        self.assertTrue(copy.repeat_after)
        self.assertEqual(copy.repeat_until, day(60))
        self.assertEqual(LilithTask.objects.filter(user=self.u).count(), 2)


class EndDateTests(Base):
    def test_ticking_the_last_one_makes_none_and_says_so(self):
        t = self.mk(start=day(0), bucket="today", repeat_until=day(3))
        r = self.tick(t)
        self.assertNotIn("next", r.data)
        self.assertIn("That was the last one", r.data["repeat_ended"])
        self.assertEqual(LilithTask.objects.filter(user=self.u).count(), 1)

    def test_a_next_one_on_the_end_day_is_still_made(self):
        t = self.mk(start=day(0), bucket="today", repeat_until=day(7))
        r = self.tick(t)
        self.assertEqual(r.data["next"]["start"], day(7).isoformat())
        self.assertNotIn("repeat_ended", r.data)

    def test_the_row_says_before_the_tick_that_this_is_the_last(self):
        t = self.mk(start=day(0), bucket="today", repeat_until=day(3))
        out = self.c.patch(reverse(TASK, args=[t.pk]), {"title": "x"}, format="json").data
        self.assertTrue(out["repeat_last"])
        self.assertEqual(out["repeat_until"], day(3).isoformat())

    def test_a_failing_copy_is_not_reported_as_the_end(self):
        t = self.mk(start=day(0), bucket="today", repeat_until=day(60))
        with mock.patch.object(W, "spawn_next", side_effect=RuntimeError("boom")):
            r = self.tick(t)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("repeat_ended", r.data)


class ApiTests(Base):
    def test_set_and_serve(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "repeat": "daily", "repeat_after": True,
                                         "repeat_until": day(30).isoformat()}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data["repeat_after"])
        self.assertEqual(r.data["repeat_until"], day(30).isoformat())

    def test_they_need_a_repeat(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "repeat_until": day(30).isoformat()}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(LilithTask.objects.exists())

    def test_a_passed_or_junk_end_is_refused(self):
        t = self.mk()
        for bad in (day(-1).isoformat(), "soon"):
            r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat_until": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat_after": "maybe"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_blank_clears_the_end(self):
        t = self.mk(repeat_until=day(30))
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat_until": ""}, format="json")
        self.assertIsNone(r.data["repeat_until"])

    def test_turning_the_repeat_off_resets_both(self):
        t = self.mk(repeat_after=True, repeat_until=day(30))
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": ""}, format="json")
        self.assertEqual((r.data["repeat_after"], r.data["repeat_until"]), (False, None))

    def test_an_unrelated_save_keeps_them(self):
        t = self.mk(repeat_after=True, repeat_until=day(30))
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": "weekly", "title": "y"}, format="json")
        self.assertEqual((r.data["repeat_after"], r.data["repeat_until"]), (True, day(30).isoformat()))
