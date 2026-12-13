"""Lilith checklists and due dates: they show progress and pay nothing."""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from . import lilith_checklist as C
from .models import LilithCheckItem, LilithPayout, LilithTask, Membership, wallet_for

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


def url(name, *a):
    from django.urls import reverse
    return reverse(name, args=a)


class DueDateTests(TestCase):
    def setUp(self):
        self.u = member("dd")
        self.c = api(self.u)

    def test_a_date_is_kept_at_noon_utc_and_reads_back_as_the_same_day(self):
        r = self.c.post(url("economy-lilith-tasks"), {"title": "x", "due": "2026-12-31"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["due_day"], "2026-12-31")

    def test_junk_is_refused_not_stored(self):
        r = self.c.post(url("economy-lilith-tasks"), {"title": "x", "due": "soon"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(LilithTask.objects.count(), 0)
        t = LilithTask.objects.create(user=self.u, title="y")
        r = self.c.patch(url("economy-lilith-task", t.pk), {"due": "2026-13-40"}, format="json")
        self.assertEqual(r.status_code, 400)
        t.refresh_from_db()
        self.assertIsNone(t.due)

    def test_clearing_a_date_works_and_an_absurd_year_is_refused(self):
        t = LilithTask.objects.create(user=self.u, title="y")
        self.assertEqual(self.c.patch(url("economy-lilith-task", t.pk), {"due": "2027-01-02"}, format="json").status_code, 200)
        r = self.c.patch(url("economy-lilith-task", t.pk), {"due": ""}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data["due"])
        self.assertEqual(self.c.patch(url("economy-lilith-task", t.pk), {"due": "9999-01-01T00:00:00"}, format="json").status_code, 400)

    def test_late_is_a_fact_about_an_open_task_only(self):
        past = C.clean_due("2020-01-01")
        t = LilithTask.objects.create(user=self.u, title="a", due=past)
        self.assertTrue(C.overdue(t))
        t.done_at = timezone.now()
        self.assertFalse(C.overdue(t))
        t.done_at, t.bucket = None, "trash"
        self.assertFalse(C.overdue(t))
        self.assertFalse(C.overdue(LilithTask(user=self.u, title="none")))


class ChecklistTests(TestCase):
    def setUp(self):
        self.u = member("cl")
        self.c = api(self.u)
        self.t = LilithTask.objects.create(user=self.u, title="album", source="self")

    def add(self, text, task=None):
        return self.c.post(url("economy-lilith-checklist", (task or self.t).pk), {"text": text}, format="json")

    def test_add_tick_edit_remove(self):
        r = self.add("  mix   the intro ")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["checklist"][0]["text"], "mix the intro")
        item = r.data["added"]
        r = self.c.patch(url("economy-lilith-check-item", self.t.pk, item), {"done": True}, format="json")
        self.assertEqual((r.data["check_done"], r.data["check_total"]), (1, 1))
        r = self.c.patch(url("economy-lilith-check-item", self.t.pk, item), {"text": "mix the outro"}, format="json")
        self.assertEqual(r.data["checklist"][0]["text"], "mix the outro")
        r = self.c.delete(url("economy-lilith-check-item", self.t.pk, item))
        self.assertEqual(r.data["check_total"], 0)

    def test_blank_and_non_boolean_are_refused(self):
        self.assertEqual(self.add("   ").status_code, 400)
        item = self.add("a").data["added"]
        self.assertEqual(self.c.patch(url("economy-lilith-check-item", self.t.pk, item), {"done": "maybe"}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(url("economy-lilith-check-item", self.t.pk, item), {"text": " "}, format="json").status_code, 400)

    def test_it_is_yours_alone(self):
        other = member("other")
        item = self.add("mine").data["added"]
        oc = api(other)
        self.assertEqual(oc.post(url("economy-lilith-checklist", self.t.pk), {"text": "x"}, format="json").status_code, 404)
        self.assertEqual(oc.patch(url("economy-lilith-check-item", self.t.pk, item), {"done": True}, format="json").status_code, 404)
        self.assertEqual(oc.delete(url("economy-lilith-check-item", self.t.pk, item)).status_code, 404)
        self.assertEqual(LilithCheckItem.objects.get().done, False)

    def test_the_ceiling_refuses_only_a_new_line_and_nothing_is_taken_back(self):
        cap = C.MAX_LINES["free"]
        for i in range(cap):
            self.assertEqual(self.add(f"l{i}").status_code, 201)
        r = self.add("one more")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.data["limit"], cap)
        self.assertEqual(self.t.checks.count(), cap)
        # A member already over a number keeps every line and may still edit and tick them.
        LilithCheckItem.objects.create(user=self.u, task=self.t, text="legacy")
        first = self.t.checks.first()
        self.assertEqual(self.c.patch(url("economy-lilith-check-item", self.t.pk, first.pk), {"done": True}, format="json").status_code, 200)
        self.assertEqual(self.t.checks.count(), cap + 1)

    def test_the_ladder_is_strictly_up(self):
        self.assertLess(C.MAX_LINES["free"], C.MAX_LINES["premium"])
        self.assertLess(C.MAX_LINES["premium"], C.MAX_LINES["statz"])
        self.assertEqual(C.max_lines("debug"), C.MAX_LINES["statz"])

    def test_it_pays_nothing_and_finishing_it_does_not_tick_the_task(self):
        before = wallet_for(self.u).spinaz, wallet_for(self.u).energy
        item = self.add("only line").data["added"]
        self.c.patch(url("economy-lilith-check-item", self.t.pk, item), {"done": True}, format="json")
        w = wallet_for(self.u)
        self.assertEqual((w.spinaz, w.energy), before)
        self.assertEqual(LilithPayout.objects.filter(user=self.u).count(), 0)
        self.t.refresh_from_db()
        self.assertIsNone(self.t.done_at)

    def test_the_board_carries_lines_and_costs_the_same_queries_for_many_tasks(self):
        def board_cost():
            with CaptureQueriesContext(connection) as q:
                r = self.c.get(url("economy-lilith"))
            self.assertEqual(r.status_code, 200)
            return len(q)
        board_cost()               # the first open creates rows and fills caches
        base = board_cost()
        for n in range(8):
            t = LilithTask.objects.create(user=self.u, title=f"t{n}", source="self")
            for k in range(3):
                LilithCheckItem.objects.create(user=self.u, task=t, text=f"c{k}")
        self.assertEqual(board_cost(), base)
        r = self.c.get(url("economy-lilith"))
        rows = [t for b in r.data["buckets"].values() for t in b if t["title"] == "t0"]
        self.assertEqual(rows[0]["check_total"], 3)
        self.assertEqual(r.data["limits"]["checklist_lines"], C.MAX_LINES["free"])

    def test_deleting_the_task_takes_its_lines(self):
        self.add("a")
        self.t.delete()
        self.assertEqual(LilithCheckItem.objects.count(), 0)
