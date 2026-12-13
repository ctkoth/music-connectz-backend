"""Post this read: the coach's read of somebody else's track can be posted, built only from a signed snapshot."""
from unittest.mock import patch

from django.core import signing
from django.test import TestCase
from rest_framework.test import APIClient

from . import readpost as R
from .models import Post, TakeScore
from .test_scorecard import fake_gemini, take
from .test_takescorez import member


class ReadPostTests(TestCase):
    def setUp(self):
        self.u = member("reader")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def _read(self):
        with patch("apps.economy.vocalcoach._key", return_value="k"), \
                patch("apps.economy.gemini.requests.post", return_value=fake_gemini()):
            r = self.c.post("/api/singz/coach/", {"take": take(), "genre": "R&B", "range": "tenor",
                                                  "difficulty": "builder", "reference": "1"}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_a_reference_read_carries_the_door_and_stores_nothing_of_the_members(self):
        d = self._read()
        door = d["exports"][0]
        self.assertEqual((door["kind"], door["tab"]), ("post_read", "postz"))
        self.assertIsNone(door["cost"])
        self.assertTrue(door["token"])
        self.assertEqual(TakeScore.everything.filter(user=self.u).count(), 0)
        self.assertEqual(Post.objects.count(), 0)

    def test_the_preview_is_exactly_what_the_post_says_and_it_says_whose_it_is(self):
        door = self._read()["exports"][0]
        pv = self.c.get("/api/singz/read/post/", {"token": door["token"]})
        self.assertEqual(pv.status_code, 200)
        self.assertIn("somebody else's track", pv.data["title"])
        self.assertIn("Not my own performance", pv.data["description"])
        self.assertIn("doesn't tag them", pv.data["note"])
        r = self.c.post("/api/singz/read/post/", {"token": door["token"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        post = Post.objects.get(pk=r.data["post_id"])
        self.assertEqual((post.title, post.description), (pv.data["title"], pv.data["description"]))
        self.assertEqual(post.author_id, self.u.pk)
        self.assertEqual(TakeScore.everything.filter(user=self.u).count(), 0)      # posting measures nothing of theirs

    def test_a_request_cannot_carry_a_score_the_coach_did_not_give(self):
        for bad in ("", "nonsense", signing.dumps({"u": self.u.pk, "app": "singz", "score": 10}, salt="other")):
            r = self.c.post("/api/singz/read/post/", {"token": bad, "score": 10, "title": "10/10"}, format="json")
            self.assertEqual(r.status_code, 404)
        self.assertEqual(Post.objects.count(), 0)

    def test_the_token_is_the_members_and_the_coachs_alone(self):
        tok = self._read()["exports"][0]["token"]
        other = APIClient()
        other.force_authenticate(member("someoneelse"))
        self.assertEqual(other.post("/api/singz/read/post/", {"token": tok}, format="json").status_code, 404)
        self.assertEqual(self.c.post("/api/rapz/read/post/", {"token": tok}, format="json").status_code, 404)   # another coach

    def test_it_expires_after_a_day(self):
        tok = self._read()["exports"][0]["token"]
        with patch.object(R, "MAX_AGE", -1):
            self.assertEqual(self.c.post("/api/singz/read/post/", {"token": tok}, format="json").status_code, 404)

    def test_a_radar_read_names_the_post_without_tagging_its_author(self):
        snap = R.snapshot(self.u, "singz", {"score": 7, "verdict": "Warm tone.", "strengths": ["Tone"]},
                          {"kind": "post", "post_id": 5, "title": "My verse", "author": "ann"})
        title, desc = R.text_of(snap, "SingZ")
        self.assertIn("“My verse” by ann", desc)
        self.assertNotIn("@", desc)                                                # no mention, so nobody is notified
        self.assertIn("Warm tone.", desc)

    def test_an_unscored_read_has_no_door_and_html_is_stripped(self):
        self.assertIsNone(R.door(self.u, "singz", {"score": None}, {"kind": "file"}))
        snap = R.snapshot(self.u, "singz", {"score": 6, "verdict": "<b>x</b>"}, {"kind": "file", "label": "<i>mix</i>"})
        self.assertNotIn("<", snap["verdict"] + snap["src"]["label"])


class UploadStorageRaisingTests(TestCase):
    """A storage backend that RAISES on write used to escape as a bare 500 ("Something went wrong on our side" on the
    post button). It is the same failure as a write that lands nowhere, so it gets the same honest 503."""

    def test_a_storage_error_is_a_503_with_the_server_sentence_not_a_500(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        u = member("uploader")
        c = APIClient()
        c.force_authenticate(u)
        with patch("apps.economy.models.Upload.objects.create", side_effect=OSError("No space left on device")):
            r = c.post("/api/economy/uploads/", {"file": SimpleUploadedFile("a.mp4", b"x" * 100, "video/mp4")},
                       format="multipart")
        self.assertEqual(r.status_code, 503)
        self.assertIn("nothing was kept or charged", r.data["detail"])
