"""The mood of a SONG: declared by the artist, filterable, and never a measurement.

(`moods.py` is how a LISTENER felt. This is what the artist says the piece is.)"""
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import moods, songmoods
from apps.economy.models import Post

User = get_user_model()


class Declared(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("artist", "a@e.com", "pw-Long-enough-1")
        self.v = User.objects.create_user("viewer", "v@e.com", "pw-Long-enough-1")
        self.c = APIClient(); self.c.force_authenticate(self.a)
        self.vc = APIClient(); self.vc.force_authenticate(self.v)

    def post(self, title, mood):
        return self.c.post("/api/economy/postz/", {"title": title, "genre": "pop", "moods": mood}, format="json")

    def feed(self, query=""):
        return [p["title"] for p in self.vc.get("/api/economy/postz/" + query).json()["posts"]]

    def test_up_to_three_valid_moods_are_kept_and_the_rest_dropped_never_refused(self):
        r = self.post("t1", ["cozy", "FIRE", "nonsense", "cozy", "sad", "happy"])
        self.assertEqual(r.status_code, 201, getattr(r, "data", None))
        self.assertEqual([m["key"] for m in r.json()["post"]["moods"]] if "post" in r.json() else [m["key"] for m in r.json()["moods"]],
                         ["cozy", "fire", "sad"])

    def test_the_post_serves_the_emoji_and_label(self):
        self.post("t1", ["cozy"])
        m = self.vc.get("/api/economy/postz/").json()["posts"][0]["moods"][0]
        self.assertEqual((m["key"], m["emoji"], m["label"]), ("cozy", "☕", "Cozy"))

    def test_a_post_with_no_mood_serves_an_empty_list(self):
        self.post("plain", [])
        self.assertEqual(self.vc.get("/api/economy/postz/").json()["posts"][0]["moods"], [])

    def test_the_filter_shows_only_that_mood_and_an_unknown_one_filters_nothing(self):
        self.post("cozy song", ["cozy"]); self.post("sad song", ["sad"]); self.post("none", [])
        self.assertEqual(self.feed("?mood=cozy"), ["cozy song"])
        self.assertEqual(sorted(self.feed("?mood=sad")), ["sad song"])
        self.assertEqual(sorted(self.feed("?mood=vibes")), ["cozy song", "none", "sad song"])
        self.assertEqual(sorted(self.feed()), ["cozy song", "none", "sad song"])

    def test_a_key_is_not_matched_inside_another(self):
        self.post("fire", ["fire"])
        self.assertEqual(self.feed("?mood=sad"), [])

    def test_the_filter_never_changes_the_order(self):
        self.post("first", ["cozy"]); self.post("second", ["cozy"]); self.post("third", ["sad"])
        self.assertEqual(self.feed("?mood=cozy"), [t for t in self.feed() if t in ("first", "second")])

    def test_the_artist_can_change_it_after(self):
        pid = Post.objects.create(author=self.a, title="old", genre="x").id
        r = self.c.post("/api/economy/postz/", {"edit_id": pid, "title": "old", "moods": ["hyped"]}, format="json")
        self.assertIn(r.status_code, (200, 201), getattr(r, "data", None))
        self.assertEqual(Post.objects.get(id=pid).moods, "|hyped|", (r.status_code, r.content[:300]))


class NeverAMeasurement(TestCase):
    def test_every_stored_form_fits_the_column(self):
        longest = sorted(moods.KEYS, key=len)[-3:]
        self.assertLessEqual(len(songmoods.pack(longest)), Post._meta.get_field("moods").max_length)

    def test_no_ranking_royalty_or_price_module_reads_it(self):
        allowed = {"songmoods.py", "postz.py", "models.py"}
        for f in Path(__file__).parent.glob("*.py"):
            if f.name.startswith("test_") or f.name in allowed or f.name.startswith("0"):
                continue
            self.assertNotRegex(f.read_text(encoding="utf-8", errors="ignore"), r"\bsongmoods\b", f.name)

    def test_the_listener_reaction_table_is_not_touched_here(self):
        self.assertNotIn("MoodReaction", Path(songmoods.__file__).read_text())
