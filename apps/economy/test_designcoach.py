import base64
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.economy import designcoach as M
from apps.economy.models import DesignScore, Transaction, profile_for
from apps.economy.skillcredit import practice_behind

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64).decode()
URL = "/api/economy/designcoach/"


def answer(**kw):
    return {"scores": {"layout": {"score": 8, "why": "Lined up", "how": "More room"}, "color": {"score": 6, "why": "Warm", "how": "One less"},
                       "lettering": {"score": None, "why": "No words"}, "attractiveness": {"score": 10}},
            "kind": "cover_art_design", "kind_why": "Square, with an artist name", "verdict": "Strong", "next": "Open it up", **kw}


class FakeResp:
    status_code = 200

    def __init__(self, t):
        self.t = t

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self.t}]}}]}


class CleanTests(TestCase):
    def test_the_overall_is_the_mean_of_what_was_scored(self):
        got = M.clean(answer())
        self.assertEqual(got["overall"], 7.0)
        self.assertNotIn("attractiveness", got["scores"])
        self.assertIsNone(got["scores"]["lettering"]["score"])

    def test_a_kind_off_the_list_is_no_kind(self):
        self.assertIsNone(M.clean(answer(kind="tattoo"))["skill_seen"])

    def test_nothing_scored_is_no_answer(self):
        for bad in (None, {}, {"scores": []}, {"scores": {"layout": {"score": "x"}}}, {"scores": {"layout": {"score": float("inf")}}}):
            self.assertIsNone(M.clean(bad), bad)

    def test_the_prompt_leaves_people_alone(self):
        self.assertIn("NEVER comment on or score any person", M.prompt())


@override_settings(GEMINI_API_KEY="k")
class ViewTests(TestCase):
    def setUp(self):
        self.u = get_user_model().objects.create_user("artist", password="pw-long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def declare(self, *names):
        p = profile_for(self.u)
        p.personas = [{"key": "designer", "name": "Designer", "skills": [{"name": n} for n in names]}]
        p.save()

    def send(self, out=None, **body):
        text = out if isinstance(out, str) else json.dumps(out or answer())
        with mock.patch.object(M, "generate_content", return_value=(FakeResp(text), ["m"])) as g:
            r = self.c.post(URL, {"image": PNG, **body}, format="json")
        return r, g

    def test_the_price_and_the_parts_are_stated_first(self):
        d = self.c.get(URL).data
        self.assertIn("cost_cents", d["price"])
        self.assertEqual(len(d["dimensions"]), len(M.DIMENSIONS))

    def test_it_is_saved_without_the_picture_and_credited_to_the_skill_it_saw(self):
        self.declare("Cover Art Design 💿", "Figma 🎯")
        r, _ = self.send(title="Night EP")
        self.assertEqual(r.status_code, 201, r.data)
        row = DesignScore.objects.get()
        self.assertEqual((row.overall, row.title, row.skills_used), (7.0, "Night EP", ["Cover Art Design 💿"]))
        self.assertNotIn("base64", json.dumps(row.read))
        self.assertEqual(self.c.get(URL).data["history"][0]["overall"], 7.0)
        takes, _ = practice_behind(self.u, ["Cover Art Design 💿"], self.u)
        self.assertEqual(takes["Cover Art Design 💿"], [{"app": "designz", "label": "DesignZ", "best": 7.0, "count": 1}])

    def test_a_skill_saved_by_its_key_is_the_same_skill(self):
        self.declare("cover_art_design")
        self.assertEqual(self.send()[0].data["skills_used"], ["cover_art_design"])

    def test_a_skill_not_on_the_profile_is_never_credited(self):
        self.assertEqual(self.send()[0].data["skills_used"], [])
        r, g = self.send(skills_used=["Cover Art Design 💿"])
        self.assertGreaterEqual(r.status_code, 400)
        g.assert_not_called()

    def test_an_unreadable_answer_is_not_charged_or_kept(self):
        r, _ = self.send("nope")
        self.assertEqual(r.status_code, 502)
        self.assertFalse(DesignScore.objects.exists())
        self.assertFalse(Transaction.objects.filter(user=self.u, note__startswith="Design coach").exists())

    def test_no_picture_and_no_account_are_refused(self):
        self.assertEqual(self.c.post(URL, {"image": "x"}, format="json").status_code, 400)
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_somebody_elses_reads_are_not_shown(self):
        self.send()
        other = APIClient()
        other.force_authenticate(get_user_model().objects.create_user("other", password="pw-long-enough-1"))
        self.assertEqual(other.get(URL).data["history"], [])
