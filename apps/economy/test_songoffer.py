"""The kept report, the 8-hour offer, and the credit on a tagged artist's profile."""
import json
from datetime import timedelta
from unittest import mock

import stripe
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import offerz_engine, songcredits, songoffer, songparts
from apps.economy.models import Block, Membership, Notification, PartCredit, TakeScore, membership_for, profile_for
from apps.economy.test_songparts import LINEUP, SECRET


class Base(TestCase):
    def setUp(self):
        self.me, self.c = self.member("owner1")
        self.kay, self.ck = self.member("kay")
        self.take = self.song([{"name": "@kay", "app_key": "rapz", "where": "Verse 1"}])
        self.url = f"/api/songz/take/{self.take.pk}/report/"

    def member(self, name):
        u = get_user_model().objects.create_user(name, f"{name}@e.com", "pw12345!")
        c = APIClient()
        c.force_authenticate(u)
        return u, c

    def song(self, artists, user=None):
        return TakeScore.objects.create(user=user or self.me, app_key="songz", overall=7,
                                        lineup=songparts.clean_lineup(LINEUP, songparts.clean_artists(artists)))

    def tier(self, tier):
        Membership.objects.filter(pk=membership_for(self.me).pk).update(tier=tier)


@override_settings(STRIPE_SECRET_KEY="sk_test")
class OfferTests(Base):
    def buy(self, **body):
        with mock.patch("stripe.checkout.Session.create", return_value=mock.Mock(url="u", id="s")) as s, \
                mock.patch("stripe.Coupon.create", side_effect=stripe.InvalidRequestError("x", "id", code="resource_already_exists")) as k:
            r = self.c.post("/api/economy/statz/checkout/", {"plan": "month", **body}, format="json")
        return r, s, k

    def test_it_starts_at_the_first_locked_report_and_never_moves_or_returns(self):
        self.assertIsNone(self.c.get("/api/songz/offer/").json()["offer"])
        o = self.c.get(self.url).json()["offer"]
        self.assertEqual((o["plans"]["month"], o["plans"]["year"]),
                         ({"cents": 1050, "was_cents": 1500}, {"cents": 10500, "was_cents": 15000}))
        left = Membership.objects.get(user=self.me).report_offer_ends - timezone.now()
        self.assertAlmostEqual(left.total_seconds(), 8 * 3600, delta=30)
        self.assertEqual(self.c.get(self.url).json()["offer"]["ends_at"], o["ends_at"])
        Membership.objects.filter(user=self.me).update(report_offer_ends=timezone.now() - timedelta(minutes=1))
        self.assertIsNone(self.c.get(self.url).json()["offer"])
        self.assertNotIn("song_report", [x["key"] for x in offerz_engine.offers_for(self.me, limit=99)])
        self.assertFalse(offerz_engine.redeemable("song_report", self.me)[0])

    def test_the_checkout_charges_it_once_while_live(self):
        self.c.get(self.url)
        r, s, k = self.buy(offer=True)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(s.call_args.kwargs["discounts"], [{"coupon": songoffer.COUPON}])
        self.assertEqual((k.call_args.kwargs["duration"], k.call_args.kwargs["percent_off"]), ("once", 30))
        self.assertEqual(s.call_args.kwargs["line_items"][0]["price_data"]["unit_amount"], 1500)

    def test_after_the_end_it_is_refused_and_a_plain_buy_is_full_price(self):
        self.c.get(self.url)
        Membership.objects.filter(user=self.me).update(report_offer_ends=timezone.now() - timedelta(minutes=1))
        r, s, _ = self.buy(offer=True)
        self.assertEqual(r.status_code, 409)
        s.assert_not_called()
        self.assertNotIn("discounts", self.buy()[1].call_args.kwargs)

    def test_premium_and_lifetime_keep_their_usual_price(self):
        self.c.get(self.url)
        self.assertEqual(self.buy(offer=True, plan="lifetime")[0].status_code, 409)
        with mock.patch("stripe.checkout.Session.create", return_value=mock.Mock(url="u", id="s")) as s:
            self.c.post("/api/economy/premium/checkout/", {"plan": "month"}, format="json")
        self.assertNotIn("discounts", s.call_args.kwargs)

    def test_it_says_when_a_founding_seat_is_the_better_deal(self):
        self.assertEqual(self.c.get(self.url).json()["offer"]["founding"]["left"], 50)
        with mock.patch("apps.economy.models.founding_status", return_value={"remaining": 0}):
            self.assertIsNone(self.c.get("/api/songz/offer/").json()["offer"]["founding"])

    def test_it_is_on_the_offer_list_with_its_own_end(self):
        self.c.get(self.url)
        row = next(x for x in offerz_engine.offers_for(self.me, limit=99) if x["key"] == "song_report")
        self.assertTrue(row["ends_at"])
        self.assertIn("$10.50 for the first month, then $15 a month", row["body"])

    def test_no_offer_without_a_card_or_on_a_paid_plan(self):
        with override_settings(STRIPE_SECRET_KEY=""):
            self.assertIsNone(self.c.get(self.url).json()["offer"])
        self.tier("premium")
        self.assertIsNone(self.c.get(self.url).json()["offer"])
        self.assertIsNone(Membership.objects.get(user=self.me).report_offer_ends)


    def answer(self, a):
        return self.c.post("/api/songz/offer/", {"answer": a}, format="json")

    def test_turning_down_an_upgrade_starts_the_one_clock_and_asking_again_never_moves_it(self):
        d = self.answer("not_now").json()
        self.assertTrue(d["now"] < d["offer"]["ends_at"])
        self.assertEqual(self.answer("not_now").json()["offer"]["ends_at"], d["offer"]["ends_at"])
        self.assertEqual(self.c.get(self.url).json()["offer"]["ends_at"], d["offer"]["ends_at"])
        Membership.objects.filter(user=self.me).update(report_offer_ends=timezone.now() - timedelta(minutes=1))
        self.assertIsNone(self.answer("not_now").json()["offer"])

    def test_turning_down_the_offer_ends_it_for_good_at_the_checkout_too(self):
        self.answer("not_now")
        self.assertIsNone(self.answer("no").json()["offer"])
        self.assertIsNone(self.answer("not_now").json()["offer"])
        self.assertEqual(self.buy(offer=True)[0].status_code, 409)
        self.assertNotIn("discounts", self.buy()[1].call_args.kwargs)

    def test_a_no_before_any_offer_and_a_paid_plan_and_a_bad_answer_start_nothing(self):
        self.answer("no")
        self.assertEqual(self.answer("maybe").status_code, 400)
        self.tier("statz")
        self.assertIsNone(self.answer("not_now").json()["offer"])
        self.assertIsNone(Membership.objects.get(user=self.me).report_offer_ends)

