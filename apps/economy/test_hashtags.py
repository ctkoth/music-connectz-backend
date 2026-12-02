"""A writer's hashtags are sized and placed for the platform the post is going to. The platforms and their numbers
are the server's (`hashtags.HASHTAG_PLATFORMS`): a screen is served the list and never types one.

What the writer is asked for is pinned here, and so is what a member is told when a platform's own limit held the
count (the note). A count that changed without a reason is one nobody can check."""
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import hashtags as H
from . import sentencez as S
from .models import BodieZExercise, BodieZSession, BodieZSet, SentenceWork, TakeScore

User = get_user_model()

SEVEN_TAGS = "Hook line for the post.\n\n#one #two #three #four #five #six #seven"
SERVED = ["x", "ig", "tt", "fb", "yt"]
READ = {"verdict": "Locked in on the beat.", "strengths": ["Cadence"], "fixes": ["Land the last bar"],
        "exact": 6.2}


def member(name):
    return User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")


def reply(text):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    r.text = text
    return r


def finished(user):
    """A workout that has ended, so its writer has something true to write from (as test_bodiez does)."""
    sess = BodieZSession.objects.create(user=user)
    sess.started_at = timezone.now()
    sess.ended_at = sess.started_at
    sess.save(update_fields=["started_at", "ended_at"])
    return sess


class PlatformRuleTests(SimpleTestCase):
    def test_a_blank_count_on_a_platform_is_that_platforms_default(self):
        self.assertEqual(H.platform_count(None, "ig"), (3, ""))
        self.assertEqual(H.platform_count(None, "yt"), (3, ""))

    def test_a_count_past_a_platforms_own_limit_is_held_to_it_and_says_why(self):
        n, note = H.platform_count(9, "ig")
        self.assertEqual(n, 5)
        self.assertEqual(note, "Instagram takes up to 5 here.")
        self.assertEqual(H.platform_count(20, "yt")[0], 15)

    def test_a_platform_with_no_limit_takes_the_members_own_count(self):
        self.assertEqual(H.platform_count(9, "x"), (9, ""))
        self.assertEqual(H.platform_count(0, "tt"), (0, ""))

    def test_no_platform_is_the_count_as_given(self):
        self.assertEqual(H.platform_count(None, None), (None, ""))
        self.assertEqual(H.platform_count(4, "nope"), (4, ""))

    def test_junk_is_not_a_platform_and_a_case_or_space_slip_is_forgiven(self):
        self.assertEqual(H.clean_platform("IG "), "ig")
        self.assertIsNone(H.clean_platform("tiktok_maybe"))
        self.assertIsNone(H.clean_platform(None))

    def test_the_screens_list_is_the_table_in_order(self):
        served = H.hashtag_platform_list()
        self.assertEqual([p["key"] for p in served], SERVED)
        self.assertEqual(next(p for p in served if p["key"] == "ig")["limit"], 5)
        self.assertEqual(next(p for p in served if p["key"] == "ig")["default"], 3)


class HashtagLineTests(SimpleTestCase):
    def test_without_a_platform_the_line_is_the_one_it_always_was(self):
        line = S.hashtag_line(3)
        self.assertTrue(line.startswith("HASHTAGS: finish with exactly 3 hashtags, together on the last line"))
        self.assertNotIn("unbroken word", line)

    def test_with_a_platform_the_line_names_it_and_asks_for_one_word_tags(self):
        line = S.hashtag_line(5, "ig")
        self.assertTrue(line.startswith("HASHTAGS for Instagram: finish with exactly 5 hashtags"))
        self.assertIn("Each is one unbroken word: no spaces or punctuation inside it.", line)

    def test_zero_is_no_hashtags_whatever_the_platform(self):
        self.assertEqual(S.hashtag_line(0, "yt"), "HASHTAGS: use no hashtags at all.")


