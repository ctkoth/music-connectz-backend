from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from . import crosspost, opusincluded
from .catalog import limits_for
from .gemini import _bill
from .models import CoachOpusUse, Membership, Transaction, membership_for, wallet_for

U = get_user_model()


def member(tier):
    u = U.objects.create_user(f"o_{tier}_{U.objects.count()}", password="pw12345!x")
    membership_for(u); Membership.objects.filter(user=u).update(tier=tier)
    return u


class OpusIncludedTests(TestCase):
    def test_the_numbers_are_free_none_premium_five_statz_twelve(self):
        self.assertEqual([limits_for(t)["coach_opus_monthly"] for t in ("free", "premium", "statz")], [0, 5, 12])
        self.assertIsNone(limits_for("debug")["coach_opus_monthly"])

    def test_only_opus_is_covered_and_only_while_some_are_left(self):
        u = member("premium")
        self.assertTrue(opusincluded.covers(u, "opus"))
        for e in ("haiku", "sonnet", "fable", None, ""):
            self.assertFalse(opusincluded.covers(u, e))
        for _ in range(5):
            opusincluded.record(u)
        self.assertFalse(opusincluded.covers(u, "opus"))
        self.assertEqual(opusincluded.state(u)["left"], 0)
        self.assertFalse(opusincluded.covers(member("free"), "opus"))

    def test_the_window_rolls_thirty_days(self):
        u = member("premium")
        for _ in range(5):
            opusincluded.record(u)
        CoachOpusUse.objects.filter(user=u).update(at=timezone.now() - timedelta(days=31))
        self.assertEqual(opusincluded.state(u)["used"], 0)
        self.assertTrue(opusincluded.covers(u, "opus"))

    def test_an_included_take_charges_no_promptz_and_says_so_in_the_ledger(self):
        u = member("premium")
        w = wallet_for(u); w.promptz = 50; w.save()
        self.assertEqual(_bill(u, note="Boss Take", count_daily=True, engine="opus", included=True), 0)
        self.assertEqual(wallet_for(u).promptz, 50)
        self.assertTrue(Transaction.objects.filter(user=u, note__contains="included in your plan").exists())

    def test_without_the_inclusion_opus_is_still_paid_for(self):
        u = member("premium")
        w = wallet_for(u); w.promptz = 50; w.save()
        _bill(u, note="Boss Take", count_daily=True, engine="opus")
        self.assertEqual(wallet_for(u).promptz, 50 - 3)    # Opus is 3 PromptZ

    def test_the_price_before_the_press_says_it_is_included_and_how_many_are_left(self):
        u = member("premium")
        opusincluded.record(u)
        with mock.patch("apps.economy.coach_think.coach_engine", return_value=("opus", {"name": "Opus", "emoji": ""})), \
             mock.patch("apps.economy.coach_think.has_key", return_value=True):
            p = crosspost.coach_price(u)
        self.assertTrue(p["free_today"]); self.assertTrue(p["affordable"])
        self.assertEqual((p["opus_included"]["left"], p["opus_included"]["limit"]), (4, 5))
        with mock.patch("apps.economy.coach_think.coach_engine", return_value=("sonnet", {"name": "Sonnet", "emoji": ""})), \
             mock.patch("apps.economy.coach_think.has_key", return_value=True):
            self.assertIsNone(crosspost.coach_price(u)["opus_included"])


class KeepsByDefaultTests(TestCase):
    def test_premium_and_statz_start_ticked_free_stays_opt_in(self):
        from rest_framework.test import APIClient
        got = {}
        for t in ("free", "premium", "statz"):
            u = member(t); c = APIClient(); c.force_authenticate(u)
            got[t] = c.get("/api/singz/coach/").data.get("keeps_by_default")
        self.assertEqual(got, {"free": False, "premium": True, "statz": True})
