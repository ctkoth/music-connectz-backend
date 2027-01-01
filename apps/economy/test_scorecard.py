"""The card a member reads after a take: the number, its tier, what is working, and what to do about the rest.

The number is made by vocalcoach.strength_weighted_exact; these tests pin that the card says what the number is
and never invents one. The badge is the Thorough ladder, on the same thresholds, so a take at 7.5 is the same
Decent as a BodieZ routine at 7.5.
"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import scorecard
from apps.economy.instruments import INSTRUMENTS, NEVER_COUNTED_EXTRAS, WIT_KEYS, scores_for
from apps.economy.models import TIER_STATZ, TakeScore, membership_for, wallet_for
from apps.economy.scorecard import ADVICE, BREATH_DOOR, build, labels_for, next_of, tier_of
from apps.economy.test_vocalcoach import GOOD, fake_gemini, take
from apps.economy.vocalcoach import strength_weighted_exact

User = get_user_model()


def _universe():
    """Every part a take can be scored on, for any instrument, plus the two reads that count beside a take."""
    keys = set()
    for app in INSTRUMENTS:
        keys |= set(scores_for(app, lyrics=True, mix=True, extras=WIT_KEYS))
    return (keys | {"hookz", "feelz"}) - {"style_match"} - set(NEVER_COUNTED_EXTRAS)


class TierTests(TestCase):
    def test_the_badge_is_the_thorough_ladder_on_its_own_thresholds(self):
        self.assertIsNone(tier_of(4.8))
        self.assertEqual(tier_of(4.9)["key"], "acceptable")
        self.assertEqual(tier_of(5.8)["key"], "acceptable")
        self.assertEqual(tier_of(5.9)["key"], "alright")
        self.assertEqual(tier_of(6.8)["key"], "alright")
        self.assertEqual(tier_of(6.9)["key"], "thorough")
        self.assertEqual(tier_of(7.5)["key"], "decent")
        self.assertEqual(tier_of(8.9)["key"], "legendary")
        self.assertEqual(tier_of(9.4)["key"], "supreme")
        self.assertEqual(tier_of(9.9)["key"], "perfect")
        self.assertEqual(tier_of(10)["key"], "perfect")
        self.assertIsNone(tier_of(None))

    def test_the_next_badge_and_how_far_off_it_is(self):
        self.assertEqual(next_of(6.8), {"key": "thorough", "name": "Thorough", "emoji": "💯", "at": 6.9, "gap": 0.1})
        self.assertEqual(next_of(5.8), {"key": "alright", "name": "Alright", "emoji": "🆗", "at": 5.9, "gap": 0.1})
        self.assertEqual(next_of(4.8)["key"], "acceptable")
        self.assertEqual(next_of(5.0)["gap"], 0.9)
        self.assertIsNone(next_of(9.9))
        self.assertIsNone(next_of(None))


class LadderTests(TestCase):
    """The whole RankZ ladder is served, so a screen can show all seven rungs and never has to guess them."""

    def test_the_seven_rungs_run_lowest_first_with_their_thresholds(self):
        self.assertEqual([(r["key"], r["at"]) for r in scorecard.ladder()],
                         [("acceptable", 4.9), ("alright", 5.9), ("thorough", 6.9), ("decent", 7.5), ("legendary", 8.9), ("supreme", 9.4), ("perfect", 9.9)])

    def test_the_ladder_is_the_thorough_badges_own_ladder_and_nothing_else(self):
        from apps.economy.thoroughz import TIERS
        self.assertEqual({(key, at, name, emoji) for at, key, name, emoji in TIERS},
                         {(r["key"], r["at"], r["name"], r["emoji"]) for r in scorecard.ladder()})

    def test_a_copy_of_the_ladder_cannot_change_it_for_the_next_caller(self):
        scorecard.ladder()[0]["at"] = 0
        self.assertEqual(scorecard.ladder()[0]["at"], 4.9)

    def test_every_card_carries_the_ladder_beside_its_number(self):
        card = build({"flow": 8}, exact=8.0, app_key="rapz")
        self.assertEqual([r["key"] for r in card["ladder"]],
                         ["acceptable", "alright", "thorough", "decent", "legendary", "supreme", "perfect"])


class BuildTests(TestCase):
    def test_strengths_are_the_top_parts_at_seven_or_over_and_weakness_is_under_seven(self):
        card = build({"delivery": 9, "flow": 9, "timing": 8, "breath": 4, "clarity": 6, "style_match": 10},
                     exact=7.4, app_key="rapz")
        self.assertEqual([s["key"] for s in card["strengths"]], ["delivery", "flow"])
        self.assertEqual([w["key"] for w in card["work"]], ["breath", "clarity"])
        self.assertFalse(card["polish"])
        self.assertIsNone(card["best"])

    def test_style_match_is_never_a_strength_or_a_weakness(self):
        card = build({"style_match": 3, "flow": 8}, exact=8.0, app_key="rapz")
        self.assertNotIn("style_match", [w["key"] for w in card["work"]])
        self.assertEqual([s["key"] for s in card["strengths"]], ["flow"])

    def test_with_nothing_at_seven_the_best_part_is_named_and_the_work_is_still_given(self):
        card = build({"breath": 4, "pitch": 5}, exact=4.5, app_key="singz")
        self.assertEqual(card["strengths"], [])
        self.assertEqual(card["best"]["key"], "pitch")
        self.assertEqual([w["key"] for w in card["work"]], ["breath", "pitch"])

    def test_with_nothing_under_seven_the_card_says_polish_and_names_the_lowest_strength(self):
        card = build({"flow": 8, "timing": 8, "delivery": 9}, exact=8.4, app_key="rapz")
        self.assertTrue(card["polish"])
        self.assertEqual(len(card["work"]), 1)
        self.assertEqual(card["work"][0]["key"], "flow")  # the lowest part there is, not a made-up weakness
        self.assertEqual([s["key"] for s in card["strengths"]], ["delivery", "timing"])  # and not also a strength

    def test_breath_opens_the_breath_app_and_every_other_part_opens_its_drills(self):
        card = build({"breath": 3, "clarity": 5}, exact=4.0, app_key="rapz")
        by_key = {w["key"]: w for w in card["work"]}
        self.assertEqual(by_key["breath"]["door"], BREATH_DOOR)
        self.assertEqual(by_key["clarity"]["door"]["target"], "metz-trainer")      # no empty drill panel

    def test_every_scored_part_has_its_drill_and_a_weak_one_says_how(self):
        # A strong part gets the drill too, to stay sharp; a weak one also gets the exercise itself.
        card = build({"breath": 3, "clarity": 9}, exact=5.0, app_key="rapz")
        by_key = {g["key"]: g for g in card["guide"]}
        self.assertTrue(by_key["breath"]["weak"])
        self.assertEqual(by_key["breath"]["door"], BREATH_DOOR)
        self.assertEqual(by_key["breath"]["how"]["title"], ADVICE["breath"]["title"])
        self.assertTrue(by_key["breath"]["how"]["steps"])
        self.assertFalse(by_key["clarity"]["weak"])
        self.assertEqual(by_key["clarity"]["door"]["target"], "metz-trainer")
        self.assertIsNone(by_key["clarity"]["how"])

    def test_a_reference_listen_has_no_guide(self):
        self.assertEqual(build({"breath": 3}, exact=3.0, app_key="rapz", advice=False)["guide"], [])

    def test_a_reference_listen_gets_praise_and_no_advice(self):
        card = build({"flow": 4, "delivery": 9}, exact=6.5, app_key="rapz",
                     strengths=["The hook sits in the pocket."], fixes=["Breathe earlier."], advice=False)
        self.assertEqual(card["work"], [])
        self.assertEqual(card["fixes"], [])
        self.assertEqual(card["praise"], ["The hook sits in the pocket."])

    def test_the_coachs_own_lines_are_kept_short_and_only_when_given(self):
        card = build({"flow": 8}, exact=8.0, app_key="rapz", strengths=["a", "b", "c"], fixes=["x", "y", "z"])
        self.assertEqual(card["praise"], ["a", "b"])
        self.assertEqual(card["fixes"], ["x", "y"])
        self.assertIsNone(build({"flow": 8}, exact=None, app_key="rapz"))

    def test_hookz_and_feelz_are_named_when_they_count(self):
        card = build({"hookz": 4, "feelz": 9}, exact=6.5, app_key="rapz")
        self.assertEqual(labels_for("rapz")["hookz"], "HookZ 🪝")
        self.assertEqual([w["key"] for w in card["work"]], ["hookz"])
        self.assertEqual(card["work"][0]["title"], ADVICE["hookz"]["title"])

    def test_the_number_carries_its_tier_and_the_next_one_it_is_short_of(self):
        card = build({"flow": 7, "timing": 7}, exact=7.1, app_key="rapz")
        self.assertEqual(card["overall"]["tier"]["key"], "thorough")
        self.assertEqual(card["overall"]["next"]["key"], "decent")
        self.assertEqual(card["overall"]["score"], 7)


# Every control a drill door may land on. The frontend keeps the same list (src/partTools.test.mjs) and checks
# each one is a real data-tour anchor there; `{app}-take` is each coach's recorder, and "" is an app with no single
# control to land on (Arsenal's reverb).
DRILL_ANCHORS = {"breathz-pacer", "tunerz-singscale", "tunerz-tuner", "metz-bpm", "metz-beats", "metz-trainer",
                 "chordz-diagram", "chordz-progressions", "sentencez-rhymes", "mixz-start", "songz-songmap",
                 "rapz-ridethebeat", ""}


class DrillDoorTests(TestCase):
    def test_every_part_of_every_coach_opens_a_real_drill_and_never_the_empty_drill_panel(self):
        for app_key in INSTRUMENTS:
            for key in sorted(_universe()):
                door = scorecard.part_door(key, app_key)
                self.assertTrue(door["label"] and door["tab"] and door["note"], (app_key, key))
                self.assertNotIn("-drills", door["target"], (app_key, key))
                self.assertIn(door["target"], DRILL_ANCHORS | {f"{app_key}-take"}, (app_key, key))
                self.assertIsNone(door["cost"], (app_key, key))

    def test_the_voice_and_the_rhythm_open_their_own_tools(self):
        self.assertEqual(scorecard.part_door("pitch", "singz")["target"], "tunerz-singscale")
        self.assertEqual(scorecard.part_door("flow", "rapz")["target"], "rapz-ridethebeat")
        self.assertEqual(scorecard.part_door("timing", "drumz")["target"], "metz-bpm")
        self.assertEqual(scorecard.part_door("rhyme", "rapz")["target"], "sentencez-rhymes")
        self.assertEqual(scorecard.part_door("delivery", "rapz")["target"], "rapz-take")


class AdviceTests(TestCase):
    def test_every_part_a_take_can_be_scored_on_has_advice_and_no_advice_is_left_orphaned(self):
        self.assertEqual(set(ADVICE), _universe(), "an advice entry for a part nobody scores, or a part with none")

    def test_every_exercise_is_short_enough_to_read_between_takes(self):
        for key, a in ADVICE.items():
            with self.subTest(key=key):
                self.assertTrue(a["title"].strip())
                self.assertIsInstance(a["minutes"], int)
                self.assertGreater(a["minutes"], 0)
                self.assertEqual(len(a["steps"]), 2)
                self.assertTrue(all(s.strip() and len(s) <= 160 for s in a["steps"]))
                self.assertTrue(a["why"].strip() and len(a["why"]) <= 180)
                self.assertLessEqual(len(a.get("memory", "")), 180)

    def test_the_memory_aid_is_on_the_parts_where_a_lost_line_or_a_lost_beat_shows(self):
        memory_keys = {k for k, a in ADVICE.items() if a.get("memory")}
        self.assertTrue({"flow", "timing"} <= memory_keys)  # a lost place and an off beat
        self.assertTrue({"story", "rhyme", "lyric_clarity"} & memory_keys)  # lyrics that get forgotten


class WeightingTests(TestCase):
    def test_the_number_leans_on_the_strongest_part_and_never_passes_it(self):
        parts = {"a": 9, "b": 4, "c": 4, "d": 4, "e": 4, "f": 4}
        exact = strength_weighted_exact(parts)
        self.assertEqual(exact, 6.0)  # rank-squared: the 9 counts 36 of 91, the weakest counts 1
        self.assertGreater(exact, sum(parts.values()) / len(parts))  # above the plain mean (4.8)
        self.assertLessEqual(exact, max(parts.values()))  # never above the best part


class ServedTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("carder", "c@e.com", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def test_every_history_row_carries_its_card_with_the_badge_and_the_advice(self):
        TakeScore.objects.create(user=self.me, app_key="rapz", overall=7,
                                 scores={"flow": 8, "delivery": 9, "breath": 4, "style_match": 6},
                                 weakest="breath",
                                 read={"exact": 7.2, "verdict": "Solid.", "strengths": ["It connects."],
                                       "fixes": ["Breathe earlier."]})
        rows = self.c.get("/api/rapz/progress/").json()["takes"]
        card = rows[0]["card"]
        self.assertEqual(card["overall"]["exact"], 7.2)
        self.assertEqual(card["overall"]["tier"]["key"], "thorough")  # 7.2 is under Decent's 7.5
        self.assertEqual([s["key"] for s in card["strengths"]], ["delivery", "flow"])
        self.assertEqual(card["work"][0]["key"], "breath")
        self.assertEqual(card["work"][0]["door"]["key"], "breathz")
        self.assertEqual(card["praise"], ["It connects."])
        self.assertEqual(card["fixes"], ["Breathe earlier."])
        self.assertEqual(card["weighting"], scorecard.WEIGHTING)

    def test_the_progress_screen_serves_the_ladder_for_its_scale_card(self):
        d = self.c.get("/api/rapz/progress/").json()
        self.assertEqual([r["key"] for r in d["ladder"]],
                         ["acceptable", "alright", "thorough", "decent", "legendary", "supreme", "perfect"])


class CoachResultCardTests(TestCase):
    """The coach's own result carries the card, built after the second pass so its words are the ones shown."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("cardcoach", "cc@e.com", "pw12345678")
        self.client.force_authenticate(self.user)
        m = membership_for(self.user); m.tier = TIER_STATZ; m.save()
        w = wallet_for(self.user); w.money_cents = 100000; w.save()

    @patch("apps.economy.vocalcoach._key", return_value="test-key")
    @patch("apps.economy.gemini.requests.post", return_value=fake_gemini())
    def test_the_result_carries_the_number_its_badge_the_strengths_and_the_advice(self, _post, _k):
        resp = self.client.post("/api/singz/coach/", {"take": take(), "genre": "R&B",
                                                      "range": "tenor", "difficulty": "builder"},
                                format="multipart")
        self.assertEqual(resp.status_code, 200, resp.content)
        card = resp.data["card"]
        # Pitch 8, Tone 7, Breath 5, Range 6, Agility 7: strength-weighted to 7.3, which is Thorough (Decent is 7.5).
        self.assertEqual(card["overall"]["exact"], 7.3)
        self.assertEqual(card["overall"]["tier"]["key"], "thorough")
        self.assertEqual([s["key"] for s in card["strengths"]], ["pitch", "agility"])
        self.assertEqual([w["key"] for w in card["work"]], ["breath", "range"])
        self.assertEqual(card["work"][0]["door"]["key"], "breathz")
        self.assertEqual(card["praise"], GOOD["strengths"])
        self.assertEqual(card["fixes"], GOOD["fixes"])

    @patch("apps.economy.vocalcoach._key", return_value="test-key")
    @patch("apps.economy.gemini.requests.post", return_value=fake_gemini())
    def test_the_result_offers_the_writer_door_for_its_own_take_priced_before_anything_is_spent(self, _post, _k):
        resp = self.client.post("/api/singz/coach/", {"take": take(), "genre": "R&B",
                                                      "range": "tenor", "difficulty": "builder"},
                                format="multipart")
        self.assertEqual(resp.status_code, 200, resp.content)
        doors = resp.data["exports"]
        # "Post it" leads (free, same door the history row carries), then the writer.
        self.assertEqual([d["key"] for d in doors], ["post_take", "sentencez", "not_mine"])
        self.assertEqual(doors[0]["id"], resp.data["take_score_id"])
        self.assertIsNone(doors[0]["cost"])
        door = doors[1]
        self.assertEqual(door["carry"]["take_id"], resp.data["take_score_id"])
        self.assertEqual(door["cost"]["resource"], "promptz")            # on the door, before the press
        self.assertIn("Score the AI coach gave this take: 7.3/10", door["carry"]["facts"])

    @patch("apps.economy.vocalcoach._key", return_value="test-key")
    @patch("apps.economy.gemini.requests.post", return_value=fake_gemini())
    def test_a_reference_listen_offers_no_writer_door_because_the_take_is_not_the_members(self, _post, _k):
        resp = self.client.post("/api/singz/coach/", {"take": take(), "genre": "R&B", "range": "tenor",
                                                      "difficulty": "builder", "reference": "1"},
                                format="multipart")
        self.assertEqual(resp.status_code, 200, resp.content)
        # No writer door and no "Post it" of a take (there is no take of theirs) — only the read of somebody
        # else's track, which says what it is.
        self.assertEqual([d["key"] for d in resp.data.get("exports") or []], ["post_read"])
        self.assertIsNone(resp.data.get("take_score_id"))
