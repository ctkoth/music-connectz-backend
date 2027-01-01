from django.test import SimpleTestCase

from . import skillheard as H
from .instruments import INSTRUMENTS
from .takescorez import read_of


class SkillHeardTests(SimpleTestCase):
    def test_every_coach_here_is_a_real_one_and_a_coach_without_a_list_is_not_asked(self):
        for app_key in H.HEARD:
            self.assertIn(app_key, INSTRUMENTS)
            self.assertIn('"skill_heard"', H.ask(app_key))
        self.assertEqual(H.ask("saxz"), "")
        self.assertIsNone(H.clean({"key": "trap", "confidence": 3}, "saxz"))

    def test_rapz_names_the_style_it_heard(self):
        got = H.clean({"key": "boom_bap", "confidence": 3, "why": "Dusty  drums,\nswung 90 BPM pocket"}, "rapz")
        self.assertEqual(got, {"key": "boom_bap", "label": "Boom Bap 🥁", "group": "Rapping", "why": "Dusty drums, swung 90 BPM pocket"})

    def test_unsure_or_off_the_list_shows_nothing(self):
        for raw in (None, "trap", [], {}, {"key": None}, {"key": ["trap"]}, {"key": "polka", "confidence": 3},
                    {"key": "trap", "confidence": 1}, {"key": "trap", "confidence": True}, {"key": "trap", "confidence": "3"},
                    {"key": "tenor", "confidence": 3}):
            self.assertIsNone(H.clean(raw, "rapz"), raw)

    def test_the_history_keeps_it_and_drops_junk(self):
        skill = H.clean({"key": "drill", "confidence": 2, "why": "Sliding 808s"}, "rapz")
        self.assertEqual(read_of({"skill_heard": skill})["skill_heard"], skill)
        for raw in (None, "drill", {"key": "drill"}, {"key": "drill", "group": "Singing"}, {"key": ["x"], "group": "Rapping"}):
            self.assertNotIn("skill_heard", read_of({"skill_heard": raw}), raw)

    def test_it_says_it_never_changes_a_score(self):
        self.assertIn("never changes any score", H.ask("rapz"))
