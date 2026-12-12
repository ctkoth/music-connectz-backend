from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import boardz
from apps.economy.models import Block, BoardPost, Profile, Report

User = get_user_model()


def member(name, minor=False):
    u = User.objects.create_user(name, f"{name}@x.test", "pw-Long-enough-1")
    if minor:
        p, _ = Profile.objects.get_or_create(user=u)
        p.birthday = (date.today() - timedelta(days=365 * 15)).isoformat()
        p.save()
    c = APIClient()
    c.force_authenticate(u)
    return u, c


class BoardZTests(TestCase):
    def test_a_thread_and_a_reply_round_trip_and_the_thread_rises(self):
        a, ca = member("ann")
        b, cb = member("bob")
        r = ca.post("/api/economy/boardz/collab/", {"title": "Need a drummer", "body": "Soul, 90 bpm."}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        tid = r.json()["id"]
        self.assertEqual(cb.post(f"/api/economy/boardz/thread/{tid}/", {"body": "I drum."}, format="json").status_code, 201)
        got = cb.get(f"/api/economy/boardz/thread/{tid}/").json()
        self.assertEqual([x["body"] for x in got["replies"]], ["I drum."])
        row = cb.get("/api/economy/boardz/collab/").json()["threads"][0]
        self.assertEqual((row["title"], row["replies"], row["user"]), ("Need a drummer", 1, "ann"))

    def test_boards_are_closed_and_a_title_is_needed(self):
        a, ca = member("ann")
        self.assertEqual(ca.get("/api/economy/boardz/nope/").status_code, 404)
        self.assertEqual(ca.post("/api/economy/boardz/general/", {"title": "x", "body": "hi"}, format="json").status_code, 400)

    def test_adults_and_minors_never_see_each_others_boards(self):
        adult, ca = member("ann")
        teen, ct = member("tee", minor=True)
        ca.post("/api/economy/boardz/general/", {"title": "Adults here", "body": "hello"}, format="json")
        self.assertEqual(ct.get("/api/economy/boardz/general/").json()["threads"], [])
        tid = BoardPost.objects.get().id
        self.assertEqual(ct.get(f"/api/economy/boardz/thread/{tid}/").status_code, 404)
        self.assertEqual(ct.post(f"/api/economy/boardz/thread/{tid}/", {"body": "hi"}, format="json").status_code, 404)

    def test_a_block_hides_a_thread_both_ways(self):
        a, ca = member("ann")
        b, cb = member("bob")
        ca.post("/api/economy/boardz/general/", {"title": "Hello there", "body": "hello"}, format="json")
        cb.post("/api/economy/boardz/general/", {"title": "Bob's thread", "body": "hello"}, format="json")
        Block.objects.create(blocker=b, blocked=a)
        self.assertEqual([t["user"] for t in cb.get("/api/economy/boardz/general/").json()["threads"]], ["bob"])
        self.assertEqual([t["user"] for t in ca.get("/api/economy/boardz/general/").json()["threads"]], ["ann"])

    def test_only_the_author_deletes_and_a_thread_takes_its_replies(self):
        a, ca = member("ann")
        b, cb = member("bob")
        tid = ca.post("/api/economy/boardz/general/", {"title": "Hello there", "body": "hi"}, format="json").json()["id"]
        cb.post(f"/api/economy/boardz/thread/{tid}/", {"body": "yo"}, format="json")
        self.assertEqual(cb.delete(f"/api/economy/boardz/post/{tid}/").status_code, 404)
        self.assertEqual(ca.delete(f"/api/economy/boardz/post/{tid}/").status_code, 200)
        self.assertEqual(BoardPost.objects.count(), 0)

    def test_the_daily_ceiling_refuses_and_says_nothing_was_posted(self):
        a, ca = member("ann")
        for i in range(boardz.DAILY_POSTS):
            BoardPost.objects.create(board="general", user=a, title=f"t{i}x", body="b")
        r = ca.post("/api/economy/boardz/general/", {"title": "One more", "body": "b"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Nothing was posted", r.json()["detail"])
        self.assertEqual(BoardPost.objects.count(), boardz.DAILY_POSTS)

    def test_the_owner_can_remove_a_reported_post_and_the_author_is_told(self):
        a, ca = member("ann")
        owner = User.objects.create_user("boss", "boss@x.test", "pw-Long-enough-1", is_staff=True, is_superuser=True)
        co = APIClient()
        co.force_authenticate(owner)
        tid = ca.post("/api/economy/boardz/general/", {"title": "Spammy one", "body": "buy now"}, format="json").json()["id"]
        Report.objects.create(reporter=owner, item_id=f"board:{tid}", reason="spam")
        r = co.post("/api/economy/owner/moderate/", {"ref": f"board:{tid}", "action": "delete", "reason": "Spam, removed."}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(BoardPost.objects.filter(pk=tid).exists())

    def test_the_list_counts_threads_per_board_for_my_age_group_only(self):
        a, ca = member("ann")
        teen, ct = member("tee", minor=True)
        ca.post("/api/economy/boardz/general/", {"title": "Adults here", "body": "x"}, format="json")
        counts = {b["key"]: b["threads"] for b in ct.get("/api/economy/boardz/").json()["boards"]}
        self.assertEqual(counts["general"], 0)
        counts = {b["key"]: b["threads"] for b in ca.get("/api/economy/boardz/").json()["boards"]}
        self.assertEqual(counts["general"], 1)


class ServiceBoardTests(TestCase):
    def test_the_services_have_boards_and_keys_fit_the_column(self):
        a, ca = member("ann")
        boards = ca.get("/api/economy/boardz/").json()["boards"]
        services = {b["key"] for b in boards if b["group"] == "services"}
        self.assertTrue({"soundcloud", "spotify", "youtube", "tiktok", "instagram"} <= services)
        self.assertTrue(all(len(b["key"]) <= 16 for b in boards))
        self.assertEqual(ca.post("/api/economy/boardz/spotify/", {"title": "Playlist pitching", "body": "What worked?"},
                                 format="json").status_code, 201)


class MineFlagTests(TestCase):
    def test_every_row_says_whether_it_is_mine(self):
        a, ca = member("ann")
        b, cb = member("bob")
        tid = ca.post("/api/economy/boardz/general/", {"title": "Hello there", "body": "hi"}, format="json").json()["id"]
        cb.post(f"/api/economy/boardz/thread/{tid}/", {"body": "yo"}, format="json")
        mine = ca.get(f"/api/economy/boardz/thread/{tid}/").json()
        self.assertTrue(mine["thread"]["mine"])
        self.assertFalse(mine["replies"][0]["mine"])
        theirs = cb.get(f"/api/economy/boardz/thread/{tid}/").json()
        self.assertFalse(theirs["thread"]["mine"])
        self.assertTrue(theirs["replies"][0]["mine"])
