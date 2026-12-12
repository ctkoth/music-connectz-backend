"""A member-list card says how the viewer stands with the member and when they were last around, in a coarse bucket."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from .models import Follow, profile_for

U = get_user_model()


class MemberListCardTests(APITestCase):
    def setUp(self):
        self.me = U.objects.create_user("viewer", "v@x.com", "pw-Strong-12345")
        self.a = U.objects.create_user("alpha", "a@x.com", "pw-Strong-12345")
        self.b = U.objects.create_user("bravo", "b@x.com", "pw-Strong-12345")
        for u in (self.me, self.a, self.b):
            profile_for(u)
        pa = profile_for(self.a); pa.last_active_at = timezone.now(); pa.save()
        pb = profile_for(self.b); pb.last_active_at = timezone.now() - timedelta(days=3); pb.headline = "Mixing all week"; pb.save()
        Follow.objects.create(follower=self.me, following=self.a)
        Follow.objects.create(follower=self.a, following=self.me)
        Follow.objects.create(follower=self.b, following=self.me)
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def cards(self):
        r = self.c.get("/api/economy/members/")
        self.assertEqual(r.status_code, 200)
        d = r.data
        rows = d["members"] if isinstance(d, dict) else d
        return {m["username"]: m for m in rows}

    def test_relationship_and_last_active_ride_the_card(self):
        c = self.cards()
        self.assertEqual(c["alpha"]["relationship"]["label"], "friends")
        self.assertEqual(c["bravo"]["relationship"]["label"], "fan")
        self.assertTrue(c["bravo"]["relationship"]["follows_me"])
        self.assertEqual(c["alpha"]["last_active"], "Active today")
        self.assertEqual(c["bravo"]["last_active"], "Active this week")
        self.assertEqual(c["bravo"]["headline"], "Mixing all week")

    def test_a_private_last_active_is_blank(self):
        pb = profile_for(self.b); pb.visibility = {"last_active": "private"}; pb.save()
        self.assertEqual(self.cards()["bravo"]["last_active"], "")

    def test_the_list_costs_the_same_queries_for_more_members(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as few:
            self.c.get("/api/economy/members/")
        for i in range(8):
            u = U.objects.create_user(f"extra{i}", f"e{i}@x.com", "pw-Strong-12345"); profile_for(u)
        with CaptureQueriesContext(connection) as many:
            self.c.get("/api/economy/members/")
        self.assertLessEqual(len(many) - len(few), 2)


class StatusFieldTests(APITestCase):
    def test_a_status_is_cleaned_capped_shown_and_hideable(self):
        from .social import clean_profile_field
        self.assertEqual(clean_profile_field("status", "  In   the studio  " + "x" * 100), ("In the studio " + "x" * 100)[:60])
        me = U.objects.create_user("me1", "m@x.com", "pw-Strong-12345")
        o = U.objects.create_user("other", "o@x.com", "pw-Strong-12345")
        po = profile_for(o); po.status = "Mixing tonight"; po.save(); profile_for(me)
        c = APIClient(); c.force_authenticate(me)
        rows = c.get("/api/economy/members/").data
        rows = rows["members"] if isinstance(rows, dict) else rows
        self.assertEqual({m["username"]: m for m in rows}["other"]["status"], "Mixing tonight")
        po.visibility = {"status": "private"}; po.save()
        rows = c.get("/api/economy/members/").data
        rows = rows["members"] if isinstance(rows, dict) else rows
        self.assertEqual({m["username"]: m for m in rows}["other"]["status"], "")
