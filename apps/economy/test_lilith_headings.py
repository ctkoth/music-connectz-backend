"""Lilith wave 7: headings inside a project. A label only; nothing pays; deleting one keeps its tasks."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_projects as P
from .models import LilithHeading, LilithProject, LilithTask

User = get_user_model()
TASKS, TASK = "economy-lilith-tasks", "economy-lilith-task"


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("h7", "h7@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.p = LilithProject.objects.create(user=self.u, name="Album")
        self.p2 = LilithProject.objects.create(user=self.u, name="Tour")

    def head(self, project=None, name="Mixing"):
        return self.c.post(reverse("economy-lilith-headings", args=[(project or self.p).pk]), {"name": name}, format="json")


class HeadingTests(Base):
    def test_add_rename_delete(self):
        r = self.head()
        self.assertEqual(r.status_code, 201, r.data)
        hid = r.data["id"]
        r = self.c.patch(reverse("economy-lilith-heading", args=[hid]), {"name": "  Mastering  "}, format="json")
        self.assertEqual(r.data["name"], "Mastering")
        self.assertEqual(self.c.delete(reverse("economy-lilith-heading", args=[hid])).status_code, 204)

    def test_blank_name_refused(self):
        self.assertEqual(self.head(name="  ").status_code, 400)

    def test_the_bound_is_the_engines_and_nothing_is_taken_back(self):
        for i in range(P.MAX_HEADINGS):
            self.assertEqual(self.head(name=f"H{i}").status_code, 201)
        r = self.head(name="one more")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(self.p.headings.count(), P.MAX_HEADINGS)

    def test_another_members_project_or_heading_is_not_found(self):
        o = User.objects.create_user("other7", "o7@mcz.test", "pw12345!")
        op = LilithProject.objects.create(user=o, name="Theirs")
        oh = LilithHeading.objects.create(user=o, project=op, name="X")
        self.assertEqual(self.head(project=op).status_code, 404)
        self.assertEqual(self.c.patch(reverse("economy-lilith-heading", args=[oh.pk]), {"name": "Y"}, format="json").status_code, 404)
        self.assertEqual(self.c.delete(reverse("economy-lilith-heading", args=[oh.pk])).status_code, 404)


class TaskTests(Base):
    def mk(self, **kw):
        return LilithTask.objects.create(user=self.u, title="Do", project=self.p, **kw)

    def test_a_task_goes_under_a_heading_of_its_project(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = self.mk()
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"heading": h.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["heading"], h.pk)
        self.assertEqual(r.data["heading_name"], "Mix")

    def test_a_heading_of_another_project_is_refused(self):
        h2 = LilithHeading.objects.create(user=self.u, project=self.p2, name="Gigs")
        t = self.mk()
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"heading": h2.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], P.NOT_HEADING)

    def test_a_heading_needs_a_project(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = LilithTask.objects.create(user=self.u, title="Loose")
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"heading": h.pk}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_moving_project_or_leaving_one_clears_the_heading(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = self.mk(heading=h)
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"project": self.p2.pk}, format="json")
        self.assertIsNone(r.data["heading"])
        t.project, t.heading = self.p, h
        t.save()
        r = self.c.patch(reverse(TASK, args=[t.pk]), {"project": None}, format="json")
        self.assertIsNone(r.data["heading"])

    def test_deleting_a_heading_keeps_its_tasks_in_the_project(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = self.mk(heading=h)
        self.c.delete(reverse("economy-lilith-heading", args=[h.pk]))
        t.refresh_from_db()
        self.assertIsNone(t.heading_id)
        self.assertEqual(t.project_id, self.p.pk)

    def test_deleting_the_project_takes_its_headings_but_keeps_the_tasks(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = self.mk(heading=h)
        self.p.delete()
        t.refresh_from_db()
        self.assertIsNone(t.project_id)
        self.assertIsNone(t.heading_id)
        self.assertFalse(LilithHeading.objects.filter(pk=h.pk).exists())

    def test_create_with_project_and_heading(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        r = self.c.post(reverse(TASKS), {"title": "New", "project": self.p.pk, "heading": h.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["heading"], h.pk)

    def test_a_repeat_copy_stays_under_the_heading(self):
        from . import lilith_when as W
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        t = self.mk(heading=h, repeat="daily", start=W.today(), bucket="today")
        W.spawn_next(t)
        self.assertEqual(LilithTask.objects.get(from_repeat=True).heading_id, h.pk)


class ServeTests(Base):
    def test_projects_carry_their_headings_with_counts_and_the_note(self):
        h = LilithHeading.objects.create(user=self.u, project=self.p, name="Mix")
        LilithTask.objects.create(user=self.u, title="a", project=self.p, heading=h)
        LilithTask.objects.create(user=self.u, title="b", project=self.p, heading=h, done_at=P.timezone.now())
        out = P.serve(self.u, "free")
        pr = next(x for x in out["projects"] if x["id"] == self.p.pk)
        self.assertEqual(pr["headings"][0]["tasks_total"], 2)
        self.assertEqual(pr["headings"][0]["tasks_done"], 1)
        self.assertTrue(pr["headings_note"])
        self.assertEqual(pr["headings_max"], P.MAX_HEADINGS)

    def test_module_spends_nothing(self):
        import inspect
        src = inspect.getsource(P)
        for w in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage"):
            self.assertNotIn(w, src)


class HeadingOrderTests(Base):
    def names(self):
        return [h["name"] for h in self.c.get(reverse("economy-lilith-projects")).data["projects"][0]["headings"]]

    def test_move_up_down_and_edges(self):
        ids = [self.head(name=n).data["id"] for n in ("A", "B", "C")]
        url = lambda i: reverse("economy-lilith-heading", args=[i])
        r = self.c.patch(url(ids[2]), {"move": "up"}, format="json")
        self.assertEqual([h["name"] for h in r.data["headings"]], ["A", "C", "B"])
        self.assertEqual(self.names(), ["A", "C", "B"])
        self.c.patch(url(ids[0]), {"move": "up"}, format="json")      # already first: unchanged
        self.assertEqual(self.names(), ["A", "C", "B"])
        self.c.patch(url(ids[0]), {"move": "down"}, format="json")
        self.assertEqual(self.names(), ["C", "A", "B"])

    def test_junk_move_is_refused_and_foreign_is_404(self):
        hid = self.head().data["id"]
        self.assertEqual(self.c.patch(reverse("economy-lilith-heading", args=[hid]), {"move": "sideways"}, format="json").status_code, 400)
        other = User.objects.create_user("h8o", "h8o@mcz.test", "pw12345!")
        o = APIClient(); o.force_authenticate(other)
        self.assertEqual(o.patch(reverse("economy-lilith-heading", args=[hid]), {"move": "up"}, format="json").status_code, 404)
