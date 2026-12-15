"""Lilith wave 11: a task can sit directly in an area; a project's tasks sit in the project's area."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import LilithArea, LilithProject, LilithTask

User = get_user_model()


class TaskAreaTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("a11", "a11@mcz.test", "pw12345!")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.a = LilithArea.objects.create(user=self.u, name="Work")
        self.b = LilithArea.objects.create(user=self.u, name="Home")
        self.p = LilithProject.objects.create(user=self.u, name="Album", area=self.a)

    def make(self, **kw):
        return self.c.post(reverse("economy-lilith-tasks"), {"title": "T", **kw}, format="json")

    def patch(self, t, **kw):
        return self.c.patch(reverse("economy-lilith-task", args=[t.pk]), kw, format="json")

    def test_create_directly_in_an_area(self):
        r = self.make(area=self.a.pk)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["area"], r.data["area_name"], r.data["area_direct"]), (self.a.pk, "Work", True))

    def test_a_projects_task_reads_the_projects_area(self):
        r = self.make(project=self.p.pk)
        self.assertEqual((r.data["area"], r.data["area_direct"]), (self.a.pk, False))

    def test_area_with_a_project_is_refused_and_a_project_clears_a_direct_area(self):
        r = self.make(area=self.b.pk)
        t = LilithTask.objects.get(pk=r.data["id"])
        self.assertEqual(self.patch(t, area=self.a.pk, project=self.p.pk).status_code, 400)
        r = self.patch(t, project=self.p.pk)
        self.assertEqual(r.status_code, 200, r.data)
        t.refresh_from_db()
        self.assertIsNone(t.area_id)
        self.assertEqual(r.data["area"], self.a.pk)
        # and out of the project, it can take an area again
        r = self.patch(t, project="", area=self.b.pk)
        self.assertEqual((r.data["area"], r.data["area_direct"]), (self.b.pk, True))

    def test_foreign_or_junk_area_is_one_sentence_and_delete_keeps_the_task(self):
        other = User.objects.create_user("a11b", "a11b@mcz.test", "pw12345!")
        theirs = LilithArea.objects.create(user=other, name="X")
        self.assertEqual(self.make(area=theirs.pk).status_code, 400)
        self.assertEqual(self.make(area="junk").status_code, 400)
        r = self.make(area=self.b.pk)
        self.b.delete()
        t = LilithTask.objects.get(pk=r.data["id"])
        self.assertIsNone(t.area_id)
