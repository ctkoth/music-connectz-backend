"""The paid plan after it is bought. Stripe is faked at the SDK's own HTTP seam, so the objects are the library's real ones."""
import json
import time
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

import stripe
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import stripe_cancel
from apps.economy.models import AutoTopUp, Membership, Notification, StripeSubscription, membership_for
from apps.economy.test_stripe_webhook import WebhookCase

User = get_user_model()
DAY = 86400


class Fake(stripe.HTTPClient):
    name = "fake"

    def __init__(self, subs, broken=()):
        super().__init__()
        self.subs, self.broken, self.calls = subs, set(broken), []

    def sub(self, sid):
        s = self.subs[sid]
        now = int(time.time())
        return {"id": sid, "object": "subscription", "customer": s.get("customer", "cus_1"), "status": s.get("status", "active"),
                "cancel_at_period_end": s.get("going", False), "cancel_at": None, "latest_invoice": f"in_{sid}",
                "items": {"object": "list", "data": [{"id": "si", "object": "subscription_item",
                          "current_period_start": now - s.get("used", 0) * DAY, "current_period_end": now + s.get("left", 30) * DAY,
                          "price": {"id": "p", "object": "price", "unit_amount": s.get("paid", 700), "recurring": {"interval": "month"}}}]}}

    def request(self, method, url, headers, post_data=None, *, _usage=None):
        method, path = method.upper(), urlparse(url).path
        data = {k: v[0] for k, v in parse_qs(post_data or "").items()} if isinstance(post_data, str) else {}
        self.calls.append((method, path, data, (headers or {}).get("Idempotency-Key")))
        what = path.split("/")[2]
        if what in self.broken:
            return json.dumps({"error": {"type": "api_error", "message": "boom"}}), 500, {}
        last = path.rsplit("/", 1)[-1]
        if what == "subscriptions":
            if last not in self.subs:
                return json.dumps({"error": {"type": "invalid_request_error", "code": "resource_missing", "message": "No such subscription"}}), 404, {}
            if method == "DELETE":
                self.subs[last]["status"] = "canceled"
            if method == "POST":
                self.subs[last]["going"] = data["cancel_at_period_end"].lower() == "true"
            return json.dumps(self.sub(last)), 200, {}
        if what == "invoices":
            sid = last[3:]
            return json.dumps({"id": last, "object": "invoice", "amount_paid": self.subs[sid].get("paid", 700), "payments": {"object": "list", "data": [
                {"id": "inpay", "object": "invoice_payment", "status": "paid", "payment": {"type": "payment_intent", "payment_intent": f"pi_{sid}"}}]}}), 200, {}
        if what == "refunds":
            return json.dumps({"id": "re_1", "object": "refund"}), 200, {}
        if what == "coupons":
            return json.dumps({"id": "co_1", "object": "coupon"}), 200, {}
        if what == "checkout":
            return json.dumps({"id": "cs_1", "object": "checkout.session", "url": "https://checkout.stripe.com/x"}), 200, {}
        if what == "customers":
            return json.dumps({"id": "cbtxn_1", "object": "customer_balance_transaction"}), 200, {}
        if path.endswith("/configurations"):
            return json.dumps({"object": "list", "data": [], "has_more": False, "url": path} if method == "GET"
                              else {"id": "bpc_1", "object": "billing_portal.configuration"}), 200, {}
        if path.endswith("/sessions"):
            return json.dumps({"id": "bps_1", "object": "billing_portal.session", "url": "https://billing.stripe.com/x"}), 200, {}
        raise AssertionError(f"unexpected {method} {path}")

    def close(self):
        pass

    def did(self, method, what):
        return [c for c in self.calls if c[0] == method and c[1].split("/")[2] == what]


def using(fake):
    return mock.patch.object(stripe_cancel, "_client", lambda key: stripe.StripeClient(key, http_client=fake, max_network_retries=0))


def on(user, tier="premium", sub="sub_1", kind="premium_sub", days_ago=0):
    m = membership_for(user)
    m.tier, m.stripe_customer_id, m.last_payment_ref, m.last_payment_kind = tier, "cus_1", sub, "premium_month"
    m.last_paid_at = timezone.now() - timedelta(days=days_ago)
    m.save()
    StripeSubscription.objects.create(user=user, stripe_subscription_id=sub, stripe_customer_id="cus_1", kind=kind)


