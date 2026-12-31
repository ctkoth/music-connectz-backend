"""Shared collab storage: whose plan, who may, turns that never overwrite, sounds kept once, and an end nobody is surprised by."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.erasure import delete_user
from apps.economy import collabspace
from apps.economy.models import (MB, CollabDeal, Notification, SharedBlob, SharedFile, SharedSpace, SharedVersion, Upload, membership_for,
                                 storage_used_bytes)

User = get_user_model()


class Base:
    def setUp(self):
        self.boss, self.pro, self.nosy = (User.objects.create_user(n, password="x") for n in ("boss", "pro", "nosy"))
        self.plan(self.boss, "statz")
        self.deal = CollabDeal.objects.create(initiator=self.boss, title="Song", participants=[
            {"username": "boss", "accepted_at": "x"}, {"username": "pro", "accepted_at": "x"}])
        self.url = f"/api/economy/collab/{self.deal.pk}/space/"

    def plan(self, user, tier):
        m = membership_for(user); m.tier = tier; m.save()

    def as_(self, user):
        c = APIClient(); c.force_authenticate(user); return c

    def cover(self, user=None, **kw):
        return self.as_(user or self.boss).post(self.url, {"cover": True, **kw}, format="json")

    def put_file(self, user, body=b"sound", **kw):
        return self.as_(user).post(self.url + "files/", {"file": SimpleUploadedFile(kw.pop("fname", "a.wav"), body, kw.pop("ctype", "audio/wav")), **kw},
                                   format="multipart")

    def sound(self, user, src, body=b"12345"):
        return self.as_(user).post(self.url + "sounds/", {"src": src, "file": SimpleUploadedFile("s.wav", body, "audio/wav")}, format="multipart")

    def save(self, user, srcs=("a",), **kw):
        return self.as_(user).put(self.url + "session/", {"app": "arsenal", "name": "Song", "session": {
            "name": "Song", "sources": {s: {} for s in srcs}, "mark": kw.pop("mark", "")}, **kw}, format="json")

    def turn(self, user, fid, do):
        return self.as_(user).post(f"{self.url}files/{fid}/turn/", {"do": do}, format="json")


class WhosePlanTests(Base, TestCase):
    def test_a_free_member_sends_a_file_the_size_of_the_bosss_plan(self):
        self.cover()
        with self.subTest("bigger than Free takes, inside StatZ"):
            f = SimpleUploadedFile("mix.wav", b"x", "audio/wav")
            f.size = 1600 * MB
            self.assertIsNone(collabspace.refuse_size(self.deal.space, f.size))
        r = self.put_file(self.pro)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(storage_used_bytes(self.pro), 0)
        self.assertEqual(storage_used_bytes(self.boss), 5)          # counted once, against the plan that covers it
        self.assertFalse(Upload.objects.exists())

    def test_nothing_goes_in_until_somebody_covers_it(self):
        r = self.put_file(self.pro)
        self.assertEqual(r.status_code, 409); self.assertIn("My plan covers", r.data["detail"])

    def test_you_can_only_offer_your_own_storage_and_only_so_much(self):
        self.assertEqual(self.cover(limit_mb=999).status_code, 409)
        self.assertEqual(self.cover(self.pro, limit_mb=51200).status_code, 409)       # half of Free is 1 GB
        self.assertEqual(self.cover(limit_mb=1024).data["cover"]["limit_mb"], 1024)
        self.assertEqual(self.cover(self.pro).status_code, 409)                         # one at a time

    def test_the_limit_and_the_plan_are_said_when_a_file_does_not_fit(self):
        self.cover(limit_mb=1024)
        sp = self.deal.space
        r = collabspace.refuse_size(sp, 1025 * MB)
        self.assertEqual(r.status_code, 409); self.assertIn("1024 MB is left", r.data["detail"])
        self.assertEqual(collabspace.refuse_size(sp, 10241 * MB).status_code, 413)
        SharedBlob.objects.create(space=sp, size_bytes=1000 * MB)
        self.assertEqual(collabspace.room(sp), 24 * MB)
        self.assertEqual(self.cover(limit_mb=2048).status_code, 200)                     # raised, by the member covering it

    def test_the_bigger_plan_is_suggested(self):
        self.assertEqual(self.as_(self.pro).get(self.url).data["best"], "boss")
        self.plan(self.pro, "statz")
        self.assertEqual(self.as_(self.pro).get(self.url).data["best"], "")

    def test_what_the_form_says_it_sets_aside(self):
        self.assertEqual([collabspace.default_mb(t) for t in ("free", "premium", "statz")], [1024, 5120, 10240])     # collabSpace.js coverMb

    def test_a_smaller_plan_is_told_what_a_bigger_one_covers(self):
        got = lambda u: [(b["plan"], b["upload_mb"], b["most_mb"]) for b in self.as_(u).get(self.url).data["offer"]["bigger"]]  # noqa: E731
        self.assertEqual(got(self.pro), [("Premium", 1024, 5120), ("StatZ", 10240, 51200)])
        self.assertEqual(got(self.boss), [])

    def test_ticked_on_the_form(self):
        r = self.as_(self.boss).post("/api/economy/collab/", {"title": "T", "cover_files": True, "participants": [
            {"username": "boss", "worth_cents": 0}, {"username": "pro", "worth_cents": 5000}]}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertEqual(SharedSpace.objects.get().cover, self.boss)


class WhoMayTests(Base, TestCase):
    def test_only_members_who_accepted(self):
        self.cover(); fid = self.put_file(self.boss).data["saved"]
        self.assertEqual(self.as_(self.nosy).get(self.url).status_code, 404)
        self.assertEqual(self.put_file(self.nosy).status_code, 404)
        self.deal.participants = [{"username": "boss"}, {"username": "pro"}]; self.deal.save()
        r = self.as_(self.pro).get(self.url)
        self.assertFalse(r.data["can_use"]); self.assertEqual(r.data["files"], []); self.assertIsNone(r.data["cover"])
        self.assertEqual(self.put_file(self.pro).status_code, 403)
        self.assertEqual(self.as_(self.pro).get(f"{self.url}files/{fid}/").status_code, 403)

    def test_a_link_opens_it_and_a_changed_one_does_not(self):
        self.cover()
        u = self.put_file(self.pro).data["files"][0]["url"]
        r = APIClient().get(u)
        self.assertEqual(b"".join(r.streaming_content), b"sound"); self.assertEqual(r["Content-Type"], "audio/wav")
        self.assertEqual(APIClient().get(u[:-4] + "xxx/").status_code, 403)

    def test_a_page_somebody_sends_is_only_ever_a_download(self):
        self.cover()
        for name, kind in (("x.html", "text/html"), ("x.svg", "image/svg+xml")):
            f = next(x for x in self.put_file(self.pro, b"<script>", fname=name, ctype=kind).data["files"] if x["name"] == name)
            r = APIClient().get(f["url"])
            self.assertEqual(r["Content-Type"], "application/octet-stream"); self.assertIn("attachment", r["Content-Disposition"])


class TurnsTests(Base, TestCase):
    def setUp(self):
        super().setUp(); self.cover()
        self.sound(self.boss, "a")
        self.s = self.save(self.boss).data

    def test_one_at_a_time_and_asking(self):
        fid = self.s["id"]
        r = self.turn(self.pro, fid, "take")
        self.assertEqual(r.status_code, 409); self.assertIn("@boss is working on it", r.data["detail"])
        self.turn(self.pro, fid, "ask"); self.turn(self.pro, fid, "ask")
        self.assertEqual(Notification.objects.filter(user=self.boss, text__contains="would like a turn").count(), 1)
        self.turn(self.boss, fid, "give")
        self.assertTrue(Notification.objects.filter(user=self.pro, text__contains="It's your turn").exists())
        self.assertEqual(self.turn(self.pro, fid, "take").status_code, 200)

    def test_a_closed_laptop_never_locks_anybody_out(self):
        SharedFile.objects.update(holder_seen=timezone.now() - timedelta(minutes=11))
        self.assertEqual(self.turn(self.pro, self.s["id"], "take").status_code, 200)
        self.assertFalse(self.turn(self.boss, self.s["id"], "keep").data["holder"]["mine"])

    def test_sending_a_file_is_not_a_turn_at_it_and_taking_one_lasts_days(self):
        d = self.put_file(self.pro).data
        f = SharedFile.objects.get(pk=d["saved"])
        self.assertIsNone(f.holder)
        self.turn(self.pro, f.pk, "take")
        SharedFile.objects.filter(pk=f.pk).update(holder_seen=timezone.now() - timedelta(days=2))
        self.assertEqual(self.turn(self.boss, f.pk, "take").status_code, 409)
        SharedFile.objects.filter(pk=f.pk).update(holder_seen=timezone.now() - timedelta(days=4))
        self.assertEqual(self.turn(self.boss, f.pk, "take").status_code, 200)

    def test_a_save_without_the_turn_never_overwrites(self):
        r = self.save(self.pro, file_id=self.s["id"], rev=self.s["rev"], mark="pro")
        self.assertTrue(r.data["own"]); self.assertNotEqual(r.data["id"], self.s["id"])
        self.assertIn("@pro's own", r.data["name"])
        self.assertEqual(SharedFile.objects.get(pk=self.s["id"]).versions.get().data["mark"], "")

    def test_worked_offline_while_somebody_else_saved(self):
        fid, rev = self.s["id"], self.s["rev"]
        self.turn(self.boss, fid, "give"); self.turn(self.pro, fid, "take")
        self.save(self.pro, file_id=fid, rev=rev, mark="pro"); self.turn(self.pro, fid, "give")
        r = self.save(self.boss, file_id=fid, rev=rev, mark="offline")                   # still holding what was there before
        self.assertTrue(r.data["own"])
        self.assertEqual(SharedFile.objects.get(pk=fid).versions.first().data["mark"], "pro")

    def test_the_others_hear_that_it_changed_only_if_it_did(self):
        fid = self.s["id"]
        self.turn(self.boss, fid, "give"); n = Notification.objects.filter(user=self.pro, text__contains="worked on").count()
        self.turn(self.pro, fid, "take"); self.turn(self.pro, fid, "give")
        self.assertEqual((n, Notification.objects.filter(user=self.boss, text__contains="worked on").count()), (1, 0))


class VersionsTests(Base, TestCase):
    def setUp(self):
        super().setUp(); self.cover(); self.sound(self.boss, "a"); self.s = self.save(self.boss).data

    def later(self):
        SharedVersion.objects.update(started_at=timezone.now() - timedelta(minutes=30))

    def test_saves_close_together_are_one_version_and_a_sound_is_kept_once(self):
        r = self.save(self.boss, file_id=self.s["id"], rev=1)
        self.assertEqual(SharedVersion.objects.count(), 1); self.assertEqual(r.data["rev"], 2)
        self.later(); self.sound(self.boss, "a"); self.sound(self.boss, "b")
        self.save(self.boss, ("a", "b"), file_id=self.s["id"], rev=2)
        self.assertEqual(SharedVersion.objects.count(), 2); self.assertEqual(SharedBlob.objects.count(), 2)
        self.assertEqual(storage_used_bytes(self.boss), 10)

    def test_an_earlier_version_comes_back_without_losing_the_newer_one(self):
        self.later(); self.save(self.boss, file_id=self.s["id"], rev=1, mark="new")
        self.as_(self.boss).post(f"{self.url}files/{self.s['id']}/versions/1/")
        self.assertEqual([v.data["mark"] for v in SharedVersion.objects.order_by("n")], ["", "new", ""])

    def test_old_versions_roll_off_and_the_sounds_only_they_used_go_a_day_later(self):
        self.sound(self.boss, "b"); rev = 1
        for i in range(collabspace.KEEP["session"]):
            self.later(); rev = self.save(self.boss, ("b",), file_id=self.s["id"], rev=rev).data["rev"]
        self.assertEqual(SharedVersion.objects.count(), 20)
        SharedBlob.objects.update(created_at=timezone.now() - timedelta(days=2))
        collabspace.prune(self.deal.space)
        self.assertEqual(list(SharedBlob.objects.values_list("src", flat=True)), ["b"])

    def test_opening_it_gives_the_arrangement_and_every_sound(self):
        d = self.as_(self.pro).get(f"{self.url}files/{self.s['id']}/").data
        self.assertEqual(d["session"]["name"], "Song")
        self.assertEqual(b"".join(APIClient().get(d["sounds"]["a"]["url"] + "?via=1").streaming_content), b"12345")

    def test_a_sound_that_was_never_sent_is_counted(self):
        self.assertEqual(self.save(self.boss, ("a", "gone"), file_id=self.s["id"], rev=1).data["missing"], 1)

    def test_yours_can_be_taken_away_until_somebody_else_works_on_it(self):
        fid = self.s["id"]
        self.assertEqual(self.as_(self.pro).delete(f"{self.url}files/{fid}/").status_code, 403)
        self.turn(self.boss, fid, "give"); self.turn(self.pro, fid, "take")
        rev = self.save(self.pro, file_id=fid, rev=1).data["rev"]
        self.assertEqual(rev, 2)
        self.assertEqual(self.as_(self.boss).delete(f"{self.url}files/{fid}/").status_code, 403)

    def test_a_file_gets_a_next_version_and_an_old_one_can_be_cleared(self):
        d = self.put_file(self.pro, b"one", name="Mix").data
        f = next(x for x in d["files"] if x["id"] == d["saved"])
        d = self.put_file(self.pro, b"three", file_id=f["id"], rev=f["rev"], note="louder").data
        f = next(x for x in d["files"] if x["id"] == d["saved"])
        self.assertEqual([v["n"] for v in f["versions"]], [2, 1]); self.assertFalse(d["own"])
        path = f"{self.url}files/{f['id']}/versions/"
        self.assertEqual(self.as_(self.boss).delete(path + "2/").status_code, 409)
        self.assertEqual(self.as_(self.boss).delete(path + "1/").status_code, 200)          # it is the boss's storage
        self.assertEqual(SharedBlob.objects.filter(src="").count(), 1)

    def test_the_list_costs_the_same_however_many_files(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost():
            with CaptureQueriesContext(connection, ) as c:
                self.as_(self.boss).get(self.url)
            return len(c)
        one = cost()
        for i in range(5):
            self.put_file(self.boss, name=str(i))
        self.assertEqual(cost(), one)


class TheEndTests(Base, TransactionTestCase):
    def test_thirty_days_then_gone_with_a_warning(self):
        self.cover(); self.put_file(self.pro)
        blob = SharedBlob.objects.get(); st, name = blob.file.storage, blob.file.name
        CollabDeal.objects.update(status="released")
        self.assertEqual(collabspace.sweep()["closing"], 1); self.assertEqual(collabspace.sweep()["closing"], 0)
        told = lambda t: Notification.objects.filter(text__contains=t).count()  # noqa: E731
        self.assertEqual(told("stay until"), 2)
        r = self.put_file(self.pro)
        self.assertEqual(r.status_code, 409); self.assertIn("has ended", r.data["detail"])
        self.assertEqual(len(self.as_(self.pro).get(self.url).data["files"]), 1)            # still theirs to keep
        SharedSpace.objects.update(closes_at=timezone.now() + timedelta(days=2))
        collabspace.sweep(); collabspace.sweep()
        self.assertEqual(told("” go on "), 2)
        self.assertTrue(st.exists(name)); self.assertEqual(storage_used_bytes(self.boss), 5)
        SharedSpace.objects.update(closes_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(collabspace.sweep()["freed"], 1)
        self.assertFalse(st.exists(name)); self.assertEqual(storage_used_bytes(self.boss), 0)

    def test_stopping_starts_the_days_and_somebody_else_can_take_it_over(self):
        self.plan(self.pro, "premium"); self.cover(); self.put_file(self.pro)
        r = self.as_(self.boss).post(self.url, {"cover": False}, format="json")
        self.assertIsNone(r.data["cover"]); self.assertTrue(r.data["closes_at"])
        self.assertEqual(storage_used_bytes(self.boss), 5)                                  # still the boss's until it goes or moves
        r = self.cover(self.pro)
        self.assertEqual(r.data["cover"]["username"], "pro"); self.assertIsNone(r.data["closes_at"])
        self.assertEqual((storage_used_bytes(self.boss), storage_used_bytes(self.pro)), (0, 5))

    def test_leaving_the_collab_stops_covering_it(self):
        self.cover(self.pro); self.put_file(self.boss)
        self.as_(self.pro).post(f"/api/economy/collab/{self.deal.pk}/accept/", {"accept": False}, format="json")
        self.assertTrue(self.as_(self.boss).get(self.url).data["closes_at"])

    def test_a_deleted_account(self):
        self.cover(self.pro); self.put_file(self.pro)
        blob = SharedBlob.objects.get(); st, name = blob.file.storage, blob.file.name
        delete_user(self.pro)
        self.assertTrue(st.exists(name))                       # the other person's work too, for the thirty days
        self.assertTrue(self.as_(self.boss).get(self.url).data["closes_at"])
        delete_user(self.boss)                                  # the collab itself goes, and the bytes with it
        self.assertFalse(st.exists(name)); self.assertFalse(SharedBlob.objects.exists())

    def test_storage_that_refuses_keeps_nothing(self):
        from unittest.mock import patch
        self.cover()
        with patch("django.core.files.storage.FileSystemStorage._save", side_effect=OSError("full")), self.assertLogs("apps.economy.collabspace", "ERROR"):
            self.assertEqual(self.put_file(self.pro).status_code, 503)
        self.assertFalse(SharedBlob.objects.exists()); self.assertFalse(SharedFile.objects.exists())

    def test_it_spends_and_earns_nothing(self):
        import inspect
        src = inspect.getsource(collabspace)
        for word in ("spend_spinaz", "award_", "charge_", "_bill(", "wallet_for"):
            self.assertNotIn(word, src)
