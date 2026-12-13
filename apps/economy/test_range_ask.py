"""If a take sounds like a different range from the member's usual, ASK whether it is them. Never assume and never exclude.

Pinned, because this is the place where "intuition" could turn into a number derived from nothing:

  1. **It is a question with its reason, and the take still counts** until the member answers.
  2. **There has to be a usual first**: a declared range, or enough takes with one class clearly leading. With neither, no question.
  3. **Neighbouring classes are the coach's reading noise**, not a different voice: only a gap of two or more asks.
  4. **Yes settles it for good, No uses the existing Not me**, and neither changes anything else.
  5. **A list reads the baseline once** — the member's history must not cost a query per row.
"""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from . import takescorez as T
from .models import InstrumentProfile, TakeScore
from .test_takescorez import member

User = get_user_model()


def take(user, cls, **kw):
    return TakeScore.objects.create(user=user, app_key="singz", scores={"pitch": 7, "tone": 7}, overall=7,
                                    weakest="pitch", range_class=cls, low_note="C3", high_note="C5", **kw)


class RangeAskTests(TestCase):
    def setUp(self):
        self.u = member("rangeask")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def _usual(self, cls="baritone", n=5):
        for _ in range(n):
            take(self.u, cls)

    def test_a_far_range_asks_with_its_reason_and_the_take_still_counts(self):
        self._usual()
        odd = take(self.u, "soprano")
        q = T.range_check(self.u, "singz", odd)
        self.assertIsNotNone(q)
        self.assertEqual((q["heard"], q["usual"], q["basis"]), ("soprano", "baritone", "takes"))
        self.assertIn("Soprano", q["question"])
        self.assertIn("Baritone", q["question"])
        self.assertIn("5 of your last 5 takes", q["question"])
        self.assertIn("Until you answer, it counts", q["note"])
        self.assertEqual(self.c.get("/api/singz/progress/").data["total_takes"], 6)      # nothing was excluded

    def test_there_is_no_usual_without_enough_takes_or_a_clear_lead(self):
        take(self.u, "baritone"); take(self.u, "baritone")
        self.assertIsNone(T.usual_range(self.u, "singz"))                                  # too few
        for cls in ("soprano", "tenor", "alto"):
            take(self.u, cls)
        self.assertIsNone(T.usual_range(self.u, "singz"))                                  # 2 of 5 is not a habit
        self.assertIsNone(T.range_check(self.u, "singz", take(self.u, "soprano")))

    def test_a_declared_range_is_the_usual_even_with_no_history(self):
        InstrumentProfile.objects.update_or_create(user=self.u, app_key="singz", defaults={"confirmed_range": "tenor"})
        q = T.range_check(self.u, "singz", take(self.u, "soprano"))
        self.assertEqual(q["basis"], "declared")
        self.assertIn("declared", q["question"])

    def test_neighbouring_classes_are_noise_and_do_not_ask(self):
        self._usual("baritone")
        self.assertIsNone(T.range_check(self.u, "singz", take(self.u, "tenor")))          # one step
        self.assertIsNone(T.range_check(self.u, "singz", take(self.u, "baritone")))
        self.assertIsNotNone(T.range_check(self.u, "singz", take(self.u, "countertenor")))  # three steps

    def test_yes_settles_it_and_no_is_not_me(self):
        self._usual()
        odd = take(self.u, "soprano")
        self.c.post(f"/api/singz/take/{odd.pk}/mine/", {"mine": True}, format="json")
        odd.refresh_from_db()
        self.assertTrue(odd.range_ok)
        self.assertIsNone(T.range_check(self.u, "singz", odd))                             # not asked again
        odd2 = take(self.u, "soprano")
        self.c.post(f"/api/singz/take/{odd2.pk}/mine/", {"mine": False}, format="json")
        self.assertEqual(self.c.get("/api/singz/progress/?takes=all").data["total_takes"], 6)   # 5 + the confirmed one

    def test_the_history_flags_the_row_and_a_confirmed_or_left_out_take_is_not_asked(self):
        self._usual()
        odd = take(self.u, "soprano")
        rows = {r["id"]: r for r in self.c.get("/api/singz/progress/?takes=all").data["takes"]}
        self.assertIsNotNone(rows[odd.pk]["range_check"])
        self.assertEqual(sum(1 for r in rows.values() if r["range_check"]), 1)

    def test_a_list_reads_the_baseline_once_not_per_row(self):
        self._usual(n=4)
        for _ in range(3):
            take(self.u, "soprano", range_ok=True)
        with CaptureQueriesContext(connection) as few:
            self.c.get("/api/singz/progress/?takes=all")
        for _ in range(8):
            take(self.u, "baritone")
        with CaptureQueriesContext(connection) as many:
            self.c.get("/api/singz/progress/?takes=all")
        self.assertLessEqual(len(many) - len(few), 4, "a per-row query crept in")

    def test_an_instrument_with_no_ranges_never_asks(self):
        TakeScore.objects.create(user=self.u, app_key="drumz", scores={"groove": 7}, overall=7, range_class="soprano")
        self.assertIsNone(T.usual_range(self.u, "drumz"))


class FreshResultTests(TestCase):
    """The question rides the coach's own answer, through the real endpoint (that path swallows its errors, so a unit test of the
    helper alone would not notice it broke)."""

    def setUp(self):
        from .models import TIER_STATZ, membership_for, wallet_for
        self.u = member("rangefresh")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        m = membership_for(self.u); m.tier = TIER_STATZ; m.save()
        w = wallet_for(self.u); w.money_cents = 100000; w.save()

    def _score(self, range_text):
        from unittest.mock import patch
        from .test_vocalcoach import GOOD, fake_gemini, take as wav
        with patch("apps.economy.vocalcoach._key", return_value="k"), \
             patch("apps.economy.gemini.requests.post", return_value=fake_gemini({**GOOD, "range_profile": range_text})):
            return self.c.post("/api/singz/coach/", {"take": wav(), "genre": "R&B", "range": "tenor", "difficulty": "builder"},
                               format="multipart")

    def test_a_far_range_on_the_fresh_result_asks_and_the_take_is_counted(self):
        for _ in range(5):
            take(self.u, "baritone")
        r = self._score("Reads Soprano, C5 to A6.")
        self.assertEqual(r.status_code, 200, r.content)
        ask = r.data["range_check"]
        self.assertIsNotNone(ask)
        self.assertEqual(ask["id"], r.data["take_score_id"])
        self.assertEqual(ask["heard"], "soprano")
        self.assertEqual(TakeScore.objects.filter(user=self.u).count(), 6)            # counted until answered

    def test_a_range_near_the_usual_asks_nothing(self):
        for _ in range(5):
            take(self.u, "baritone")
        r = self._score("Reads Tenor, C3 to A4.")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.data["range_check"])

    def test_with_no_history_there_is_no_usual_and_nothing_to_ask(self):
        r = self._score("Reads Soprano, C5 to A6.")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.data["range_check"])
