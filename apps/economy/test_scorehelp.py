"""What the coach's scores mean is served with the numbers, and it says the same thing on every screen.

The scale is held to the coach's own prompt (instruments.THE SCALE), so the member reads the words the
coach was asked to score by. Every score key a take can carry has a sentence beside it, because a score
with no meaning is a number the member cannot act on.
"""
import pathlib

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import instruments
from apps.economy.instruments import INSTRUMENTS, WIT_KEYS, scores_for
from apps.economy.scorehelp import DESCRIBE, SCALE_HELP, SCALE_ROWS

User = get_user_model()


class ScoreHelpTests(TestCase):
    def test_every_score_a_take_can_carry_has_a_description(self):
        missing = set()
        for app in INSTRUMENTS:
            missing |= set(scores_for(app, lyrics=True, mix=True, extras=WIT_KEYS)) - set(DESCRIBE)
        self.assertEqual(missing, set(), "a score with no description is a number nobody can read")

    def test_every_description_is_one_plain_sentence_of_a_sane_length(self):
        for key, text in DESCRIBE.items():
            self.assertTrue(text.strip(), key)
            self.assertLessEqual(len(text), 160, key)

    def test_the_scale_runs_from_one_to_ten_in_order(self):
        self.assertEqual([r["range"] for r in SCALE_ROWS], ["10", "8–9", "7", "5–6", "3–4", "1–2"])
        self.assertTrue(all(r["text"].strip() for r in SCALE_ROWS))

    def test_six_is_normal_in_the_scale_exactly_as_the_coach_is_asked_to_read_it(self):
        prompt_source = pathlib.Path(instruments.__file__).read_text(encoding="utf-8")
        self.assertIn("6 is normal", prompt_source)
        band = next(r["text"] for r in SCALE_ROWS if r["range"] == "5–6")
        self.assertIn("6 is normal", band)


class ScoreHelpServedTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("scorer", "s@e.com", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def test_the_history_screen_carries_the_descriptions_and_the_scale(self):
        d = self.c.get("/api/rapz/progress/").json()
        self.assertEqual(d["describe"], DESCRIBE)
        self.assertEqual(d["scale"], SCALE_HELP)

    def test_the_coach_screen_carries_the_same_descriptions(self):
        d = self.c.get("/api/rapz/coach/").json()
        self.assertEqual(d["describe"], DESCRIBE)

    def test_the_front_door_carries_the_descriptions_too(self):
        # A stranger's first score is the one nobody can ask anybody about, so it has to say what it measures.
        d = APIClient().get("/api/rapz/trial/").json()
        self.assertEqual(d["describe"], DESCRIBE)
