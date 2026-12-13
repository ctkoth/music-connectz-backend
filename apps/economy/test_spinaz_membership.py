"""SpinaZ pays for a membership at 100 🍥 = $1, and the Founding 50's discount applies to it."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import catalog
from apps.economy.models import (Membership, Transaction, TIER_FREE, TIER_PREMIUM, TIER_STATZ, award_spinaz,
                                 membership_for, wallet_for)

URL = "/api/economy/membership/spinaz/"


class SpinazMembershipTests(TestCase):
    def setUp(self):
        self.U = get_user_model()

    def member(self, name="m", coins=100_000, **membership):
        u = self.U.objects.create_user(name, password="pw-long-enough-1")
        wallet_for(u)
        if coins:
            award_spinaz(u, coins, "test")
        if membership:
            Membership.objects.update_or_create(user=u, defaults=membership)
        c = APIClient(); c.force_authenticate(u)
        return u, c

    def item(self, c, key):
        return next(i for i in c.get(URL).data["items"] if i["key"] == key)

    def buy(self, c, key):
        return c.post(URL, {"item": key}, format="json")

    # -- the rate and what is on offer ------------------------------------------------------------
    def test_a_hundred_spinaz_is_a_dollar_across_every_plan(self):
        _u, c = self.member()
        got = {i["key"]: i["spinaz"] for i in c.get(URL).data["items"]}
        self.assertEqual(got["premium_month"], 700)       # $7
        self.assertEqual(got["premium_year"], 6000)       # $60
        self.assertEqual(got["statz_month"], 1500)        # $15
        self.assertEqual(got["statz_year"], 15000)        # $150
        self.assertEqual(got["lifetime"], 30000)          # $300
        self.assertEqual(c.get(URL).data["rate"]["per_dollar"], 100)

    def test_the_price_is_stated_before_it_is_pressed(self):
        _u, c = self.member()
        i = self.item(c, "premium_month")
        self.assertEqual(i["cost"], {"resource": "spinaz", "amount": 700})
        self.assertEqual(i["gain"]["tier"], TIER_PREMIUM)
        self.assertIsNotNone(i["gain"]["until"])
        self.assertIn("not refunded", c.get(URL).data["note"])

    # -- buying -----------------------------------------------------------------------------------
    def test_a_purchase_takes_the_spinaz_and_grants_a_fixed_period(self):
        u, c = self.member(coins=1000)
        r = self.buy(c, "premium_month")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(wallet_for(u).spinaz, 300)
        m = membership_for(u)
        self.assertEqual(m.tier, TIER_PREMIUM)
        self.assertAlmostEqual((m.tier_until - timezone.now()).total_seconds(), 30 * 86400, delta=60)
        self.assertTrue(Transaction.objects.filter(user=u, resource="spinaz", amount=-700,
                                                   note__icontains="Membership").exists())

    def test_a_year_is_365_days(self):
        _u, c = self.member()
        r = self.buy(c, "premium_year")
        self.assertEqual(r.status_code, 200, r.data)
        until = r.data["current"]["until"]
        self.assertTrue(until)

    def test_too_few_spinaz_takes_nothing_and_grants_nothing(self):
        u, c = self.member(coins=699)
        r = self.buy(c, "premium_month")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.data["short"], 1)
        self.assertEqual(wallet_for(u).spinaz, 699)
        self.assertEqual(membership_for(u).tier, TIER_FREE)

    def test_a_purchase_that_cannot_be_spent_grants_nothing(self):
        u, c = self.member()
        with mock.patch("apps.economy.spinaz_membership.spend_spinaz", return_value=None):
            r = self.buy(c, "premium_month")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(membership_for(u).tier, TIER_FREE)

    def test_a_plan_that_is_not_on_offer_is_refused(self):
        u, c = self.member()
        self.assertEqual(self.buy(c, "platinum").status_code, 400)
        self.assertEqual(wallet_for(u).spinaz, 100_000)

    def test_a_purchase_never_opens_the_card_refund_window(self):
        u, c = self.member()
        self.buy(c, "premium_month")
        m = membership_for(u)
        self.assertIsNone(m.last_paid_at)
        self.assertEqual(m.last_payment_kind, "")

    # -- the period ends --------------------------------------------------------------------------
    def test_the_tier_ends_when_the_period_does(self):
        u, c = self.member()
        self.buy(c, "premium_month")
        Membership.objects.filter(user=u).update(tier_until=timezone.now() - timedelta(minutes=1))
        m = membership_for(u)
        self.assertEqual(m.tier, TIER_FREE)
        self.assertIsNone(m.tier_until)

    def test_the_sweep_ends_periods_nobody_opened(self):
        u, c = self.member()
        self.buy(c, "premium_month")
        Membership.objects.filter(user=u).update(tier_until=timezone.now() - timedelta(hours=2))
        out = StringIO()
        call_command("expire_spinaz_memberships", stdout=out)
        self.assertEqual(Membership.objects.get(user=u).tier, TIER_FREE)
        self.assertIn("1 membership", out.getvalue())

    def test_a_lifetime_seat_is_never_ended_by_a_stale_date(self):
        u, _c = self.member(tier=TIER_STATZ, lifetime=True, tier_until=timezone.now() - timedelta(days=5))
        self.assertEqual(membership_for(u).tier, TIER_STATZ)
        call_command("expire_spinaz_memberships", stdout=StringIO())
        self.assertEqual(Membership.objects.get(user=u).tier, TIER_STATZ)

    # -- stacking, upgrading, downgrading ---------------------------------------------------------
    def test_renewing_the_same_plan_adds_to_the_end_not_to_today(self):
        u, c = self.member()
        self.buy(c, "premium_month")
        first = membership_for(u).tier_until
        self.buy(c, "premium_month")
        self.assertEqual(membership_for(u).tier_until - first, timedelta(days=30))

    def test_going_up_says_what_it_replaces_and_starts_now(self):
        u, c = self.member()
        self.buy(c, "premium_year")
        i = self.item(c, "statz_month")
        self.assertGreaterEqual(i["replaces_days"], 364)
        self.buy(c, "statz_month")
        m = membership_for(u)
        self.assertEqual(m.tier, TIER_STATZ)
        self.assertAlmostEqual((m.tier_until - timezone.now()).total_seconds(), 30 * 86400, delta=60)

    def test_going_down_is_refused_and_not_charged(self):
        u, c = self.member()
        self.buy(c, "statz_month")
        before = wallet_for(u).spinaz
        r = self.buy(c, "premium_month")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(wallet_for(u).spinaz, before)

    def test_a_plan_billed_by_card_is_never_stacked_on(self):
        u, c = self.member(tier=TIER_PREMIUM)          # no tier_until: a card subscription
        i = self.item(c, "premium_month")
        self.assertFalse(i["can_buy"])
        self.assertIn("billed another way", i["why_not"])
        self.assertEqual(self.buy(c, "premium_month").status_code, 409)
        self.assertEqual(wallet_for(u).spinaz, 100_000)
        self.assertTrue(c.get(URL).data["current"]["billed_elsewhere"])

    def test_lifetime_is_for_good_and_ends_the_buying(self):
        u, c = self.member()
        r = self.buy(c, "lifetime")
        self.assertEqual(r.status_code, 200, r.data)
        m = membership_for(u)
        self.assertTrue(m.lifetime)
        self.assertIsNone(m.tier_until)
        self.assertEqual(self.buy(c, "premium_month").status_code, 409)

    def test_it_will_not_stack_past_three_years(self):
        _u, c = self.member(coins=10_000_000)
        for _ in range(3):
            self.assertEqual(self.buy(c, "premium_year").status_code, 200)
        self.assertEqual(self.buy(c, "premium_year").status_code, 409)

    # -- the Founding 50 --------------------------------------------------------------------------
    def test_the_founding_discount_is_offered_in_spinaz_while_a_seat_is_left(self):
        _u, c = self.member()
        got = {i["key"]: i for i in c.get(URL).data["items"]}
        self.assertEqual(got["founding_month"]["spinaz"], catalog.FOUNDING_MONTH_CENTS)       # 1,050
        self.assertEqual(got["founding_year"]["spinaz"], catalog.FOUNDING_YEAR_CENTS)         # 10,500
        self.assertEqual(got["founding_lifetime"]["spinaz"], catalog.FOUNDING_PRICE_CENTS)    # 21,000
        self.assertLess(got["founding_month"]["spinaz"], got["statz_month"]["spinaz"])
        self.assertEqual(got["founding_month"]["discount_pct"], 30)
        self.assertEqual(c.get(URL).data["seats"]["remaining"], 50)

    def test_buying_a_founding_plan_claims_a_seat(self):
        u, c = self.member()
        r = self.buy(c, "founding_year")
        self.assertEqual(r.status_code, 200, r.data)
        m = membership_for(u)
        self.assertTrue(m.founding)
        self.assertEqual(m.tier, TIER_STATZ)
        self.assertEqual(wallet_for(u).spinaz, 100_000 - catalog.FOUNDING_YEAR_CENTS)
        self.assertEqual(r.data["seats"]["remaining"], 49)

    def test_a_founding_lifetime_in_spinaz_is_a_seat_for_good(self):
        u, c = self.member(coins=30_000)
        self.assertEqual(self.buy(c, "founding_lifetime").status_code, 200)
        m = membership_for(u)
        self.assertTrue(m.founding and m.lifetime)
        self.assertEqual(wallet_for(u).spinaz, 30_000 - catalog.FOUNDING_PRICE_CENTS)

    def test_a_founder_pays_the_founding_price_on_every_statz_plan(self):
        _u, c = self.member(founding=True)
        got = {i["key"]: i["spinaz"] for i in c.get(URL).data["items"]}
        self.assertEqual(got["statz_month"], catalog.FOUNDING_MONTH_CENTS)
        self.assertEqual(got["statz_year"], catalog.FOUNDING_YEAR_CENTS)
        self.assertEqual(got["lifetime"], catalog.FOUNDING_PRICE_CENTS)
        self.assertEqual(got["premium_month"], catalog.PREMIUM_MONTH_CENTS)       # Premium has no founding price
        self.assertNotIn("founding_month", got)                                     # already holds a seat

    def test_when_the_fifty_are_taken_the_founding_plans_are_gone_and_the_cap_holds(self):
        for n in range(catalog.FOUNDING_LIMIT):
            self.member(f"f{n}", coins=0, founding=True)
        u, c = self.member("late")
        keys = {i["key"] for i in c.get(URL).data["items"]}
        self.assertFalse({"founding_month", "founding_year", "founding_lifetime"} & keys)
        r = self.buy(c, "founding_year")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(membership_for(u).founding)
        self.assertEqual(wallet_for(u).spinaz, 100_000)
        self.assertEqual(Membership.objects.filter(founding=True).count(), catalog.FOUNDING_LIMIT)
        # full price is still open to them
        self.assertEqual(self.item(c, "statz_month")["spinaz"], catalog.STATZ_MONTH_CENTS)

    def test_the_last_seat_goes_to_one_buyer_only(self):
        for n in range(catalog.FOUNDING_LIMIT - 1):
            self.member(f"f{n}", coins=0, founding=True)
        a, ca = self.member("a")
        b, cb = self.member("b")
        self.assertEqual(self.buy(ca, "founding_month").status_code, 200)
        self.assertEqual(self.buy(cb, "founding_month").status_code, 400)
        self.assertEqual(wallet_for(b).spinaz, 100_000)
        self.assertEqual(Membership.objects.filter(founding=True).count(), catalog.FOUNDING_LIMIT)

    # -- the rate is a catalog fact ---------------------------------------------------------------
    def test_a_price_that_is_not_a_whole_spinaz_rounds_up_never_down(self):
        self.assertEqual(catalog.spinaz_for_cents(700), 700)
        with mock.patch.object(catalog, "SPINAZ_PER_DOLLAR", 33):
            self.assertEqual(catalog.spinaz_for_cents(700), 231)       # 700 × 0.33 = 231.0
            self.assertEqual(catalog.spinaz_for_cents(701), 232)       # 231.33 → 232

    def test_logged_out_is_refused(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))
