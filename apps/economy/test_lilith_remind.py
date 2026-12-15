"""Lilith task reminders: they only tell, once per day they name, in the member's own time, and never late."""
from datetime import datetime, time, timedelta, timezone as dt_tz
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_remind as R
from . import lilith_when as W
from . import push
from .models import LilithPayout, LilithTask, Membership, Notification, UserPreferences, wallet_for

User = get_user_model()
TASKS, TASK = "economy-lilith-tasks", "economy-lilith-task"


def member(name, tier=None, tz=None):
    u = User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")
    if tier:
        m, _ = Membership.objects.get_or_create(user=u)
        m.tier = tier
        m.save()
    if tz:
        p, _ = UserPreferences.objects.get_or_create(user=u)
        p.push_tz = tz
        p.save()
    return u


def api(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def noon(d):
    return datetime.combine(d, time(12, 0), tzinfo=dt_tz.utc)


def utc(y, m, d, h):
    return datetime(y, m, d, h, 0, tzinfo=dt_tz.utc)


def mk(u, **kw):
    kw.setdefault("title", "Call the venue")
    return LilithTask.objects.create(user=u, **kw)


class CleanTests(TestCase):
    def test_modes_and_blank(self):
        self.assertEqual(R.clean_remind(""), "")
        self.assertEqual(R.clean_remind(None), "")
        self.assertEqual(R.clean_remind("DUE"), "due")
        with self.assertRaises(ValueError):
            R.clean_remind("soon")

    def test_hour_is_zero_to_twenty_three(self):
        self.assertEqual(R.clean_hour(0), 0)
        self.assertEqual(R.clean_hour("23"), 23)
        for bad in (-1, 24, "9am", None, 9.5):
            with self.assertRaises(ValueError):
                R.clean_hour(bad)


class WhenItFiresTests(TestCase):
    def setUp(self):
        self.u = member("a", tz="America/New_York")

    def test_fires_on_its_day_from_its_hour_in_the_members_time(self):
        t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        # 13:00 UTC is 08:00 in New York in December: not yet.
        self.assertEqual(R.sweep(utc(2026, 12, 20, 13)), 0)
        # 14:00 UTC is 09:00 there.
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 1)
        n = Notification.objects.get(user=self.u, kind="task_reminder")
        self.assertEqual(n.item_id, f"lilith:{t.pk}")
        self.assertIn("starts today", n.text)

    def test_once_per_day_it_names(self):
        mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 1)
        self.assertEqual(R.sweep(utc(2026, 12, 20, 15)), 0)
        self.assertEqual(Notification.objects.filter(kind="task_reminder").count(), 1)

    def test_a_missed_hour_is_caught_up_the_same_day(self):
        mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        self.assertEqual(R.sweep(utc(2026, 12, 21, 1)), 1)   # 20:00 on the 20th in New York

    def test_never_on_a_later_day(self):
        mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        self.assertEqual(R.sweep(utc(2026, 12, 21, 14)), 0)  # the 21st at 09:00 local: the day is over

    def test_due_and_before(self):
        mk(self.u, title="Due", due=noon(utc(2026, 12, 22, 0).date()), remind="due", remind_hour=9)
        mk(self.u, title="Soon", due=noon(utc(2026, 12, 22, 0).date()), remind="before", remind_hour=9)
        self.assertEqual(R.sweep(utc(2026, 12, 21, 14)), 1)
        self.assertEqual(Notification.objects.get().text, "Soon is due tomorrow.")
        self.assertEqual(R.sweep(utc(2026, 12, 22, 14)), 1)
        self.assertEqual(Notification.objects.filter(text="Due is due today.").count(), 1)

    def test_two_runs_at_once_send_one(self):
        t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=0, bucket="upcoming")
        LilithTask.objects.filter(pk=t.pk).update(reminded_for=utc(2026, 12, 20, 0).date())
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 0)

    def test_finished_and_trashed_tasks_are_not_reminded(self):
        d = utc(2026, 12, 20, 0).date()
        mk(self.u, start=d, remind="start", remind_hour=0, done_at=utc(2026, 12, 19, 1))
        mk(self.u, start=d, remind="start", remind_hour=0, bucket="trash")
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 0)

    def test_without_its_date_it_rests(self):
        mk(self.u, remind="due", remind_hour=0)
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 0)

    def test_the_default_clock_is_new_york_for_a_member_with_no_preferences(self):
        u = member("nopref")
        mk(u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        self.assertEqual(R.sweep(utc(2026, 12, 20, 13)), 0)
        self.assertEqual(R.sweep(utc(2026, 12, 20, 14)), 1)

    def test_another_zone_is_respected(self):
        u = member("tokyo", tz="Asia/Tokyo")
        mk(u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=9, bucket="upcoming")
        self.assertEqual(R.sweep(utc(2026, 12, 20, 0)), 1)  # 09:00 on the 20th in Tokyo (UTC+9)
        self.assertEqual(Notification.objects.filter(user=u).count(), 1)

    def test_it_pays_and_moves_nothing(self):
        t = mk(self.u, start=utc(2026, 12, 20, 0).date(), remind="start", remind_hour=0, bucket="upcoming")
        before = wallet_for(self.u).spinaz
        R.sweep(utc(2026, 12, 20, 14))
        t.refresh_from_db()
        self.assertEqual(t.bucket, "upcoming")
        self.assertIsNone(t.done_at)
        self.assertEqual(wallet_for(self.u).spinaz, before)
        self.assertFalse(LilithPayout.objects.filter(user=self.u).exists())


class ApiTests(TestCase):
    def setUp(self):
        self.u = member("b")
        self.c = api(self.u)

    def test_a_reminder_needs_the_date_it_is_about(self):
        r = self.c.post(reverse(TASKS), {"title": "x", "remind": "start"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], R.NEEDS_START)
        r = self.c.post(reverse(TASKS), {"title": "x", "remind": "before"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], R.NEEDS_DUE)
        self.assertEqual(LilithTask.objects.count(), 0)

    def test_set_with_its_date_and_served(self):
        due = (W.today() + timedelta(days=5)).isoformat()
        r = self.c.post(reverse(TASKS), {"title": "x", "due": due, "remind": "before", "remind_hour": 7},
                        format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["remind"], r.data["remind_hour"]), ("before", 7))
        self.assertEqual(r.data["remind_day"], (W.today() + timedelta(days=4)).isoformat())

    def test_junk_hour_is_refused(self):
        due = (W.today() + timedelta(days=5)).isoformat()
        r = self.c.post(reverse(TASKS), {"title": "x", "due": due, "remind": "due", "remind_hour": 30}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_patch_sets_changes_and_clears(self):
        t = mk(self.u, due=noon(W.today() + timedelta(days=3)))
        url = reverse(TASK, args=[t.pk])
        r = self.c.patch(url, {"remind": "due"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["remind"], "due")
        self.assertEqual(r.data["remind_hour"], 9)
        r = self.c.patch(url, {"remind": ""}, format="json")
        self.assertEqual(r.data["remind"], "")
        self.assertIsNone(r.data["remind_day"])

    def test_clearing_the_date_rests_it_and_serves_no_day(self):
        t = mk(self.u, due=noon(W.today() + timedelta(days=3)), remind="due")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"due": None}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["remind"], "due")
        self.assertIsNone(r.data["remind_day"])

    def test_changing_the_hour_lets_today_fire_again(self):
        t = mk(self.u, due=noon(W.today()), remind="due", remind_hour=9, reminded_for=W.today())
        self.c.patch(reverse(TASK, args=[t.pk]), {"remind_hour": 10}, format="json")
        t.refresh_from_db()
        self.assertIsNone(t.reminded_for)

    def test_an_unrelated_save_does_not_refire(self):
        t = mk(self.u, due=noon(W.today()), remind="due", remind_hour=9, reminded_for=W.today())
        self.c.patch(reverse(TASK, args=[t.pk]), {"title": "renamed"}, format="json")
        t.refresh_from_db()
        self.assertEqual(t.reminded_for, W.today())