class WriterHashtagTests(TestCase):
    def setUp(self):
        self.u = member("tagger")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def _write(self, body):
        seen = {}

        def fake(kind, req, **kw):
            seen["prompt"] = req["contents"][0]["parts"][0]["text"]
            return reply(SEVEN_TAGS), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.c.post("/api/economy/sentencez/", body, format="json")
        return r, seen

    def test_a_platform_sets_the_count_asked_for_and_the_reply_is_held_to_it(self):
        r, seen = self._write({"kind": "caption", "topic": "a new single", "hashtag_platform": "ig"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("HASHTAGS for Instagram: finish with exactly 3 hashtags", seen["prompt"])
        self.assertEqual(r.data["hashtags"], {"asked": 3, "got": 3, "platform": "ig", "note": ""})
        self.assertTrue(r.data["text"].endswith("#one #two #three"))
        self.assertEqual(SentenceWork.objects.get().inputs["hashtag_platform"], "ig")

    def test_a_count_past_the_limit_is_held_to_it_and_the_note_says_why(self):
        r, seen = self._write({"kind": "post", "topic": "a new single", "hashtags": 9, "hashtag_platform": "ig"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["hashtags"]["asked"], 5)
        self.assertEqual(r.data["hashtags"]["note"], "Instagram takes up to 5 here.")
        self.assertEqual(SentenceWork.objects.get().inputs["hashtags"], 5)

    def test_without_a_platform_nothing_about_hashtags_changes(self):
        r, seen = self._write({"kind": "post", "topic": "a new single"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn("HASHTAGS", seen["prompt"])
        self.assertNotIn("hashtags", r.data)

    def test_a_platform_on_a_kind_with_no_hashtags_is_ignored(self):
        r, seen = self._write({"kind": "poem", "topic": "a new single", "hashtag_platform": "ig"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn("HASHTAGS", seen["prompt"])
        self.assertNotIn("hashtags", r.data)

    def test_a_take_written_up_takes_the_platform_too(self):
        take = TakeScore.objects.create(user=self.u, app_key="rapz", overall=6, genre="Trap",
                                        scores={"flow": 6, "punchlines": 4}, weakest="punchlines", read=READ)
        seen = {}

        def fake(kind, req, **kw):
            seen["prompt"] = req["contents"][0]["parts"][0]["text"]
            return reply("Got a 6 from the AI coach.\n\n#a #b #c #d"), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.c.post("/api/economy/sentencez/", {"kind": "post", "take_id": take.pk,
                                                       "hashtag_platform": "yt"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("HASHTAGS for YouTube: finish with exactly 3 hashtags", seen["prompt"])
        self.assertEqual(r.data["hashtags"], {"asked": 3, "got": 3, "platform": "yt", "note": ""})

    def test_the_screen_is_served_the_platforms(self):
        d = self.c.get("/api/economy/sentencez/").data
        self.assertEqual([p["key"] for p in d["hashtag_platforms"]], SERVED)


class PromoHashtagTests(TestCase):
    def setUp(self):
        self.u = member("promoter")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def test_a_promo_post_takes_the_platform(self):
        take = TakeScore.objects.create(user=self.u, app_key="rapz", overall=6, genre="Trap",
                                        scores={"flow": 6, "punchlines": 4}, weakest="punchlines", read=READ)
        seen = {}

        def fake(kind, req, **kw):
            seen["prompt"] = req["contents"][0]["parts"][0]["text"]
            return reply(SEVEN_TAGS), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.c.post(f"/api/rapz/take/{take.pk}/promo/", {"kind": "post", "hashtag_platform": "ig"},
                            format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("HASHTAGS for Instagram: finish with exactly 3 hashtags", seen["prompt"])
        self.assertEqual(r.data["hashtags"], {"asked": 3, "got": 3, "platform": "ig", "note": ""})


class WorkoutWriterHashtagTests(TestCase):
    def setUp(self):
        self.u = member("workout")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")
        self.sess = finished(self.u)
        BodieZSet.objects.create(session=self.sess, exercise=bench, set_number=1, reps=8, weight_kg=60)

    def test_the_workout_writer_is_served_the_platforms(self):
        d = self.c.get(f"/api/economy/bodiez/sessions/{self.sess.id}/write/").data
        self.assertEqual([p["key"] for p in d["hashtag_platforms"]], SERVED)

    def test_a_platform_reaches_the_workout_writer(self):
        seen = {}

        def fake(kind, req, **kw):
            seen["prompt"] = req["contents"][0]["parts"][0]["text"]
            return reply(SEVEN_TAGS), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.c.post(f"/api/economy/bodiez/sessions/{self.sess.id}/write/",
                            {"kind": "post", "hashtag_platform": "ig"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("HASHTAGS for Instagram: finish with exactly 3 hashtags", seen["prompt"])
        self.assertEqual(r.data["hashtags"], {"asked": 3, "got": 3, "platform": "ig", "note": ""})


class ServedToTheTakeScreensTests(TestCase):
    def setUp(self):
        self.u = member("takescreens")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def test_a_take_list_is_served_the_platforms_with_it(self):
        TakeScore.objects.create(user=self.u, app_key="singz", overall=7)
        d = self.c.get("/api/singz/progress/").data
        self.assertEqual([p["key"] for p in d["hashtag_platforms"]], SERVED)
