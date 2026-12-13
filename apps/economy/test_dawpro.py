from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .dawpro import KINDS
from .models import DawProUse, Membership, membership_for

U = get_user_model()
URL = "/api/economy/dawz/pro/"


def client(tier):
    u = U.objects.create_user(f"p_{tier}_{U.objects.count()}", password="pw12345!x")
    membership_for(u); Membership.objects.filter(user=u).update(tier=tier)
    c = APIClient(); c.force_authenticate(u)
    return c, u


def rec(c, kind="freeze"):
    return c.post(URL, {"kind": kind}, format="json")


class DawProTests(TestCase):
    def test_every_plan_may_edit_the_tier_only_sets_how_often(self):
        got = {t: client(t)[0].get(URL).data for t in ("free", "premium", "statz")}
        self.assertEqual([got[t]["limit"] for t in got], [3, 6, None])
        self.assertTrue(all(g["can"] for g in got.values()))
        self.assertEqual(got["free"]["next_limit"], 6)
        self.assertIs(got["statz"]["next_limit"], False)

    def test_free_gets_three_then_a_sentence_and_nothing_is_written(self):
        c, u = client("free")
        self.assertEqual([rec(c).status_code for _ in range(3)], [201] * 3)
        r = rec(c)
        self.assertEqual(r.status_code, 403)
        self.assertIn("3 of 3", r.data["detail"]); self.assertIn("Nothing was charged", r.data["detail"])
        self.assertEqual(DawProUse.objects.filter(user=u).count(), 3)

    def test_premium_six_and_statz_unlimited(self):
        c, _ = client("premium")
        self.assertEqual([rec(c).status_code for _ in range(7)], [201] * 6 + [403])
        s, _ = client("statz")
        self.assertEqual([rec(s, "pitch").status_code for _ in range(20)], [201] * 20)

    def test_unknown_kind_is_refused_and_unfreeze_is_not_a_kind(self):
        c, u = client("free")
        for bad in ("", "unfreeze", "heal", "nope"):
            self.assertEqual(rec(c, bad).status_code, 400)
        self.assertEqual(DawProUse.objects.filter(user=u).count(), 0)
        self.assertEqual(set(KINDS), {"consolidate", "freeze", "commit", "crossfade", "cuthits", "ripple", "tempo", "conform", "warp", "pitch"})

    def test_rolling_window_and_own_counts_and_login(self):
        c, u = client("free")
        for _ in range(3):
            rec(c)
        DawProUse.objects.filter(user=u).update(at=timezone.now() - timedelta(hours=25))
        self.assertEqual(c.get(URL).data["used"], 0)
        b, _ = client("free")
        self.assertEqual(b.get(URL).data["used"], 0)
        self.assertEqual(APIClient().get(URL).status_code, 401)


class PitchLadderTests(TestCase):
    def test_parts_of_a_semitone_are_point_three_six_and_one_two(self):
        from .catalog import limits_for
        self.assertEqual([limits_for(t)["daw_pitch_tenths"] for t in ("free", "premium", "statz")], [3, 6, None])
        self.assertIsNone(limits_for("debug")["daw_pitch_tenths"])

    def test_pitch_has_its_own_day(self):
        c, _ = client("free")
        for _ in range(3):
            rec(c, "freeze")
        self.assertEqual(rec(c, "freeze").status_code, 403)
        self.assertEqual([rec(c, "pitch").status_code for _ in range(4)], [201] * 3 + [403])
        g = c.get(URL).data
        self.assertEqual((g["left"], g["pitch"]["left"]), (0, 0))


class ConformKindTests(TestCase):
    """Beat Detective's Conform to grid is one of the day's Pro Tools edits, and its name fits the column."""

    def test_conform_is_counted_in_the_shared_pool(self):
        from .dawpro import used_since
        c, u = client("free")
        self.assertEqual(rec(c, "conform").status_code, 201)
        self.assertEqual(used_since(u), 1)
        self.assertEqual(used_since(u, kind="pitch"), 0)

    def test_a_warp_is_counted_in_the_same_pool(self):
        from .dawpro import used_since
        c, u = client("free")
        self.assertEqual(rec(c, "warp").status_code, 201)
        self.assertEqual(rec(c, "conform").status_code, 201)
        self.assertEqual(used_since(u), 2)

    def test_every_kind_fits_the_column(self):
        from .models import DawProUse
        width = DawProUse._meta.get_field("kind").max_length
        self.assertTrue(all(len(k) <= width for k in KINDS))
