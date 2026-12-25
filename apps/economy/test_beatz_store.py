"""BeatZ as a store: several licenses on one beat, files only a buyer gets, an agreement that never changes, and offers."""
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.economy import beatz_terms
from apps.economy.beatz import clean_key, clean_tags, relative_key
from apps.economy.models import (
    BeatFile, BeatOffer, BeatOption, BeatPurchase, BeatZ, Block, ModerationAction, Notification, Transaction, Upload, Wallet, profile_for,
    storage_used_bytes,
)

User = get_user_model()
U = "/api/economy/beatz/"
MP3 = b"ID3\x04" + b"m" * 600
WAV = b"RIFF\x00\x00\x00\x00WAVE" + b"w" * 900
ZIP = b"PK\x03\x04" + b"z" * 1200
BODY = {"preview": MP3 + b"tag", "mp3": MP3, "wav": WAV, "stems": ZIP}


class Store(APITestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.enterContext(override_settings(MEDIA_ROOT=self.media))
        self.addCleanup(shutil.rmtree, self.media, True)
        self.prod, self.ann, self.bob = (User.objects.create_user(n, f"{n}@e.com", "pw12345!") for n in ("prod", "ann", "bob"))
        for u in (self.prod, self.ann, self.bob):
            Wallet.objects.create(user=u, spinaz=0, money_cents=50000)

    def as_(self, u):
        c = APIClient()
        if u:
            c.force_authenticate(user=u)
        return c

    def send(self, beat, kind, body=None, who=None):
        return self.as_(who or self.prod).post(f"{U}{beat}/files/", {"kind": kind, "file": SimpleUploadedFile("x.bin", body or BODY[kind])})

    def options(self, *kinds, **extra):
        price = {"mp3": 2000, "wav": 3500, "stems": 8000, "unlimited": 12000, "exclusive": 40000}
        return [{"kind": k, **({"price_cents": price[k]} if k in price else {}), **extra} for k in kinds]

    def make(self, *kinds, files=("preview", "mp3", "wav", "stems"), on=True, **extra):
        r = self.as_(self.prod).post(U, {"title": "Night Drive", "genre": "Trap", "tempo_bpm": 140, "key": "A minor", "tags": ["Dark", "#Piano", "dark"],
                                         "options": self.options(*kinds, **extra)}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        for k in files:
            self.assertEqual(self.send(r.data["id"], k).status_code, 201)
        if on:
            p = self.as_(self.prod).patch(f"{U}{r.data['id']}/", {"listed": True}, format="json")
            self.assertEqual(p.status_code, 200, p.data)
        return r.data["id"]

    def buy(self, who, beat, kind, **more):
        return self.as_(who).post(f"{U}{beat}/purchase/", {"option": kind, **more}, format="json")

    def money(self, u):
        return Wallet.objects.get(user=u).money_cents


class FilesTests(Store):
    def test_a_buyer_hears_the_preview_and_is_never_given_the_file(self):
        b = self.make("mp3", "wav")
        row = self.as_(self.ann).get(U).data["beats"][0]
        self.assertTrue(row["protected"])
        self.assertNotIn("files", row)
        self.assertEqual(b"".join(self.as_(None).get(row["audio_url"]).streaming_content), BODY["preview"])
        names = [f.file.name.rsplit("/", 1)[-1] for f in BeatFile.objects.exclude(kind="preview")]
        for url in (U, f"{U}{b}/", f"{U}{b}/purchase/?option=wav", f"{U}public/"):
            text = self.as_(self.ann).get(url).content.decode()
            self.assertNotIn("/take/", text)
            for n in names:
                self.assertNotIn(n, text)
        # Walking the ids of the open door finds nothing either.
        for f in BeatFile.objects.exclude(kind="preview"):
            self.assertEqual(self.as_(None).get(f"{U}hear/{f.pk}/{f.file.name.rsplit('/', 1)[-1]}").status_code, 404)

    def test_each_license_gives_its_own_files(self):
        b = self.make("free", "mp3", "wav", "stems")
        for kind, want in (("free", ["preview"]), ("mp3", ["mp3"]), ("wav", ["wav", "mp3"]), ("stems", ["stems", "wav", "mp3"])):
            r = self.buy(self.ann, b, kind)
            self.assertEqual(r.status_code, 201, r.data)
            got = r.data["license"]["files"]
            self.assertEqual([f["kind"] for f in got], want)
            first = self.as_(None).get(got[0]["url"])
            self.assertEqual(b"".join(first.streaming_content), BODY[want[0]])
            self.assertIn("attachment", first["Content-Disposition"])

    def test_a_download_link_runs_out_and_cant_be_made_up(self):
        b = self.make("mp3")
        url = self.buy(self.ann, b, "mp3").data["license"]["files"][0]["url"]
        from unittest import mock
        import time
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 7 * 3600):
            self.assertEqual(self.as_(None).get(url).status_code, 403)
        self.assertEqual(self.as_(None).get(f"{U}take/1/").status_code, 403)

    def test_a_bucket_hands_over_a_download_itself(self):
        from unittest import mock
        b = self.make("stems")
        url = self.buy(self.ann, b, "stems").data["license"]["files"][0]["url"]
        from django.core.files.storage import FileSystemStorage as store
        with mock.patch.object(store, "bucket_name", "media", create=True), mock.patch.object(store, "url", return_value="https://bucket/x?sig") as made:
            r = self.as_(None).get(url + "?dl=1")
            self.assertEqual((r.status_code, r["Location"]), (302, "https://bucket/x?sig"))
            self.assertIn("Night Drive stems.zip", made.call_args.kwargs["parameters"]["ResponseContentDisposition"])
            self.assertEqual(self.as_(None).get(url).status_code, 200)              # read by a screen: still from here

    def test_storage_refusing_the_file_changes_nothing(self):
        from unittest import mock
        b = self.make("mp3")
        before = list(BeatFile.objects.values_list("id", flat=True))
        with mock.patch("django.core.files.storage.FileSystemStorage._save", side_effect=RuntimeError("bucket down")), self.assertLogs("apps.economy.beatz_files"):
            self.assertEqual(self.send(b, "mp3").status_code, 503)
        self.assertEqual(list(BeatFile.objects.values_list("id", flat=True)), before)

    def test_a_file_is_read_not_trusted(self):
        b = self.make("mp3", files=(), on=False)
        for kind, body in (("wav", MP3), ("mp3", WAV), ("stems", MP3), ("preview", b"<html>")):
            self.assertEqual(self.send(b, kind, body).status_code, 400)
        self.assertEqual(self.send(b, "mp3", who=self.ann).status_code, 404)
        self.assertEqual(BeatFile.objects.count(), 0)

    def test_a_licensed_file_cant_be_swapped_but_the_preview_can(self):
        b = self.make("mp3", "wav")
        self.assertEqual(self.send(b, "mp3").status_code, 201)
        self.buy(self.ann, b, "wav")
        for k in ("mp3", "wav"):
            self.assertEqual(self.send(b, k).status_code, 409)
            self.assertEqual(self.as_(self.prod).delete(f"{U}{b}/files/{k}/").status_code, 409)
        self.assertEqual(self.send(b, "stems").status_code, 201)
        self.assertEqual(self.send(b, "preview").status_code, 201)

    def test_replacing_a_file_removes_the_old_one_and_they_count_as_storage(self):
        b = self.make("mp3")
        f = BeatFile.objects.get(kind="mp3")
        store, name = f.file.storage, f.file.name
        self.assertEqual(storage_used_bytes(self.prod), sum(len(x) for x in BODY.values()))
        self.send(b, "mp3")
        self.assertFalse(store.exists(name))
        self.assertEqual(BeatFile.objects.filter(beat=b, kind="mp3").count(), 1)
        from unittest import mock
        with mock.patch("apps.economy.beatz_files.limits_for", return_value={"upload_mb": 5, "storage_mb": 0}):
            self.assertEqual(self.send(b, "mp3").status_code, 409)
        with mock.patch("apps.economy.beatz_files.limits_for", return_value={"upload_mb": 0, "storage_mb": 5}):
            self.assertEqual(self.send(b, "mp3").status_code, 413)


class ListingTests(Store):
    def test_a_draft_is_nobodys_until_it_has_what_it_sells(self):
        b = self.make("mp3", "stems", files=("preview", "mp3"), on=False)
        self.assertEqual(self.as_(self.ann).get(U).data["beats"], [])
        r = self.as_(self.prod).patch(f"{U}{b}/", {"listed": True}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Stems", r.data["detail"])
        self.assertEqual(self.buy(self.ann, b, "mp3").status_code, 400)
        mine = self.as_(self.prod).get(f"{U}my-beats/").data["beats"][0]
        self.assertEqual(mine["missing"], [{"option": "stems", "needs": "stems"}])
        self.send(b, "stems")
        self.assertEqual(self.as_(self.prod).patch(f"{U}{b}/", {"listed": True}, format="json").status_code, 200)
        self.assertEqual(len(self.as_(self.ann).get(U).data["beats"]), 1)

    def test_options_are_checked_and_a_refusal_changes_nothing(self):
        b = self.make("mp3", "exclusive")
        for bad in ([], "x", [{"kind": "gold"}], self.options("mp3") * 2, [{"kind": "mp3", "price_cents": 5}],
                    [{"kind": "mp3", "price_cents": 2000, "terms": {"streams": "lots"}}], [{"kind": "mp3", "price_cents": 2000, "terms": {"share": 101}}],
                    [{"kind": "mp3", "price_cents": 2000, "terms": {"years": 0}}], [{"kind": "mp3", "price_cents": 2000, "terms": {"shows": "yes"}}],
                    [{"kind": "wav", "price_cents": 40000}, {"kind": "exclusive", "price_cents": 30000}]):
            self.assertEqual(self.as_(self.prod).patch(f"{U}{b}/", {"options": bad, "title": "Changed"}, format="json").status_code, 400, bad)
        self.assertEqual(sorted(BeatOption.objects.filter(beat=b).values_list("kind", flat=True)), ["exclusive", "mp3"])
        self.assertEqual(BeatZ.objects.get(pk=b).title, "Night Drive")

    def test_what_a_word_means_is_fixed_and_the_limits_are_the_producers(self):
        t = beatz_terms.clean_terms({"streams": 5, "shows": False, "share": 30}, "unlimited")
        self.assertIsNone(t["streams"])
        self.assertTrue(t["shows"])
        self.assertEqual(t["share"], 30)
        t = beatz_terms.clean_terms({"streams": "", "copies": 10, "years": 2}, "mp3")
        self.assertEqual((t["streams"], t["copies"], t["years"]), (None, 10, 2))

    def test_search(self):
        self.make("mp3")
        BeatZ.objects.create(producer=self.bob, title="Sunny", genre="boom bap", tempo_bpm=90, price_cents=500, musical_key="C", tags=",happy,",
                             audio_upload=Upload.objects.create(user=self.bob, file="uploads/9/s.mp3", name="s.mp3", size_bytes=1))
        def got(**q):
            return sorted(b["title"] for b in self.as_(self.ann).get(U, q).data["beats"])
        both = ["Night Drive", "Sunny"]
        self.assertEqual(got(), both)
        for q, want in (({"genre": "TRAP"}, ["Night Drive"]), ({"q": "drive"}, ["Night Drive"]), ({"q": "bob boom"}, ["Sunny"]), ({"tag": "#Dark"}, ["Night Drive"]),
                        ({"tag": "dar"}, []), ({"bpm_min": "100"}, ["Night Drive"]), ({"bpm_max": 100}, ["Sunny"]), ({"max_cents": 600}, ["Sunny"]),
                        ({"key": "Am"}, both), ({"key": "D"}, []), ({"license": "mp3"}, both), ({"license": "exclusive"}, []), ({"bpm_min": "abc"}, both),
                        ({"by": "bob"}, ["Sunny"])):
            self.assertEqual(got(**q), want, q)
        d = self.as_(self.ann).get(U, {"sort": "cheap"}).data
        self.assertEqual([b["title"] for b in d["beats"]], ["Sunny", "Night Drive"])
        self.assertEqual({g["name"] for g in d["genres"]}, {"Trap", "boom bap"})
        Block.objects.create(blocker=self.bob, blocked=self.ann)
        self.assertEqual(got(), ["Night Drive"])

    def test_browsing_costs_the_same_for_one_beat_or_many(self):
        self.make("mp3", "wav")
        c = self.as_(self.ann)
        c.get(U)
        def cost():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                c.get(U)
            return len(q)
        one = cost()
        for _ in range(3):
            self.make("mp3", "wav")
        self.assertEqual(cost(), one)

    def test_keep_for_later(self):
        b = self.make("mp3")
        c = self.as_(self.ann)
        self.assertEqual(c.post(f"{U}{b}/save/", {"on": "yes"}, format="json").status_code, 404)
        c.post(f"{U}{b}/save/", {"on": True}, format="json")
        self.assertTrue(c.get(U).data["beats"][0]["saved"])
        self.assertEqual(len(c.get(U, {"saved": 1}).data["beats"]), 1)
        c.post(f"{U}{b}/save/", {"on": False}, format="json")
        self.assertEqual(c.get(U, {"saved": 1}).data["beats"], [])

    def test_keys_and_tags(self):
        for raw, want in (("A minor", "Am"), ("bbm", "A#m"), ("F#", "F#"), ("Eb major", "D#"), ("H", ""), ("Am7", ""), ("", ""), (None, "")):
            self.assertEqual(clean_key(raw), want, raw)
        self.assertEqual((relative_key("Am"), relative_key("C"), relative_key("F#m")), ("C", "Am", "A"))
        self.assertEqual(clean_tags("#Dark, piano ,dark,"), ",dark,piano,")
        self.assertEqual(clean_tags([]), "")

    def test_delete_keeps_what_somebody_bought(self):
        b = self.make("mp3")
        store = [(f.file.storage, f.file.name) for f in BeatFile.objects.all()]
        self.buy(self.ann, b, "mp3")
        r = self.as_(self.prod).delete(f"{U}{b}/")
        self.assertFalse(r.data["deleted"])
        self.assertEqual(self.as_(self.bob).get(U).data["beats"], [])
        self.assertEqual(len(self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]["files"]), 1)
        c = self.make("mp3")
        gone = [(f.file.storage, f.file.name) for f in BeatFile.objects.filter(beat=c)]
        self.assertEqual(self.as_(self.ann).delete(f"{U}{c}/").status_code, 403)
        self.assertTrue(self.as_(self.prod).delete(f"{U}{c}/").data["deleted"])
        self.assertTrue(all(s.exists(n) for s, n in store))
        self.assertFalse(any(s.exists(n) for s, n in gone))


class BuyingTests(Store):
    def test_the_quote_is_what_moves(self):
        b = self.make("mp3", "wav")
        q = self.as_(self.ann).get(f"{U}{b}/purchase/?option=wav").data
        self.assertEqual((q["price_cents"], q["fee_cents"] + q["producer_cents"]), (3500, 3500))
        self.assertIn("Up to 250,000 audio streams", q["agreement"])
        self.assertEqual(self.buy(self.ann, b, "wav", price_cents=3500).status_code, 201)
        self.assertEqual((self.money(self.ann), self.money(self.prod)), (46500, 50000 + q["producer_cents"]))
        self.assertTrue(Notification.objects.filter(user=self.prod, kind="pay", item_id="beatz:sales").exists())
        self.assertEqual(Transaction.objects.filter(user=self.ann, app_key="beatz").count(), 1)
        self.assertEqual(self.buy(self.ann, b, "wav").status_code, 400)          # the same one twice
        self.assertEqual(self.buy(self.ann, b, "mp3").status_code, 201)          # another license is another sale
        self.assertEqual(self.money(self.ann), 44500)

    def test_a_price_that_moved_is_not_charged(self):
        b = self.make("mp3")
        self.as_(self.prod).patch(f"{U}{b}/", {"options": [{"kind": "mp3", "price_cents": 9900}]}, format="json")
        r = self.buy(self.ann, b, "mp3", price_cents=2000)
        self.assertEqual((r.status_code, r.data["price_cents"]), (409, 9900))
        self.assertEqual(self.buy(self.ann, b, "stems").status_code, 409)
        self.assertEqual(self.money(self.ann), 50000)

    def test_free_moves_no_money_and_writes_no_ledger(self):
        b = self.make("free", "mp3")
        before = Transaction.objects.count()
        self.assertEqual(self.buy(self.ann, b, "free").status_code, 201)
        self.assertEqual((self.money(self.ann), Transaction.objects.count()), (50000, before))
        e = self.as_(self.prod).get(f"{U}earnings/").data
        self.assertEqual((e["total_sales"], e["free_licenses"]), (0, 1))

    def test_exclusive_is_one_artist_for_good(self):
        b = self.make("mp3", "exclusive")
        self.buy(self.bob, b, "mp3")
        self.assertEqual(self.buy(self.ann, b, "exclusive").status_code, 201)
        for k in ("mp3", "exclusive"):
            self.assertEqual(self.buy(self.bob if k == "exclusive" else User.objects.create_user("cat"), b, k).status_code, 400)
        self.assertEqual(self.as_(self.bob).get(U).data["beats"], [])
        self.assertEqual(self.as_(self.prod).patch(f"{U}{b}/", {"listed": True}, format="json").status_code, 400)
        self.ann.delete()                                                       # the buyer leaving doesn't put it back
        self.assertEqual(self.buy(self.bob, b, "exclusive").status_code, 400)
        self.assertEqual(len(self.as_(self.bob).get(f"{U}purchases/").data["licenses"][0]["files"]), 1)

    def test_what_was_bought_outlives_the_listing_and_the_producer(self):
        b = self.make("mp3")
        self.buy(self.ann, b, "mp3")
        first = self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]
        self.as_(self.prod).patch(f"{U}{b}/", {"title": "Renamed", "options": [{"kind": "mp3", "price_cents": 100, "terms": {"streams": 1}}]}, format="json")
        again = self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]
        self.assertEqual((again["agreement"], again["lines"], again["title"]), (first["agreement"], first["lines"], "Night Drive"))
        from apps.accounts.erasure import delete_user
        paths = [(f.file.storage, f.file.name) for f in BeatFile.objects.all()]
        with self.captureOnCommitCallbacks(execute=True):
            delete_user(self.prod)
        left = self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]
        self.assertEqual((left["agreement"], left["producer"], left["files"]), (first["agreement"], "prod", []))
        self.assertTrue(left["gone"])
        self.assertFalse(any(s.exists(n) for s, n in paths))

    def test_a_license_with_an_end_says_when(self):
        b = self.make("mp3", terms={"years": 2})
        lic = self.buy(self.ann, b, "mp3").data["license"]
        self.assertAlmostEqual((lic["expires_at"] - timezone.now()).days, 730, delta=2)
        self.assertIn("Ends after 2 years", lic["lines"])
        self.assertFalse(lic["ended"])
        BeatPurchase.objects.update(expires_at=timezone.now() - timedelta(days=1))
        self.assertTrue(self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]["ended"])

    def test_a_listing_from_before_still_sells_as_it_did(self):
        up = Upload.objects.create(user=self.prod, file=SimpleUploadedFile("old.mp3", MP3), name="old.mp3", size_bytes=len(MP3))
        for lt, want in (("nonexclusive", "mp3"), ("exclusive", "exclusive")):
            b = BeatZ.objects.create(producer=self.prod, title="Old", genre="trap", tempo_bpm=90, price_cents=700, license_type=lt, audio_upload=up,
                                     quantity_available=1)
            row = self.as_(self.ann).get(f"{U}{b.pk}/").data
            self.assertEqual(([o["kind"] for o in row["options"]], row["protected"], row["can_buy"]), ([want], False, True))
            r = self.as_(self.ann).post(f"{U}{b.pk}/purchase/", {}, format="json")
            self.assertEqual((r.status_code, r.data["price_cents"], r.data["license"]["files"][0]["kind"]), (201, 700, "audio"))
        old = BeatPurchase.objects.create(buyer=self.bob, beat=b, license_type="exclusive", price_cents=700)     # a row from then
        self.assertEqual(self.as_(self.bob).get(f"{U}purchases/").data["licenses"][0]["id"], old.id)

    def test_uses_are_the_buyers_and_the_producer_sees_them(self):
        b = self.make("mp3")
        pk = self.buy(self.ann, b, "mp3").data["id"]
        self.assertEqual(self.as_(self.bob).post(f"{U}purchases/{pk}/report-usage/", {"usage_kind": "youtube"}).status_code, 404)
        self.as_(self.ann).post(f"{U}purchases/{pk}/report-usage/", {"usage_kind": "youtube", "details": "my video"})
        self.assertEqual(self.as_(self.prod).get(f"{U}earnings/").data["sales"][0]["uses"][0]["details"], "my video")


