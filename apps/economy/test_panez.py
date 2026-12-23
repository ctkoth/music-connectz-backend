from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Membership


class PaneZTests(TestCase):
    def setUp(self):
        self.u = get_user_model().objects.create_user("splitter", password="pw-long-enough-1")
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_free_opens_its_number_a_day_then_is_told_when(self):
        from .catalog import limits_for
        for _ in range(limits_for("free")["split_opens"]):
            self.assertEqual(self.c.post("/api/economy/panez/", {"app": "sentencez"}, format="json").status_code, 200)
        r = self.c.post("/api/economy/panez/", {"app": "sentencez"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertIn("frees up in", r.data["detail"]); self.assertIn(f"Premium opens {limits_for('premium')['split_opens']}", r.data["detail"])
        self.assertEqual(self.c.get("/api/economy/panez/").data["left"], 0)

    def test_statz_opens_are_never_refused(self):
        # StatZ is unlimited (Corey, Nov 2026): a pane costs nothing, so the top plan is not counted.
        m = Membership.objects.get_or_create(user=self.u)[0]; m.tier = "statz"; m.save()
        for _ in range(15):
            self.assertEqual(self.c.post("/api/economy/panez/", {}, format="json").status_code, 200)
        self.assertIsNone(self.c.get("/api/economy/panez/").data["left"])
