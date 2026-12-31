"""SongZ, the marketability coach: what it asks the model, and the What if.

The word "marketability" is the easiest one in this app to dress a guess up in, so most of what is pinned here is
what it must NOT do: score a genre's size, predict streams, or show a What if that isn't the number's own arithmetic.
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.economy.instruments import INSTRUMENTS, extras_offered, prompt_for, rates_mix, scores_for
from apps.economy.models import TakeScore
from apps.economy.scorecard import build, what_if_target
from apps.economy.vocalcoach import strength_weighted_exact

SCORES = {"opening": 5, "replay": 7, "identity": 8, "clip": 6, "finish": 7}


def card(scores=None, app_key="songz", exact=None, **kw):
    s = scores or SCORES
    return build(s, exact=strength_weighted_exact(s) if exact is None else exact, app_key=app_key, **kw)


class PromptTests(SimpleTestCase):
    def setUp(self):
        self.p = prompt_for("songz", "Drill", "", "performer")

    def test_it_defines_every_part_it_asks_for(self):
        for key in INSTRUMENTS["songz"]["scores"]:
            self.assertIn(f'- "{key}":', self.p)

    def test_it_judges_a_song_in_its_own_lane_and_predicts_nothing(self):
        self.assertIn("MARKETABLE IS NOT MAINSTREAM", self.p)
        self.assertIn("NEVER PREDICT", self.p)
        self.assertIn("never guess who they are", self.p)

    def test_the_performance_rule_is_replaced_and_no_other_coach_gets_this_one(self):
        self.assertNotIn("Score the PERFORMANCE, not the recording", self.p)
        for key in INSTRUMENTS:
            if key != "songz":
                self.assertNotIn("MARKETABLE IS NOT MAINSTREAM", prompt_for(key, "Drill", "", "performer"), key)

    def test_the_recording_is_not_scored_twice(self):
        self.assertFalse(rates_mix("songz"))
        self.assertNotIn("clarity_mix", scores_for("songz", mix=True))

    def test_mainstream_appeal_stays_an_extra(self):
        self.assertIn("mainstream", extras_offered("songz"))
        self.assertNotIn("mainstream", scores_for("songz"))


class WhatIfTests(SimpleTestCase):
    def test_every_row_is_the_overalls_own_formula(self):
        w = card()["what_if"]
        self.assertEqual(w["now"], strength_weighted_exact(SCORES))
        self.assertTrue(w["rows"])
        for r in w["rows"]:
            self.assertEqual(r["to"], what_if_target(r["from"]))
            self.assertEqual(r["overall"], strength_weighted_exact({**SCORES, r["key"]: r["to"]}))
            self.assertGreater(r["overall"], w["now"])
            self.assertTrue(r["title"])

    def test_the_biggest_move_is_first_and_there_are_at_most_three(self):
        gains = [r["gain"] for r in card()["what_if"]["rows"]]
        self.assertEqual(gains, sorted(gains, reverse=True))
        self.assertLessEqual(len(gains), 3)

    def test_the_weakest_part_keeps_a_row_however_small_its_move(self):
        s = {**SCORES, "hookz": 8, "feelz": 7}
        rows = card(s)["what_if"]["rows"]
        self.assertEqual(len(rows), 3)
        self.assertIn("opening", [r["key"] for r in rows])

    def test_a_perfect_song_has_no_what_if(self):
        self.assertIsNone(card({k: 10 for k in SCORES})["what_if"])

    def test_a_number_the_parts_do_not_make_gets_none_rather_than_a_wrong_sum(self):
        exact = strength_weighted_exact(SCORES)
        self.assertIsNone(card({**SCORES, "wit": 10}, exact=exact)["what_if"])

    def test_only_songz_has_it_and_a_reference_listen_does_not(self):
        self.assertIsNone(card({"pitch": 5, "tone": 7}, app_key="singz")["what_if"])
        self.assertIsNone(card(advice=False)["what_if"])


class EndToEndTests(TestCase):
    def setUp(self):
        self.me = get_user_model().objects.create_user("artist", "a@e.com", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def test_a_song_is_scored_kept_and_carries_its_what_if(self):
        reply = {"score": 7, "scores": {**SCORES, "style_match": 8}, "hook_score": 8, "feelz_score": 7,
                 "strengths": ["the first line"], "fixes": ["cut four bars of the intro"], "verdict": "close"}
        resp = mock.Mock(status_code=200, text="")
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}
        song = SimpleUploadedFile("song.mp3", b"0" * 900, content_type="audio/mpeg")
        with mock.patch("apps.economy.vocalcoach._key", return_value="k"), \
                mock.patch("apps.economy.vocalcoach.generate_content", return_value=(resp, ["m"])):
            r = self.c.post("/api/songz/coach/", {"take": song, "genre": "Drill"}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body["card"]["what_if"]["now"], body["score_exact"])
        take = TakeScore.objects.get(user=self.me, app_key="songz")
        self.assertEqual(take.scores["opening"], 5)
        # The history rebuilds the same card, so the What if is the same there.
        history = self.c.get("/api/songz/progress/").json()
        self.assertIn(json.dumps(body["card"]["what_if"], sort_keys=True), json.dumps(history, sort_keys=True))

    def test_a_stranger_can_try_it_and_is_told_what_it_scores(self):
        r = APIClient().get("/api/songz/trial/")
        self.assertEqual(r.status_code, 200)
        doors = APIClient().get("/api/economy/trialdoorz/")
        self.assertContains(doors, "songz")