class OfferTests(Store):
    def offer(self, who, beat, cents, kind="mp3"):
        return self.as_(who).post(f"{U}{beat}/offer/", {"option": kind, "amount_cents": cents}, format="json")

    def answer(self, who, o, do, **more):
        return self.as_(who).post(f"{U}offers/{o}/", {"do": do, **more}, format="json")

    def test_a_yes_is_a_price_to_buy_at_and_nothing_is_taken_before(self):
        b = self.make("mp3", offers=True)
        o = self.offer(self.ann, b, 1200).data
        self.assertEqual(self.offer(self.ann, b, 1300).status_code, 409)
        self.assertEqual(self.answer(self.bob, o["id"], "accept").status_code, 404)
        self.assertEqual(self.answer(self.ann, o["id"], "accept").status_code, 409)       # not hers to accept
        self.assertEqual(self.answer(self.prod, o["id"], "accept").data["state"], "accepted")
        self.assertEqual(self.money(self.ann), 50000)
        q = self.as_(self.ann).get(f"{U}{b}/purchase/?option=mp3").data
        self.assertEqual((q["price_cents"], q["option"]["listed_cents"], q["option"]["agreed"]), (1200, 2000, True))
        self.assertEqual(self.as_(self.bob).get(f"{U}{b}/purchase/?option=mp3").data["price_cents"], 2000)
        self.assertEqual(self.buy(self.ann, b, "mp3", price_cents=1200).status_code, 201)
        self.assertEqual((self.money(self.ann), BeatOffer.objects.get().state), (48800, "paid"))

    def test_another_number_and_the_artist_says_yes(self):
        b = self.make("mp3", offers=True)
        o = self.offer(self.ann, b, 1000).data["id"]
        self.assertEqual(self.answer(self.prod, o, "counter", amount_cents=2000).status_code, 400)
        self.assertEqual(self.answer(self.prod, o, "counter", amount_cents=1500).data["state"], "countered")
        self.assertEqual(self.answer(self.ann, o, "accept").data["can"], ["buy", "withdraw"])
        self.assertEqual(self.buy(self.ann, b, "mp3").data["price_cents"], 1500)

    def test_offers_end_and_an_agreed_price_does_too(self):
        b = self.make("mp3", offers=True)
        o = self.offer(self.ann, b, 1000).data["id"]
        self.answer(self.prod, o, "accept")
        BeatOffer.objects.update(ends_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.as_(self.ann).get(f"{U}offers/").data["made"][0]["state"], "ended")
        self.assertEqual(self.buy(self.ann, b, "mp3").data["price_cents"], 2000)

    def test_only_where_the_producer_takes_them_and_in_range(self):
        b = self.make("mp3")
        self.assertEqual(self.offer(self.ann, b, 1000).status_code, 400)
        b = self.make("mp3", "wav", offers=True)
        for n in (0, 99, 2000, 5000, "x", None):
            self.assertEqual(self.offer(self.ann, b, n).status_code, 400, n)
        self.assertEqual(self.offer(self.prod, b, 1000).status_code, 400)
        Block.objects.create(blocker=self.prod, blocked=self.bob)
        self.assertEqual(self.offer(self.bob, b, 1000).status_code, 404)

    def test_no_is_no(self):
        b = self.make("mp3", offers=True)
        for _ in range(3):
            self.assertEqual(self.answer(self.prod, self.offer(self.ann, b, 1000).data["id"], "decline").data["state"], "declined")
        self.assertEqual(self.offer(self.ann, b, 1000).status_code, 429)

    def test_an_exclusive_sale_closes_the_rest(self):
        b = self.make("mp3", "exclusive", offers=True)
        self.offer(self.bob, b, 1000)
        self.buy(self.ann, b, "exclusive")
        self.assertEqual(BeatOffer.objects.get().state, "declined")


