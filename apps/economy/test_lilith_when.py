"""Lilith: a When date and tasks that repeat. Neither may be a faucet, and neither may move what the member put somewhere."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_when as W
from .models import LilithCheckItem, LilithPayout, LilithTag, LilithTask, Membership

User = get_user_model()


def member(name, tier=None):
    u = User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")
    if tier:
        m, _ = Membership.objects.get_or_create(user=u)
        m.tier = tier
        m.save()
    return u


def api(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def day(n):
    return (W.today() + timedelta(days=n)).isoformat()


TASKS, TASK = "economy-lilith-tasks", "economy-lilith-task"


class ScheduleTests(TestCase):
    def test_each_step(self):
        self.assertEqual(W.step(date(2026, 12, 14), "daily"), date(2026, 12, 15))
        self.assertEqual(W.step(date(2026, 12, 14), "weekly"), date(2026, 12, 21))
        # Friday -> Monday, never a weekend
        self.assertEqual(W.step(date(2026, 12, 11), "weekdays"), date(2026, 12, 14))
        self.assertEqual(W.step(date(2026, 12, 12), "weekdays"), date(2026, 12, 14))
        self.assertEqual(W.step(date(2026, 12, 31), "monthly"), date(2027, 1, 31))

    def test_a_short_month_lands_on_its_last_day(self):
        self.assertEqual(W.step(date(2027, 1, 31), "monthly"), date(2027, 2, 28))
        self.assertEqual(W.step(date(2028, 1, 31), "monthly"), date(2028, 2, 29))

    def test_late_never_lands_in_the_past_and_stays_on_its_own_weekday(self):
        anchor, now = date(2026, 12, 1), date(2026, 12, 14)        # a Tuesday, done on a Monday two weeks on
        n = W.next_after(anchor, "weekly", now)
        self.assertEqual(n, date(2026, 12, 15))
        self.assertEqual(n.weekday(), anchor.weekday())

    def test_an_anchor_in_the_future_steps_from_the_anchor(self):
        self.assertEqual(W.next_after(date(2026, 12, 20), "daily", date(2026, 12, 14)), date(2026, 12, 21))

    def test_junk_is_refused_and_blank_is_none(self):
        for bad in ("soon", "2026-13-40", "1999-01-01"):
            with self.assertRaises(ValueError):
                W.clean_start(bad)
        self.assertIsNone(W.clean_start(""))
        self.assertIsNone(W.clean_start(None))
        with self.assertRaises(ValueError):
            W.clean_repeat("hourly")
        self.assertEqual(W.clean_repeat("never"), "")


class WhenTests(TestCase):
    def setUp(self):
        self.u = member("wh")
        self.c = api(self.u)

    def board(self):
        return self.c.get(reverse("economy-lilith")).data

    def test_a_future_start_parks_a_task_in_upcoming_and_says_it_is_waiting(self):
        r = self.c.post(reverse(TASKS), {"title": "later", "start": day(5)}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["bucket"], "upcoming")
        self.assertTrue(r.data["waiting"])
        self.assertEqual(r.data["start"], day(5))

    def test_a_start_of_today_goes_straight_to_today(self):
        r = self.c.post(reverse(TASKS), {"title": "now", "start": day(0)}, format="json")
        self.assertEqual(r.data["bucket"], "today")
        self.assertFalse(r.data["waiting"])

    def test_no_date_is_never_given_one(self):
        r = self.c.post(reverse(TASKS), {"title": "plain"}, format="json")
        self.assertIsNone(r.data["start"])
        self.assertEqual(r.data["bucket"], "inbox")

    def test_the_board_moves_a_parked_task_to_today_on_its_day(self):
        t = LilithTask.objects.create(user=self.u, title="due now", bucket="upcoming", start=W.today())
        later = LilithTask.objects.create(user=self.u, title="not yet", bucket="upcoming",
                                          start=W.today() + timedelta(days=3))
        b = self.board()
        t.refresh_from_db(), later.refresh_from_db()
        self.assertEqual((t.bucket, later.bucket), ("today", "upcoming"))
        self.assertIn(t.pk, [x["id"] for x in b["buckets"]["today"]])

    def test_only_upcoming_is_moved_so_a_member_who_put_it_elsewhere_keeps_it_there(self):
        t = LilithTask.objects.create(user=self.u, title="mine", bucket="someday", start=W.today() - timedelta(days=2))
        self.board()
        t.refresh_from_db()
        self.assertEqual(t.bucket, "someday")

    def test_a_task_the_member_moved_back_to_upcoming_is_not_dragged_back_every_read(self):
        t = LilithTask.objects.create(user=self.u, title="mine", bucket="today", start=W.today())
        r = self.c.post(reverse("economy-lilith-move"), {"kind": "task", "id": t.pk, "to": "upcoming"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("start_cleared", r.data)
        self.board()
        t.refresh_from_db()
        self.assertEqual(t.bucket, "upcoming")
        self.assertIsNone(t.start)

    def test_patch_sets_clears_and_refuses_junk(self):
        t = LilithTask.objects.create(user=self.u, title="x")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"start": day(4)}, format="json")
        self.assertEqual((r.data["start"], r.data["bucket"]), (day(4), "upcoming"))
        self.assertEqual(self.c.patch(reverse(TASK, args=[t.pk]), {"start": "later"}, format="json").status_code, 400)
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"start": ""}, format="json")
        self.assertIsNone(r.data["start"])
        self.assertEqual(r.data["bucket"], "upcoming")           # clearing a date does not move it

    def test_an_explicit_bucket_with_a_future_start_is_the_members_choice(self):
        t = LilithTask.objects.create(user=self.u, title="x")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"start": day(4), "bucket": "someday"}, format="json")
        self.assertEqual(r.data["bucket"], "someday")

    def test_trash_and_logbook_are_never_released_or_waiting(self):
        t = LilithTask.objects.create(user=self.u, title="x", bucket="trash", start=W.today() + timedelta(days=2))
        self.assertFalse(W.waiting(t))
        self.assertIsNone(W.placement(t))
        self.board()
        t.refresh_from_db()
        self.assertEqual(t.bucket, "trash")

    def test_a_start_date_pays_nothing(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "start": day(1)}, format="json")
        self.assertEqual(r.data["pays"]["spinaz"], 1)            # the same as any typed task, no bonus or discount
        self.assertEqual(LilithPayout.objects.count(), 0)


class RepeatTests(TestCase):
    def setUp(self):
        self.u = member("rp")
        self.c = api(self.u)

    def make(self, **kw):
        r = self.c.post(reverse(TASKS), {"title": "water plants", "repeat": "weekly", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return LilithTask.objects.get(pk=r.data["id"])

    def tick(self, t):
        return self.c.post(reverse("economy-lilith-task-complete", args=[t.pk]), {}, format="json")

    def test_ticking_makes_the_next_one_in_upcoming_on_its_day(self):
        t = self.make()
        r = self.tick(t)
        self.assertEqual(r.status_code, 200)
        nxt = LilithTask.objects.exclude(pk=t.pk).get()
        self.assertEqual((nxt.bucket, nxt.start, nxt.repeat, nxt.from_repeat),
                         ("upcoming", W.today() + timedelta(days=7), "weekly", True))
        self.assertEqual(r.data["next"]["id"], nxt.pk)

    def test_it_follows_the_tasks_own_schedule_and_shifts_the_deadline_with_it(self):
        t = self.make(start=day(-3), due=day(0))                  # started 3 days ago, due today, done late
        self.tick(t)
        nxt = LilithTask.objects.exclude(pk=t.pk).get()
        self.assertEqual(nxt.start, W.today() + timedelta(days=4))
        self.assertEqual(nxt.due.date(), nxt.start + timedelta(days=3))

    def test_one_copy_only_however_often_it_is_pressed(self):
        t = self.make()
        self.tick(t), self.tick(t)
        self.assertEqual(LilithTask.objects.count(), 2)

    def test_the_copy_keeps_its_checklist_undone_and_its_tags(self):
        t = self.make()
        LilithCheckItem.objects.create(user=self.u, task=t, text="fern", done=True)
        LilithTag.objects.create(user=self.u, task=t, to_app_key="bodiez", to_target="x")
        self.tick(t)
        nxt = LilithTask.objects.exclude(pk=t.pk).get()
        self.assertEqual([(c.text, c.done) for c in nxt.checks.all()], [("fern", False)])
        self.assertEqual(nxt.tags.count(), 1)

    def test_the_first_one_pays_its_coin_and_the_copies_never_do(self):
        t = self.make()
        first = self.tick(t).data
        self.assertEqual(first["spinaz"], 1)
        nxt = LilithTask.objects.exclude(pk=t.pk).get()
        self.assertEqual(self.c.get(reverse("economy-lilith")).data["buckets"]["upcoming"][0]["pays"]["spinaz"], 0)
        r = self.tick(nxt).data
        self.assertEqual(r["spinaz"], 0)
        self.assertGreater(r["xp"], 0)                           # effort still counts
        self.assertEqual(LilithPayout.objects.filter(kind=LilithPayout.KIND_SELF).count(), 1)
        self.assertEqual(LilithTask.objects.filter(done_at__isnull=True).count(), 1)   # and it carries on

    def test_turning_it_off_stops_the_copies(self):
        t = self.make()
        self.assertEqual(self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": ""}, format="json").data["repeat"], "")
        self.tick(t)
        self.assertEqual(LilithTask.objects.count(), 1)

    def test_a_task_that_points_at_an_action_does_not_repeat(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "app_key": "singz", "repeat": "daily"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(LilithTask.objects.count(), 0)
        t = LilithTask.objects.create(user=self.u, title="y", source="platform", app_key="singz")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": "daily"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], W.ONLY_OWN)

    def test_junk_cadence_is_refused(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "repeat": "hourly"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_the_ceiling_refuses_only_a_new_repeat_and_says_so(self):
        for i in range(3):
            self.make(title=f"r{i}")
        r = self.c.post(reverse(TASKS), {"title": "fourth", "repeat": "daily"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertTrue(r.data["at_limit"])
        self.assertEqual(LilithTask.objects.count(), 3)
        # an ordinary task is still fine, and one already repeating can change cadence
        self.assertEqual(self.c.post(reverse(TASKS), {"title": "plain"}, format="json").status_code, 201)
        t = LilithTask.objects.filter(repeat="weekly").first()
        self.assertEqual(self.c.patch(reverse(TASK, args=[t.pk]), {"repeat": "daily"}, format="json").status_code, 200)

    def test_a_member_over_the_number_keeps_every_repeat(self):
        for i in range(5):
            LilithTask.objects.create(user=self.u, title=f"r{i}", repeat="daily")
        b = self.c.get(reverse("economy-lilith")).data
        self.assertEqual(b["when"]["repeating"], 5)
        self.assertEqual(LilithTask.objects.exclude(repeat="").count(), 5)
        t = LilithTask.objects.first()
        self.assertEqual(self.tick(t).status_code, 200)
        self.assertEqual(LilithTask.objects.exclude(repeat="").filter(done_at__isnull=True).count(), 5)

    def test_trashed_and_finished_repeats_do_not_count(self):
        t = self.make()
        self.assertEqual(W.repeating_count(self.u), 1)
        LilithTask.objects.filter(pk=t.pk).update(bucket="trash")
        self.assertEqual(W.repeating_count(self.u), 0)

    def test_the_ladder_is_corey_rung(self):
        f, p, s = (W.limit_for(x) for x in ("free", "premium", "statz"))
        self.assertEqual((f, p, s), (3, 6, 12))
        self.assertIsNone(W.limit_for("debug"))                  # the owner is unlimited, like routines
        from . import lilith_taskz as L
        self.assertEqual(L.tier_limits("premium")["repeating_tasks"], 6)

    def test_the_board_states_the_rule_and_the_count_before_anything_is_pressed(self):
        b = self.c.get(reverse("economy-lilith")).data
        self.assertEqual(b["when"]["repeat_limit"], 3)
        self.assertEqual([r["key"] for r in b["when"]["repeats"]], ["daily", "weekdays", "weekly", "monthly"])
        self.assertIn("no 🍥", b["when"]["repeat_note"])

    def test_a_failed_copy_never_undoes_the_tick(self):
        from unittest import mock
        t = self.make()
        with mock.patch.object(W, "spawn_next", side_effect=RuntimeError("boom")):
            r = self.tick(t)
        self.assertEqual(r.status_code, 200)
        t.refresh_from_db()
        self.assertIsNotNone(t.done_at)
