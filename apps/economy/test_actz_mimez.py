"""ActZ and MimeZ: coaches that watch, like DanceZ. A sound-only take is refused free, the body is never judged, a scene has
a kind instead of a music genre, and what came back is only what each coach scores."""
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import challengez, instruments as I, matchref, skillheard, vocalcoach
from apps.economy.models import TIER_STATZ, TakeScore, membership_for, profile_for, wallet_for
from apps.economy.personaz import ROLE_COACH, role_pairs
from apps.economy.royaltyfactor import coach_skill_key

User = get_user_model()
SCORES = {"actz": ["believable", "voice", "expression", "pacing", "character"],
          "mimez": ["clear_story", "shapes", "expression", "control", "pacing"]}


def answer(app_key, heard, **over):
    body = {"score": 7, "scores": {**{k: 7 for k in SCORES[app_key]}, "style_match": 7}, "song_score": 9, "song_why": "great",
            "hook_score": 9, "mix_tips": [{"helps": "both", "what": "a", "why": "b", "how": "c"}], "verdict": "Good.",
            "strengths": ["Held it."], "fixes": ["Slow down."],
            "skill_heard": {"key": heard, "confidence": 3, "why": "One person, talking to camera."}, **over}
    r = MagicMock(status_code=200, text="")
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(body)}]}}]}
    return r


def clip(ctype="video/mp4"):
    return SimpleUploadedFile("s.mp4", b"\0" * 2048, content_type=ctype)


@patch("apps.economy.vocalcoach._key", return_value="test-key")
class WatchedCoachTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="player", password="pw-Long-enough-1")
        m = membership_for(self.me); m.tier = TIER_STATZ; m.save()
        w = wallet_for(self.me); w.money_cents = 100000; w.energy = 1000; w.save()
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def test_each_scores_its_own_parts_and_credits_the_skill_it_saw(self, _k):
        for app, persona, skill in (("actz", "actor", "monologues"), ("mimez", "mime", "pantomime")):
            p = profile_for(self.me)
            p.personas = [{"key": persona, "name": persona.title(), "skills": [{"name": skill}]}]; p.save()
            with patch("apps.economy.gemini.requests.post", return_value=answer(app, skill)) as rq:
                r = self.c.post(f"/api/{app}/coach/", {"take": clip(), "genre": "Comedy"}, format="multipart")
            self.assertEqual(r.status_code, 200, r.data)
            sent = rq.call_args_list[0].kwargs["json"]
            self.assertEqual(sent["contents"][0]["parts"][1]["video_metadata"], {"fps": vocalcoach.VISUAL_FPS})
            self.assertIn("Kind of scene: Comedy", sent["contents"][0]["parts"][0]["text"])
            self.assertEqual(set(r.data["scores"]), {*SCORES[app], "style_match"})
            self.assertIsNone(r.data["song_score"]); self.assertIsNone(r.data["hook_score"])
            self.assertEqual(r.data["mix_tips"], [])
            self.assertEqual(r.data["skill_heard"]["key"], skill)
            self.assertEqual(TakeScore.objects.get(user=self.me, app_key=app).skills_used, [skill])

    def test_sound_only_is_refused_free_and_says_which_coach(self, _k):
        with patch("apps.economy.gemini.requests.post") as rq:
            for app, word in (("actz", "acting coach has to see your face"), ("mimez", "mime coach has to see you perform")):
                for c, path in ((self.c, "coach"), (APIClient(), "trial")):
                    r = c.post(f"/api/{app}/{path}/", {"take": clip("audio/webm")}, format="multipart")
                    self.assertEqual(r.status_code, 400); self.assertIn(word, r.data["detail"])
        rq.assert_not_called()
        self.assertFalse(TakeScore.objects.exists())

    def test_the_screen_is_told_and_the_old_mimez_pages_still_answer(self, _k):
        rap = self.c.get("/api/rapz/coach/").data
        for app in SCORES:
            d = self.c.get(f"/api/{app}/coach/").data
            self.assertTrue(d["visual"] and d["needs_video"]); self.assertEqual(d["cost_cents"], rap["cost_cents"])
            self.assertFalse(d["rates_mix"] or d["rates_lyrics"] or d["wit_scores"])
            self.assertIsNone(d["challenge"]["bpm"]); self.assertNotIn("BPM", d["challenge"]["title"])
            self.assertIn(d["challenge"]["genre"], I.SCENE_GENRES)
            self.assertEqual(self.c.post(f"/api/{app}/match/", {}).data["detail"], matchref.NO_DANCE)
        self.assertEqual(self.c.get("/api/mimez/overview/").status_code, 200)
        self.assertEqual(self.c.get("/api/mimez/skillz/drills/").status_code, 200)
        self.assertIsNotNone(challengez.challenge_for("rapz")["bpm"])


class WatchedPromptTests(TestCase):
    def test_the_craft_is_judged_and_never_the_person(self):
        act = I.prompt_for("actz", "Drama", "", "builder", style="Monologues 🗣️")
        mime = I.prompt_for("mimez", "Comedy", "", "builder", style="LipSync 👄")
        for t in (act, mime):
            for need in ("NEVER THE BODY", "may be a minor", "seated", '"unscorable"'):
                self.assertIn(need, t)
            self.assertNotIn("dancing", t)
        self.assertIn("IT IS A SCENE", act); self.assertIn("not against acting in general", act)
        self.assertIn("NOTHING SAID OUT LOUD COUNTS", mime); self.assertIn("THE SONG ARE NOT THEIRS", mime)
        self.assertIn("ACTING VIDEO", I.reference_prompt_for("actz", "Drama"))

    def test_skills_and_roles_reach_the_right_coach(self):
        for s, want in (("scene_work", "actz"), ("Stage Acting 🎪", "actz"), ("improv", "actz"), ("lipsync", "mimez"), ("Pantomime 🎭", "mimez"),
                        ("drama", None), ("comedy", None), ("dance", "dancez"), ("scene_blocking", None)):
            self.assertEqual(coach_skill_key(s), want, s)
        self.assertEqual({ROLE_COACH[r] for _, r in role_pairs({"key": "actress", "skills": ["improv", "monologues"]})}, {"actz"})
        self.assertEqual({ROLE_COACH[r] for _, r in role_pairs({"key": "mime", "skills": ["lipsync"]})}, {"mimez"})

    def test_every_style_offered_can_come_back_as_the_skill_seen(self):
        for app in SCORES:
            self.assertLessEqual({k for k, _ in I.INSTRUMENTS[app]["styles"]}, set(skillheard.HEARD[app][2]))
