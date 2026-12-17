"""WishlistZ: private, a volume ceiling that only refuses a NEW wish, links cleaned never trusted, and shop links that are
Premium's and built from the name alone."""
from urllib.parse import quote_plus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import wishlistz as W
from .models import Membership, WishItem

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
        self.assertEqual([s["key"] for s in shops], [m[0] for m in W.MARKETS])
        for s in shops:
            self.assertTrue(s["url"].startswith("https://"), s)
            self.assertIn(quote_plus("Shure SM7B"), s["url"])
            self.assertNotIn("SECRET", s["url"])
            self.assertNotIn("39900", s["url"])
            self.assertNotIn("tag=", s["url"])                 # no affiliate tag, and the note says so

    def test_each_kind_searches_the_shops_that_carry_it(self):
        self.assertEqual([s["key"] for s in W.where_to_buy("Serum", "software")], ["sweetwater", "thomann", "amazon"])
        self.assertEqual([s["key"] for s in W.where_to_buy("Hoodie", "merch")], ["amazon", "ebay"])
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
