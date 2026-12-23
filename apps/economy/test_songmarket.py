from django.test import SimpleTestCase

from . import songmarket
from .instruments import INSTRUMENTS, prompt_for
from .models import _share_payload
from .takescorez import read_of

PLAN = {"pitch": "A late-night drill record with a hook you know by the second time.", "listeners": "People driving home at 1am.",
        "clip": {"start": "0:42", "why": "The hook lands with no setup."},
        "posts": [{"idea": f"Idea {i}", "caption": f"Caption {i}"} for i in range(5)], "first": None, "streams": 90000}


class SongMarketTests(SimpleTestCase):
    def test_only_what_we_asked_for_is_kept(self):
        out = songmarket.clean(PLAN)
        self.assertEqual(set(out), {"pitch", "listeners", "clip", "posts", "first", "note"})
        self.assertEqual(len(out["posts"]), songmarket.MAX_POSTS)
        self.assertEqual(out["first"], "")
        self.assertEqual(out["clip"]["start"], "0:42")

    def test_junk_gives_no_plan_and_never_raises(self):
        for raw in (None, [], "x", {}, {"posts": "x"}, {"posts": [1, {}, {"idea": 4}]}, {"pitch": "null"}, {"clip": {"start": "0:42"}}):
            self.assertEqual(songmarket.clean(raw), {}, raw)
        self.assertIsNone(songmarket.clean({"pitch": "p", "clip": {"start": "around the hook", "why": "x"}})["clip"])

    def test_a_long_caption_is_cut_between_words(self):
        cap = songmarket.clean({"posts": [{"idea": "i", "caption": "word " * 100}]})["posts"][0]["caption"]
        self.assertLessEqual(len(cap), songmarket.CAPTION_MAX + 1)
        self.assertTrue(cap.endswith("word…"))

    def test_only_the_song_coach_is_asked_and_it_is_told_not_to_predict(self):
        for key in INSTRUMENTS:
            p = prompt_for(key, "Drill", "", "performer")
            self.assertEqual('"marketing": {' in p, key == "songz", key)
        p = prompt_for("songz", "Drill", "", "performer")
        self.assertIn("Never predict", p)
        self.assertIn("buying plays", p)

    def test_the_history_keeps_it_and_a_share_card_never_carries_it(self):
        plan = songmarket.clean(PLAN)
        payload = {"verdict": "v", "score": 7, "marketing": plan}
        self.assertEqual(read_of(payload)["marketing"], plan)
        self.assertNotIn("marketing", read_of({"verdict": "v"}))
        self.assertNotIn("marketing", _share_payload(payload))
