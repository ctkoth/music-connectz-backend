"""Written lyrics scored on the voice coach's lyric dimensions; under 6 opens the fixer."""
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import WriteScore, wallet_for
from apps.economy.writecoach import parse

User = get_user_model()


def reply(score=6.5, dims=None):
    dims = dims or {"rhyme": 7, "punchlines": 4, "story": 6, "imagery": 8, "freshness": 5}
    body = {"score": score, "verdict": "Real bones.", "scores": dims,
            "reasons": {k: f"why {k}" for k in dims}, "fixes": {k: f"fix {k}" for k in dims}, "strengths": ["imagery"]}
    r = MagicMock(status_code=200)
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(body)}]}}]}
    return r


class WriteCoachTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("w", "w@e.com", "pw12345678")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        w = wallet_for(self.u); w.promptz = 100; w.save()

    def test_under_six_is_handed_to_its_fixer(self):
        out = parse(json.dumps({"score": 6, "verdict": "", "scores": {"rhyme": 7, "punchlines": 4, "story": 6, "imagery": 8, "freshness": 5}}))
        fixers = {d["key"]: d.get("fixer") for d in out["dimensions"]}
        self.assertEqual(fixers, {"rhyme": None, "punchlines": "punchlines", "story": None, "imagery": None, "freshness": "freshangles"})

    def test_a_missing_dimension_is_unreadable_not_a_zero(self):
        self.assertIsNone(parse(json.dumps({"score": 6, "scores": {"rhyme": 7}})))

    @patch("apps.economy.writecoach._key", return_value="k")
    @patch("apps.economy.gemini.requests.post", return_value=reply())
    def test_scored_saved_and_xp(self, _p, _k):
        r = self.c.post("/api/economy/writecoach/", {"text": "my bars\nmore bars"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(WriteScore.objects.get().scores["punchlines"], 4)
        self.assertEqual(r.data["xp_awarded"], 25)
        self.assertEqual(len(self.c.get("/api/economy/writecoach/").data["history"]), 1)
        one = self.c.get(f"/api/economy/writecoach/{r.data['id']}/")
        self.assertEqual((one.data["text"], len(one.data["dimensions"])), ("my bars\nmore bars", 5))
        other = APIClient()
        other.force_authenticate(User.objects.create_user("nosy", "n@e.com", "pw12345678"))
        self.assertEqual(other.get(f"/api/economy/writecoach/{r.data['id']}/").status_code, 404)

    @patch("apps.economy.writecoach._key", return_value="k")
    @patch("apps.economy.gemini.requests.post", return_value=reply(score=None))
    def test_unreadable_is_not_charged(self, _p, _k):
        before = wallet_for(self.u).promptz
        r = self.c.post("/api/economy/writecoach/", {"text": "hmm"}, format="json")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(wallet_for(self.u).promptz, before)
        self.assertEqual(WriteScore.objects.count(), 0)

    def test_the_lens_changes_the_prompt_and_each_number_says_what_it_is(self):
        from apps.economy.writecoach import prompt
        self.assertIn("SUNG", prompt("x", "singz"))
        self.assertIn("RAPPED", prompt("x", "rapz"))
        self.assertNotIn("SUNG", prompt("x"))
        out = parse(json.dumps({"score": 6, "scores": {"rhyme": 7, "punchlines": 4, "story": 6, "imagery": 8, "freshness": 5}}))
        self.assertTrue(all(d["what"] for d in out["dimensions"]))

    def test_a_device_is_only_credited_where_the_words_are(self):
        raw = json.dumps({"score": 6, "scores": {"rhyme": 7, "punchlines": 4, "story": 6, "imagery": 8, "freshness": 5},
                          "devices": [{"key": "simile", "score": 8, "quote": "Cold like January"},
                                      {"key": "pun", "score": 9, "quote": "words never written"},
                                      {"key": "made_up", "score": 9, "quote": "cold"}],
                          "suggestions": [{"key": "simile", "try": "x"}, {"key": "bandwagon", "try": "everybody up"}]})
        out = parse(raw, "I'm cold, like January.")
        self.assertEqual([d["key"] for d in out["devices"]], ["simile"])
        self.assertEqual([d["key"] for d in out["suggestions"]], ["bandwagon"])

    @patch("apps.economy.writecoach._key", return_value="k")
    @patch("apps.economy.gemini.requests.post", return_value=reply())
    def test_the_same_words_again_cost_nothing(self, post, _k):
        body = {"text": "my bars\nmore bars"}
        self.c.post("/api/economy/writecoach/", body, format="json")
        before = wallet_for(self.u).promptz
        r = self.c.post("/api/economy/writecoach/", body, format="json")
        self.assertEqual((r.status_code, r.data["cached"], r.data["charged_cents"]), (200, True, 0))
        self.assertEqual(post.call_count, 1)
        self.assertEqual(wallet_for(self.u).promptz, before)
        self.assertEqual(WriteScore.objects.count(), 1)
        self.c.post("/api/economy/writecoach/", {**body, "lens": "rapz"}, format="json")
        self.assertEqual(post.call_count, 2)

    def test_every_use_is_scored_and_gains_stay_inside_the_room_left(self):
        raw = json.dumps({"score": 9, "potential": 14, "gains": {"rhyme": 99, "story": -2},
                          "scores": {"rhyme": 7, "punchlines": 4, "story": 6, "imagery": 8, "freshness": 5},
                          "devices": [{"key": "simile", "score": 8, "quote": "like ice", "gain": 5},
                                      {"key": "simile", "score": 6, "quote": "like fire"},
                                      {"key": "simile", "score": 6, "quote": "like fire"}],
                          "suggestions": [{"key": "pun", "gain": 3}]})
        out = parse(raw, "like ice, like fire")
        self.assertEqual([(d["score"], d["gain"]) for d in out["devices"]], [(8, 2.0), (6, None)])
        self.assertEqual(out["suggestions"][0]["gain"], 1.0)
        gains = {d["key"]: d["gain"] for d in out["dimensions"]}
        self.assertEqual((gains["rhyme"], gains["story"], gains["imagery"]), (3.0, 0.0, None))
        self.assertEqual(out["potential"], 10.0)

    def test_devices_on_the_same_words_earn_a_bonus_and_weak_ones_do_not(self):
        from apps.economy.literary import read
        text = "I'm about to buy a girl, I'm bi"
        row = lambda k, s, q: {"key": k, "score": s, "quote": q}
        out = read({"devices": [row("homophone", 8, "buy a girl"), row("double_meaning", 7, "about to buy a girl"),
                                row("pun", 4, "buy"), row("alliteration", 7, "I'm bi")]}, text)
        self.assertEqual(len(out["combos"]), 1)
        self.assertEqual((out["combos"][0]["bonus"], out["combos"][0]["score"]), (0.5, 8.5))
        self.assertEqual(len(out["combos"][0]["names"]), 2)

    def test_spelling_is_shown_only_if_on_the_page_and_never_scored(self):
        from apps.economy.writecoach import corrections
        rows = [{"wrong": "ashekenazi", "right": "Ashkenazi"}, {"wrong": "ash", "right": "x"},
                {"wrong": "missing", "right": "y"}, {"wrong": "ashekenazi", "right": "Ashkenazi"}, "junk"]
        self.assertEqual(corrections(rows, "polish, ashekenazi jew"), [{"wrong": "ashekenazi", "right": "Ashkenazi"}])

    def test_boards_are_opt_in_best_per_member_and_never_show_words(self):
        from apps.economy.models import Block
        other = User.objects.create_user("x", "x@e.com", "pw12345678")
        words = "one two three four five six seven eight nine ten " * 2
        def row(user, score, text=words, ranked=True, genre="Trap"):
            return WriteScore.objects.create(user=user, text=text, overall=score, read={
                "ranked": ranked, "genre": genre, "devices": [{"key": "pun", "score": int(score)}]})
        row(self.u, 6); row(self.u, 7, words + "more"); row(other, 9, words + "mine", ranked=False)
        row(other, 9, words)                                   # copied words count for the first writer only
        data = self.c.get("/api/economy/ghostboard/?genre=Trap").data
        self.assertEqual([(x["username"], x["score"]) for x in data["rows"]], [("w", 7)])
        self.assertNotIn("seven", json.dumps(data["rows"]))
        self.assertEqual(self.c.get("/api/economy/ghostboard/?device=pun").data["mine"]["score"], 7)
        short = row(self.u, 8, "too short", ranked=False)
        self.assertEqual(self.c.post(f"/api/economy/writecoach/{short.id}/rank/", {"on": True}, format="json").status_code, 400)

    @patch("apps.economy.writecoach._key", return_value="k")
    @patch("apps.economy.gemini.requests.post", return_value=reply())
    def test_a_read_is_credited_to_the_writing_skill_it_was_made_for(self, post, _k):
        from apps.economy.models import profile_for
        p = profile_for(self.u)
        p.personas = [{"key": "ghostwriter", "name": "Ghost Writer", "skills": [{"name": "bars"}, {"name": "hooks"}]}]
        p.save()
        url, body = "/api/economy/writecoach/", {"text": "my bars\nmore bars"}
        # A skill not on the profile is refused before the coach is asked, so nothing is spent.
        self.assertGreaterEqual(self.c.post(url, {**body, "skills_used": ["mixing"]}, format="json").status_code, 400)
        self.assertEqual(post.call_count, 0)
        r = self.c.post(url, {**body, "skills_used": ["bars"]}, format="json")
        self.assertEqual((r.status_code, r.data["skills_used"]), (201, ["bars"]))
        # The same words for another skill: added, not read again.
        r2 = self.c.post(url, {**body, "skills_used": ["hooks"]}, format="json")
        self.assertEqual((r2.data["cached"], r2.data["skills_used"], post.call_count), (True, ["bars", "hooks"], 1))
        self.assertEqual(self.c.post(f"{url}{r.data['id']}/skills/", {"skills_used": ["bars"]}, format="json").data["skills_used"], ["bars"])
        mine = {s["skill"]: s for x in self.c.get("/api/economy/ratez/skills/").data["personas"] for s in x["skills"]}
        self.assertEqual(mine["bars"]["takes"], [{"app": "sentencez", "label": "SentenceZ", "best": r.data["score_exact"], "count": 1}])
        self.assertIsNone(mine["bars"]["rating"])              # credit beside the members' rating, never counted as one
        self.assertEqual(mine["hooks"]["takes"], [])

    def test_somebody_elses_read_cannot_be_credited(self):
        other = User.objects.create_user("x2", "x2@e.com", "pw12345678")
        row = WriteScore.objects.create(user=other, text="t", overall=5)
        self.assertEqual(self.c.post(f"/api/economy/writecoach/{row.id}/skills/", {"skills_used": []}, format="json").status_code, 404)
