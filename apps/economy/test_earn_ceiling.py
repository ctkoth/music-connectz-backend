from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.economy.models import (EARN_ENERGY_DAILY_CEILING, award_energy, earn_energy, earned_energy_today,
                                 wallet_for)

User = get_user_model()


class EarnCeilingTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("e", "e@e.com", "hunter2hunter2")
        wallet_for(self.u)

    def test_earning_stops_at_the_ceiling_and_says_what_landed(self):
        self.assertEqual(earn_energy(self.u, EARN_ENERGY_DAILY_CEILING - 3, "x"), EARN_ENERGY_DAILY_CEILING - 3)
        self.assertEqual(earn_energy(self.u, 10, "x"), 3)
        self.assertEqual(earn_energy(self.u, 10, "x"), 0)
        self.assertEqual(earned_energy_today(self.u), EARN_ENERGY_DAILY_CEILING)

    def test_a_reset_or_refund_does_not_use_up_the_ceiling(self):
        award_energy(self.u, 500, "New day")
        self.assertEqual(earned_energy_today(self.u), 0)
        self.assertEqual(earn_energy(self.u, 5, "x"), 5)

    def test_the_wallet_only_gets_what_landed(self):
        before = wallet_for(self.u).energy
        earn_energy(self.u, EARN_ENERGY_DAILY_CEILING + 50, "x")
        self.assertEqual(wallet_for(self.u).energy, before + EARN_ENERGY_DAILY_CEILING)


class EarnListStatesTheCeilingTests(TestCase):
    def test_the_ceiling_is_on_the_earn_list_before_anything_is_done(self):
        from rest_framework.test import APIClient
        u = User.objects.create_user("l", "l@e.com", "hunter2hunter2")
        c = APIClient()
        c.force_authenticate(u)
        earn_energy(u, 30, "x")
        d = c.get("/api/economy/earn/").json()["earn_ceiling"]
        self.assertEqual(d["daily"], EARN_ENERGY_DAILY_CEILING)
        self.assertEqual(d["left"], EARN_ENERGY_DAILY_CEILING - 30)
