"""Lilith projects: a container that pays nothing, counts rather than scores, and keeps the work when it goes."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_projects as P
from . import lilith_when as W
from .models import LilithPayout, LilithProject, LilithTask, Membership, wallet_for

User = get_user_model()
LIST, ONE, TASKS, TASK = "economy-lilith-projects", "economy-lilith-project", "economy-lilith-tasks", "economy-lilith-task"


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


class ProjectTests(TestCase):
    def setUp(self):
        self.u = member("p1")
        self.c = api(self.u)

    def make(self, name="EP"):
        return self.c.post(reverse(LIST), {"name": name}, format="json")

    def test_make_rename_note_finish_reopen_delete(self):
        r = self.make("  The   EP ")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["name"], "The EP")
        pid = r.data["id"]
        r = self.c.patch(reverse(ONE, args=[pid]), {"name": "Album", "note": "n", "done": True}, format="json")
        self.assertEqual((r.data["name"], r.data["done"]), ("Album", True))
        r = self.c.patch(reverse(ONE, args=[pid]), {"done": False}, format="json")
        self.assertFalse(r.data["done"])
        self.assertEqual(self.c.delete(reverse(ONE, args=[pid])).status_code, 204)

    def test_a_name_is_required(self):
        self.assertEqual(self.c.post(reverse(LIST), {"name": "  "}, format="json").status_code, 400)

    def test_tasks_join_and_counts_are_two_numbers(self):
        pid = self.make().data["id"]
        a = self.c.post(reverse(TASKS), {"title": "a", "project": pid}, format="json")
        self.assertEqual((a.data["project"], a.data["project_name"]), (pid, "EP"))
        b = self.c.post(reverse(TASKS), {"title": "b", "project": pid}, format="json")
        LilithTask.objects.filter(pk=b.data["id"]).update(done_at=W.timezone.now())
        LilithTask.objects.create(user=self.u, title="trashed", project_id=pid, bucket="trash")
        row = self.c.get(reverse(LIST)).data["projects"][0]
        self.assertEqual((row["tasks_done"], row["tasks_total"]), (1, 2))
        self.assertNotIn("percent", row)

    def test_a_task_can_be_filed_and_unfiled(self):
        pid = self.make().data["id"]
        t = LilithTask.objects.create(user=self.u, title="x")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"project": pid}, format="json")
        self.assertEqual(r.data["project"], pid)
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"project": None}, format="json")
        self.assertIsNone(r.data["project"])

    def test_somebody_elses_or_missing_project_is_one_sentence(self):
        other = LilithProject.objects.create(user=member("o"), name="theirs")
        t = LilithTask.objects.create(user=self.u, title="x")
        for bad in (other.pk, 999999, "abc"):
            r = self.c.patch(reverse(TASK, args=[t.pk]), {"project": bad}, format="json")
            self.assertEqual((r.status_code, r.data["detail"]), (400, P.NOT_YOURS))
        self.assertEqual(self.c.patch(reverse(ONE, args=[other.pk]), {"name": "x"}, format="json").status_code, 404)
        self.assertEqual(self.c.delete(reverse(ONE, args=[other.pk])).status_code, 404)

    def test_deleting_keeps_the_tasks(self):
        pid = self.make().data["id"]
        t = LilithTask.objects.create(user=self.u, title="x", project_id=pid)
        self.c.delete(reverse(ONE, args=[pid]))
        t.refresh_from_db()
        self.assertIsNone(t.project_id)

    def test_finishing_every_task_does_not_finish_it_and_nothing_is_paid(self):
        pid = self.make().data["id"]
        t = LilithTask.objects.create(user=self.u, title="x", project_id=pid)
        before = wallet_for(self.u).spinaz
        self.c.post(reverse("economy-lilith-task-complete", args=[t.pk]), {}, format="json")
        self.assertFalse(LilithProject.objects.get(pk=pid).done_at)
        self.assertEqual(LilithPayout.objects.filter(ref__startswith="project").count(), 0)
        self.assertGreaterEqual(wallet_for(self.u).spinaz, before)

    def test_a_repeat_copy_stays_in_the_project(self):
        pid = self.make().data["id"]
        t = LilithTask.objects.create(user=self.u, title="x", project_id=pid, repeat="weekly", start=W.today())
        self.assertEqual(W.spawn_next(t).project_id, pid)


class CeilingTests(TestCase):
    def test_free_holds_three_open_and_finishing_makes_room(self):
        u = member("f")
        c = api(u)
        ids = [c.post(reverse(LIST), {"name": f"p{i}"}, format="json").data["id"] for i in range(3)]
        r = c.post(reverse(LIST), {"name": "p4"}, format="json")
        self.assertEqual((r.status_code, r.data["at_limit"]), (402, True))
        c.patch(reverse(ONE, args=[ids[0]]), {"done": True}, format="json")
        self.assertEqual(c.post(reverse(LIST), {"name": "p4"}, format="json").status_code, 201)
        # reopening now would go over: refused, and everything stays
        r = c.patch(reverse(ONE, args=[ids[0]]), {"done": False}, format="json")
        self.assertEqual(r.status_code, 402)

    def test_over_the_number_keeps_everything_and_can_still_edit(self):
        u = member("over")
        for i in range(5):
            LilithProject.objects.create(user=u, name=f"p{i}")
        c = api(u)
        pid = LilithProject.objects.filter(user=u).first().pk
        self.assertEqual(c.patch(reverse(ONE, args=[pid]), {"name": "renamed"}, format="json").status_code, 200)

    def test_rungs_and_board(self):
        self.assertEqual([P.limit_for(t) for t in ("free", "premium", "statz")], [3, 6, 12])
        self.assertIsNone(P.limit_for("owner"))
        u = member("b", tier="premium")
        LilithProject.objects.create(user=u, name="one")
        b = api(u).get(reverse("economy-lilith")).data
        self.assertEqual((b["projects"]["open"], b["projects"]["limit"]), (1, 6))
        self.assertEqual(b["limits"]["projects"], 6)
