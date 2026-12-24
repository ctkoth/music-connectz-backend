""""Coach this track": fetch a member's own SoundCloud audio once. Never touches SoundCloud."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Post, TIER_STATZ, membership_for, wallet_for
from apps.economy.test_vocalcoach import URL, fake_gemini

User = get_user_model()
CDN = "https://playback.media-streaming.soundcloud.cloud/x"


class R:
    def __init__(self, status=200, body=None, text="", data=b"", headers=None):
        self.status_code, self._body, self.text = status, body, text
        self._data, self.headers = data, headers or {}

    def json(self):
        return self._body

    def iter_content(self, _n):
        yield self._data

    def close(self):
        pass


class CoachThisTrackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("k", "k@e.com", "pw12345678")
        self.c = APIClient()
        self.c.force_authenticate(self.user)
        m = membership_for(self.user); m.tier = TIER_STATZ; m.save()
        w = wallet_for(self.user); w.money_cents = 100000; w.save()
        self.post = self.make(self.user)
        self.owner, self.access, self.seconds, self.playlist_extra = 5, "playable", 180, ""
        self.seen = []

    def make(self, author):
        return Post.objects.create(author=author, title="Hook", visibility="private",
                                   embeds=[{"type": "soundcloud", "url": "u", "sc_id": "42"}])

    def fake_get(self, url, headers=None, **kw):
        self.seen.append((url, dict(headers or {})))
        if url.endswith("/me"):
            return R(body={"id": 5})
        if url.endswith("/tracks/42"):
            return R(body={"user": {"id": self.owner}, "access": self.access,
                           "duration": 180000, "title": "Hook"})
        if url.endswith("/streams"):
            return R(body={"hls_aac_160_url": "https://api.soundcloud.com/hls"})
        if url.endswith("/hls"):
            return R(302, headers={"Location": CDN + "/list.m3u8"})
        if url.endswith(".m3u8"):
            return R(text=f'#EXTM3U\n{self.playlist_extra}#EXT-X-MAP:URI="init.mp4"\n'
                          f"#EXTINF:{self.seconds},\n1.m4s\n")
        return R(data=b"audio")

    def go(self, **extra):
        with patch("apps.economy.soundcloud_coach.access_token_for", return_value="SECRET") as tok, \
             patch("apps.economy.soundcloud_coach.requests.get", side_effect=self.fake_get), \
             patch("apps.economy.vocalcoach._key", return_value="k"), \
             patch("apps.economy.gemini.requests.post", return_value=fake_gemini()) as ai:
            r = self.c.post(URL, {"soundcloud_post_id": self.post.id, "code": "c",
                                  "redirect_uri": "r", **extra}, format="json")
        self.tok, self.ai = tok, ai
        return r

    def test_your_own_track_is_fetched_and_scored_and_nothing_is_kept(self):
        from apps.economy.models import Upload
        r = self.go(keep="1")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["score"], 7)
        self.assertFalse(r.data["kept"])
        self.assertEqual(Upload.objects.count(), 0)
        self.assertNotIn("SECRET", str(r.data))

    def test_the_token_only_ever_goes_to_the_api_host(self):
        self.go()
        cdn = [h for u, h in self.seen if u.startswith(CDN)]
        self.assertTrue(cdn)
        self.assertTrue(all("Authorization" not in h for h in cdn))

    def refused(self, status):
        r = self.go()
        self.assertEqual(r.status_code, status, r.data)
        self.assertIn("Nothing was charged", r.data["detail"])
        self.ai.assert_not_called()

    def test_somebody_elses_track_is_refused(self):
        self.owner = 9
        self.refused(403)

    def test_a_preview_only_track_is_refused(self):
        self.access = "preview"
        self.refused(422)

    def test_a_short_stream_is_not_scored_as_the_track(self):
        self.seconds = 30
        self.refused(422)

    def test_an_encrypted_stream_is_refused(self):
        self.playlist_extra = '#EXT-X-KEY:METHOD=AES-128,URI="k"\n'
        self.refused(422)

    def test_another_members_post_never_spends_the_authorisation(self):
        self.post = self.make(User.objects.create_user("o", "o@e.com", "pw12345678"))
        self.assertEqual(self.go().status_code, 404)
        self.tok.assert_not_called()

    def test_a_link_off_soundcloud_is_not_followed(self):
        from apps.economy.soundcloud_coach import _allowed
        self.assertFalse(_allowed("https://evil.example/x"))
        self.assertFalse(_allowed("http://api.soundcloud.com/x"))
        self.assertFalse(_allowed("https://notsoundcloud.com/x"))
