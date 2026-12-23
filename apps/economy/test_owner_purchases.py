from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import stripe_cancel
from .models import (MerchItem, MerchPurchase, PaymentIntent, StripeSubscription, Transaction, membership_for)

U = get_user_model()
URL = "/api/economy/owner/purchases/"


class OwnerPurchasesTests(TestCase):
    def setUp(self):
        self.owner = U.objects.create_user("boss", "boss@e.com", "pw", is_staff=True)
        self.a = U.objects.create_user("alice", "alice@e.com", "pw")
        self.b = U.objects.create_user("bob", "bob@e.com", "pw")
        m = membership_for(self.a); m.tier = "statz"; m.save()
        self.c = APIClient(); self.c.force_authenticate(self.owner)

    def test_only_the_owner_reads_it(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.c.force_authenticate(self.a)
        self.assertEqual(self.c.get(URL).status_code, 403)

    def test_who_bought_what_with_their_plan(self):
        stripe_cancel.remember(self.a, "cus_1", "sub_1", "statz_sub", amount_cents=1050, plan="month")
        PaymentIntent.objects.create(user=self.b, provider="stripe", provider_ref="p1", amount_cents=500, status="completed", completed_at=timezone.now())
        PaymentIntent.objects.create(user=self.b, provider="stripe", provider_ref="p2", amount_cents=900)     # never paid
        Transaction.objects.create(user=self.b, kind="purchase", amount_cents=-100, note="Bought 80 PromptZ 🏷️")
        item = MerchItem.objects.create(seller=self.a, title="Tee", price_cents=2000)
        MerchPurchase.objects.create(buyer=self.b, item=item, price_cents=2000, refunded=True)
        d = self.c.get(URL).data["members"]
        self.assertEqual([(m["username"], m["tier"], m["count"]) for m in d], [("bob", "free", 3), ("alice", "statz", 1)])
        self.assertEqual((d[1]["items"][0]["what"], d[1]["items"][0]["cents"]), ("StatZ plan, by the month", 1050))
        self.assertEqual([i["refunded"] for i in d[0]["items"] if i["kind"] == "merch"], [True])
        self.assertNotIn("email", str(self.c.get(URL).data))

    def test_an_old_plan_has_no_amount_and_is_never_called_free(self):
        stripe_cancel.remember(self.a, "cus_1", "sub_1", "premium_sub")
        self.assertIsNone(self.c.get(URL).data["members"][0]["items"][0]["cents"])

    def test_a_plan_bought_with_spinaz_shows_what_it_cost(self):
        from .models import Wallet, spend_spinaz, wallet_for
        wallet_for(self.b)
        Wallet.objects.filter(user=self.b).update(spinaz=900)
        spend_spinaz(self.b, 700, "Membership: Premium (month)", app_key="membershipz", target="plans")
        i = self.c.get(URL).data["members"][0]["items"][0]
        self.assertEqual((i["what"], i["spinaz"], i["cents"]), ("Membership: Premium (month)", 700, None))

    def test_a_replay_without_the_amount_does_not_blank_it(self):
        stripe_cancel.remember(self.a, "cus_1", "sub_1", "statz_sub", amount_cents=1500, plan="month")
        stripe_cancel.remember(self.a, "cus_1", "sub_1", "statz_sub")
        self.assertEqual(StripeSubscription.objects.get().amount_cents, 1500)

    def test_the_window_is_respected_and_the_owner_is_marked(self):
        stripe_cancel.remember(self.a, "c", "s1", "statz_sub")
        StripeSubscription.objects.update(created_at=timezone.now() - timedelta(days=60))
        stripe_cancel.remember(self.owner, "c", "s2", "statz_sub")
        self.assertEqual([(m["username"], m["tier"]) for m in self.c.get(URL + "?days=30").data["members"]], [("boss", "owner")])
        self.assertEqual([m["username"] for m in self.c.get(URL + "?days=90").data["members"]], ["alice", "boss"])

    def test_the_cost_does_not_grow_with_the_members(self):
        def cost():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                self.c.get(URL)
            return len(q)
        stripe_cancel.remember(self.a, "c", "s1", "statz_sub")
        one = cost()
        for i in range(6):
            u = U.objects.create_user(f"m{i}", f"m{i}@e.com", "pw"); membership_for(u)
            stripe_cancel.remember(u, "c", f"x{i}", "premium_sub")
        self.assertEqual(cost(), one)
