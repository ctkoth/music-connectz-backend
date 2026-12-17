"""WishlistZ: private, a volume ceiling that only refuses a NEW wish, links cleaned never trusted, and shop links that are
Premium's and built from the name alone."""
from urllib.parse import quote_plus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import wishlistz as W
from .models import BudgetLine, Membership, WishItem

User = get_user_model()
LIST, ONE = "economy-wishlistz", "economy-wish"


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


class WishTests(TestCase):
    def setUp(self):
        self.u = member("w1")
        self.c = api(self.u)

    def add(self, **kw):
        return self.c.post(reverse(LIST), {"name": "Boss DS-1", **kw}, format="json")

    def test_make_edit_mark_got_and_delete(self):
        r = self.add(kind="gear", price_cents=5900, note=" a  pedal ")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data["name"], r.data["note"], r.data["price_cents"]), ("Boss DS-1", "a pedal", 5900))
        wid = r.data["id"]
        r = self.c.patch(reverse(ONE, args=[wid]), {"name": "Boss DS-2", "price_cents": ""}, format="json")
        self.assertEqual((r.data["name"], r.data["price_cents"]), ("Boss DS-2", None))
        r = self.c.patch(reverse(ONE, args=[wid]), {"got": True}, format="json")
        self.assertTrue(r.data["got"])
        r = self.c.patch(reverse(ONE, args=[wid]), {"got": False}, format="json")
        self.assertFalse(r.data["got"])
        self.assertEqual(self.c.delete(reverse(ONE, args=[wid])).status_code, 204)
        self.assertEqual(WishItem.objects.count(), 0)

    def test_refuses_never_trims(self):
        self.assertEqual(self.c.post(reverse(LIST), {"name": "  "}, format="json").status_code, 400)
        self.assertEqual(self.add(name="x" * 81).status_code, 400)
        self.assertEqual(self.add(note="n" * 201).status_code, 400)
        self.assertEqual(self.add(kind="spaceship").status_code, 400)
        for bad in (-1, 10_000_001, "ten", 5.5, True):
            self.assertEqual(self.add(price_cents=bad).status_code, 400, bad)
        self.assertEqual(WishItem.objects.count(), 0)

    def test_the_stored_widths_fit_their_columns(self):
        # SQLite ignores varchar length and Postgres does not: every bound the code allows must fit the column.
        f = {x.name: x for x in WishItem._meta.fields}
        self.assertLessEqual(W.NAME_MAX, f["name"].max_length)
        self.assertLessEqual(W.NOTE_MAX, f["note"].max_length)
        self.assertLessEqual(W.LINK_MAX, f["link"].max_length)
        self.assertTrue(all(len(k) <= f["kind"].max_length for k in W.KIND_KEYS))

    def test_a_buy_link_is_cleaned_and_a_bad_one_is_refused(self):
        r = self.add(link="sweetwater.com/store/detail/DS1")
        self.assertEqual(r.data["link"], "https://sweetwater.com/store/detail/DS1")
        for bad in ("javascript:alert(1)", "https://user:pw@shop.com/x", "ftp://shop.com/x", "https://localhost/x",
                    "https://shop.com/a b", "data:text/html,<b>"):
            self.assertEqual(self.add(link=bad).status_code, 400, bad)
        self.assertEqual(self.add(link="").data["link"], "")

    def test_another_member_cannot_see_or_touch_it(self):
        wid = self.add().data["id"]
        other = api(member("w2"))
        self.assertEqual(other.get(reverse(LIST)).data["items"], [])
        self.assertEqual(other.patch(reverse(ONE, args=[wid]), {"name": "mine"}, format="json").status_code, 404)
        self.assertEqual(other.delete(reverse(ONE, args=[wid])).status_code, 404)
        self.assertEqual(WishItem.objects.get(pk=wid).name, "Boss DS-1")

    def test_a_logged_out_caller_gets_nothing(self):
        self.assertIn(APIClient().get(reverse(LIST)).status_code, (401, 403))


