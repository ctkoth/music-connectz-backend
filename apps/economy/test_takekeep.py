import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.models import TakeScore, Transaction, Upload


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class KeepLaterTests(TestCase):
    """The coach scored a small copy; the original is saved after the score."""

    def setUp(self):
        self.u = get_user_model().objects.create_user("dancer", password="pw-long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.take = TakeScore.objects.create(user=self.u, app_key="dancez", overall=7, source="upload")

    def send(self, client=None, key="dancez", pk=None, name="d.mp4", kind="video/mp4", body=b"x" * 2048):
        f = SimpleUploadedFile(name, body, content_type=kind)
        return (client or self.c).post(f"/api/{key}/take/{pk or self.take.pk}/keep/", {"take": f}, format="multipart")

    def test_the_original_is_saved_onto_the_take_and_nothing_is_charged(self):
        r = self.send()
        self.assertEqual(r.status_code, 201, r.data)
        self.take.refresh_from_db()
        self.assertEqual((self.take.upload_id, self.take.upload.size_bytes, self.take.overall), (r.data["kept_upload_id"], 2048, 7))
        self.assertTrue(r.data["kept_url"])
        self.assertFalse(Transaction.objects.filter(user=self.u, note__icontains="coach").exists())

    def test_once_only(self):
        self.send()
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(Upload.objects.count(), 1)

    def test_only_their_own_take_on_its_own_coach(self):
        other = APIClient()
        other.force_authenticate(get_user_model().objects.create_user("other", password="pw-long-enough-1"))
        self.assertEqual(self.send(other).status_code, 404)
        self.assertEqual(self.send(key="singz").status_code, 404)
        self.assertIn(self.send(APIClient()).status_code, (401, 403))
        self.assertFalse(Upload.objects.exists())

    def test_not_a_take_that_came_from_a_post_and_not_an_old_one(self):
        post = TakeScore.objects.create(user=self.u, app_key="dancez", overall=7, source="post", ref="post:1")
        self.assertEqual(self.send(pk=post.pk).status_code, 409)
        TakeScore.objects.filter(pk=self.take.pk).update(created_at=timezone.now() - timedelta(hours=2))
        self.assertEqual(self.send().status_code, 409)

    def test_only_a_recording(self):
        self.assertEqual(self.send(name="a.html", kind="text/html").status_code, 400)
        self.assertEqual(self.send(body=b"").status_code, 400)

    def test_no_room_says_so_and_the_score_stands(self):
        Upload.objects.create(user=self.u, name="big", size_bytes=10 ** 13)
        r = self.send()
        self.assertEqual((r.status_code, r.data["kept"]), (200, False))
        self.assertIn("storage", r.data["kept_note"])
