from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from .models import BudgetGoal, membership_for, wallet_for

U = get_user_model()
URL = "/api/economy/budgetz/goals/"


class GoalTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("saver", "s@x.com", "pw12345!")
        membership_for(self.u); wallet_for(self.u)
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_make_add_take_and_floor(self):
        r = self.c.post(URL, {"name": "Mic", "target": "200"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        gid = r.data["goals"][0]["id"]
        r = self.c.patch(f"{URL}{gid}/", {"add": "50"}, format="json")
        self.assertEqual((r.data["goals"][0]["saved_cents"], r.data["goals"][0]["pct"]), (5000, 25))
        r = self.c.patch(f"{URL}{gid}/", {"take": "999"}, format="json")
        self.assertEqual(r.data["goals"][0]["saved_cents"], 0)
        self.assertEqual(self.c.patch(f"{URL}{gid}/", {"add": "x"}, format="json").status_code, 400)

    def test_free_keeps_three_and_only_stops_a_new_one(self):
        for i in range(3):
            self.assertEqual(self.c.post(URL, {"name": f"g{i}", "target": "10"}, format="json").status_code, 201)
        r = self.c.post(URL, {"name": "g4", "target": "10"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("stays", r.data["detail"])
        self.assertEqual(len(self.c.get(URL).data["goals"]), 3)

    def test_not_anothers_and_junk(self):
        o = U.objects.create_user("o", "o@x.com", "pw12345!")
        g = BudgetGoal.objects.create(user=o, name="x", target_cents=100)
        self.assertEqual(self.c.patch(f"{URL}{g.id}/", {"add": "1"}, format="json").status_code, 404)
        self.assertEqual(self.c.post(URL, {"name": "", "target": "5"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(URL, {"name": "a", "target": "0"}, format="json").status_code, 400)
