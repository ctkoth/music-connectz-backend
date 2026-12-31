import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import stripe_cancel
from .models import Group, GroupMember, MemberStep, membership_for, profile_for

U = get_user_model()
URL = "/api/economy/owner/charts/shared/"


class SharedChartsTests(TestCase):
    def setUp(self):
        self.owner = U.objects.create_user("boss", "boss@e.com", "pw", is_staff=True, is_superuser=True)
        self.who = [U.objects.create_user(f"person{i}", f"p{i}@e.com", "pw") for i in range(6)]
        for u in self.who[:5]:
            MemberStep.objects.create(user=u, kind="tab", key="singz")
        MemberStep.objects.create(user=self.who[0], kind="tab", key="journalz")
        MemberStep.objects.create(user=self.owner, kind="tab", key="funnelz")
        stripe_cancel.remember(self.who[0], "c", "s", "statz_sub", amount_cents=1050)

    def share(self, *level):
        p = profile_for(self.owner); p.visibility = {"platform_charts": list(level)}; p.save()

    def read(self, user=None):
        c = APIClient()
        if user:
            c.force_authenticate(user)
        return c.get(URL).data

    def test_private_until_the_owner_says_otherwise(self):
        self.assertFalse(self.read()["shared"])
        self.assertFalse(self.read(self.who[0])["shared"])
        self.assertTrue(self.read(self.owner)["shared"])

    def test_restricted_is_members_and_public_is_everybody(self):
        self.share("member")
        self.assertFalse(self.read()["shared"])
        self.assertTrue(self.read(self.who[0])["shared"])
        self.share("public")
        self.assertTrue(self.read()["shared"])

    def test_a_group_lets_in_its_own_members_only(self):
        g = Group.objects.create(owner=self.owner, title="Team")
        GroupMember.objects.create(group=g, member=self.who[1])
        self.share(f"group:{g.pk}")
        self.assertTrue(self.read(self.who[1])["shared"])
        self.assertFalse(self.read(self.who[2])["shared"])

    def test_nobody_is_named_and_a_small_row_is_left_out(self):
        self.share("public")
        d = self.read()
        self.assertEqual([(r["key"], r["members"], r["owner"]) for r in d["apps"]], [("singz", 5, 0), ("funnelz", 0, 1)])
        self.assertEqual(d["purchases"], [])
        text = json.dumps(d)
        self.assertNotIn("person", text); self.assertNotIn("1050", text); self.assertNotIn("journalz", text)

    def test_a_plan_split_that_points_at_one_person_is_withheld(self):
        self.share("public")
        self.assertEqual(self.read()["apps"][0]["tiers"], {"free": 5})
        m = membership_for(self.who[0]); m.tier = "statz"; m.save()
        self.assertIsNone(self.read()["apps"][0]["tiers"])

    def test_only_the_owner_is_offered_the_setting(self):
        def has(u):
            c = APIClient(); c.force_authenticate(u)
            return "platform_charts" in {r["field"] for r in c.get("/api/auth/me/").data["visibility"]}
        self.assertTrue(has(self.owner)); self.assertFalse(has(self.who[0]))
