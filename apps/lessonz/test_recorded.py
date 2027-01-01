"""Recorded lessons: files that open, a price that is paid, and a student who keeps what they bought."""
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.economy import models as E

from .models import LessonPart, LessonPost, LessonPostPurchase, TeacherSkillRating
from .test_live import as_, cents, person

User = get_user_model()
TMP = tempfile.mkdtemp()
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"v" * 400


@override_settings(MEDIA_ROOT=TMP)
class RecordedTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.t, self.s = person("teach"), person("stu", 5000, verified=False, age=15)
        TeacherSkillRating.objects.create(user=self.t, skill="guitarz", rating=8)
        r = as_(self.t).post("/api/lessonz/posts/", {"skill": "guitar", "title": "Ten riffs", "price": "12.00"}, format="json")
        self.assertEqual((r.status_code, r.data["is_active"], r.data["skill"]), (201, False, "guitarz"))
        self.id = r.data["id"]

    def add(self, data=MP4, name="a.mp4", **kw):
        return as_(self.t).post(f"/api/lessonz/posts/{self.id}/parts/", {"file": SimpleUploadedFile(name, data), "title": "One", "seconds": "61", **kw})

    def up(self):
        self.add(free="1")
        self.add(title="Two")
        r = as_(self.t).patch(f"/api/lessonz/posts/{self.id}/", {"is_active": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def unlock(self, who=None, price=1200):
        return as_(who or self.s).post(f"/api/lessonz/posts/{self.id}/unlock/", {"price_cents": price}, format="json")

    def test_it_needs_something_in_it(self):
        self.assertEqual(as_(self.t).patch(f"/api/lessonz/posts/{self.id}/", {"is_active": True}, format="json").status_code, 409)
        self.assertEqual(as_(self.s).get("/api/lessonz/posts/").data, [])

    def test_the_free_part_opens_and_the_other_has_no_link(self):
        self.up()
        got = as_(self.s).get(f"/api/lessonz/posts/{self.id}/").data["parts"]
        self.assertEqual([bool(p["url"]) for p in got], [True, False])
        r = APIClient().get(got[0]["url"], HTTP_RANGE="bytes=4-7")
        self.assertEqual((r.status_code, b"".join(r.streaming_content), r["Content-Type"]), (206, b"ftyp", "video/mp4"))
        self.assertEqual(APIClient().get(got[0]["url"][:-3] + "xx/").status_code, 403)

    def test_unlocking_pays_the_teacher_and_opens_everything(self):
        self.up()
        r = self.unlock()
        self.assertEqual((r.status_code, all(p["url"] for p in r.data["parts"])), (201, True))
        self.assertEqual(cents(self.s), 3800)
        took = cents(self.t)
        self.assertTrue(0 < took < 1200)
        self.assertEqual(self.unlock().status_code, 200)
        self.assertEqual((cents(self.s), cents(self.t)), (3800, took))

    def test_short_or_a_moved_price_takes_nothing_and_opens_nothing(self):
        self.up()
        self.assertEqual(self.unlock(price=500).status_code, 409)
        self.assertEqual(self.unlock(price=None).status_code, 409)
        E.Wallet.objects.filter(user=self.s).update(money_cents=100)
        r = self.unlock()
        self.assertEqual((r.status_code, r.data["short_cents"], cents(self.s), LessonPostPurchase.objects.count()), (402, 1100, 100, 0))

    def test_taking_it_down_leaves_it_with_whoever_paid(self):
        self.up()
        self.unlock()
        as_(self.t).delete(f"/api/lessonz/posts/{self.id}/")
        self.assertEqual(len(as_(self.s).get("/api/lessonz/posts/?bought=1").data), 1)
        self.assertTrue(as_(self.s).get(f"/api/lessonz/posts/{self.id}/").data["parts"][1]["url"])
        self.assertEqual(as_(person("late")).get(f"/api/lessonz/posts/{self.id}/").status_code, 404)

    def test_a_sold_lesson_keeps_its_parts(self):
        self.up()
        pk = LessonPart.objects.last().pk
        self.unlock()
        self.assertEqual(as_(self.t).delete(f"/api/lessonz/parts/{pk}/").status_code, 409)

    def test_taking_out_the_last_part_takes_it_down_and_removes_the_file(self):
        self.add()
        LessonPost.objects.filter(pk=self.id).update(is_active=True)
        p = LessonPart.objects.get()
        store, name = p.file.storage, p.file.name
        self.assertFalse(as_(self.t).delete(f"/api/lessonz/parts/{p.pk}/").data["is_active"])
        self.assertFalse(store.exists(name))

    def test_what_it_is_is_read_from_the_file_not_its_name(self):
        self.assertEqual(self.add(b"<html><script>1</script>", "a.mp4").status_code, 400)
        self.assertEqual(self.add(b"%PDF-1.7 " + b"x" * 40, "a.mp4").data["parts"][0]["kind"], "pdf")

    def test_the_plans_size_and_room(self):
        with override_settings():
            from unittest import mock
            with mock.patch("apps.economy.catalog.limits_for", return_value={"upload_mb": 0, "storage_mb": 1}):
                self.assertEqual(self.add().status_code, 413)
            with mock.patch("apps.economy.catalog.limits_for", return_value={"upload_mb": 1, "storage_mb": 0}):
                self.assertEqual(self.add().status_code, 409)
        self.add()
        self.assertEqual(E.storage_used_bytes(self.t), len(MP4))

    def test_order_and_somebody_elses(self):
        self.up()
        ids = [p["id"] for p in as_(self.t).get(f"/api/lessonz/posts/{self.id}/").data["parts"]]
        r = as_(self.t).patch(f"/api/lessonz/posts/{self.id}/parts/", {"order": ids[::-1]}, format="json")
        self.assertEqual([p["id"] for p in r.data["parts"]], ids[::-1])
        self.assertEqual(as_(self.t).patch(f"/api/lessonz/posts/{self.id}/parts/", {"order": ids[:1]}, format="json").status_code, 409)
        self.assertEqual(as_(person("x")).patch(f"/api/lessonz/parts/{ids[0]}/", {"title": "no"}, format="json").status_code, 404)

    def test_a_place_in_the_lesson_and_a_review(self):
        self.up()
        ids = list(LessonPart.objects.values_list("pk", flat=True))
        ref = {"ref": f"post:{self.id}", "score": 8}
        self.assertEqual(as_(self.s).post(f"/api/lessonz/parts/{ids[1]}/", {}, format="json").status_code, 404)
        self.assertEqual(as_(self.s).post("/api/lessonz/reviews/", ref, format="json").status_code, 403)
        self.unlock()
        as_(self.s).post(f"/api/lessonz/parts/{ids[1]}/", {}, format="json")
        self.assertEqual(as_(self.s).get("/api/lessonz/posts/?bought=1").data[0]["done_n"], 1)
        self.assertEqual(as_(self.s).post("/api/lessonz/reviews/", ref, format="json").status_code, 201)

    def test_the_shared_page_gives_the_free_part_and_no_more(self):
        self.up()
        d = APIClient().get(f"/api/lessonz/posts/{self.id}/public/").data
        self.assertEqual([bool(p["url"]) for p in d["parts"]], [True, False])
        LessonPost.objects.filter(pk=self.id).update(visibility="statz")
        self.assertEqual(APIClient().get(f"/api/lessonz/posts/{self.id}/public/").status_code, 404)

    def test_a_free_lesson(self):
        self.up()
        LessonPost.objects.filter(pk=self.id).update(price=Decimal("0"))
        self.assertEqual(self.unlock(price=0).status_code, 201)
        self.assertEqual(cents(self.s), 5000)

    def test_deleting_the_teacher_takes_the_files(self):
        from apps.accounts.erasure import delete_user
        self.add()
        p = LessonPart.objects.get()
        store, name = p.file.storage, p.file.name
        with self.captureOnCommitCallbacks(execute=True):
            delete_user(self.t)
        self.assertFalse(store.exists(name))
