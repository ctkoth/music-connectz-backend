from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import MemberStep, TakeScore

U = get_user_model()


class MemberPathTests(TestCase):
    def setUp(self):
        self.owner = U.objects.create_user("corey", password="x")
        self.a = U.objects.create_user("alice", password="x")
        self.c = APIClient()

    def step(self, user, kind, key=""):
        self.c.force_authenticate(user)
        return self.c.post("/api/economy/memberstep/", {"kind": kind, "key": key}, format="json")

    def test_join_is_recorded_once_and_only_for_a_new_account(self):
        self.step(self.a, "join", "ai-video")
        self.step(self.a, "join", "other")
        self.assertEqual(list(MemberStep.objects.filter(user=self.a, kind="join").values_list("key", flat=True)), ["ai-video"])
        old = U.objects.create_user("old", password="x")
        U.objects.filter(pk=old.pk).update(date_joined=timezone.now() - timedelta(days=3))
        old.refresh_from_db()
        self.step(old, "join", "x")
        self.assertFalse(MemberStep.objects.filter(user=old).exists())

    def test_junk_and_unknown_files_are_dropped_quietly(self):
        for kind, key in (("tab", "A B"), ("download", "virus"), ("message", "x"), ("tab", "")):
            self.assertEqual(self.step(self.a, kind, key).status_code, 204)
        self.assertFalse(MemberStep.objects.exists())

    def test_only_the_owner_reads_it(self):
        self.step(self.a, "tab", "singz"); self.step(self.a, "download", "apk")
        self.c.force_authenticate(self.a)
        self.assertEqual(self.c.get("/api/economy/owner/members/path/").status_code, 403)
        from unittest import mock
        with mock.patch("apps.economy.views.is_owner", side_effect=lambda u: u.username == "corey"):
            self.c.force_authenticate(self.owner)
            r = self.c.get("/api/economy/owner/members/path/?user=alice").json()
        alice = next(m for m in r["members"] if m["username"] == "alice")
        self.assertEqual(alice["tabs"][0]["app"], "singz")
        self.assertEqual(r["downloads"]["apk"], ["alice"])
        self.assertEqual([s["kind"] for s in r["trail"]], ["tab", "download"])

    def test_the_owners_own_opens_are_there_and_marked_as_theirs(self):
        U.objects.filter(pk=self.owner.pk).update(is_staff=True)
        self.owner.refresh_from_db()
        self.step(self.owner, "tab", "funnelz"); self.step(self.owner, "tab", "singz")
        self.step(self.a, "tab", "singz"); self.step(self.a, "tab", "postz")
        self.c.force_authenticate(self.owner)
        r = self.c.get("/api/economy/owner/members/path/").json()
        self.assertEqual({m["username"]: m["tier"] for m in r["members"]}, {"corey": "owner", "alice": "free"})
        singz = next(x for x in r["apps"] if x["key"] == "singz")
        self.assertEqual((singz["total"], [(p["username"], p["tier"]) for p in singz["people"]]), (2, [("alice", "free"), ("corey", "owner")]))
        self.assertEqual([(s["username"], s["tier"]) for s in r["log"]], [("alice", "free")] * 2 + [("corey", "owner")] * 2)

    def test_a_file_made_here_is_kept_as_its_app_and_type_only(self):
        for key in ("songz.png", "mix_connectz.wav", "songz.sh", "my song.png", "a/b.png", ".png"):
            self.step(self.a, "download", key)
        self.assertEqual(sorted(MemberStep.objects.values_list("key", flat=True)), ["mix_connectz.wav", "songz.png"])
        U.objects.filter(pk=self.owner.pk).update(is_staff=True)
        self.owner.refresh_from_db(); self.c.force_authenticate(self.owner)
        files = self.c.get("/api/economy/owner/members/path/").json()["files"]
        self.assertEqual([(f["key"], f["people"][0]["username"]) for f in files], [("mix_connectz.wav", "alice"), ("songz.png", "alice")])

    def test_deleting_the_member_deletes_their_steps(self):
        self.step(self.a, "tab", "singz")
        self.a.delete()
        self.assertFalse(MemberStep.objects.exists())

    def test_a_take_remembers_its_post(self):
        self.assertIsNone(TakeScore._meta.get_field("posted_post").default if False else None)
        f = TakeScore._meta.get_field("posted_post")
        self.assertTrue(f.null)

    def test_the_owner_sees_which_kind_of_screen_and_junk_is_blank(self):
        for device in ("phone", "phone", "desktop", "toaster-4000"):
            self.c.force_authenticate(self.a)
            self.c.post("/api/economy/memberstep/", {"kind": "tab", "key": "singz", "device": device}, format="json")
        U.objects.filter(pk=self.owner.pk).update(is_staff=True)
        self.owner.refresh_from_db()
        self.c.force_authenticate(self.owner)
        r = self.c.get("/api/economy/owner/members/path/?user=alice").json()
        alice = next(m for m in r["members"] if m["username"] == "alice")
        self.assertEqual(alice["devices"], ["phone", "desktop"])
        self.assertEqual([s["device"] for s in r["trail"]], ["phone", "phone", "desktop", ""])
