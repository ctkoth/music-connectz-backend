"""Money and memberships come from a payment. Two testing doors handed both out to anybody signed in until December 2026."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings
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


class AddingMoneyTests(APITestCase):
    def setUp(self):
        self.ann = User.objects.create_user("ann", password="pw12345!")
        self.client.force_authenticate(user=self.ann)

    def test_what_a_dollar_becomes_is_said_first_and_is_what_happens(self):
        from apps.economy.payments import _complete_intent
        c = self.client.get("/api/economy/checkout/config/").data
        pi = PaymentIntent.objects.create(user=self.ann, provider="stripe", provider_ref="cs_9", amount_cents=2000)
        before = wallet_for(self.ann).energy
        _complete_intent(pi)
        _complete_intent(pi)                                            # a replayed webhook
        w = wallet_for(self.ann)
        self.assertEqual(w.money_cents, 2000 - round(2000 * c["fee_rate"]))
        self.assertEqual(w.energy - before, 2000 * c["energy_per_cent"])

    @override_settings(STRIPE_SECRET_KEY="sk_test_x", FRONTEND_URL="https://site.test")
    def test_paying_lands_back_on_the_screen_you_left_and_nowhere_else(self):
        for back, want in (("beat", "https://site.test/beat?"), ("", "https://site.test/?"), ("//evil.com", "https://site.test/?"),
                           ("https://evil.com", "https://site.test/?"), ("a?b=c", "https://site.test/?")):
            with mock.patch("stripe.checkout.Session.create", return_value=mock.Mock(id=f"cs_{len(back)}{want}", url="https://pay")) as made:
                self.client.post("/api/economy/checkout/stripe/", {"amount_cents": 500, "back": back}, format="json")
            for k in ("success_url", "cancel_url"):
                self.assertTrue(made.call_args.kwargs[k].startswith(want), (back, made.call_args.kwargs[k]))