class PublicTests(Store):
    def test_a_stranger_hears_previews_and_nothing_personal(self):
        b = self.make("mp3")
        d = self.as_(None).get(f"{U}public/").data["beats"]
        self.assertEqual((len(d), d[0]["owned_by_me"], d[0]["mine"], d[0]["can_buy"]), (1, False, False, True))
        self.assertEqual(len(self.as_(None).get(f"{U}public/?id={b}").data["beats"]), 1)
        self.as_(self.prod).patch(f"{U}{b}/", {"listed": False}, format="json")
        self.assertEqual(self.as_(None).get(f"{U}public/?id={b}").data["beats"], [])

    def test_a_known_minor_is_reached_by_a_link_not_by_browsing(self):
        b = self.make("mp3")
        p = profile_for(self.prod)
        p.birthday = timezone.now().date() - timedelta(days=365 * 15)
        p.save()
        self.assertEqual(self.as_(None).get(f"{U}public/").data["beats"], [])
        self.assertEqual(len(self.as_(None).get(f"{U}public/?id={b}").data["beats"]), 1)

    def test_the_owner_can_take_a_listing_down_and_it_stays_down(self):
        from unittest import mock
        b = self.make("mp3")
        self.buy(self.ann, b, "mp3")
        with mock.patch("apps.economy.views.is_owner", return_value=True):
            r = self.as_(self.bob).post("/api/economy/owner/moderate/", {"ref": f"beat:{b}", "action": "delete", "reason": "stolen beat"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(ModerationAction.objects.get().kind, "beat")
        self.assertEqual(self.as_(self.prod).patch(f"{U}{b}/", {"listed": True}, format="json").status_code, 400)
        self.assertEqual(len(self.as_(self.ann).get(f"{U}purchases/").data["licenses"][0]["files"]), 1)


class WordsTests(APITestCase):
    def test_every_option_is_whole(self):
        for k, o in beatz_terms.OPTIONS.items():
            self.assertIn(o["needs"], o["gives"], k)
            self.assertEqual(set(o["terms"]), {*beatz_terms.LIMIT_KEYS, "shows", "share"})
            text = beatz_terms.agreement(number="BZ-1", title="T", producer="p", buyer="b", option=k, terms=o["terms"], price_cents=100,
                                         on=timezone.now(), files=o["gives"])
            self.assertIn("not legal", text)
            self.assertEqual("EXCLUSIVE\n   From" in text, k == "exclusive")
            self.assertTrue(all(x in text for x in beatz_terms.lines(o["terms"], k)))
