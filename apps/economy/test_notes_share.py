"""SentenceZ: a note shared as a link, or posted to PostZ (notes_share.py)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import Membership, NoteShare, Post, WorkSave

User = get_user_model()
B = "/api/economy/works/sentencez/"


def put(c, wid, title, text, stamp=1):
    return c.put(f"{B}{wid}/", {"name": title, "data": {"title": title, "text": text}, "updated": stamp}, format="json")


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="writer", password="x-test-only-1")
        Membership.objects.update_or_create(user=self.me, defaults={"tier": "free"})
        self.c = APIClient(); self.c.force_login(self.me)


class LinkTests(Base):
    def test_share_makes_a_public_snapshot(self):
        put(self.c, "a", "Midnight", "first line\nsecond")
        r = self.c.post(f"{B}a/share/")
        self.assertEqual(r.status_code, 200)
        tok = r.data["link"]["token"]
        self.assertTrue(r.data["link"]["path"].endswith(tok))
        anon = APIClient().get(f"/api/economy/notes/s/{tok}/")
        self.assertEqual(anon.status_code, 200)
        self.assertEqual((anon.data["title"], anon.data["text"], anon.data["by"]), ("Midnight", "first line\nsecond", "writer"))
        self.assertEqual(NoteShare.objects.get().views, 1)

    def test_editing_changes_nothing_until_update(self):
        put(self.c, "a", "T", "old words"); tok = self.c.post(f"{B}a/share/").data["link"]["token"]
        put(self.c, "a", "T", "new words", stamp=2)
        self.assertEqual(APIClient().get(f"/api/economy/notes/s/{tok}/").data["text"], "old words")
        self.assertTrue(self.c.get(f"{B}a/share/").data["stale"])
        self.c.post(f"{B}a/share/")
        self.assertEqual(APIClient().get(f"/api/economy/notes/s/{tok}/").data["text"], "new words")
        self.assertFalse(self.c.get(f"{B}a/share/").data["stale"])

    def test_nothing_in_the_body_reaches_the_page(self):
        put(self.c, "a", "T", "real"); self.c.post(f"{B}a/share/", {"text": "FORGED", "title": "X"}, format="json")
        self.assertEqual(NoteShare.objects.get().text, "real")

    def test_empty_note_refused(self):
        put(self.c, "a", "T", "   ")
        self.assertEqual(self.c.post(f"{B}a/share/").status_code, 400)

    def test_take_down_trash_and_delete_end_it(self):
        put(self.c, "a", "T", "x"); tok = self.c.post(f"{B}a/share/").data["link"]["token"]
        self.c.delete(f"{B}a/share/")
        self.assertEqual(APIClient().get(f"/api/economy/notes/s/{tok}/").status_code, 404)
        tok = self.c.post(f"{B}a/share/").data["link"]["token"]
        self.c.delete(f"{B}a/")                                   # to the Trash
        self.assertEqual(APIClient().get(f"/api/economy/notes/s/{tok}/").status_code, 404)
        self.c.post(f"{B}a/restore/")
        self.assertEqual(APIClient().get(f"/api/economy/notes/s/{tok}/").status_code, 200)
        self.c.delete(f"{B}a/?forever=1")
        self.assertEqual(NoteShare.objects.count(), 0)

    def test_unknown_token_and_someone_elses_note(self):
        self.assertEqual(APIClient().get("/api/economy/notes/s/nope/").status_code, 404)
        put(self.c, "a", "T", "x")
        other = User.objects.create_user(username="other", password="x-test-only-1"); o = APIClient(); o.force_login(other)
        self.assertEqual(o.post(f"{B}a/share/").status_code, 404)
        self.assertEqual(o.get(f"{B}a/share/").status_code, 404)

    def test_the_plans_number_refuses_only_a_new_link(self):
        n = TIER_LIMITS["free"]["note_links"]
        for i in range(n):
            put(self.c, f"w{i}", "T", "x"); self.assertEqual(self.c.post(f"{B}w{i}/share/").status_code, 200)
        put(self.c, "extra", "T", "x")
        r = self.c.post(f"{B}extra/share/")
        self.assertEqual(r.status_code, 402); self.assertIn("stays up", r.data["detail"])
        self.assertEqual(self.c.post(f"{B}w0/share/").status_code, 200)         # an update is never refused
        self.c.delete(f"{B}w0/share/")
        self.assertEqual(self.c.post(f"{B}extra/share/").status_code, 200)
        self.assertEqual(self.c.get(f"{B}extra/share/").data["left"], 0)

    def test_the_ladder_rung(self):
        self.assertEqual([TIER_LIMITS[t]["note_links"] for t in ("free", "premium", "statz")], [6, 12, 24])


class PostTests(Base):
    def test_post_uses_the_stored_words(self):
        put(self.c, "a", "My verse", "line one\nline two")
        r = self.c.post(f"{B}a/post/", {"visibility": "public", "title": "FORGED", "description": "FORGED"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        p = Post.objects.get(pk=r.data["id"])
        self.assertEqual((p.title, p.description, p.author_id), ("My verse", "line one\nline two", self.me.id))

    def test_refused_before_anything_is_made(self):
        put(self.c, "a", "", "words")
        self.assertEqual(self.c.post(f"{B}a/post/").status_code, 400)
        put(self.c, "b", "T", "x" * 4001)
        r = self.c.post(f"{B}b/post/")
        self.assertEqual(r.status_code, 400); self.assertIn("4,000", r.data["detail"])
        self.assertEqual(Post.objects.count(), 0)
        self.assertFalse(self.c.get(f"{B}b/share/").data["post"]["ok"])

    def test_junk_visibility_is_public_and_private_is_kept(self):
        put(self.c, "a", "T", "x")
        self.assertEqual(Post.objects.get(pk=self.c.post(f"{B}a/post/", {"visibility": "weird"}, format="json").data["id"]).visibility, "public")
        put(self.c, "b", "T2", "x")
        self.assertEqual(Post.objects.get(pk=self.c.post(f"{B}b/post/", {"visibility": "private"}, format="json").data["id"]).visibility, "private")

    def test_somebody_elses_note(self):
        put(self.c, "a", "T", "x")
        other = User.objects.create_user(username="other", password="x-test-only-1"); o = APIClient(); o.force_login(other)
        self.assertEqual(o.post(f"{B}a/post/").status_code, 404)
