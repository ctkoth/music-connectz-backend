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


class TakingItBackTests(APITestCase):
    URL = "/api/economy/owner/purchases/"

    def setUp(self):
        self.ann = User.objects.create_user("ann", password="pw12345!")
        self.boss = User.objects.create_superuser("boss", password="pw12345!")
        _, net = credit_funds(self.ann, 5000)
        PaymentIntent.objects.create(user=self.ann, provider="stripe", provider_ref="cs_1", amount_cents=5000, net_cents=net, status="completed")
        _, self.fake = credit_funds(self.ann, 90000)
        self.paid = net
        self.client.force_authenticate(user=self.boss)

    def take(self, cents, who="ann"):
        return self.client.post(self.URL, {"take_back": who, "cents": cents}, format="json")

    def test_only_what_was_never_paid_leaves_and_the_member_is_told(self):
        row = self.client.get(self.URL).data["unpaid"][0]
        self.assertEqual((row["cents"], row["removable"]), (self.fake, self.fake))
        r = self.take(self.fake)
        self.assertEqual((r.status_code, r.data["unpaid"]), (200, []))
        self.assertEqual(wallet_for(self.ann).money_cents, self.paid)
        self.assertIn("without a payment", self.ann.notifications.first().text)
        self.client.force_authenticate(user=self.ann)
        self.assertIn("never paid in", str(self.client.get("/api/economy/logz/").data["entries"][0]))

    def test_pressing_twice_takes_it_once(self):
        self.take(self.fake)
        self.assertEqual(self.take(self.fake).status_code, 409)
        self.assertEqual(wallet_for(self.ann).money_cents, self.paid)

    def test_never_below_zero_and_never_a_figure_that_moved(self):
        w = wallet_for(self.ann)
        w.money_cents = 700
        w.save()
        self.assertEqual(self.take(self.fake).status_code, 409)              # what the screen showed before the wallet moved
        self.assertEqual(wallet_for(self.ann).money_cents, 700)
        self.assertEqual(self.take(700).status_code, 200)
        self.assertEqual(wallet_for(self.ann).money_cents, 0)
        left = self.client.get(self.URL).data["unpaid"][0]
        self.assertEqual((left["cents"], left["removable"]), (self.fake - 700, 0))

    def test_a_wallet_that_was_paid_for_cannot_be_touched(self):
        bob = User.objects.create_user("bob")
        _, net = credit_funds(bob, 2000)
        PaymentIntent.objects.create(user=bob, provider="stripe", provider_ref="cs_2", amount_cents=2000, net_cents=net, status="completed")
        self.assertEqual(self.take(net, "bob").status_code, 409)
        self.assertEqual(wallet_for(bob).money_cents, net)

    def test_members_cannot(self):
        self.client.force_authenticate(user=self.ann)
        self.assertEqual(self.take(100).status_code, 403)
        self.assertEqual(self.take(True).status_code, 403)

    def test_junk_amounts(self):
        for bad in (0, -5, "100", 1.5, None, True):
            self.assertEqual(self.take(bad).status_code, 400, bad)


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
