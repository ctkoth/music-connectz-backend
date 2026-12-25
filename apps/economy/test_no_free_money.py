"""Money and memberships come from a payment. Two testing doors handed both out to anybody signed in until December 2026."""
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.economy.models import Membership, PaymentIntent, credit_funds, membership_for, wallet_for

User = get_user_model()


class NoFreeMoneyTests(APITestCase):
    def setUp(self):
        self.ann = User.objects.create_user("ann", password="pw12345!")
        self.boss = User.objects.create_superuser("boss", password="pw12345!")

    def test_a_member_cannot_credit_themselves(self):
        self.client.force_authenticate(user=self.ann)
        r = self.client.post("/api/economy/wallet/add/", {"amount_cents": 100000}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(wallet_for(self.ann).money_cents, 0)

    def test_a_member_cannot_claim_a_founding_seat(self):
        self.client.force_authenticate(user=self.ann)
        self.assertEqual(self.client.post("/api/economy/founding/claim/").status_code, 403)
        m = membership_for(self.ann)
        self.assertEqual((m.tier, m.lifetime), ("free", False))
        self.assertFalse(Membership.objects.filter(founding=True).exists())

    def test_the_owner_sees_who_was_credited_without_paying(self):
        paid = User.objects.create_user("paid")
        _, net = credit_funds(paid, 5000, note="Wallet funding (stripe)")
        PaymentIntent.objects.create(user=paid, provider="stripe", provider_ref="cs_1", amount_cents=5000, net_cents=net, status="completed")
        credit_funds(self.ann, 90000, note="Wallet funding (stripe)")        # the note is typed by the caller, so it proves nothing
        self.client.force_authenticate(user=self.boss)
        got = self.client.get("/api/economy/owner/purchases/").data["unpaid"]
        self.assertEqual([r["username"] for r in got], ["ann"])
        self.assertEqual(got[0]["cents"], wallet_for(self.ann).money_cents)
        self.assertEqual(self.client.post("/api/economy/wallet/add/", {"amount_cents": 100}, format="json").status_code, 200)
