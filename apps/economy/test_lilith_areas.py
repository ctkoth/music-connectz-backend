"""Lilith wave 8: areas above projects. A label only; the plan's count refuses only a NEW one; deleting keeps projects."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import lilith_projects as P
from .models import LilithArea, LilithProject

User = get_user_model()
PROJECTS = "economy-lilith-projects"


class AreaTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("a8", "a8@mcz.test", "pw12345!")
        self.o = User.objects.create_user("a8o", "a8o@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def area(self, name="Work"):
        return self.c.post(reverse("economy-lilith-areas"), {"name": name}, format="json")

    def test_add_rename_delete(self):
        r = self.area()
        self.assertEqual(r.status_code, 201, r.data)
        aid = r.data["id"]
        r = self.c.patch(reverse("economy-lilith-area", args=[aid]), {"name": " Health "}, format="json")
        self.assertEqual(r.data["name"], "Health")
        self.assertEqual(self.c.delete(reverse("economy-lilith-area", args=[aid])).status_code, 204)

    def test_blank_refused(self):
        self.assertEqual(self.area("  ").status_code, 400)

    def test_free_count_refuses_only_a_new_one(self):
        for i in range(3):
            self.assertEqual(self.area(f"A{i}").status_code, 201)
        r = self.area("A3")
        self.assertEqual(r.status_code, 402)
        self.assertIn("Every one you have stays", r.data["detail"])
        self.assertEqual(LilithArea.objects.filter(user=self.u).count(), 3)

    def test_project_in_an_area_and_served(self):
        aid = self.area().data["id"]
        r = self.c.post(reverse(PROJECTS), {"name": "Album", "area": aid}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["area"], aid)
        g = self.c.get(reverse(PROJECTS)).data
        self.assertEqual(g["areas"], [{"id": aid, "name": "Work"}])
        self.assertEqual(g["projects"][0]["area"], aid)

    def test_a_foreign_or_missing_area_is_one_sentence(self):
        foreign = LilithArea.objects.create(user=self.o, name="Theirs")
        for raw in (foreign.pk, 99999, "junk"):
            r = self.c.post(reverse(PROJECTS), {"name": "X", "area": raw}, format="json")
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.data["detail"], P.NOT_AREA)
        self.assertEqual(self.c.patch(reverse("economy-lilith-area", args=[foreign.pk]), {"name": "x"}, format="json").status_code, 404)
        self.assertEqual(self.c.delete(reverse("economy-lilith-area", args=[foreign.pk])).status_code, 404)

    def test_patch_moves_and_clears(self):
        a = self.area().data["id"]
        p = self.c.post(reverse(PROJECTS), {"name": "Album"}, format="json").data["id"]
        r = self.c.patch(reverse("economy-lilith-project", args=[p]), {"area": a}, format="json")
        self.assertEqual(r.data["area"], a)
        r = self.c.patch(reverse("economy-lilith-project", args=[p]), {"area": ""}, format="json")
        self.assertIsNone(r.data["area"])

    def test_deleting_an_area_keeps_its_projects(self):
        a = self.area().data["id"]
        p = self.c.post(reverse(PROJECTS), {"name": "Album", "area": a}, format="json").data["id"]
        self.c.delete(reverse("economy-lilith-area", args=[a]))
        self.assertIsNone(LilithProject.objects.get(pk=p).area_id)

    def test_the_module_spends_nothing(self):
        import inspect
        src = inspect.getsource(P)
        for w in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage"):
            self.assertNotIn(w, src)
