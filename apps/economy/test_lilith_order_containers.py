"""Lilith wave 12: areas and projects can be put in the member's own order."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import LilithArea, LilithProject

User = get_user_model()


class ContainerOrderTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("o12", "o12@mcz.test", "pw12345!")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.a = [LilithArea.objects.create(user=self.u, name=n) for n in ("Alpha", "Beta", "Gamma")]
        self.p = [LilithProject.objects.create(user=self.u, name=n) for n in ("One", "Two", "Three")]

    def area(self, a, way):
        return self.c.patch(reverse("economy-lilith-area", args=[a.pk]), {"move": way}, format="json")

    def proj(self, p, way):
        return self.c.patch(reverse("economy-lilith-project", args=[p.pk]), {"move": way}, format="json")

    def test_unmoved_rows_keep_name_order_and_a_move_swaps(self):
        r = self.area(self.a[2], "up")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x["name"] for x in r.data["areas"]], ["Alpha", "Gamma", "Beta"])
        r = self.area(self.a[0], "down")
        self.assertEqual([x["name"] for x in r.data["areas"]], ["Gamma", "Alpha", "Beta"])

    def test_projects_move_among_open_ones_and_edges_are_no_ops(self):
        # Unmoved projects read by name: One, Three, Two.
        r = self.proj(self.p[1], "down")          # Two is shown last: can't go down, nothing changes
        self.assertEqual([x["name"] for x in r.data["projects"]], ["One", "Three", "Two"])
        r = self.proj(self.p[1], "up")
        self.assertEqual([x["name"] for x in r.data["projects"]], ["One", "Two", "Three"])
        r = self.proj(self.p[0], "up")            # One is first: an edge, nothing changes
        self.assertEqual([x["name"] for x in r.data["projects"]], ["One", "Two", "Three"])

    def test_junk_finished_and_foreign(self):
        self.assertEqual(self.area(self.a[0], "sideways").status_code, 400)
        self.assertEqual(self.proj(self.p[0], "x").status_code, 400)
        LilithProject.objects.filter(pk=self.p[0].pk).update(done_at="2026-01-01T00:00:00Z")
        self.assertEqual(self.proj(self.p[0], "down").status_code, 400)
        o = User.objects.create_user("o12b", "o12b@mcz.test", "pw12345!")
        c2 = APIClient(); c2.force_authenticate(o)
        self.assertEqual(c2.patch(reverse("economy-lilith-area", args=[self.a[0].pk]), {"move": "up"}, format="json").status_code, 404)
        self.assertEqual(c2.patch(reverse("economy-lilith-project", args=[self.p[1].pk]), {"move": "up"}, format="json").status_code, 404)
