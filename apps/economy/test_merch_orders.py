"""MerchZ: what a buyer gets, where a shipped order's money is, and what stays after a listing goes."""
import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import merch_orders as mo
from .itemcards import cards
from .models import (Block, MerchFile, MerchItem, MerchPurchase, Notification, Transaction, Wallet, profile_for, storage_used_bytes,
                     wallet_for)

User = get_user_model()
M = "/api/economy/merch/"
MEDIA = tempfile.mkdtemp()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 30
HOME = "Sam Jones, 12 Long Street, New Haven CT 06510"


@override_settings(MEDIA_ROOT=MEDIA)
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.seller, self.s = self.member("maker")
        self.buyer, self.b = self.member("fan", 10000)

    def member(self, name, cents=0):
        u = User.objects.create_user(name, f"{name}@x.test", "pw12345!")
        wallet_for(u)
        Wallet.objects.filter(user=u).update(money_cents=cents)
        c = APIClient()
        c.force_authenticate(u)
        return u, c

    def cash(self, u):
        return Wallet.objects.get(user=u).money_cents

    def young(self, u):
        p = profile_for(u)
        p.birthday = (date.today() - timedelta(days=365 * 15)).isoformat()
        p.save()

    def file_item(self, body=b"PK\x03\x04stuff", name="pack.zip"):
        r = self.s.post(M, {"title": "Drum pack", "price_cents": 1000, "delivery": "file"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        pk = r.data["item"]["id"]
        up = self.s.post(f"{M}{pk}/files/", {"file": SimpleUploadedFile(name, body)}, format="multipart")
        self.assertEqual(up.status_code, 201, up.data)
        r = self.s.patch(f"{M}{pk}/", {"active": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return pk

    def ship_item(self, **more):
        r = self.s.post(M, {"title": "Tour hoodie", "price_cents": 3000, "delivery": "ship", "shipping_cents": 500, **more}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["item"]["id"]

    def order(self, **more):
        r = self.b.post(f"{M}{self.ship_item(**more)}/buy/", {"price_cents": 3500, "address": HOME, "option": (more.get("options") or [""])[0]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return MerchPurchase.objects.get(pk=r.data["order"]["id"])

    def do(self, c, o, do, **more):
        return c.post(f"{M}orders/{o.pk}/", {"do": do, **more}, format="json")


class DownloadTests(Base):
    def test_the_buyer_gets_the_file_and_the_seller_is_paid(self):
        pk = self.file_item()
        shown = self.b.get(M).data["items"][0]
        self.assertEqual(shown["gets"], [{"name": "pack.zip", "size_bytes": 9}])
        self.assertNotIn("take", str(shown))
        r = self.b.post(f"{M}{pk}/buy/", {"price_cents": 1000}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        got = APIClient().get(r.data["order"]["files"][0]["url"])
        self.assertEqual(b"".join(got.streaming_content), b"PK\x03\x04stuff")
        self.assertIn('attachment; filename="pack.zip"', got["Content-Disposition"])
        self.assertEqual(self.cash(self.buyer), 9000)
        self.assertEqual(self.cash(self.seller), 1000 - MerchPurchase.objects.get().dev_tax_cents)
        again = self.b.post(f"{M}{pk}/buy/", {"price_cents": 1000}, format="json")
        self.assertEqual((again.status_code, self.cash(self.buyer)), (409, 9000))

    def test_nobody_else_is_given_a_link_and_a_forged_one_opens_nothing(self):
        pk = self.file_item()
        self.b.post(f"{M}{pk}/buy/", {}, format="json")
        self.assertEqual(self.s.get(M + "orders/").data["orders"][0]["files"], [])
        self.assertEqual(APIClient().get(M + "take/abc:def/").status_code, 403)
        f = MerchFile.objects.get()
        self.assertEqual(APIClient().get(f"{M}photo/f{f.pk}/{f.file.name.rsplit('/', 1)[-1]}").status_code, 404)

    def test_it_is_not_on_sale_until_it_has_its_file(self):
        r = self.s.post(M, {"title": "Empty", "price_cents": 1000, "delivery": "file"}, format="json")
        pk = r.data["item"]["id"]
        self.assertFalse(r.data["item"]["active"])
        self.assertEqual(self.s.patch(f"{M}{pk}/", {"active": True}, format="json").status_code, 409)
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {}, format="json").status_code, 404)

    def test_programs_and_pages_are_refused_and_storage_counts(self):
        pk = self.file_item()
        self.assertEqual(storage_used_bytes(self.seller), 9)
        for name, body in (("a.exe", b"MZ123"), ("song.wav", b"MZ123"), ("x.html", b"<html>"), ("y.txt", b"<!DOCTYPE html>")):
            r = self.s.post(f"{M}{pk}/files/", {"file": SimpleUploadedFile(name, body)}, format="multipart")
            self.assertEqual(r.status_code, 400, name)
        self.assertEqual(self.b.post(f"{M}{pk}/files/", {"file": SimpleUploadedFile("a.zip", b"PK")}, format="multipart").status_code, 404)

    def test_what_was_sold_keeps_opening_after_the_listing_goes(self):
        pk = self.file_item()
        self.b.post(f"{M}{pk}/buy/", {}, format="json")
        f = MerchFile.objects.get()
        self.assertEqual(self.s.delete(f"{M}files/{f.pk}/").status_code, 409)
        self.assertEqual(self.s.delete(f"{M}{pk}/").data["off_sale"], pk)
        self.assertEqual(self.b.get(M).data["items"], [])
        self.assertEqual(len(self.b.get(M + "orders/").data["orders"][0]["files"]), 1)

    def test_an_unsold_listing_goes_with_its_files(self):
        pk = self.file_item()
        stored = MerchFile.objects.get().file
        self.assertTrue(stored.storage.exists(stored.name))
        self.assertEqual(self.s.delete(f"{M}{pk}/").data["deleted"], pk)
        self.assertFalse(stored.storage.exists(stored.name))

    def test_pictures_are_open_and_only_pictures(self):
        pk = self.file_item()
        bad = self.s.post(f"{M}{pk}/files/", {"photo": 1, "file": SimpleUploadedFile("a.png", b"not one")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        r = self.s.post(f"{M}{pk}/files/", {"photo": 1, "file": SimpleUploadedFile("a.png", PNG)}, format="multipart")
        got = APIClient().get(r.data["item"]["image_url"])
        self.assertEqual((got.status_code, got["Content-Type"]), (200, "image/png"))


class ShippedTests(Base):
    def test_the_money_is_held_then_goes_to_the_seller_when_it_arrives(self):
        o = self.order()
        self.assertEqual((self.cash(self.buyer), self.cash(self.seller), o.state), (6500, 0, "to_ship"))
        self.assertEqual(self.s.get(M + "orders/").data["orders"][0]["address"], HOME)
        self.assertEqual(self.do(self.b, o, "arrived").status_code, 409)
        self.assertEqual(self.do(self.s, o, "sent", tracking="USPS 123").data["order"]["state"], "sent")
        self.assertEqual(self.do(self.b, o, "arrived").status_code, 200)
        o.refresh_from_db()
        self.assertEqual((o.state, o.address), ("done", ""))
        self.assertEqual(self.cash(self.seller), 3500 - o.dev_tax_cents)
        self.assertEqual(self.do(self.b, o, "arrived").status_code, 409)
        self.assertEqual(self.cash(self.seller), 3500 - o.dev_tax_cents)

    def test_the_fee_is_on_the_price_and_not_on_the_shipping(self):
        from .models import membership_for
        self.assertEqual(self.order().dev_tax_cents, round(3000 * membership_for(self.buyer).dev_tax_rate))

    def test_cancelling_before_it_is_sent_gives_it_all_back_and_the_stock_too(self):
        o = self.order(stock=1)
        it = MerchItem.objects.get()
        self.assertEqual(it.stock, 0)
        _, other = self.member("late", 9000)
        self.assertEqual(other.post(f"{M}{it.pk}/buy/", {"address": HOME}, format="json").status_code, 409)
        self.do(self.b, o, "cancel")
        it.refresh_from_db()
        self.assertEqual((self.cash(self.buyer), it.stock), (10000, 1))

    def test_it_settles_by_itself_both_ways(self):
        a, b = self.order(), self.order()
        MerchPurchase.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(days=mo.SHIP_DAYS, hours=1))
        self.do(self.s, b, "sent")
        self.assertEqual(mo.settle(MerchPurchase.objects.all()), (1, 0))
        self.assertEqual(self.cash(self.buyer), 6500)
        MerchPurchase.objects.filter(pk=b.pk).update(sent_at=timezone.now() - timedelta(days=mo.ARRIVE_DAYS, hours=1))
        self.assertEqual(mo.settle(MerchPurchase.objects.all()), (0, 1))
        self.assertEqual(mo.settle(MerchPurchase.objects.all()), (0, 0))

    def test_a_problem_stops_the_clock_and_the_owner_can_decide(self):
        o = self.order()
        self.do(self.s, o, "sent")
        self.assertEqual(self.do(self.b, o, "problem", problem="Wrong size came").status_code, 200)
        MerchPurchase.objects.filter(pk=o.pk).update(sent_at=timezone.now() - timedelta(days=90))
        self.assertEqual(mo.settle(MerchPurchase.objects.all()), (0, 0))
        boss = User.objects.create_user("boss", "b@x.test", "x", is_superuser=True, is_staff=True)
        c = APIClient()
        c.force_authenticate(boss)
        stuck = c.get(M + "orders/").data["problems"][0]
        self.assertEqual((stuck["problem"], stuck["address"]), ("Wrong size came", ""))
        self.assertEqual(self.do(c, o, "refund").status_code, 200)
        self.assertEqual((self.cash(self.buyer), self.cash(self.seller)), (10000, 0))

    def test_a_stranger_can_do_nothing(self):
        o = self.order()
        _, c = self.member("nosy")
        self.assertEqual(self.do(c, o, "sent").status_code, 404)
        self.assertEqual(c.get(M + "orders/").data["orders"], [])

    def test_the_price_on_the_button_is_the_price(self):
        pk = self.ship_item()
        for body, code in (({"price_cents": 3000, "address": HOME}, 409), ({"price_cents": 3500, "address": "home"}, 400)):
            self.assertEqual(self.b.post(f"{M}{pk}/buy/", body, format="json").status_code, code)
        self.assertEqual(self.cash(self.buyer), 10000)
        self.assertFalse(MerchPurchase.objects.exists())

    def test_a_choice_has_to_be_one_of_the_choices(self):
        pk = self.ship_item(options=["S", "M"])
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {"address": HOME, "option": "XL"}, format="json").status_code, 400)
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {"address": HOME, "option": "M"}, format="json").data["order"]["option"], "M")

    def test_not_enough_money_leaves_the_stock_alone(self):
        pk = self.ship_item(stock=2)
        Wallet.objects.filter(user=self.buyer).update(money_cents=100)
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {"address": HOME}, format="json").status_code, 402)
        self.assertEqual(MerchItem.objects.get().stock, 2)

    def test_known_minors_neither_buy_nor_sell_shipped_things(self):
        pk = self.ship_item()
        self.young(self.buyer)
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {"address": HOME}, format="json").status_code, 403)
        self.assertEqual(self.b.post(M, {"title": "x", "price_cents": 500, "delivery": "ship"}, format="json").status_code, 403)
        self.assertEqual(self.b.post(M, {"title": "x", "price_cents": 500, "delivery": "file"}, format="json").status_code, 201)

    def test_a_block_hides_the_shop_both_ways(self):
        pk = self.ship_item()
        Block.objects.create(blocker=self.seller, blocked=self.buyer)
        self.assertEqual(self.b.get(M).data["items"], [])
        self.assertEqual(self.b.post(f"{M}{pk}/buy/", {"address": HOME}, format="json").status_code, 404)

    def test_closing_an_account_sends_what_is_held_to_the_one_who_stays(self):
        o = self.order()
        self.seller.delete()
        o.refresh_from_db()
        self.assertEqual((self.cash(self.buyer), o.state, o.title, o.seller), (10000, "refunded", "Tour hoodie", None))

    def test_a_buyer_closing_after_it_was_sent_pays_the_seller(self):
        o, p = self.order(), self.order()
        self.do(self.s, o, "sent")
        self.buyer.delete()
        self.assertEqual(self.cash(self.seller), 3500 - o.dev_tax_cents)
        self.assertFalse(Transaction.objects.filter(user_id=p.buyer_id).exists())
        self.assertTrue(Notification.objects.filter(user=self.seller, text__contains="Don't send it").exists())

    def test_only_a_buyer_who_has_it_rates_it(self):
        o = self.order()
        self.assertEqual(self.do(self.b, o, "rate", rating=9).status_code, 409)
        self.do(self.s, o, "sent")
        self.do(self.b, o, "arrived")
        self.assertEqual(self.do(self.s, o, "rate", rating=10).status_code, 409)
        self.assertEqual(self.do(self.b, o, "rate", rating=11).status_code, 400)
        self.do(self.b, o, "rate", rating=8)
        shown = self.b.get(M).data["items"][0]
        self.assertEqual((shown["rating"], shown["rated"], shown["sold"]), (8, 1, 1))

    def test_they_may_write_to_each_other_about_it(self):
        from .messages_view import is_cold
        self.assertTrue(is_cold(self.buyer, self.seller))
        self.order()
        self.assertFalse(is_cold(self.buyer, self.seller) or is_cold(self.seller, self.buyer))


