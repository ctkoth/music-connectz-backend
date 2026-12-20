"""PoliticZ — a declared stance, private by default, and never readable through the member search."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import politicz as pz
from apps.economy.models import profile_for
from apps.economy.visibility import DEFAULTS, PRIVATE

U = get_user_model()


class ListTests(TestCase):
    def test_the_list_is_grouped_closed_and_open_logged_out(self):
        r = APIClient().get("/api/economy/politicz/")
        self.assertEqual(r.status_code, 200)
        keys = [o["key"] for g in r.json()["groups"] for o in g["options"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("conservative", keys); self.assertIn("progressive", keys)
        self.assertIn("never moves a rating", r.json()["note"])

    def test_clean_never_refuses(self):
        self.assertEqual(pz.clean_politics(" Libertarian "), "libertarian")
        for junk in ("", None, "nonsense", "left-ish"):
            self.assertEqual(pz.clean_politics(junk), "")

    def test_it_is_private_by_default(self):
        self.assertEqual(DEFAULTS["politics"], PRIVATE)


class ProfileAndSearchTests(TestCase):
    def setUp(self):
        self.me = U.objects.create_user("me", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def member(self, name, stance, show=False):
        u = U.objects.create_user(name, password="x")
        p = profile_for(u); p.politics = stance
        if show:
            p.visibility = {"politics": ["member"]}
        p.save()
        return u

    def names(self, q):
        r = self.c.get(f"/api/economy/members/?{q}")
        return {m["username"] for m in r.json().get("members", r.json() if isinstance(r.json(), list) else [])}

    def test_both_writers_clean_and_save_it(self):
        self.c.post("/api/economy/profile/", {"politics": " Green "}, format="json")
        self.assertEqual(profile_for(self.me).politics, "green")
        self.c.patch("/api/auth/me/", {"politics": "socialist"}, format="json")
        self.assertEqual(profile_for(self.me).politics, "socialist")
        self.c.post("/api/economy/profile/", {"politics": "garbage"}, format="json")
        self.assertEqual(profile_for(self.me).politics, "")

    def test_a_hidden_stance_is_never_a_filter_oracle(self):
        self.member("hidden", "conservative", show=False)
        self.member("shown", "conservative", show=True)
        self.member("other", "green", show=True)
        self.assertEqual(self.names("politics=conservative"), {"shown"})

    def test_the_undeclared_never_match(self):
        self.member("blank", "", show=True)
        self.assertEqual(self.names("politics=conservative"), set())

    def test_a_private_stance_is_not_on_the_card(self):
        self.member("hidden", "conservative", show=False)
        r = self.c.get("/api/economy/members/?q=hidden").json()
        rows = r.get("members", r) if isinstance(r, dict) else r
        for m in rows:
            if m["username"] == "hidden":
                self.assertFalse(m.get("politics"))
