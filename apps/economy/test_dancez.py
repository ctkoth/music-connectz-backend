"""DanceZ: the coach that has to see the take. Sound only is refused before anything runs, the clip is watched at more
pictures a second, and the song on the video is never rated."""
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import instruments as I, matchref, songparts, vocalcoach
from apps.economy.catalog import ai_cost
from apps.economy.models import TIER_STATZ, TakeScore, TrialTake, membership_for, profile_for, wallet_for
from apps.economy.personaz import ROLE_COACH, role_pairs
from apps.economy.royaltyfactor import coach_skill_key

User = get_user_model()
REPLY = {"score": 7, "scores": {"on_beat": 7, "moves": 6, "control": 6, "musicality": 8, "presence": 9, "style_match": 7},
         "song_score": 9, "song_why": "great song", "hook_score": 10, "hook_why": "sticky", "feelz_score": 8,
         "mix_tips": [{"helps": "both", "what": "turn it up", "why": "quiet", "how": "fader"}],
         "skill_heard": {"key": "popping", "confidence": 3, "why": "Hard hits on every snare."},
         "verdict": "Sharp.", "strengths": ["The hits land."], "fixes": ["Finish the arm."]}


def answer(**over):
    r = MagicMock(status_code=200, text="")
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({**REPLY, **over})}]}}]}
    return r


def clip(name="d.mp4", ctype="video/mp4"):
    return SimpleUploadedFile(name, b"\0" * 2048, content_type=ctype)


@patch("apps.economy.vocalcoach._key", return_value="test-key")
class DanceZTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="mover", password="pw-Long-enough-1")
        m = membership_for(self.me); m.tier = TIER_STATZ; m.save()
        w = wallet_for(self.me); w.money_cents = 100000; w.energy = 1000; w.save()
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def test_a_dance_is_scored_from_video_and_the_song_is_not(self, _k):
        p = profile_for(self.me)
        p.personas = [{"key": "dancer", "name": "Dancer", "skills": [{"name": "popping"}]}]; p.save()
        with patch("apps.economy.gemini.requests.post", return_value=answer()) as rq:
            r = self.c.post("/api/dancez/coach/", {"take": clip(), "style": "Popping 🎪"}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        sent = rq.call_args_list[0].kwargs["json"]
        self.assertEqual(sent["contents"][0]["parts"][1]["video_metadata"], {"fps": vocalcoach.VISUAL_FPS})
        self.assertEqual(sent["generationConfig"]["mediaResolution"], "MEDIA_RESOLUTION_LOW")
        self.assertEqual(set(r.data["scores"]), {"on_beat", "moves", "control", "musicality", "presence", "style_match"})
        self.assertIsNone(r.data["song_score"]); self.assertIsNone(r.data["hook_score"])
        self.assertFalse(r.data["hook_counted"]); self.assertEqual(r.data["mix_tips"], [])
        self.assertEqual(r.data["skill_heard"]["label"], "Popping 🎪")
        self.assertEqual(TakeScore.objects.get(user=self.me).skills_used, ["popping"])

    def test_sound_only_is_refused_before_anything_runs(self, _k):
        with patch("apps.economy.gemini.requests.post") as rq:
            r = self.c.post("/api/dancez/coach/", {"take": clip("d.webm", "audio/webm")}, format="multipart")
            t = APIClient().post("/api/dancez/trial/", {"take": clip("d.mp3", "audio/mpeg")}, format="multipart")
        for x in (r, t):
            self.assertEqual(x.status_code, 400)
            self.assertTrue(x.data["needs_video"])
        rq.assert_not_called()
        self.assertEqual(wallet_for(self.me).prompts_used_today or 0, 0)
        self.assertFalse(TakeScore.objects.exists() or TrialTake.objects.exists())

    def test_a_link_keeps_its_window_and_gets_the_same_frames(self, _k):
        with patch("apps.economy.gemini.requests.post", return_value=answer()) as rq:
            r = self.c.post("/api/dancez/coach/", {"link": "https://youtu.be/dQw4w9WgXcQ?t=15"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        meta = rq.call_args_list[0].kwargs["json"]["contents"][0]["parts"][1]["video_metadata"]
        self.assertEqual((meta["start_offset"], meta["fps"]), ("15s", vocalcoach.VISUAL_FPS))

    def test_the_price_is_every_coachs_price_and_the_screen_is_told_it_needs_video(self, _k):
        d, r = self.c.get("/api/dancez/coach/").data, self.c.get("/api/rapz/coach/").data
        self.assertEqual((d["cost_cents"], d["max_mb"]), (r["cost_cents"], r["max_mb"]))
        self.assertTrue(d["visual"]); self.assertTrue(d["needs_video"])
        self.assertFalse(r["visual"]); self.assertEqual(r["needs_video"], "")
        self.assertFalse(d["rates_mix"] or d["rates_lyrics"] or d["wit_scores"]); self.assertIsNone(d["my_part"])
        self.assertEqual(ai_cost("standard"), self.c.get("/api/rapz/match/").data["cost_cents"])

    def test_other_coaches_are_sent_exactly_as_before(self, _k):
        with patch("apps.economy.gemini.requests.post", return_value=answer(scores={"flow": 7})) as rq:
            self.c.post("/api/rapz/coach/", {"take": clip()}, format="multipart")
        sent = rq.call_args_list[0].kwargs["json"]
        self.assertNotIn("video_metadata", sent["contents"][0]["parts"][1])
        self.assertNotIn("mediaResolution", sent["generationConfig"])

    def test_inspiration_is_not_offered(self, _k):
        self.assertFalse(self.c.get("/api/dancez/match/").data["available"])
        self.assertEqual(self.c.post("/api/dancez/match/", {}).data["detail"], matchref.NO_DANCE)
        self.assertEqual(APIClient().post("/api/dancez/trial/inspiration/", {}).data["detail"], matchref.NO_DANCE)


class DancePromptTests(TestCase):
    def test_the_body_is_never_what_is_judged(self):
        text = I.prompt_for("dancez", "House", "", "builder", style="Popping 🎪")
        for need in ("JUDGE THE DANCING, NEVER THE BODY", "may be a minor", "seated", "THE MUSIC IS NOT THEIRS", "not against dance in general"):
            self.assertIn(need, text)
        self.assertIn("not against rap in general", I.prompt_for("rapz", "Trap", "", "builder", style="Trap"))
        self.assertIn("never the dancer's body", I.reference_prompt_for("dancez", "House"))

    def test_nobody_is_seen_in_a_song_file(self):
        self.assertNotIn("dancez", songparts.PART_APPS)

    def test_dance_skills_reach_the_dance_coach_and_music_ones_do_not(self):
        for s in ("hip_hop", "Hip Hop 🎤", "jazz", "Popping 🎪", "tap", "choreography", "Backup Dancer 🕺", "ballet"):
            self.assertEqual(coach_skill_key(s), "dancez", s)
        for s, want in (("scene_blocking", None), ("jazz_rap", "rapz"), ("freestyle", None), ("hardcore_hip_hop", None), ("typography", None),
                        ("Graphic Design 🖌️", None), ("trap", "rapz")):
            self.assertEqual(coach_skill_key(s), want, s)
        roles = role_pairs({"key": "dancer", "skills": ["hip_hop", "tap"]})
        self.assertEqual({ROLE_COACH[r] for _, r in roles}, {"dancez"})