class ShelfTests(Base):
    def test_an_old_listing_waits_for_its_seller_and_they_are_told_once(self):
        it = MerchItem.objects.create(seller=self.seller, title="Old", price_cents=500)
        self.assertEqual(self.b.get(M).data["items"], [])
        self.assertTrue(self.s.get(M + "?mine=1").data["items"][0]["needs"])
        self.assertEqual((mo.run()["asked to finish"], mo.run()["asked to finish"]), (1, 0))
        self.s.patch(f"{M}{it.pk}/", {"delivery": "ship"}, format="json")
        self.assertEqual(len(self.b.get(M).data["items"]), 1)

    def test_search_category_sort_and_pages(self):
        for n in range(27):
            MerchItem.objects.create(seller=self.seller, title=f"Print {n}", price_cents=500 + n, category="art", delivery="ship")
        r = self.b.get(M + "?sort=high&category=art").data
        self.assertEqual((len(r["items"]), r["items"][0]["price_cents"], r["next_offset"]), (24, 526, 24))
        self.assertEqual(len(self.b.get(M + "?offset=24").data["items"]), 3)
        self.assertEqual(len(self.b.get(M + "?q=maker+26").data["items"]), 1)
        self.assertEqual(self.b.get(M + "?category=beats").data["items"], [])
        self.assertEqual(self.b.get(M + "?id=abc").data["items"], [])

    def test_a_page_costs_the_same_however_long_it_is(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost():
            with CaptureQueriesContext(connection, ) as q:
                self.b.get(M)
            return len(q)
        self.ship_item()
        cost()                                   # the first read makes rows a member has once
        one = cost()
        for _ in range(8):
            self.ship_item()
        self.assertEqual(cost(), one)

    def test_the_logged_out_shelf_never_browses_to_a_minor(self):
        pk = self.file_item()
        c = APIClient()
        self.assertEqual(len(c.get(M + "public/").data["items"]), 1)
        self.young(self.seller)
        self.assertEqual(c.get(M + "public/").data["items"], [])
        self.assertEqual(len(c.get(f"{M}public/?id={pk}").data["items"]), 1)

    def test_it_has_a_card_while_it_is_on_sale(self):
        pk = self.ship_item()
        self.assertEqual(cards([f"merch:{pk}"], self.buyer)[f"merch:{pk}"]["path"], f"/merch?i={pk}")
        self.s.patch(f"{M}{pk}/", {"active": False}, format="json")
        self.assertEqual(cards([f"merch:{pk}"], self.buyer), {})

    def test_the_owner_taking_it_down_is_final(self):
        from .owner_moderate import OwnerModerateView
        pk = self.ship_item()
        it = MerchItem.objects.get()
        OwnerModerateView._apply("merch", it, "delete", {}, None, None)
        self.assertEqual(self.b.get(M).data["items"], [])
        self.assertEqual(self.s.patch(f"{M}{pk}/", {"active": True}, format="json").status_code, 409)

    def test_bad_forms_say_what_is_wrong(self):
        for body in ({"title": "", "price_cents": 500}, {"title": "a", "price_cents": 50}, {"title": "a", "price_cents": "x"},
                     {"title": "a", "price_cents": 500, "delivery": "pigeon"}, {"title": "a", "price_cents": 500, "stock": "many"},
                     {"title": "a", "price_cents": 500, "description": "x" * 501}, {"title": "a", "price_cents": 500, "options": [str(i) for i in range(13)]}):
            self.assertEqual(self.s.post(M, body, format="json").status_code, 400, body)
