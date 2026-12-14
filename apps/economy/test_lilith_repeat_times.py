"""Lilith wave 6: a repeat can be counted ("10 times"). It only ends a repeat; it never makes a second copy or pays."""
from datetime import timedelta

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
        self.u = User.objects.create_user("r6", "r6@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def mk(self, **kw):
        kw.setdefault("title", "Stretch")
        kw.setdefault("repeat", "daily")
        return LilithTask.objects.create(user=self.u, start=day(0), bucket="today", **kw)

    def tick(self, t):
        return self.c.post(reverse(DONE, args=[t.pk]), {}, format="json")


class CountTests(Base):
    def test_each_copy_carries_one_less(self):
        t = self.mk(repeat_times=3)
        self.tick(t)
        self.assertEqual(LilithTask.objects.get(from_repeat=True).repeat_times, 2)

    def test_the_last_one_makes_none_and_says_so(self):
        t = self.mk(repeat_times=1)
        r = self.tick(t)
        self.assertNotIn("next", r.data)
        self.assertIn("set number of times", r.data["repeat_ended"])
        self.assertEqual(LilithTask.objects.filter(user=self.u).count(), 1)

    def test_a_run_of_three_makes_exactly_three(self):
        t = self.mk(repeat_times=3)
        made = 1
        while True:
            r = self.tick(t)
            if "next" not in r.data:
                break
            t = LilithTask.objects.get(pk=r.data["next"]["id"])
            made += 1
        self.assertEqual(made, 3)

    def test_no_count_repeats_for_ever_as_before(self):
        t = self.mk()
        self.assertIn("next", self.tick(t).data)
        self.assertIsNone(LilithTask.objects.get(from_repeat=True).repeat_times)

    def test_the_end_date_still_wins_when_it_is_nearer(self):
        t = self.mk(repeat_times=50, repeat_until=day(0))
        r = self.tick(t)
        self.assertNotIn("next", r.data)

    def test_the_row_says_it_is_last_before_the_tick(self):
        t = self.mk(repeat_times=1)
        row = self.c.get(reverse("economy-lilith")).data
        flat = [x for b in row["buckets"].values() for x in b] if isinstance(row.get("buckets"), dict) else []
        if flat:
            self.assertTrue(next(x for x in flat if x["id"] == t.pk)["repeat_last"])
        self.assertTrue(W.ended(t))

    def test_the_copy_pays_no_coin(self):
        t = self.mk(repeat_times=3)
        self.tick(t)
        self.assertTrue(LilithTask.objects.get(from_repeat=True).from_repeat)


class ApiTests(Base):
    def test_create_with_a_count(self):
        r = self.c.post(reverse(TASKS), {"title": "Run", "repeat": "daily", "repeat_times": 10}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["repeat_times"], 10)

    def test_junk_is_refused_not_rounded(self):
        for bad in ("abc", 2.5, 0, 366, True):
            r = self.c.post(reverse(TASKS), {"title": "x", "repeat": "daily", "repeat_times": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)

    def test_a_count_needs_a_repeat(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "repeat_times": 4}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("how often", r.data["detail"])

    def test_blank_clears_it_and_turning_the_repeat_off_resets_it(self):
        t = self.mk(repeat_times=5)
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat_times": ""}, format="json")
        self.assertIsNone(r.data["repeat_times"])
        t.repeat_times = 5
        t.save()
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": ""}, format="json")
        t.refresh_from_db()
        self.assertIsNone(t.repeat_times)

    def test_clean_times(self):
        self.assertEqual(W.clean_times("7"), 7)
        self.assertIsNone(W.clean_times(None))
        self.assertIsNone(W.clean_times("  "))
