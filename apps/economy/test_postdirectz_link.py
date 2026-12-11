from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
from django.test import TestCase
from apps.economy.models import Post, Upload, DirectZWork

class PostDirectZTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.me = U.objects.create_user(username="maker", password="x-Pass-1234")
        self.other = U.objects.create_user(username="other", password="x-Pass-1234")
        f = SimpleUploadedFile("clip.mp4", b"0" * 100, content_type="video/mp4")
        self.up = Upload.objects.create(user=self.me, file=f, name="clip.mp4", size_bytes=100, content_type="video/mp4")
        self.url = self.up.file.url
        self.post = Post.objects.create(author=self.me, title="Night drive", description="official video",
                                        media_type="video", media_url=self.url)
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def path(self, pk):
        return f"/api/economy/postz/{pk}/directz/"

    def test_links_same_file_into_reelz_and_is_idempotent(self):
        r = self.c.post(self.path(self.post.pk), {"duration_sec": 210}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        w = DirectZWork.objects.get(owner=self.me)
        self.assertEqual((w.fmt, w.media_url, w.duration_sec), ("reelz", self.url, 210))
        r2 = self.c.post(self.path(self.post.pk), {"duration_sec": 210}, format="json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(DirectZWork.objects.filter(owner=self.me).count(), 1)

    def test_out_of_band_and_unmeasured_refused_and_nothing_written(self):
        self.assertEqual(self.c.post(self.path(self.post.pk), {"duration_sec": 0}, format="json").status_code, 400)
        r = self.c.post(self.path(self.post.pk), {"duration_sec": 10, "fmt": "reelz"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(DirectZWork.objects.count(), 0)

    def test_not_the_author_is_refused(self):
        c = APIClient(); c.force_authenticate(self.other)
        r = c.post(self.path(self.post.pk), {"duration_sec": 210}, format="json")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(DirectZWork.objects.count(), 0)

    def test_linked_video_not_an_upload_refused(self):
        self.post.media_url = "https://www.youtube.com/watch?v=abc"
        self.post.save()
        r = self.c.post(self.path(self.post.pk), {"duration_sec": 210}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(DirectZWork.objects.count(), 0)

    def test_a_music_video_longer_than_reelz_is_refused_not_moved(self):
        r = self.c.post(self.path(self.post.pk), {"duration_sec": 2000, "fmt": "episodez"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ReelZ", r.json()["detail"])
        self.assertEqual(DirectZWork.objects.count(), 0)
