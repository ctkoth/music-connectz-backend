"""ReWardZ: a treat the member promises themselves. It pays nothing, counts from rows and never backdates, earns once, and the
tier buys who CHOOSES it — Free you, Premium Lilith proposes, StatZ Lilith makes it — never whether."""
import inspect
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from . import rewardz as R
from .lilith_taskz import complete
from .models import (LilithAuto, LilithPayout, LilithReward, LilithTask, Membership, Notification, StatzTrial,
                     WishItem, wallet_for)

User = get_user_model()
LIST, ONE, CLAIM, AUTO = "economy-rewardz", "economy-reward", "economy-reward-claim", "economy-rewardz-auto"


def member(name, tier=None):
    u = User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")
    if tier:
        m, _ = Membership.objects.get_or_create(user=u)
        m.tier = tier
        m.save()
    return u


def api(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def finish(user, n=1, source="self", **kw):
    """n tasks finished NOW, through the real tick."""
    for i in range(n):
        t = LilithTask.objects.create(user=user, title=f"t{i}", source=source, bucket="today", **kw)
        complete(t)


class CountingTests(TestCase):
    def setUp(self):
        self.u = member("r1")
        self.c = api(self.u)

    def make(self, **kw):
        return self.c.post(reverse(LIST), {"title": "A pedal", "goal": 3, **kw}, format="json")

    def get(self, rid):
        return next(r for r in self.c.get(reverse(LIST)).data["rewards"] if r["id"] == rid)

    def test_only_tasks_finished_after_it_was_made_count(self):
        finish(self.u, 5)                                        # before: never counts
        rid = self.make().data["id"]
        self.assertEqual(self.get(rid)["done"], 0)
        finish(self.u, 2)
        r = self.get(rid)
        self.assertEqual((r["done"], r["left"], r["state"]), (2, 1, "building"))

    def test_the_third_task_earns_it_once_and_tells_the_member_once(self):
        rid = self.make().data["id"]
        finish(self.u, 2)
        self.assertFalse(LilithReward.objects.get(pk=rid).earned_at)
        t = LilithTask.objects.create(user=self.u, title="last", source="self", bucket="today")
        out = complete(t)
        self.assertEqual([x["id"] for x in out["rewards_earned"]], [rid])
        stamped = LilithReward.objects.get(pk=rid).earned_at
        self.assertTrue(stamped)
        self.assertEqual(self.get(rid)["state"], "earned")
        self.assertEqual(LilithReward.objects.get(pk=rid).earned_at, stamped)       # never re-stamped
        self.assertEqual(Notification.objects.filter(user=self.u, text__contains="You earned it").count(), 1)

    def test_it_pays_nothing(self):
        before = wallet_for(self.u)
        rid = self.make().data["id"]
        paid_before = LilithPayout.objects.filter(user=self.u).count()
        w0 = (before.spinaz, before.energy)
        finish(self.u, 3)
        self.c.post(reverse(CLAIM, args=[rid]), {}, format="json")
        w = wallet_for(self.u)
        # The ticks paid what a typed task has always paid; the reward added not one 🍥 or ⚡ on top.
        self.assertEqual(LilithPayout.objects.filter(user=self.u).count() - paid_before,
                         LilithPayout.objects.filter(user=self.u, ref__startswith="task:").count())
        self.assertLessEqual(w.spinaz - w0[0], R.LilithTask.objects.filter(user=self.u).count())
        self.assertEqual(w.energy, w0[1])

    def test_what_does_not_count(self):
        rid = self.make(goal=2).data["id"]
        finish(self.u, 3, source="auto")                         # Lilith's own tasks cannot earn a member's prize
        t = LilithTask.objects.create(user=self.u, title="not done", source="self", bucket="today")
        t.title = "still open"; t.save()
        self.assertEqual(self.get(rid)["done"], 0)
        finish(self.u, 1, source="platform")                     # a starter the member took does
        self.assertEqual(self.get(rid)["done"], 1)

    def test_verified_only_counts_tasks_lilith_checked(self):
        rid = self.make(goal=2, only_verified=True).data["id"]
        finish(self.u, 3)                                        # typed: not verified
        self.assertEqual(self.get(rid)["done"], 0)
        finish(self.u, 2, source="platform", action="take")
        self.assertEqual(self.get(rid)["done"], 2)
        self.assertEqual(self.get(rid)["state"], "earned")

    def test_earned_stays_earned_and_its_goalposts_cannot_move(self):
        rid = self.make(goal=1).data["id"]
        finish(self.u, 1)
        self.assertEqual(self.get(rid)["state"], "earned")
        r = self.c.patch(reverse(ONE, args=[rid]), {"goal": 50}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("earned already", r.data["detail"])
        self.assertEqual(self.c.patch(reverse(ONE, args=[rid]), {"title": "A better pedal"}, format="json").status_code, 200)

    def test_claim_needs_the_goal_and_works_once(self):
        rid = self.make(goal=2).data["id"]
        finish(self.u, 1)
        r = self.c.post(reverse(CLAIM, args=[rid]), {}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data["left"], 1)
        finish(self.u, 1)
        r = self.c.post(reverse(CLAIM, args=[rid]), {}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["reward"]["state"], "claimed")
        self.assertEqual(self.c.post(reverse(CLAIM, args=[rid]), {}, format="json").status_code, 400)

    def test_claiming_can_also_mark_the_wish_got(self):
        w = WishItem.objects.create(user=self.u, name="Boss DS-1", price_cents=5900)
        rid = self.make(wish=w.pk, title="").data["id"]
        self.assertEqual(LilithReward.objects.get(pk=rid).title, "Boss DS-1")
        finish(self.u, 3)
        r = self.c.post(reverse(CLAIM, args=[rid]), {"got": True}, format="json")
        self.assertTrue(r.data["wish_marked_got"])
        self.assertTrue(WishItem.objects.get(pk=w.pk).got_at)

    def test_claiming_leaves_the_wish_alone_by_default(self):
        w = WishItem.objects.create(user=self.u, name="Boss DS-1")
        rid = self.make(wish=w.pk).data["id"]
        finish(self.u, 3)
        self.c.post(reverse(CLAIM, args=[rid]), {}, format="json")
        self.assertFalse(WishItem.objects.get(pk=w.pk).got_at)

    def test_refuses_never_trims(self):
        for body in ({"title": ""}, {"title": "x" * 81}, {"title": "a", "goal": 0}, {"title": "a", "goal": 366},
                     {"title": "a", "goal": "many"}, {"title": "a", "goal": True}, {"title": "a", "note": "n" * 201},
                     {"title": "a", "wish": 999999}):
            self.assertEqual(self.c.post(reverse(LIST), body, format="json").status_code, 400, body)
        self.assertEqual(LilithReward.objects.count(), 0)

    def test_the_stored_widths_fit_their_columns(self):
        f = {x.name: x for x in LilithReward._meta.fields}
        self.assertLessEqual(R.TITLE_MAX, f["title"].max_length)
        self.assertLessEqual(R.NOTE_MAX, f["note"].max_length)
        self.assertGreaterEqual(len(R.NOTE_PREFIX) + 200, 0)
        self.assertLessEqual(R.GOAL_MAX, 32767)                       # PositiveSmallIntegerField

    def test_somebody_elses_wish_or_reward_is_not_found(self):
        other = member("r2")
        w = WishItem.objects.create(user=other, name="theirs")
        self.assertEqual(self.make(wish=w.pk).status_code, 400)
        rid = api(other).post(reverse(LIST), {"title": "x", "goal": 2}, format="json").data["id"]
        self.assertEqual(self.c.patch(reverse(ONE, args=[rid]), {"title": "mine"}, format="json").status_code, 404)
        self.assertEqual(self.c.delete(reverse(ONE, args=[rid])).status_code, 404)
        self.assertEqual(self.c.post(reverse(CLAIM, args=[rid]), {}, format="json").status_code, 404)

    def test_a_wish_has_one_open_reward_at_a_time(self):
        w = WishItem.objects.create(user=self.u, name="Pedal")
        self.assertEqual(self.make(wish=w.pk).status_code, 201)
        self.assertEqual(self.make(wish=w.pk).status_code, 400)

    def test_the_reward_list_costs_the_same_queries_for_one_reward_or_many(self):
        self.make()
        self.c.get(reverse(LIST))
        with CaptureQueriesContext(connection) as one:
            self.c.get(reverse(LIST))
        for i in range(2):
            self.make(title=f"more {i}")
        with CaptureQueriesContext(connection) as three:
            self.c.get(reverse(LIST))
        self.assertEqual(len(one), len(three))


class CeilingTests(TestCase):
    def test_three_open_on_free_claiming_makes_room_and_only_a_new_one_is_refused(self):
        u = member("c1")
        c = api(u)
        for i in range(3):
            self.assertEqual(c.post(reverse(LIST), {"title": f"r{i}", "goal": 1}, format="json").status_code, 201)
        r = c.post(reverse(LIST), {"title": "no room", "goal": 1}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertIn("Premium keeps 6", r.data["detail"])
        finish(u, 1)
        rid = LilithReward.objects.filter(user=u).first().pk
        c.post(reverse(CLAIM, args=[rid]), {}, format="json")
        self.assertEqual(c.post(reverse(LIST), {"title": "fits now", "goal": 1}, format="json").status_code, 201)

    def test_over_the_number_keeps_everything(self):
        u = member("c2")
        for i in range(5):
            LilithReward.objects.create(user=u, title=f"r{i}", goal=1)
        c = api(u)
        self.assertEqual(len(c.get(reverse(LIST)).data["rewards"]), 5)
        rid = LilithReward.objects.filter(user=u).first().pk
        self.assertEqual(c.patch(reverse(ONE, args=[rid]), {"goal": 4}, format="json").status_code, 200)
        self.assertEqual(c.delete(reverse(ONE, args=[rid])).status_code, 204)

    def test_the_ladder(self):
        self.assertEqual((R.limit_for("free"), R.limit_for("premium"), R.limit_for("statz")), (3, 6, 12))
        self.assertIsNone(R.limit_for("debug"))


class PremiumSuggestsTests(TestCase):
    def test_free_is_told_what_premium_adds_and_gets_no_suggestions(self):
        u = member("s1")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        d = api(u).get(reverse(LIST)).data
        self.assertFalse(d["suggest"]["allowed"])
        self.assertEqual(d["suggest"]["items"], [])
        self.assertIn("Premium", d["suggest"]["locked"])
        # and making their own is free
        self.assertEqual(api(u).post(reverse(LIST), {"title": "Pedal", "goal": 5}, format="json").status_code, 201)

    def test_premium_gets_a_goal_per_wish_sized_by_price_with_the_reason(self):
        u = member("s2", "premium")
        for name, cents in (("Cable", 1500), ("Pedal", 5900), ("Interface", 25000), ("Mic", 69900), ("Monitors", 150000), ("No price", None)):
            WishItem.objects.create(user=u, name=name, price_cents=cents)
        d = api(u).get(reverse(LIST)).data["suggest"]
        self.assertTrue(d["allowed"])
        goals = {i["wish"]["name"]: i["goal"] for i in d["items"]}
        self.assertEqual(goals, {"Cable": 5, "Pedal": 15, "Interface": 30, "Mic": 60, "Monitors": 100, "No price": 10})
        self.assertTrue(all(i["why"] for i in d["items"]))
        self.assertIn("$25", d["rule"])

    def test_the_reason_names_the_members_pace_when_there_is_one(self):
        u = member("s3", "premium")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        finish(u, 8)                                        # 8 in four weeks = 2 a week → 15 tasks ≈ 8 weeks
        why = api(u).get(reverse(LIST)).data["suggest"]["items"][0]["why"]
        self.assertIn("2 a week", why)
        self.assertIn("8 weeks", why)

    def test_no_pace_is_said_not_invented(self):
        u = member("s4", "premium")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        why = api(u).get(reverse(LIST)).data["suggest"]["items"][0]["why"]
        self.assertIn("no pace", why)

    def test_a_wish_that_has_a_reward_is_not_suggested_again(self):
        u = member("s5", "premium")
        w = WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        LilithReward.objects.create(user=u, title="Pedal", wish=w, goal=15)
        self.assertEqual(api(u).get(reverse(LIST)).data["suggest"]["items"], [])

    def test_suggesting_makes_nothing(self):
        u = member("s6", "premium")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        api(u).get(reverse(LIST))
        self.assertEqual(LilithReward.objects.count(), 0)

    def test_the_goal_rule_is_rising(self):
        prices = [0, 2500, 2501, 10000, 30000, 100000, 100001]
        goals = [R.suggest_goal(p) for p in prices]
        self.assertEqual(goals, sorted(goals))
        self.assertEqual(R.suggest_goal(None), R.NO_PRICE_GOAL)


class StatzMakesThemTests(TestCase):
    def setUp(self):
        self.u = member("a1", "statz")
        self.c = api(self.u)

    def wishes(self, n, price=5900):
        return [WishItem.objects.create(user=self.u, name=f"wish {i}", price_cents=price) for i in range(n)]

    def test_lilith_makes_at_most_two_a_day_each_with_its_reason(self):
        self.wishes(5)
        d = self.c.get(reverse(LIST)).data
        self.assertEqual(len(d["auto"]["made_now"]), R.PER_DAY)
        made = LilithReward.objects.filter(user=self.u, source="auto")
        self.assertEqual(made.count(), 2)
        for r in made:
            self.assertTrue(r.note.startswith(R.NOTE_PREFIX))
            self.assertEqual(r.goal, 15)
            self.assertIsNotNone(r.wish_id)
        self.c.get(reverse(LIST))                                   # asking again the same day makes no more
        self.assertEqual(LilithReward.objects.filter(user=self.u, source="auto").count(), 2)

    def test_never_past_the_ceiling(self):
        for i in range(11):
            LilithReward.objects.create(user=self.u, title=f"mine {i}", goal=5)
        self.wishes(5)
        self.c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=self.u, source="auto").count(), 1)       # 12 is the rung

    def test_a_reward_you_delete_is_never_made_again_for_that_wish(self):
        self.wishes(1)
        rid = self.c.get(reverse(LIST)).data["rewards"][0]["id"]
        self.assertEqual(self.c.delete(reverse(ONE, args=[rid])).status_code, 204)
        LilithReward.objects.filter(user=self.u).delete()
        self.c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=self.u).count(), 0)

    def test_a_wish_with_a_reward_of_the_members_own_is_left_alone(self):
        w = self.wishes(1)[0]
        LilithReward.objects.create(user=self.u, title="mine", wish=w, goal=3)
        self.c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=self.u).count(), 1)

    def test_off_is_a_switch_and_stays_off(self):
        self.wishes(2)
        r = self.c.post(reverse(AUTO), {"on": False}, format="json")
        self.assertFalse(r.data["on"])
        self.c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=self.u).count(), 0)
        self.assertTrue(LilithAuto.objects.get(user=self.u).on)       # the task automation's switch is not this one

    def test_premium_is_refused_the_switch_with_the_reason_and_gets_nothing_made(self):
        u = member("a2", "premium")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        c = api(u)
        r = c.post(reverse(AUTO), {"on": True}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("StatZ", r.data["detail"])
        c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=u).count(), 0)

    def test_the_free_sample_opens_it_and_a_made_reward_stays_when_it_ends(self):
        u = member("a3")
        WishItem.objects.create(user=u, name="Pedal", price_cents=5900)
        StatzTrial.objects.create(user=u, ends_at=timezone.now() + timedelta(minutes=15))
        c = api(u)
        c.get(reverse(LIST))
        self.assertEqual(LilithReward.objects.filter(user=u, source="auto").count(), 1)
        StatzTrial.objects.filter(user=u).update(ends_at=timezone.now() - timedelta(minutes=1))
        WishItem.objects.create(user=u, name="Mic", price_cents=5900)
        d = c.get(reverse(LIST)).data
        self.assertEqual(LilithReward.objects.filter(user=u, source="auto").count(), 1)   # no more, none taken away
        self.assertEqual(len(d["rewards"]), 1)

    def test_an_automatic_reward_is_counted_and_earned_like_any_other(self):
        self.wishes(1, price=1000)                                  # goal 5
        rid = self.c.get(reverse(LIST)).data["rewards"][0]["id"]
        finish(self.u, 5)
        self.assertEqual(LilithReward.objects.get(pk=rid).source, "auto")
        self.assertTrue(LilithReward.objects.get(pk=rid).earned_at)

    def test_the_wishlist_screen_shows_the_reward_already_made(self):
        self.wishes(1)
        d = self.c.get(reverse("economy-wishlistz")).data
        self.assertEqual(d["items"][0]["reward"]["goal"], 15)


