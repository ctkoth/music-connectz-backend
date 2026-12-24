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


class TrackWithTheReadTests(TestCase):
    """The track can ride with the read: another member's public post, or the member's own attached file."""

    def setUp(self):
        self.u, self.maker = member("poster"), member("maker")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.src = Post.objects.create(author=self.maker, title="My verse", visibility="public",
                                       media_url="/api/economy/media/1/verse.mp3", media_type="audio")

    def _tok(self, source=None, user=None):
        return R.door(user or self.u, "singz", {"score": 7, "verdict": "Warm."},
                      source or {"kind": "post", "post_id": self.src.pk, "title": "My verse",
                                 "author": "maker"})["token"]

    def _post(self, tok, **body):
        return self.c.post("/api/singz/read/post/", {"token": tok, **body}, format="json")

    def test_a_public_posts_track_goes_with_it_and_the_maker_is_told(self):
        r = self._post(self._tok(), include_track=True)
        self.assertEqual(r.status_code, 201, r.content)
        p = Post.objects.get(pk=r.data["post_id"])
        self.assertEqual((p.media_url, p.media_type, p.not_mine), (self.src.media_url, "audio", True))
        self.assertEqual(p.derived["author_id"], self.maker.pk)
        self.assertTrue(self.maker.notifications.filter(item_id=f"post:{p.pk}").exists())

    def test_without_the_tick_no_track_but_still_not_mine(self):
        p = Post.objects.get(pk=self._post(self._tok()).data["post_id"])
        self.assertEqual((p.media_url, p.not_mine, p.derived), ("", True, {}))

    def test_the_maker_can_remove_the_repost_and_a_stranger_cannot(self):
        pk = self._post(self._tok(), include_track=True).data["post_id"]
        other = APIClient()
        other.force_authenticate(member("bystander"))
        self.assertEqual(other.delete(f"/api/economy/postz/{pk}/delete/").status_code, 403)
        other.force_authenticate(self.maker)
        self.assertEqual(other.delete(f"/api/economy/postz/{pk}/delete/").status_code, 200)

    def test_the_track_goes_when_the_original_does(self):
        pk = self._post(self._tok(), include_track=True).data["post_id"]
        self.src.visibility = "private"
        self.src.save(update_fields=["visibility"])
        self.assertEqual(Post.objects.get(pk=pk).media_url, "")

    def test_deleting_the_original_takes_the_track_too(self):
        pk = self._post(self._tok(), include_track=True).data["post_id"]
        self.src.delete()
        self.assertEqual(Post.objects.get(pk=pk).media_url, "")

    def test_a_members_only_original_is_never_copied(self):
        self.src.visibility = "restricted"
        self.src.save()
        r = self._post(self._tok(), include_track=True)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Post.objects.count(), 1)

    def test_an_attached_file_needs_the_permission_tick_and_to_be_mine(self):
        from .models import Upload
        up = Upload.objects.create(user=self.u, file="uploads/1/friend.mp3", name="friend.mp3",
                                   content_type="audio/mpeg", size_bytes=3)
        theirs = Upload.objects.create(user=self.maker, file="uploads/2/other.mp3", name="other.mp3",
                                       content_type="audio/mpeg", size_bytes=3)
        tok = self._tok({"kind": "file", "label": "friend"})
        url = f"/api/economy/media/{up.pk}/friend.mp3"
        self.assertEqual(self._post(tok, include_track=True, media_url=url).status_code, 400)
        self.assertEqual(self._post(tok, include_track=True, permission=True,
                                    media_url=f"/api/economy/media/{theirs.pk}/other.mp3").status_code, 400)
        r = self._post(tok, include_track=True, permission=True, media_url=url, visibility="restricted")
        self.assertEqual(r.status_code, 201, r.content)
        anon = APIClient().get(f"/api/economy/public/posts/{r.data['post_id']}/")
        if anon.status_code == 404:
            anon = APIClient().get(f"/api/postz/{r.data['post_id']}/")
        self.assertEqual((anon.status_code, anon.data["author"]), (403, "poster"))
        self.assertNotIn("media_url", anon.data)

    def test_a_join_pays_the_poster_whoever_owns_the_track(self):
        pk = self._post(self._tok(), include_track=True, visibility="restricted").data["post_id"]
        friend = APIClient()
        friend.force_authenticate(member("friend"))
        r = friend.post(f"/api/economy/postz/{pk}/join/", {"active_seconds": 60}, format="json")
        self.assertEqual((r.status_code, r.data["rewarded"], r.data["reward_spinaz"]), (200, True, 150))
