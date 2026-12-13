"""Passive Energy — the rate the app has always stated, now actually paid.

`energy_rate_per_hour` shipped with reach and nothing ever credited it. The
profile published an hourly rate, the wallet never moved, and a StatZ member
with real reach sat at 0 ⚡ forever.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.models import (
    TIER_FREE,
    TIER_PREMIUM,
    TIER_STATZ,
    Transaction,
    energy_rate_per_hour,
    membership_for,
    settle_energy,
    wallet_for,
)

User = get_user_model()
PW = "hunter2hunter2"


class SettleEnergyTests(TestCase):
    """Energy is a day's allowance: use it or lose it, reset once per UTC day."""

    def setUp(self):
        self.user = User.objects.create_user("k", "k@e.com", PW)

    def rate_of(self, n):
        import apps.economy.models as m
        orig = m.energy_rate_per_hour
        m.energy_rate_per_hour = lambda user: n
        self.addCleanup(setattr, m, "energy_rate_per_hour", orig)

    def yesterday(self):
        w = wallet_for(self.user)
        w.energy_accrued_at = timezone.now() - timedelta(days=1)
        w.save(update_fields=["energy_accrued_at"])

    def test_the_first_touch_gives_the_days_amount(self):
        self.rate_of(2)
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_a_second_touch_the_same_day_changes_nothing(self):
        self.rate_of(2)
        settle_energy(self.user)
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_the_next_day_resets_it_does_not_add(self):
        self.rate_of(2)
        settle_energy(self.user)
        self.yesterday()
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_unspent_energy_expires(self):
        self.rate_of(2)
        settle_energy(self.user)
        w = wallet_for(self.user)
        w.energy = 500
        w.save(update_fields=["energy"])
        self.yesterday()
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_a_spent_day_comes_back_full(self):
        self.rate_of(2)
        settle_energy(self.user)
        w = wallet_for(self.user)
        w.energy = 0
        w.save(update_fields=["energy"])
        self.yesterday()
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_being_away_banks_nothing(self):
        self.rate_of(2)
        settle_energy(self.user)
        w = wallet_for(self.user)
        w.energy_accrued_at = timezone.now() - timedelta(days=30)
        w.save(update_fields=["energy_accrued_at"])
        self.assertEqual(settle_energy(self.user).energy, 48)

    def test_the_reset_is_written_to_logz(self):
        self.rate_of(3)
        settle_energy(self.user)
        row = Transaction.objects.filter(user=self.user, resource=Transaction.RES_ENERGY).first()
        self.assertEqual(row.amount, 72)
        self.assertIn("New day", row.note)


class EnergyRateByTierTests(TestCase):
    """Free = reach/10, Premium = reach/5, StatZ = reach/1."""

    def setUp(self):
        self.user = User.objects.create_user("r", "r@e.com", PW)
        import apps.economy.models as m
        orig = m.reach_median
        m.reach_median = lambda user: 100
        self.addCleanup(setattr, m, "reach_median", orig)

    def as_tier(self, tier):
        mem = membership_for(self.user)
        mem.tier = tier
        mem.save(update_fields=["tier", "updated_at"])

    def test_the_ladder_is_what_the_profile_advertises(self):
        self.as_tier(TIER_FREE)
        self.assertEqual(energy_rate_per_hour(self.user), 10)
        self.as_tier(TIER_PREMIUM)
        self.assertEqual(energy_rate_per_hour(self.user), 20)
        self.as_tier(TIER_STATZ)
        self.assertEqual(energy_rate_per_hour(self.user), 100)


class EnergyReachesTheClientTests(TestCase):
    """Settling in the model is worthless if no endpoint calls it."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("c", "c@e.com", PW)
        self.client.force_authenticate(self.user)
        import apps.economy.models as m
        orig = m.energy_rate_per_hour
        m.energy_rate_per_hour = lambda user: 9
        self.addCleanup(setattr, m, "energy_rate_per_hour", orig)

    def owed(self, hours):
        w = wallet_for(self.user)
        w.energy_accrued_at = timezone.now() - timedelta(days=1)
        w.save(update_fields=["energy_accrued_at"])

    def test_me_pays_it(self):
        self.assertEqual(self.client.get("/api/auth/me/").data["energy"], 216)   # 9 an hour, a day's worth
        self.owed(2)
        self.assertEqual(self.client.get("/api/auth/me/").data["energy"], 216)

    def test_the_wallet_screen_pays_it(self):
        resp = self.client.get("/api/economy/wallet/")
        self.assertEqual(resp.data["wallet"]["energy"], 216)

    def test_the_two_surfaces_agree(self):
        self.client.get("/api/auth/me/")
        self.owed(5)
        wallet = self.client.get("/api/economy/wallet/").data["wallet"]["energy"]
        me = self.client.get("/api/auth/me/").data["energy"]
        self.assertEqual(wallet, me)