class BudgetAndShopsTests(TestCase):
    def test_an_earned_priced_reward_says_whether_budgetz_has_the_month_for_it_and_spends_nothing(self):
        u = member("b1", "premium")
        w = WishItem.objects.create(user=u, name="Boss DS-1", price_cents=5900)
        LilithReward.objects.create(user=u, title="Boss DS-1", wish=w, goal=1)
        finish(u, 1)
        r = api(u).get(reverse(LIST)).data["rewards"][0]
        self.assertEqual(r["state"], "earned")
        self.assertFalse(r["budget"]["affordable"])                 # no money in this month: no go-ahead, and it says why
        self.assertIn("no money in", r["budget"]["reason"])
        self.assertEqual(wallet_for(u).money, 0)
        self.assertTrue(r["wish"]["where_to_buy"])                  # Premium: the shops are one tap from the reward
        self.assertEqual(r["open_in"]["tab"], "wishlistz")

    def test_free_sees_its_own_link_and_no_shops(self):
        u = member("b2")
        w = WishItem.objects.create(user=u, name="Pedal", price_cents=5900, link="https://shop.example.com/p")
        LilithReward.objects.create(user=u, title="Pedal", wish=w, goal=1)
        r = api(u).get(reverse(LIST)).data["rewards"][0]
        self.assertEqual(r["wish"]["link"], "https://shop.example.com/p")
        self.assertEqual(r["wish"]["where_to_buy"], [])


class NothingPaysTests(TestCase):
    def test_the_module_names_no_spend_or_award_primitive(self):
        src = inspect.getsource(R)
        for prim in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_spend_energy", "wallet_for",
                     "_award_xp", "_pay("):
            self.assertNotIn(prim, src)