@override_settings(STRIPE_SECRET_KEY="sk_test_x")
class PlanTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("payer", "p@x.test", "pw-Long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def get(self):
        return self.c.get("/api/economy/membership/plan/").json()

    def act(self, action):
        return self.c.post("/api/economy/membership/plan/", {"action": action}, format="json")

    def tier(self):
        return Membership.objects.get(user=self.u).tier

    def test_free_has_nothing_to_cancel_and_asks_stripe_nothing(self):
        fake = Fake({})
        with using(fake):
            d = self.get()
            self.assertEqual((d["how"], d["can_cancel"], d["refund"]["eligible"]), ("free", False, False))
            self.assertEqual(self.act("cancel").status_code, 409)
        self.assertEqual(fake.calls, [])

    def test_cancel_keeps_the_plan_to_the_end_and_can_be_taken_back(self):
        on(self.u, days_ago=20)
        with using(Fake({"sub_1": {"left": 10}})):
            d = self.get()
            self.assertEqual((d["how"], d["price_cents"], d["every"], d["can_cancel"]), ("card", 700, "month", True))
            self.assertTrue(d["renews_at"] and not d["ends_at"])
            self.assertFalse(d["refund"]["eligible"])
            d = self.act("cancel").json()
            self.assertTrue(d["cancelled"] and d["ends_at"] and d["can_keep"] and not d["renews_at"])
            self.assertEqual(self.tier(), "premium")
            self.assertFalse(self.act("keep").json()["cancelled"])

    def test_within_ten_days_the_money_comes_back_first_then_the_plan_stops(self):
        on(self.u, days_ago=3)
        fake = Fake({"sub_1": {}})
        with using(fake):
            self.assertTrue(self.get()["refund"]["eligible"])
            r = self.c.post("/api/economy/membership/refund/")
        self.assertEqual((r.status_code, r.json()["refunded"], self.tier()), (200, True, "free"))
        self.assertEqual(fake.did("POST", "refunds")[0][2], {"payment_intent": "pi_sub_1"})
        self.assertTrue(fake.did("POST", "refunds")[0][3])          # a second press can't refund twice
        kinds = [(c[0], c[1].split("/")[2]) for c in fake.calls]
        self.assertLess(kinds.index(("POST", "refunds")), kinds.index(("DELETE", "subscriptions")))

    def test_after_ten_days_there_is_no_refund_and_nothing_moves(self):
        on(self.u, days_ago=11)
        fake = Fake({"sub_1": {}})
        with using(fake):
            self.assertEqual(self.c.post("/api/economy/membership/refund/").status_code, 409)
        self.assertEqual((self.tier(), fake.did("POST", "refunds")), ("premium", []))

    def test_a_refund_that_fails_leaves_the_plan_alone(self):
        on(self.u, days_ago=1)
        fake = Fake({"sub_1": {}}, broken=["refunds"])
        with using(fake):
            r = self.c.post("/api/economy/membership/refund/")
        self.assertEqual((r.status_code, self.tier()), (502, "premium"))
        self.assertIn("still have your plan", r.json()["detail"])
        self.assertEqual(fake.subs["sub_1"].get("status", "active"), "active")

    def test_a_lifetime_refund_goes_to_the_one_payment(self):
        on(self.u, tier="statz", days_ago=1)
        Membership.objects.filter(user=self.u).update(lifetime=True, founding=True, last_payment_ref="pi_life", last_payment_kind="lifetime")
        fake = Fake({"sub_1": {"status": "canceled"}})
        with using(fake):
            self.assertEqual(self.get()["how"], "lifetime")
            self.assertTrue(self.c.post("/api/economy/membership/refund/").json()["refunded"])
        self.assertEqual(fake.did("POST", "refunds")[0][2]["payment_intent"], "pi_life")
        self.assertFalse(Membership.objects.get(user=self.u).lifetime)

    def test_stripe_being_away_says_so_and_changes_nothing(self):
        on(self.u)
        with using(Fake({"sub_1": {}}, broken=["subscriptions"])):
            d = self.get()
            self.assertEqual((d["how"], d["tier"], d["can_cancel"]), ("card", "premium", False))
            self.assertIn("couldn't reach", d["note"])
            self.assertEqual(self.act("cancel").status_code, 502)

    def test_changing_the_card_is_stripes_own_page(self):
        on(self.u)
        with using(Fake({"sub_1": {}})):
            self.assertEqual(self.act("card").json(), {"url": "https://billing.stripe.com/x"})

    def test_the_same_plan_or_a_lower_one_is_never_sold_twice(self):
        on(self.u, tier="statz", kind="statz_sub")
        for door in ("premium", "statz", "founding"):
            r = self.c.post(f"/api/economy/{door}/checkout/", {"plan": "month"}, format="json")
            self.assertEqual(r.status_code, 409, door)
            self.assertIn("nothing was charged", r.json()["detail"])

    def test_a_spinaz_plan_says_when_it_ends(self):
        m = membership_for(self.u)
        m.tier, m.tier_until = "premium", timezone.now() + timedelta(days=9)
        m.save()
        d = self.get()
        self.assertEqual((d["how"], d["can_cancel"]), ("spinaz", False))
        self.assertTrue(d["ends_at"])

    def test_a_top_up_that_could_not_be_stopped_is_not_called_stopped(self):
        a = AutoTopUp.objects.create(user=self.u, stripe_subscription_id="sub_top", stripe_customer_id="cus_1", amount_cents=500, interval="month", active=True)
        from apps.economy.autotopup import AutoTopUpCancelView
        from rest_framework.test import APIRequestFactory, force_authenticate
        for broken, code, active in ((["subscriptions"], 502, True), ([], 200, False)):
            req = APIRequestFactory().post("/")
            force_authenticate(req, self.u)
            with using(Fake({"sub_top": {}}, broken=broken)):
                self.assertEqual(AutoTopUpCancelView.as_view()(req, pk=a.pk).status_code, code)
            a.refresh_from_db()
            self.assertEqual(a.active, active)


@override_settings(STRIPE_SECRET_KEY="sk_test_x")
class UpgradeTests(WebhookCase):
    """Through the real webhook: one plan bills at a time."""

    def buy(self, kind, sub, **obj):
        return self.send({"id": "evt_9", "object": "event", "type": "checkout.session.completed", "data": {"object": {
            "id": "cs_9", "object": "checkout.session", "customer": "cus_2", "subscription": sub, "amount_total": 1500,
            "metadata": {"kind": kind, "user_id": str(self.user.pk), "plan": "month"}, **obj}}})

    def tier(self):
        return Membership.objects.get(user=self.user).tier

    def test_going_up_stops_the_old_plan_and_credits_its_unused_days(self):
        on(self.user)
        fake = Fake({"sub_1": {"used": 15, "left": 15, "paid": 700}, "sub_2": {"customer": "cus_2"}})
        with using(fake):
            self.assertEqual(self.buy("statz_sub", "sub_2").status_code, 200)
            self.buy("statz_sub", "sub_2")                       # Stripe sends things twice
        self.assertEqual((fake.subs["sub_1"]["status"], fake.subs["sub_2"].get("status", "active"), self.tier()), ("canceled", "active", "statz"))
        credits = fake.did("POST", "customers")
        self.assertEqual(len(credits), 1)
        self.assertIn("cus_2", credits[0][1])
        self.assertAlmostEqual(int(credits[0][2]["amount"]), -350, delta=2)
        self.assertEqual(fake.did("POST", "refunds"), [])          # Corey: no refund outside a cancel in ten days
        self.assertTrue(Notification.objects.filter(user=self.user, kind="pay").exists())
        # Stripe then says the old one ended. That must not take the new plan away.
        self.send({"id": "evt_3", "object": "event", "type": "customer.subscription.deleted", "data": {"object": {"id": "sub_1", "customer": "cus_1"}}})
        self.assertEqual(self.tier(), "statz")
        self.send({"id": "evt_4", "object": "event", "type": "customer.subscription.deleted", "data": {"object": {"id": "sub_2", "customer": "cus_2"}}})
        self.assertEqual(self.tier(), "free")

    def test_after_paying_only_the_difference_the_old_days_are_not_credited_too(self):
        on(self.user)
        fake = Fake({"sub_1": {"used": 15, "left": 15, "paid": 700}, "sub_2": {"customer": "cus_2"}})
        with using(fake):
            self.buy("statz_sub", "sub_2", metadata={"kind": "statz_sub", "user_id": str(self.user.pk), "plan": "month", "upgrade": "1"})
        self.assertEqual((fake.subs["sub_1"]["status"], self.tier(), fake.did("POST", "customers")), ("canceled", "statz", []))

    def test_an_old_plan_that_cannot_be_stopped_makes_stripe_try_again(self):
        on(self.user)
        self.client.raise_request_exception = False
        with using(Fake({"sub_1": {}, "sub_2": {}}, broken=["subscriptions"])):
            try:
                code = self.buy("statz_sub", "sub_2").status_code
            except Exception:  # noqa: BLE001 — the test client re-raises; Stripe would see a 500
                code = 500
        self.assertGreaterEqual(code, 500)
        self.assertEqual(self.tier(), "statz")

    def test_paying_once_for_good_stops_the_monthly(self):
        on(self.user)
        fake = Fake({"sub_1": {}})
        with using(fake):
            self.buy("lifetime", None, payment_intent="pi_9")
        self.assertEqual(fake.subs["sub_1"]["status"], "canceled")
        self.assertTrue(Membership.objects.get(user=self.user).lifetime)

    def test_somebody_who_paid_for_good_as_the_seats_ran_out_still_gets_it(self):
        with mock.patch("apps.economy.catalog.FOUNDING_LIMIT", 0), using(Fake({})):
            self.buy("lifetime", None, payment_intent="pi_9")
        m = Membership.objects.get(user=self.user)
        self.assertEqual((m.lifetime, m.founding, m.tier), (True, False, "statz"))


@override_settings(STRIPE_SECRET_KEY="sk_test_x")
class DifferenceTests(TestCase):
    """Premium pays the difference for StatZ, with 15% off it for 90 minutes, once."""
    url = "/api/economy/membership/upgrade/"

    def setUp(self):
        self.u = User.objects.create_user("riser", "r@x.test", "pw-Long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        p = mock.patch("apps.economy.models.founding_status", lambda: {"remaining": self.seats})
        p.start()
        self.addCleanup(p.stop)
        self.seats = 0

    def offer(self):
        return self.c.get(self.url).json()["offer"]

    def seen(self):
        return self.c.post(self.url, {"seen": True}, format="json").json()["offer"]

    def cents(self, o):
        return {k: (p["cents"], p["difference_cents"], p["then_cents"]) for k, p in o["plans"].items()}

    def test_the_price_is_the_difference_and_looking_does_not_start_the_clock(self):
        on(self.u)
        o = self.offer()
        self.assertEqual(self.cents(o), {"month": (800, 800, 1500), "year": (14300, 14300, 15000), "lifetime": (29300, 29300, 0)})
        self.assertEqual((o["percent_off"], o["ends_at"]), (0, None))
        self.assertIsNone(Membership.objects.get(user=self.u).upgrade_sale_ends)

    def test_ninety_minutes_once(self):
        on(self.u)
        o = self.seen()
        self.assertEqual(self.cents(o)["month"], (680, 800, 1500))
        self.assertEqual(o["percent_off"], 15)
        self.assertEqual(self.seen()["ends_at"], o["ends_at"])               # opening it again does not start it again
        Membership.objects.filter(user=self.u).update(upgrade_sale_ends=timezone.now() - timedelta(seconds=1))
        self.assertEqual((self.cents(self.seen())["month"], self.offer()["percent_off"]), ((800, 800, 1500), 0))

    def test_no_thanks_gets_thirty_percent_for_thirty_seconds_once(self):
        on(self.u)
        first = self.seen()
        self.assertTrue(first["can_decline"])
        o = self.c.post(self.url, {"decline": True}, format="json").json()["offer"]
        self.assertEqual((self.cents(o)["month"][0], o["percent_off"], o["last_chance"], o["can_decline"]), (560, 30, True, False))
        self.assertEqual(self.c.post(self.url, {"decline": True}, format="json").json()["offer"]["ends_at"], o["ends_at"])
        fake = Fake({})
        with using(fake):
            Membership.objects.filter(user=self.u).update(upgrade_last_ends=timezone.now() - timedelta(seconds=2))      # pressed in time, slow phone
            self.assertEqual(self.c.post(self.url, {"plan": "month", "cents": 560}, format="json").status_code, 200)
            self.assertEqual(self.c.post(self.url, {"plan": "month", "cents": 680}, format="json").status_code, 200)     # or the price now
            Membership.objects.filter(user=self.u).update(upgrade_last_ends=timezone.now() - timedelta(seconds=20))
            self.assertEqual(self.c.post(self.url, {"plan": "month", "cents": 560}, format="json").status_code, 409)
        after = self.offer()                                                  # the 90 minutes they were told still run
        self.assertEqual((after["percent_off"], after["ends_at"], after["last_chance"]), (15, first["ends_at"], False))
        from apps.economy import offerz_engine as fz
        self.assertFalse(fz.OFFERS["premium_to_statz"]["when"](fz._context(self.u)))

    def test_stripe_being_away_is_said_and_charges_nothing(self):
        on(self.u)
        with using(Fake({}, broken=["coupons"])):
            r = self.c.post(self.url, {"plan": "month", "cents": 800}, format="json")
        self.assertEqual(r.status_code, 502)
        self.assertIn("nothing was charged", r.json()["detail"])

    def test_a_founding_seat_is_used_while_one_is_left(self):
        on(self.u)
        self.seats = 3
        self.assertEqual(self.cents(self.offer())["month"], (350, 350, 1050))
        fake = Fake({})
        with using(fake):
            self.assertEqual(self.c.post(self.url, {"plan": "month", "cents": 350}, format="json").status_code, 200)
        self.assertEqual(fake.did("POST", "checkout")[0][2]["metadata[kind]"], "founding_sub")

    def test_a_year_of_premium_is_offered_the_year(self):
        on(self.u, kind="premium_sub")
        Membership.objects.filter(user=self.u).update(last_payment_kind="premium_year")
        StripeSubscription.objects.filter(user=self.u).update(amount_cents=6000)
        self.assertEqual(self.cents(self.offer()), {"year": (9000, 9000, 15000), "lifetime": (24000, 24000, 0)})

    def test_only_somebody_paying_for_premium_by_card(self):
        self.assertIsNone(self.seen())                                       # free
        on(self.u, tier="statz", kind="statz_sub")
        self.assertIsNone(self.seen())
        Membership.objects.filter(user=self.u).update(tier="premium", last_payment_ref="", tier_until=timezone.now() + timedelta(days=9))
        self.assertIsNone(self.seen())                                       # paid in 🍥
        self.assertIsNone(Membership.objects.get(user=self.u).upgrade_sale_ends)
        self.assertEqual(self.c.post(self.url, {"plan": "month", "cents": 800}, format="json").status_code, 409)

    def test_the_card_page_charges_what_the_button_said(self):
        on(self.u)
        self.seen()
        fake = Fake({})
        with using(fake):
            r = self.c.post(self.url, {"plan": "month", "cents": 680}, format="json")
        self.assertEqual(r.json()["url"], "https://checkout.stripe.com/x")
        coupon, sess = fake.did("POST", "coupons")[0][2], fake.did("POST", "checkout")[0][2]
        self.assertEqual((coupon["amount_off"], coupon["duration"]), ("820", "once"))
        self.assertEqual((sess["line_items[0][price_data][unit_amount]"], sess["metadata[upgrade]"], sess["discounts[0][coupon]"]), ("1500", "1", "co_1"))

    def test_lifetime_is_one_payment(self):
        on(self.u)
        self.seen()
        fake = Fake({})
        with using(fake):
            self.assertEqual(self.c.post(self.url, {"plan": "lifetime", "cents": 24905}, format="json").status_code, 200)
        sess = fake.did("POST", "checkout")[0][2]
        self.assertEqual((sess["mode"], sess["metadata[kind]"], fake.did("POST", "coupons")[0][2]["amount_off"]), ("payment", "lifetime", "5095"))
        self.assertFalse([k for k in sess if "recurring" in k])

    def test_a_price_that_ended_is_refused_with_the_one_that_holds(self):
        on(self.u)
        self.seen()
        Membership.objects.filter(user=self.u).update(upgrade_sale_ends=timezone.now() - timedelta(seconds=1))
        fake = Fake({})
        with using(fake):
            r = self.c.post(self.url, {"plan": "month", "cents": 680}, format="json")
        self.assertEqual((r.status_code, fake.calls), (409, []))
        self.assertEqual(r.json()["offer"]["plans"]["month"]["cents"], 800)

    def test_the_offers_panel_leads_to_it(self):
        from apps.economy import offerz_engine as fz
        on(self.u)
        ctx = fz._context(self.u)
        row = fz.OFFERS["premium_to_statz"]
        self.assertTrue(row["when"](ctx))
        self.assertIn("$8.00 for the first month, then $15.00 a month. Open it and you get 15% off that for 90 minutes", row["body"](ctx))
        self.assertIsNone(row["ends_at"](ctx))
        self.seen()
        ctx = fz._context(self.u)
        self.assertIn("$6.80", row["body"](ctx))
        self.assertIsNotNone(row["ends_at"](ctx))
