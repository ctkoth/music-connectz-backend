from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from . import energy_buy
from .models import Transaction, wallet_for


class EnergyBuyTests(APITestCase):
    def setUp(self):
        self.u = get_user_model().objects.create_user("eb1", password="x")
        self.client.force_authenticate(self.u)

    def fund(self, cents):
        w = wallet_for(self.u); w.money_cents = cents; w.energy = 0; w.save()

    def test_a_hundred_costs_eighty_cents(self):
        self.fund(1000)
        r = self.client.post("/api/economy/energy/buy/", {"energy": 500}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["paid_cents"], 400)
        w = wallet_for(self.u); w.refresh_from_db()
        self.assertEqual((w.money_cents, w.energy), (600, 500))

    def test_both_halves_are_in_logz(self):
        self.fund(1000)
        self.client.post("/api/economy/energy/buy/", {"energy": 100}, format="json")
        rows = {(t.resource, t.amount) for t in Transaction.objects.filter(user=self.u)}
        self.assertIn((Transaction.RES_MONEY, -80), rows)
        self.assertIn((Transaction.RES_ENERGY, 100), rows)

    def test_a_short_balance_moves_nothing(self):
        self.fund(79)
        r = self.client.post("/api/economy/energy/buy/", {"energy": 100}, format="json")
        self.assertEqual(r.status_code, 402)
        w = wallet_for(self.u); w.refresh_from_db()
        self.assertEqual((w.money_cents, w.energy), (79, 0))
        self.assertFalse(Transaction.objects.filter(user=self.u).exists())

    def test_only_whole_hundreds_within_bounds(self):
        self.fund(10**6)
        for bad in (0, 50, 150, 10_100, -100, "x", None):
            r = self.client.post("/api/economy/energy/buy/", {"energy": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        w = wallet_for(self.u); w.refresh_from_db()
        self.assertEqual(w.money_cents, 10**6)

    def test_the_quote_states_price_and_the_topup_alternative(self):
        self.fund(1000)
        q = self.client.get("/api/economy/energy/buy/").data
        self.assertEqual((q["cents_per_100"], q["affordable_energy"]), (80, 1200))
        self.assertFalse(q["topup"]["better"])          # Free: 100 ⚡ a dollar < 125 ⚡ a dollar

    def test_spinaz_is_not_sold_here(self):
        # Corey: only Energy is sold cheaper. Nothing in this module may mint SpinaZ.
        import inspect
        src = inspect.getsource(energy_buy)
        code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("#", '"""')))
        self.assertNotIn("award_spinaz", code)
        self.assertNotIn("spinaz=", code)
