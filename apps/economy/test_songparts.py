"""SongZ's part-by-part report: who gets what, what the model is told, and what never leaves the server."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.economy import songparts
from apps.economy.instruments import INSTRUMENTS, prompt_for
from apps.economy.models import ScoreShare, TakeScore, TrialTake, membership_for
from apps.economy.vocalcoach import strength_weighted_exact

RAP = {"flow": 9, "timing": 8, "breath": 6, "clarity": 7, "delivery": 9}
SING = {"pitch": 6, "tone": 8, "breath": 5, "range": 7, "agility": 6}
SECRET = "the third bar rushes ahead of the snare"
NOTES = {"flow": {"why": SECRET, "tip": "sit back on the snare"}}


def part(app_key="rapz", scores=None, **kw):
    return {"app_key": app_key, "artist": None, "where": "verse 1", "scores": scores or RAP, "notes": NOTES,
            "strength": "The pocket is locked.", "fix": "Breathe before bar five.", **kw}


LINEUP = [part(artist="A1"), part(where="verse 2"), part("singz", SING, where="hook", notes={})]
ARTISTS = [{"name": "K-Oth", "app_key": "rapz", "where": ["Verse 1"]}]


class CleanTests(SimpleTestCase):
    def test_each_part_is_its_own_coachs_dimensions_and_our_formula(self):
        out = songparts.clean_lineup([part(scores={**RAP, "pitch": 10, "vibes": 10})])
        self.assertEqual(out[0]["scores"], RAP)
        self.assertEqual(out[0]["exact"], strength_weighted_exact(RAP))

    def test_two_voices_are_two_parts_and_a_name_lands_once(self):
        artists = songparts.clean_artists(ARTISTS)
        out = songparts.clean_lineup([part(artist="A1"), part(artist="A1"), part("singz", SING, artist="A1")], artists)
        self.assertEqual([p["name"] for p in out], ["K-Oth", "", ""])
        self.assertEqual([p["job"] for p in out], ["Rapper 1", "Rapper 2", "Vocalist"])

    def test_a_part_too_buried_to_judge_is_left_out(self):
        self.assertEqual(songparts.clean_lineup([part(scores={"flow": 8, "timing": None})]), [])

    def test_junk_never_breaks_a_song(self):
        for raw in (None, "x", {}, [None, 3, {"app_key": "songz", "scores": RAP}, {"app_key": "kazoo"},
                                    {"app_key": "rapz", "scores": "x"}]):
            self.assertEqual(songparts.clean_lineup(raw), [])
        for raw in (None, "", "{", "3", [3], [{"name": "x"}], [{"name": " ", "app_key": "rapz"}]):
            self.assertEqual(songparts.clean_artists(raw), [])
        self.assertEqual(len(songparts.clean_lineup([part()] * 30)), songparts.MAX_PARTS)
        self.assertEqual(len(songparts.clean_artists(ARTISTS * 30)), songparts.MAX_ARTISTS)


class PromptTests(SimpleTestCase):
    def test_every_coach_and_its_dimensions_are_asked_for(self):
        p = prompt_for("songz", "Drill", "", "performer")
        for k in songparts.PART_APPS:
            self.assertIn(f'- "{k}" ({INSTRUMENTS[k]["performer"]}): {", ".join(INSTRUMENTS[k]["scores"])}', p)
        self.assertIn('"lineup": [', p)

    def test_a_name_never_reaches_the_model(self):
        p = prompt_for("songz", "Drill", "", "performer", artists=songparts.clean_artists(ARTISTS))
        self.assertIn("A1: rapper, on Verse 1", p)
        self.assertNotIn("K-Oth", p.split("THE LINE-UP")[1])

    def test_no_other_coach_is_asked(self):
        for k in songparts.PART_APPS:
            self.assertNotIn("lineup", prompt_for(k, "Drill", "", "performer").lower(), k)


class ViewTests(SimpleTestCase):
    def setUp(self):
        self.lineup = songparts.clean_lineup(LINEUP)

    def test_free_sees_every_parts_number_and_what_is_locked(self):
        v = songparts.view(self.lineup, "free")
        self.assertFalse(v["open"])
        self.assertEqual(v["needs"], "premium")
        for p in v["parts"]:
            self.assertTrue(p["exact"] and p["icon"] and p["locked"] and p["strength"] and p["open_in"])
            self.assertNotIn("card", p)
            self.assertNotIn("dims", p)
        self.assertNotIn(SECRET, json.dumps(v))

    def test_premium_and_statz_get_the_full_coach_card_per_part(self):
        for tier in ("premium", "statz"):
            v = songparts.view(self.lineup, tier)
            self.assertTrue(v["open"])
            rap = v["parts"][0]
            self.assertEqual({d["key"]: d["value"] for d in rap["dims"]}, RAP)
            self.assertTrue(all(d["means"] for d in rap["dims"]))
            self.assertEqual(rap["dims"][0]["why"], SECRET)
            self.assertTrue(rap["card"]["what_if"]["rows"])
            self.assertEqual(rap["card"]["overall"]["exact"], rap["exact"])

    def test_a_card_carries_no_name_and_no_detail(self):
        lineup = songparts.clean_lineup(LINEUP, songparts.clean_artists(ARTISTS))
        self.assertEqual(set(songparts.public(lineup)[0]), {"app_key", "label", "job", "icon", "exact"})
        self.assertNotIn("K-Oth", json.dumps(songparts.public(lineup)))


class EndToEndTests(TestCase):
    def setUp(self):
        self.me = get_user_model().objects.create_user("artist", "a@e.com", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def send(self, path="/api/songz/coach/", client=None, **extra):
        reply = {"score": 7, "scores": {"opening": 5, "replay": 7, "identity": 8, "clip": 6, "finish": 7},
                 "strengths": ["the first line"], "fixes": ["cut the intro"], "verdict": "close", "lineup": LINEUP}
        resp = mock.Mock(status_code=200, text="")
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}
        song = SimpleUploadedFile("song.mp3", b"0" * 900, content_type="audio/mpeg")
        with mock.patch("apps.economy.vocalcoach._key", return_value="k"), \
                mock.patch("apps.economy.trial._key", return_value="k"), \
                mock.patch("apps.economy.vocalcoach.generate_content", return_value=(resp, ["m"])) as g:
            r = (client or self.c).post(path, {"take": song, "genre": "Drill", "artists": json.dumps(ARTISTS), **extra},
                                        format="multipart")
        self.sent = json.dumps([str(a) for a in g.call_args.args])
        return r

    def upgrade(self):
        m = membership_for(self.me)
        m.tier = "premium"
        m.save()

    def test_free_gets_scores_nothing_locked_leaks_and_premium_opens_the_same_song(self):
        r = self.send()
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual([p["who"] for p in body["lineup"]["parts"]], ["K-Oth", "Rapper 2", "Vocalist"])
        self.assertNotIn(SECRET, r.content.decode())
        self.assertNotIn("K-Oth", self.sent)
        take = TakeScore.objects.get(user=self.me, app_key="songz")
        url = f"/api/songz/take/{take.pk}/report/"
        history = self.c.get("/api/songz/progress/")
        self.assertNotIn(SECRET, history.content.decode())
        self.assertIn('"report_parts":3', history.content.decode().replace(" ", ""))
        self.assertNotIn(SECRET, self.c.get(url).content.decode())
        self.upgrade()
        self.assertIn(SECRET, self.c.get(url).content.decode())

    def test_somebody_elses_report_is_not_found(self):
        self.send()
        other = APIClient()
        other.force_authenticate(get_user_model().objects.create_user("b", "b@e.com", "pw12345!"))
        pk = TakeScore.objects.get(user=self.me).pk
        self.assertEqual(other.get(f"/api/songz/take/{pk}/report/").status_code, 404)
        self.assertIn(APIClient().get(f"/api/songz/take/{pk}/report/").status_code, (401, 403))

    def test_a_premium_members_public_card_shows_coaches_not_names_or_detail(self):
        self.upgrade()
        token = self.send().json()["share_url"].split("/")[-1]
        self.assertNotIn(SECRET, json.dumps(ScoreShare.objects.get(token=token).payload))
        page = APIClient().get(f"/api/economy/scores/{token}/")
        self.assertEqual([p["label"] for p in page.json()["song_parts"]], ["RapZ", "RapZ", "SingZ"])
        self.assertNotIn(SECRET, page.content.decode())
        self.assertNotIn("K-Oth", page.content.decode())

    def test_a_stranger_sees_every_part_and_the_stored_row_holds_no_detail(self):
        r = self.send("/api/songz/trial/", client=APIClient())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(len(r.json()["lineup"]["parts"]), 3)
        self.assertNotIn(SECRET, r.content.decode())
        self.assertNotIn(SECRET, json.dumps(TrialTake.objects.get().result))

    def test_the_screen_is_told_before_a_song_is_sent(self):
        o = self.c.get("/api/songz/coach/").json()
        self.assertEqual([a["key"] for a in o["lineup"]["apps"]], songparts.PART_APPS)
        self.assertFalse(o["lineup"]["open"])
        self.assertIsNone(o["my_part"])
        self.assertIsNone(self.c.get("/api/rapz/coach/").json()["lineup"])