class KeepTests(Base):
    def test_a_report_opened_on_premium_stays_open_after_the_plan_ends(self):
        other = self.song([])
        self.tier("premium")
        self.assertTrue(self.c.get(self.url).json()["kept"])
        self.tier("free")
        self.assertIn(SECRET, self.c.get(self.url).content.decode())
        # A song never opened while paying is locked like any other.
        self.assertNotIn(SECRET, self.c.get(f"/api/songz/take/{other.pk}/report/").content.decode())

    def test_a_refund_takes_it_back(self):
        self.tier("premium")
        self.c.get(self.url)
        Membership.objects.filter(user=self.me).update(last_paid_at=timezone.now(), last_payment_kind="premium_month")
        self.assertEqual(self.c.post("/api/economy/membership/refund/").status_code, 200)
        self.assertNotIn(SECRET, self.c.get(self.url).content.decode())

    def test_the_free_sample_does_not_open_it(self):
        with mock.patch("apps.economy.statz_trial.trial_active", return_value=True):
            self.assertFalse(self.c.get(self.url).json()["open"])


class CreditTests(Base):
    def rows(self, viewer, who="kay"):
        return viewer.get(f"/api/economy/members/{who}/").json()["song_credits"]

    def test_a_tagged_artist_is_asked_and_the_score_shows_only_after_yes(self):
        self.assertEqual(songcredits.tag_artists(self.me, self.take), [])
        self.assertIn("ProfileZ", Notification.objects.get(user=self.kay).text)
        self.assertEqual(self.rows(self.c), [])
        w = self.ck.get("/api/economy/partcredit/").json()["waiting"][0]
        self.assertEqual((w["score"]["app"], w["score"]["exact"]), ("rapz", self.take.lineup[0]["exact"]))
        self.ck.post(f"/api/economy/partcredit/{w['id']}/", {"accept": True}, format="json")
        got = self.rows(self.c)
        self.assertEqual([(r["app"], r["exact"], r["by"]) for r in got], [("rapz", self.take.lineup[0]["exact"], "owner1")])
        self.assertNotIn(SECRET, json.dumps(got))
        self.assertEqual(self.c.get("/api/economy/members/kay/").json()["coach_best"], [])      # never their own best
        self.assertEqual(self.c.get(self.url).json()["parts"][0]["credits"][0]["status"], "accepted")
        self.ck.post(f"/api/economy/partcredit/{w['id']}/", {"accept": False}, format="json")
        self.assertEqual(self.rows(self.c), [])

    def test_the_members_own_setting_hides_it_and_deleting_the_song_removes_it(self):
        songcredits.tag_artists(self.me, self.take)
        PartCredit.objects.update(status="accepted")
        p = profile_for(self.kay)
        p.visibility = {"coach_best": ["private"]}
        p.save()
        self.assertEqual(self.rows(self.c), [])
        self.assertEqual(len(self.rows(self.ck)), 1)
        self.take.delete()
        self.assertEqual(self.rows(self.ck), [])

    def test_a_viewer_who_blocked_the_owner_does_not_see_them(self):
        songcredits.tag_artists(self.me, self.take)
        PartCredit.objects.update(status="accepted")
        them, ct = self.member("viewer")
        self.assertEqual(len(self.rows(ct)), 1)
        Block.objects.create(blocker=them, blocked=self.me)
        self.assertEqual(self.rows(ct), [])

    def test_only_a_real_part_of_your_own_song_can_be_credited(self):
        body = {"app": "songz", "part": "p1", "username": "kay", "role": "rapped"}
        for c, work, part in ((self.c, "999999", "p1"), (self.c, str(self.take.pk), "p9"), (self.c, "x", "p1")):
            self.assertEqual(c.post("/api/economy/partcredit/", {**body, "work": work, "part": part}, format="json").status_code, 404)
        _, other = self.member("stranger")
        self.assertEqual(other.post("/api/economy/partcredit/", {**body, "work": str(self.take.pk)}, format="json").status_code, 404)
        self.assertEqual(self.c.post("/api/economy/partcredit/", {**body, "work": str(self.take.pk)}, format="json").status_code, 201)

    def test_an_unknown_name_is_reported_and_naming_yourself_needs_no_answer(self):
        t = self.song([{"name": "@nobody", "app_key": "rapz"}])
        self.assertIn("@nobody", songcredits.tag_artists(self.me, t)[0])
        t = self.song([{"name": "@owner1", "app_key": "rapz"}])
        self.assertEqual(songcredits.tag_artists(self.me, t), [])
        self.assertEqual(len(self.rows(self.ck, "owner1")), 1)
        # Said afterwards, from the report, and taken back the same way.
        body = {"app": "songz", "work": str(t.pk), "part": "p2", "username": "@Owner1"}
        self.assertTrue(self.c.post("/api/economy/partcredit/", body, format="json").json()["me"])
        self.assertEqual(len(self.rows(self.ck, "owner1")), 2)
        self.assertFalse(self.c.post("/api/economy/partcredit/", body, format="json").json()["me"])
        self.assertEqual(len(self.rows(self.ck, "owner1")), 1)