class CeilingTests(TestCase):
    def test_free_keeps_twelve_active_and_only_a_new_one_is_refused(self):
        u = member("c1")
        c = api(u)
        self.assertEqual(W.limit_for("free"), 12)
        for i in range(12):
            self.assertEqual(c.post(reverse(LIST), {"name": f"w{i}"}, format="json").status_code, 201)
        r = c.post(reverse(LIST), {"name": "one more"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertTrue(r.data["at_limit"])
        self.assertIn("Premium keeps 24", r.data["detail"])
        self.assertIn("StatZ keeps 48", r.data["detail"])
        # getting one makes room, and a got one can come back only if it fits.
        first = WishItem.objects.filter(user=u).first()
        self.assertTrue(c.patch(reverse(ONE, args=[first.pk]), {"got": True}, format="json").data["got"])
        self.assertEqual(c.post(reverse(LIST), {"name": "now it fits"}, format="json").status_code, 201)
        self.assertEqual(c.patch(reverse(ONE, args=[first.pk]), {"got": False}, format="json").status_code, 402)

    def test_somebody_over_the_number_keeps_everything_and_can_still_edit(self):
        u = member("c2")
        for i in range(15):
            WishItem.objects.create(user=u, name=f"w{i}")
        c = api(u)
        d = c.get(reverse(LIST)).data
        self.assertEqual(len(d["items"]), 15)
        w = WishItem.objects.filter(user=u).first()
        self.assertEqual(c.patch(reverse(ONE, args=[w.pk]), {"name": "renamed"}, format="json").status_code, 200)
        self.assertEqual(c.post(reverse(LIST), {"name": "new"}, format="json").status_code, 402)
        self.assertEqual(c.delete(reverse(ONE, args=[w.pk])).status_code, 204)

    def test_the_ladder_is_strictly_rising_and_the_owner_is_unlimited(self):
        self.assertTrue(W.LIMITS["free"] < W.LIMITS["premium"] < W.LIMITS["statz"])
        self.assertIsNone(W.limit_for("debug"))


class WhereToBuyTests(TestCase):
    def test_free_has_no_shop_links_and_is_told_what_premium_adds(self):
        u = member("b1")
        c = api(u)
        c.post(reverse(LIST), {"name": "Shure SM7B", "link": "https://shop.example.com/sm7b"}, format="json")
        d = c.get(reverse(LIST)).data
        self.assertFalse(d["buy"]["allowed"])
        self.assertEqual(d["items"][0]["where_to_buy"], [])
        self.assertIn("Premium", d["buy"]["locked"])
        self.assertEqual(d["items"][0]["link"], "https://shop.example.com/sm7b")    # their own link is theirs at every tier

    def test_premium_gets_a_search_on_each_shop_built_from_the_name_alone(self):
        u = member("b2", "premium")
        c = api(u)
        c.post(reverse(LIST), {"name": "Shure SM7B", "kind": "gear", "note": "SECRET NOTE", "price_cents": 39900}, format="json")
        d = c.get(reverse(LIST)).data
        self.assertTrue(d["buy"]["allowed"])
        shops = d["items"][0]["where_to_buy"]
        self.assertEqual([s["key"] for s in shops], W.KIND_MARKETS["gear"])
        for s in shops:
            self.assertTrue(s["url"].startswith("https://"), s)
            self.assertIn(quote_plus("Shure SM7B"), s["url"])
            self.assertNotIn("SECRET", s["url"])
            self.assertNotIn("39900", s["url"])
            self.assertNotIn("tag=", s["url"])                 # no affiliate tag, and the note says so

    def test_each_kind_searches_the_shops_that_carry_it(self):
        software = [s["key"] for s in W.where_to_buy("Serum", "software")]
        self.assertEqual(software[:3], ["sweetwater", "bhphoto", "amazon"])
        self.assertIn("pluginboutique", software[:6])            # a plugin shop near the top, not a guitar shop only
        self.assertNotIn("reverb", software)
        merch = [s["key"] for s in W.where_to_buy("Hoodie", "merch")]
        self.assertEqual(merch[:3], ["amazon", "walmart", "ebay"])
        self.assertIn("nike", merch[:6])
        self.assertNotIn("sweetwater", merch)
        for kind in ("instrument", "gear", "accessory"):
            self.assertEqual([s["key"] for s in W.where_to_buy("x", kind)][:6], W.TOP, kind)
        # a name with characters that mean something in a query string cannot add a parameter
        url = W.where_to_buy("a&b=c#d", "gear")[0]["url"]
        self.assertNotIn("&b=c", url)
        self.assertNotIn("#d", url)

    def test_every_template_has_exactly_one_slot_and_is_https(self):
        for key, label, tpl in W.MARKETS:
            self.assertEqual(tpl.count("{q}"), 1, key)
            self.assertTrue(tpl.startswith("https://"), key)
        for kind, keys in W.KIND_MARKETS.items():
            self.assertTrue(set(keys) <= {m[0] for m in W.MARKETS}, kind)
            self.assertEqual(len(keys), len(set(keys)), f"{kind} lists a shop twice")

    def test_there_are_fifty_shops_and_every_one_is_reachable_from_some_kind(self):
        keys = [m[0] for m in W.MARKETS]
        self.assertEqual(len(keys), 50)
        self.assertEqual(len(keys), len(set(keys)))
        reachable = set().union(*[set(v) for v in W.KIND_MARKETS.values()])
        self.assertEqual(reachable, set(keys), "a shop no kind searches is a dead entry")
        hosts = [tpl.split("/")[2] for _, _, tpl in W.MARKETS]
        self.assertEqual(len(hosts), len(set(hosts)), "two entries for one shop")


class NothingSpendsTests(TestCase):
    def test_the_module_names_no_spend_primitive(self):
        # A wish list costs nothing and pays nothing; test_credit_outcomes would otherwise want it declared.
        import inspect
        src = inspect.getsource(W)
        for prim in ("spend_spinaz", "award_spinaz", "charge_ai_usage", "_spend_energy", "award_energy", "wallet_for"):
            self.assertNotIn(prim, src)

    def test_the_wishlist_is_in_the_account_export(self):
        u = member("e1")
        WishItem.objects.create(user=u, name="Neumann U87", price_cents=350000)
        d = api(u).get("/api/economy/account/export/").data
        self.assertEqual([w["name"] for w in d["wishlist"]], ["Neumann U87"])


class BudgetBeforeBuyingTests(TestCase):
    """Every priced wish is checked against BudgetZ before it is bought; logging the spend is the member's tick."""

    def put_in(self, u, cents=100000):
        import datetime as dt
        from .models import BudgetLine
        BudgetLine.objects.create(user=u, kind="income", category="Other", amount_cents=cents, on=dt.date.today(), note="gig")

    def test_a_priced_wish_gets_a_verdict_in_its_category_and_spends_nothing(self):
        u = member("g1"); c = api(u)
        self.put_in(u, 100000)
        c.post(reverse(LIST), {"name": "Mic stand", "kind": "accessory", "price_cents": 4500}, format="json")
        c.post(reverse(LIST), {"name": "Serum", "kind": "software", "price_cents": 18900}, format="json")
        c.post(reverse(LIST), {"name": "Dream", "kind": "gear", "price_cents": 9_000_000}, format="json")
        c.post(reverse(LIST), {"name": "No price"}, format="json")
        items = {i["name"]: i for i in c.get(reverse(LIST)).data["items"]}
        self.assertTrue(items["Mic stand"]["budget"]["affordable"])
        self.assertEqual(items["Mic stand"]["budget_category"], "Gear")          # stands and storage are Gear
        self.assertEqual(items["Serum"]["budget_category"], "Software")
        self.assertFalse(items["Dream"]["budget"]["affordable"])
        self.assertIn("left this month", items["Dream"]["budget"]["reason"])
        self.assertIsNone(items["No price"]["budget"])
        from .models import BudgetLine
        self.assertEqual(BudgetLine.objects.filter(user=u, kind="expense").count(), 0)

    def test_no_money_in_means_no_go_ahead_and_it_says_why(self):
        u = member("g2"); c = api(u)
        c.post(reverse(LIST), {"name": "Pedal", "price_cents": 5900}, format="json")
        b = c.get(reverse(LIST)).data["items"][0]["budget"]
        self.assertFalse(b["affordable"])
        self.assertIn("no money in", b["reason"])

    def test_a_category_limit_is_part_of_the_verdict(self):
        import datetime as dt
        from .models import BudgetLimit
        u = member("g3"); c = api(u)
        self.put_in(u, 100000)
        BudgetLimit.objects.create(user=u, category="Gear", monthly_cents=3000)
        c.post(reverse(LIST), {"name": "Rack case", "kind": "accessory", "price_cents": 5000}, format="json")
        b = c.get(reverse(LIST)).data["items"][0]["budget"]
        self.assertFalse(b["affordable"])
        self.assertIn("Gear limit", b["reason"])

    def test_the_member_can_pick_the_category_and_it_is_refused_when_long(self):
        u = member("g4"); c = api(u)
        w = c.post(reverse(LIST), {"name": "Rack", "kind": "accessory", "budget_category": "Studio time"}, format="json").data
        self.assertEqual(w["budget_category"], "Studio time")
        self.assertEqual(c.patch(reverse(ONE, args=[w["id"]]), {"budget_category": "x" * 41}, format="json").status_code, 400)
        self.assertEqual(c.patch(reverse(ONE, args=[w["id"]]), {"budget_category": ""}, format="json").data["budget_category"], "Gear")

    def test_got_logs_the_spend_only_when_ticked_and_only_once(self):
        from .models import BudgetLine
        u = member("g5"); c = api(u)
        a = c.post(reverse(LIST), {"name": "Boss DS-1", "kind": "gear", "price_cents": 5900}, format="json").data["id"]
        r = c.patch(reverse(ONE, args=[a]), {"got": True}, format="json")
        self.assertNotIn("budget_logged", r.data)
        self.assertEqual(BudgetLine.objects.filter(user=u).count(), 0)           # not ticked: nothing recorded behind their back
        b = c.post(reverse(LIST), {"name": "Stand", "kind": "accessory", "price_cents": 4500}, format="json").data["id"]
        r = c.patch(reverse(ONE, args=[b]), {"got": True, "log_spend": True}, format="json")
        self.assertTrue(r.data["budget_logged"]["logged"])
        line = BudgetLine.objects.get(user=u)
        self.assertEqual((line.kind, line.category, line.amount_cents, line.source), ("expense", "Gear", 4500, "manual"))
        c.patch(reverse(ONE, args=[b]), {"got": False}, format="json")
        r = c.patch(reverse(ONE, args=[b]), {"got": True, "log_spend": True}, format="json")
        self.assertFalse(r.data["budget_logged"]["logged"])                      # once per wish
        self.assertEqual(BudgetLine.objects.filter(user=u).count(), 1)

    def test_a_wish_with_no_price_has_nothing_to_log(self):
        u = member("g6"); c = api(u)
        a = c.post(reverse(LIST), {"name": "Something"}, format="json").data["id"]
        r = c.patch(reverse(ONE, args=[a]), {"got": True, "log_spend": True}, format="json")
        self.assertFalse(r.data["budget_logged"]["logged"])


class PriceLogTests(TestCase):
    def setUp(self):
        self.u = member("pl1")
        self.c = api(self.u)
        self.w = self.c.post(reverse(LIST), {"name": "Focusrite 2i2", "kind": "gear", "price_cents": 18000,
                                             "target_cents": 14000}, format="json").data

    def price(self, cents, shop="Sweetwater"):
        return self.c.post(reverse("economy-wish-price", args=[self.w["id"]]), {"price_cents": cents, "shop": shop}, format="json")

    def test_a_logged_price_is_a_record_and_says_so(self):
        r = self.price(17000)
        self.assertEqual(r.status_code, 201)
        self.assertFalse(r.data["hit"])
        w = self.c.get(reverse(LIST)).data["items"][0]
        self.assertEqual(w["watch"]["last_cents"], 17000)
        self.assertEqual(w["watch"]["lowest_cents"], 17000)
        self.assertFalse(w["watch"]["at_target"])
        self.assertIn("Nothing is looked up", w["watch"]["note"])
        self.assertEqual(w["price_cents"], 18000)               # logging never changes what the member declared

    def test_a_price_at_or_under_the_target_is_said_once(self):
        from .models import Notification
        r = self.price(13500)
        self.assertTrue(r.data["hit"])
        self.assertEqual(Notification.objects.filter(user=self.u, item_id="wishlistz").count(), 1)
        self.assertTrue(self.c.get(reverse(LIST)).data["items"][0]["watch"]["at_target"])

    def test_budgetz_is_asked_about_the_price_just_seen_and_nothing_is_spent(self):
        r = self.price(13500)
        self.assertIn("budget", r.data)
        self.assertEqual(BudgetLine.objects.filter(user=self.u).count(), 0)

    def test_junk_and_zero_are_refused_and_nobody_else_can_log_or_delete(self):
        self.assertEqual(self.price(0).status_code, 400)
        self.assertEqual(self.price("lots").status_code, 400)
        other = api(member("pl2"))
        url = reverse("economy-wish-price", args=[self.w["id"]])
        self.assertEqual(other.post(url, {"price_cents": 100}, format="json").status_code, 404)
        pid = self.price(15000).data["item"]["watch"]["prices"][0]["id"]
        self.assertEqual(other.delete(reverse("economy-wish-price-del", args=[self.w["id"], pid])).status_code, 404)
        self.assertEqual(self.c.delete(reverse("economy-wish-price-del", args=[self.w["id"], pid])).status_code, 204)

    def test_the_list_costs_the_same_queries_for_one_wish_or_many(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.price(15000)
        with CaptureQueriesContext(connection) as one:
            self.c.get(reverse(LIST))
        for i in range(6):
            w = self.c.post(reverse(LIST), {"name": f"Thing {i}"}, format="json").data
            self.c.post(reverse("economy-wish-price", args=[w["id"]]), {"price_cents": 1000 + i}, format="json")
        with CaptureQueriesContext(connection) as many:
            self.c.get(reverse(LIST))
        self.assertEqual(len(many), len(one))


class FromCoachTests(TestCase):
    def setUp(self):
        from .models import TakeScore
        self.u = member("fc1")
        self.c = api(self.u)
        self.take = TakeScore.objects.create(user=self.u, app_key="singz", overall=6, upgrades={"items": [
            {"category": "microphone", "heading": "A mic that rejects the room", "products": [{"name": "Shure SM7B"}, {"name": "Rode NT1"}]},
            {"category": "room", "heading": "Treat first reflections", "products": [{"name": "Foam panels"}]}]})

    def add(self, item, product, take=None):
        return self.c.post(reverse("economy-wish-from-coach"),
                           {"take_id": (take or self.take).pk, "item": item, "product": product}, format="json")

    def test_the_name_comes_from_the_coachs_own_advice_never_the_request(self):
        r = self.add(0, 1)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["item"]["name"], "Rode NT1")
        self.assertEqual(r.data["item"]["kind"], "gear")
        self.assertIn("Suggested by the singz coach", r.data["item"]["note"])
        self.assertIsNone(r.data["item"]["price_cents"])        # the advice never sets a price
        r = self.c.post(reverse("economy-wish-from-coach"), {"take_id": self.take.pk, "item": 0, "product": 0, "name": "EVIL"}, format="json")
        self.assertEqual(r.data["item"]["name"], "Shure SM7B")
        self.assertEqual(self.add(1, 0).data["item"]["kind"], "accessory")

    def test_the_same_suggestion_twice_is_one_wish(self):
        self.add(0, 0)
        r = self.add(0, 0)
        self.assertTrue(r.data["already"])
        self.assertEqual(WishItem.objects.filter(user=self.u).count(), 1)

    def test_somebody_elses_take_and_a_missing_index_are_not_found(self):
        other = api(member("fc2"))
        r = other.post(reverse("economy-wish-from-coach"), {"take_id": self.take.pk, "item": 0, "product": 0}, format="json")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.add(5, 0).status_code, 404)
        self.assertEqual(self.add("x", 0).status_code, 400)

    def test_it_obeys_the_ceiling_like_any_new_wish(self):
        for i in range(W.LIMITS["free"]):
            WishItem.objects.create(user=self.u, name=f"w{i}")
        self.assertEqual(self.add(0, 0).status_code, 402)


class ProjectionTests(TestCase):
    """Coach score if you get it? — from the member's OWN past gear for the skill, with a question mark."""
    def setUp(self):
        import datetime
        from django.utils import timezone
        from .models import TakeScore, profile_for
        self.u = member("pj1")
        self.c = api(self.u)
        p = profile_for(self.u)
        d1 = (timezone.now() - datetime.timedelta(days=60)).date()
        d2 = (timezone.now() - datetime.timedelta(days=20)).date()
        p.personas = [{"name": "Artist", "emoji": "🎤", "skills": [{"name": "Singer", "periods": [{"start": "2020-01-01", "end": ""}]}]}]
        p.inventory = [{"name": "Mic A", "kind": "instrument", "where": "home", "skills": ["Singer"], "acquired": d1.isoformat()},
                       {"name": "Mic B", "kind": "instrument", "where": "home", "skills": ["Singer"], "acquired": d2.isoformat()}]
        p.save()
        # takes: three at 5 before d1, three at 7 between, three at 8 after d2
        def take(score, day):
            t = TakeScore.objects.create(user=self.u, app_key="singz", overall=score, scores={})
            TakeScore.everything.filter(pk=t.pk).update(created_at=datetime.datetime.combine(day, datetime.time(12), tzinfo=datetime.timezone.utc))
        for i in range(3):
            take(5, d1 - datetime.timedelta(days=3 + i))
            take(7, d1 + datetime.timedelta(days=3 + i))
            take(8, d2 + datetime.timedelta(days=3 + i))

    def wish(self, **kw):
        r = self.c.post(reverse(LIST), {"name": "Neve preamp", "kind": "gear", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return next(i for i in self.c.get(reverse(LIST)).data["items"] if i["id"] == r.data["id"])

    def test_the_projection_is_the_middle_of_your_own_past_changes_and_lists_them(self):
        w = self.wish(skill="Singer")
        p = w["projection"]
        self.assertIn("Singer", self.c.get(reverse(LIST)).data["skills"])
        # Mic A: 5 before, 7 and 8 since (median 7.5) → +2.5; Mic B: 6 before (5s and 7s), 8 since → +2
        self.assertEqual(sorted(x["change"] for x in p["pieces"]), [2, 2.5])
        self.assertEqual(p["projected"], round((2 + 2.5) / 2, 1))
        self.assertIn("A guess, not a promise", p["note"])

    def test_no_skill_no_projection_and_too_few_pieces_is_a_reason_not_a_number(self):
        self.assertIsNone(self.wish()["projection"])
        from .models import profile_for
        pr = profile_for(self.u)
        pr.inventory = pr.inventory[:1]
        pr.save()
        p = self.wish(skill="Singer")["projection"]
        self.assertIsNone(p["projected"])
        self.assertIn("Nothing projected", p["why"])

    def test_a_skill_that_is_not_on_the_profile_is_refused_and_a_got_wish_has_none(self):
        r = self.c.post(reverse(LIST), {"name": "x", "skill": "Drummer"}, format="json")
        self.assertEqual(r.status_code, 400)
        w = self.wish(skill="Singer")
        self.c.patch(reverse(ONE, args=[w["id"]]), {"got": True}, format="json")
        got = next(i for i in self.c.get(reverse(LIST)).data["items"] if i["id"] == w["id"])
        self.assertIsNone(got["projection"])


class SkillAskTests(TestCase):
    """Is it for this skill? — a suggestion from a written rule, only from the member's own skills, asked once."""
    def setUp(self):
        from .models import profile_for
        self.u = member("ask1")
        self.c = api(self.u)
        p = profile_for(self.u)
        p.personas = [{"name": "Artist", "emoji": "🎤", "skills": [{"name": "Singer"}, {"name": "Bassist"}, {"name": "Producer"}]}]
        p.save()

    def add(self, name, **kw):
        r = self.c.post(reverse(LIST), {"name": name, "kind": "gear", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def item(self, pk):
        return next(i for i in self.c.get(reverse(LIST)).data["items"] if i["id"] == pk)

    def sug(self, name):
        return self.c.get(reverse("economy-wish-suggest-skill"), {"name": name}).data["suggestions"]

    def test_a_microphone_asks_about_the_singer_skill_with_its_reason(self):
        s = self.sug("Shure SM7B microphone")
        self.assertEqual([x["skill"] for x in s], ["Singer"])
        self.assertIn("SingZ coach", s[0]["because"])

    def test_only_skills_on_the_profile_are_ever_suggested(self):
        from .models import profile_for
        p = profile_for(self.u)
        p.personas = [{"name": "Artist", "skills": [{"name": "Bassist"}]}]
        p.save()
        self.assertEqual(self.sug("Neumann microphone"), [])          # nobody on this profile sings or raps

    def test_a_bass_trap_is_not_a_bass_and_an_unknown_thing_asks_nothing(self):
        self.assertEqual(self.sug("Bass trap acoustic panels"), [])
        self.assertEqual(self.sug("Standing desk"), [])
        self.assertEqual([x["skill"] for x in self.sug("Fender bass amp")], ["Bassist"])

    def test_a_word_inside_another_word_does_not_count(self):
        self.assertEqual(self.sug("Microsoft Surface"), [])            # 'mic' is not 'Microsoft'

    def test_an_unanswered_wish_carries_the_question_and_yes_or_no_ends_it(self):
        pk = self.add("Rode microphone")
        ask = self.item(pk)["skill_ask"]
        self.assertEqual(ask[0]["skill"], "Singer")
        r = self.c.patch(reverse(ONE, args=[pk]), {"skill": "Singer", "skill_asked": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(self.item(pk)["skill_ask"])
        self.assertEqual(self.item(pk)["skill"], "Singer")
        pk2 = self.add("Another microphone")
        self.c.patch(reverse(ONE, args=[pk2]), {"skill_asked": True}, format="json")
        self.assertIsNone(self.item(pk2)["skill_ask"])                  # a no stays a no
        self.assertEqual(self.item(pk2)["skill"], "")

    def test_a_skill_not_on_the_profile_is_still_refused_when_answering_yes(self):
        pk = self.add("Rode microphone")
        r = self.c.patch(reverse(ONE, args=[pk]), {"skill": "Astronaut"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_a_coach_suggested_wish_names_its_coach_as_the_reason(self):
        pk = self.add("Odd thing", note="Suggested by the singz coach — a thing")
        self.assertIn("Your SingZ coach suggested it", self.item(pk)["skill_ask"][0]["because"])

    def test_a_wish_with_a_skill_is_not_asked_and_the_answer_comes_across_to_gear(self):
        pk = self.add("Rode microphone", skill="Singer")
        self.assertIsNone(self.item(pk)["skill_ask"])
        self.c.patch(reverse(ONE, args=[pk]), {"got": True}, format="json")
        r = self.c.post(reverse("economy-equipmentz-import"), {"wish": pk, "kind": "instrument", "where": "home"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        from .models import profile_for
        piece = next(x for x in profile_for(self.u).inventory if x["name"] == "Rode microphone")
        self.assertEqual(piece["skills"], ["Singer"])


class StatzAutoTieTests(TestCase):
    """StatZ ties a wish or a piece of gear to its one clear skill by itself — and says why, and an untie stays untied."""
    def setUp(self):
        from .models import profile_for
        self.u = member("auto1")
        self.c = api(self.u)
        p = profile_for(self.u)
        p.personas = [{"name": "Artist", "skills": [{"name": "Singer"}, {"name": "Bassist"}, {"name": "Rapper"}]}]
        p.inventory = [{"name": "Fender bass amp", "kind": "instrument", "where": "home"},
                       {"name": "Shure microphone", "kind": "instrument", "where": "home"}]   # a mic is Singer OR Rapper: ambiguous
        p.save()

    def statz(self, on=True):
        from unittest import mock
        return mock.patch("apps.economy.statz_trial.has_statz", return_value=on)

    def wish(self, name, **kw):
        r = self.c.post(reverse(LIST), {"name": name, "kind": "gear", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def items(self):
        return {i["id"]: i for i in self.c.get(reverse(LIST)).data["items"]}

    def test_statz_ties_the_one_clear_skill_and_says_why(self):
        pk = self.wish("Fender bass amp")
        with self.statz():
            it = self.items()[pk]
        self.assertEqual(it["skill"], "Bassist")
        self.assertIn("BassZ coach", it["skill_auto"]["because"])
        self.assertIsNone(it["skill_ask"])

    def test_two_possible_skills_are_asked_never_picked(self):
        pk = self.wish("Shure microphone")
        with self.statz():
            it = self.items()[pk]
        self.assertEqual(it["skill"], "")
        self.assertEqual(sorted(x["skill"] for x in it["skill_ask"]), ["Rapper", "Singer"])

    def test_without_statz_nothing_is_tied(self):
        pk = self.wish("Fender bass amp")
        with self.statz(False):
            it = self.items()[pk]
        self.assertEqual(it["skill"], "")
        self.assertEqual(it["skill_ask"][0]["skill"], "Bassist")
        self.assertFalse(self.c.get(reverse(LIST)).data["skill_auto_state"]["allowed"])

    def test_untying_stays_untied_and_the_switch_stops_it(self):
        pk = self.wish("Fender bass amp")
        with self.statz():
            self.items()
            self.c.patch(reverse(ONE, args=[pk]), {"skill": ""}, format="json")
            it = self.items()[pk]
            self.assertEqual(it["skill"], "")
            self.assertIsNone(it["skill_auto"])
            pk2 = self.wish("Another bass amp")
            self.assertEqual(self.c.post(reverse("economy-wish-skill-auto"), {"on": False}, format="json").data["on"], False)
            self.assertEqual(self.items()[pk2]["skill"], "")

    def test_the_switch_cannot_be_turned_on_without_statz(self):
        with self.statz(False):
            r = self.c.post(reverse("economy-wish-skill-auto"), {"on": True}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_gear_is_tied_the_same_way_and_the_members_untie_sticks(self):
        from .models import profile_for
        with self.statz():
            r = self.c.get(reverse("economy-equipmentz"))
            self.assertEqual(r.status_code, 200)
            inv = {x["name"]: x for x in profile_for(self.u).inventory}
            self.assertEqual(inv["Fender bass amp"]["skills"], ["Bassist"])
            self.assertTrue(inv["Fender bass amp"]["skills_auto"])
            self.assertNotIn("skills", inv["Shure microphone"])        # ambiguous: left for the member
            self.c.patch(reverse("economy-equipmentz-skills"), {"name": "Fender bass amp", "skills": []}, format="json")
            self.c.get(reverse("economy-equipmentz"))
            inv = {x["name"]: x for x in profile_for(self.u).inventory}
            self.assertNotIn("skills", inv["Fender bass amp"])