class CeilingTests(TestCase):
    def _mk(self, u, n):
        for i in range(n):
            mk(u, title=f"t{i}", due=noon(W.today() + timedelta(days=2)), remind="due")

    def test_free_holds_three_and_only_a_new_one_is_refused(self):
        u = member("free")
        c = api(u)
        self._mk(u, 3)
        extra = mk(u, title="extra", due=noon(W.today() + timedelta(days=2)))
        r = c.patch(reverse(TASK, args=[extra.pk]), {"remind": "due"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertTrue(r.data["at_limit"])
        # one already set can still change mode and hour
        held = LilithTask.objects.filter(user=u).exclude(pk=extra.pk).first()
        r = c.patch(reverse(TASK, args=[held.pk]), {"remind": "before", "remind_hour": 6}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        # and a refused create saves nothing
        r = c.post(reverse(TASKS), {"title": "n", "due": (W.today() + timedelta(days=2)).isoformat(),
                                    "remind": "due"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertFalse(LilithTask.objects.filter(title="n").exists())

    def test_a_member_over_the_number_keeps_every_reminder(self):
        u = member("over")
        self._mk(u, 5)
        self.assertEqual(R.reminding_count(u), 5)
        self.assertEqual(R.may_remind(u, "free").__class__, str)

    def test_finished_and_trashed_do_not_count(self):
        u = member("fin")
        self._mk(u, 3)
        LilithTask.objects.filter(user=u, title="t0").update(done_at=utc(2026, 1, 1, 0))
        LilithTask.objects.filter(user=u, title="t1").update(bucket="trash")
        self.assertEqual(R.reminding_count(u), 1)

    def test_the_rungs(self):
        self.assertEqual([R.limit_for(t) for t in ("free", "premium", "statz")], [3, 6, 12])
        self.assertIsNone(R.limit_for("owner"))

    def test_board_serves_the_numbers_and_the_note(self):
        u = member("brd", tier="premium")
        self._mk(u, 2)
        w = api(u).get(reverse("economy-lilith")).data["when"]
        self.assertEqual((w["reminding"], w["remind_limit"]), (2, 6))
        self.assertTrue(w["remind_note"])
        self.assertEqual([r["key"] for r in w["reminds"]], ["start", "due", "before"])


class RepeatCopyTests(TestCase):
    def test_the_copy_carries_the_reminder_but_not_the_day_already_told(self):
        u = member("rep")
        t = mk(u, due=noon(W.today() + timedelta(days=1)), start=W.today(), repeat="weekly",
               remind="due", remind_hour=8, reminded_for=W.today())
        copy = W.spawn_next(t)
        self.assertEqual((copy.remind, copy.remind_hour), ("due", 8))
        self.assertIsNone(copy.reminded_for)


class PushTests(TestCase):
    def test_kind_is_known_and_opens_lilith(self):
        self.assertIn("task_reminder", push.KINDS)
        n = Notification(kind="task_reminder", item_id="lilith:5", text="x")
        self.assertEqual(push.url_for(n), "/lilith")

    def test_task_reminders_have_their_own_daily_allowance(self):
        from unittest import mock
        u = member("p")
        for _ in range(push.TASK_DAILY_CAP):
            push.PushLog.objects.create(user=u, kind="task_reminder")
        # This is about the cap, not the member's quiet hours: at 05:00 UTC it is midnight in New York and the
        # real clock made this test answer "quiet hours" (and crashed a parallel run), so the hour is taken out.
        with mock.patch.object(push, "_quiet_now", return_value=False):
            self.assertEqual(push.should_send(u, "task_reminder"), "daily cap")
            # they do not use up everybody else's
            self.assertIsNone(push.should_send(u, "message"))
