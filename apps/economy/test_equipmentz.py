"""EquipmentZ: the ONE inventory list (it replaced the name InVenTorieZ), with where each piece was bought, and a way to bring in a wish that
was got or a reward that was claimed. No second list, nothing spent, and a link is cleaned, never trusted."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .inventoryz import inventory_shown
from .models import LilithReward, WishItem, profile_for
from .social import INVENTORY_MAX, clean_inventory

User = get_user_model()
E, IMP, LINK = "/api/economy/equipmentz/", "/api/economy/equipmentz/import/", "/api/economy/equipmentz/link/"


def member(name):
    return User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")


def api(u):
    c = APIClient(); c.force_authenticate(u); return c


class LinkOnAPieceTests(TestCase):
    def test_the_profile_cleaner_keeps_a_good_link_and_drops_a_bad_one_without_refusing(self):
        out = clean_inventory([
            {"name": "SM7B", "kind": "microphone", "link": "sweetwater.com/store/detail/SM7B"},
            {"name": "Evil", "kind": "other", "link": "javascript:alert(1)"},
            {"name": "Login", "kind": "other", "link": "https://u:p@shop.com/x"},
        ])
        self.assertEqual(out[0]["link"], "https://sweetwater.com/store/detail/SM7B")
        self.assertNotIn("link", out[1])
        self.assertNotIn("link", out[2])
        self.assertEqual(len(out), 3)                              # the piece is kept, only the link goes

    def test_a_link_survives_a_profile_save_that_sends_the_piece_back(self):
        u = member("l1"); c = api(u)
        c.post("/api/economy/profile/", {"inventory": [{"name": "SM7B", "kind": "microphone", "link": "https://shop.example.com/m"}]}, format="json")
        got = c.get(E).data["items"]
        self.assertEqual(got[0]["link"], "https://shop.example.com/m")

    def test_set_change_and_clear_where_it_was_bought(self):
        u = member("l2"); c = api(u)
        p = profile_for(u); p.inventory = [{"name": "SM7B", "kind": "microphone", "where": "studio", "note": ""}]; p.save()
        r = c.patch(LINK, {"name": " sm7b ", "link": "shop.example.com/sm7b"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["items"][0]["link"], "https://shop.example.com/sm7b")
        r = c.patch(LINK, {"name": "SM7B", "link": ""}, format="json")
        self.assertNotIn("link", r.data["items"][0])
        for bad in ("javascript:x", "ftp://a.com/b", "https://u:p@a.com/b", "https://localhost/x"):
            self.assertEqual(c.patch(LINK, {"name": "SM7B", "link": bad}, format="json").status_code, 400, bad)
        self.assertEqual(c.patch(LINK, {"name": "Nope", "link": "https://a.com/b"}, format="json").status_code, 404)

    def test_another_member_sees_the_link_where_they_see_the_piece_and_the_worth_only_if_allowed(self):
        owner = member("l3")
        p = profile_for(owner)
        p.inventory = [{"name": "SM7B", "kind": "microphone", "where": "studio", "note": "", "price_cents": 39900,
                        "link": "https://shop.example.com/m"}]
        p.visibility = {"inventory_value": "private"}
        p.save()
        shown = inventory_shown(profile_for(owner), member("l3b"))
        self.assertEqual(shown[0]["link"], "https://shop.example.com/m")
        self.assertNotIn("price_cents", shown[0])

    def test_equipmentz_is_the_whole_inventory_clothes_included(self):
        u = member("l4")
        p = profile_for(u)
        p.inventory = [{"name": "Strat", "kind": "instrument"}, {"name": "Hoodie", "kind": "clothing"}]; p.save()
        d = api(u).get(E).data
        self.assertEqual([x["name"] for x in d["items"]], ["Strat", "Hoodie"])
        self.assertEqual(d["count"], 2)
        self.assertIn("clothes", d["note"])


class ImportTests(TestCase):
    def setUp(self):
        self.u = member("i1"); self.c = api(self.u)

    def wish(self, **kw):
        return WishItem.objects.create(user=self.u, **{"name": "Boss DS-1", "kind": "gear", "price_cents": 5900,
                                                       "link": "https://shop.example.com/ds1", **kw})

    def test_a_got_wish_is_offered_and_comes_in_with_its_name_and_link_but_not_its_price(self):
        w = self.wish(got_at=timezone.now())
        self.wish(name="Not yet")                                   # not got, no reward: not offered
        d = self.c.get(E).data
        self.assertEqual([x["name"] for x in d["importable"]], ["Boss DS-1"])
        self.assertEqual(d["importable"][0]["source"], "wishlistz")
        r = self.c.post(IMP, {"wish": w.pk, "kind": "outboard", "where": "studio"}, format="json")
        self.assertEqual(r.status_code, 201)
        piece = r.data["items"][0]
        self.assertEqual((piece["name"], piece["kind"], piece["where"], piece["link"]), ("Boss DS-1", "outboard", "studio", "https://shop.example.com/ds1"))
        self.assertNotIn("price_cents", piece)
        self.assertEqual(r.data["importable"], [])                  # now a piece, so no longer offered

    def test_the_price_comes_over_as_worth_only_when_ticked(self):
        w = self.wish(got_at=timezone.now())
        r = self.c.post(IMP, {"wish": w.pk, "with_price": True}, format="json")
        self.assertEqual(r.data["items"][0]["price_cents"], 5900)

    def test_a_claimed_reward_offers_its_wish_and_importing_marks_it_got(self):
        w = self.wish()
        LilithReward.objects.create(user=self.u, title="Boss DS-1", wish=w, goal=1, earned_at=timezone.now(), claimed_at=timezone.now())
        d = self.c.get(E).data
        self.assertEqual(d["importable"][0]["source"], "rewardz")
        self.assertIn("Claimed on ReWardZ", d["importable"][0]["source_label"])
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 201)
        self.assertTrue(WishItem.objects.get(pk=w.pk).got_at)

    def test_a_wish_that_is_neither_got_nor_claimed_is_refused(self):
        w = self.wish()
        r = self.c.post(IMP, {"wish": w.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("what you own", r.data["detail"])
        self.assertEqual(profile_for(self.u).inventory, [])

    def test_a_got_clothes_wish_comes_in_as_clothing(self):
        w = self.wish(kind="merch", got_at=timezone.now(), name="Tour hoodie")
        d = self.c.get(E).data
        self.assertEqual(d["importable"][0]["kind"], "clothing")
        r = self.c.post(IMP, {"wish": w.pk}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["items"][0]["kind"], "clothing")

    def test_twice_is_refused_and_so_is_somebody_elses_wish(self):
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 201)
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 400)
        theirs = WishItem.objects.create(user=member("i2"), name="Theirs", got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": theirs.pk}, format="json").status_code, 400)
        self.assertEqual(self.c.post(IMP, {"wish": "x"}, format="json").status_code, 400)

    def test_bad_kind_or_place_is_refused_not_guessed(self):
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk, "kind": "spaceship"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(IMP, {"wish": w.pk, "where": "moon"}, format="json").status_code, 400)

    def test_a_full_inventory_refuses_a_new_piece(self):
        p = profile_for(self.u)
        p.inventory = [{"name": f"p{i}", "kind": "other"} for i in range(INVENTORY_MAX)]; p.save()
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 402)

    def test_it_is_the_one_list_and_spends_nothing(self):
        import inspect
        from . import equipmentz
        src = inspect.getsource(equipmentz)
        for prim in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "wallet_for"):
            self.assertNotIn(prim, src)
        self.assertNotIn("models.Model", src)                      # no table of its own
