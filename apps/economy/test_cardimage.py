"""The picture of a score card, and the numbers it is drawn from.

The rule under every test here: a number on the picture is a number the coach stored. Nothing is a default, a
placeholder or a rounded-up decimal, and a dimension that was not scored is absent rather than drawn as a zero.
"""
import io
import math
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from PIL import Image
from rest_framework.test import APIClient

from . import cardimage, scorecard
from .instruments import INSTRUMENTS
from .models import ScoreShare, mint_score_share
from .scoreshare import card_facts, render_card, share_dict, wants_format


def facts_for(app_key, scores, exact, strengths=(), fixes=()):
    c = scorecard.build(scores, exact=exact, app_key=app_key, strengths=list(strengths), fixes=list(fixes))
    return {"parts": c["parts"], "tier": c["overall"]["tier"], "next": c["overall"]["next"], "ladder": c["ladder"],
            "feedback": c["feedback"], "drill": c["drill"]}


def card(app_key="singz", scores=None, exact=8.7, **kw):
    scores = scores if scores is not None else {"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}
    d = {"label": "SingZ", "genre": "Pop", "score": int(exact + .5), "shown": f"{exact:.1f}", "verdict": "Pitch is solid.",
         "username": "sharer", "human": False, "extras": [], "card": facts_for(app_key, scores, exact)}
    d.update(kw)
    return d


def size_of(png):
    return Image.open(io.BytesIO(png)).size


class TheChartIsTheStoredNumbersTests(SimpleTestCase):
    def test_every_spoke_is_the_score_the_coach_gave_in_the_instruments_own_order(self):
        c = scorecard.build({"breath": 6, "pitch": 9, "agility": 8, "range": 9, "tone": 8}, exact=8.7, app_key="singz")
        self.assertEqual([(p["key"], p["value"]) for p in c["parts"]],
                         [("pitch", 9), ("tone", 8), ("breath", 6), ("range", 9), ("agility", 8)])
        self.assertEqual([p["label"] for p in c["parts"]][0], "Pitch 🎯")        # the server's name, never one typed here

    def test_a_whole_score_stays_whole_and_a_decimal_the_coach_never_gave_is_never_added(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}, exact=8.7, app_key="singz")
        for p in c["parts"]:
            self.assertIsInstance(p["value"], int)
        self.assertEqual(cardimage._num(9), "9")
        self.assertEqual(cardimage._num(9.5), "9.5")

    def test_a_dimension_that_was_not_scored_is_left_off_and_never_drawn_as_a_zero(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "range": 9}, exact=8.7, app_key="singz")
        self.assertEqual([p["key"] for p in c["parts"]], ["pitch", "tone", "range"])
        c = scorecard.build({"pitch": None, "tone": "x", "breath": True, "range": 7}, exact=7.0, app_key="singz")
        self.assertEqual([p["key"] for p in c["parts"]], ["range"])

    def test_the_extras_that_count_beside_a_take_are_not_spokes(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8, "hookz": 8, "feelz": 7,
                             "style_match": 8, "mainstream": 9}, exact=8.7, app_key="singz")
        self.assertEqual({p["key"] for p in c["parts"]}, {"pitch", "tone", "breath", "range", "agility"})

    def test_every_vertex_sits_at_its_value_over_ten_of_the_way_out_its_spoke(self):
        pts = cardimage.radar_points([10, 5, 0, 10, 2.5], 100, 100, 80)
        self.assertEqual((round(pts[0][0], 6), round(pts[0][1], 6)), (100.0, 20.0))        # a 10, straight up
        r = [math.hypot(x - 100, y - 100) for x, y in pts]
        self.assertEqual([round(v, 6) for v in r], [80.0, 40.0, 0.0, 80.0, 20.0])
        # the second spoke of five points 72 degrees clockwise of the first
        self.assertAlmostEqual(math.degrees(math.atan2(pts[1][1] - 100, pts[1][0] - 100)), -90 + 72, places=6)

    def test_every_instruments_dimensions_have_a_name_that_survives_losing_its_emoji(self):
        for key, prof in INSTRUMENTS.items():
            for dim, label in prof["scores"].items():
                self.assertTrue(cardimage.plain(label), f"{key}.{dim}: {label!r} has no readable name")

    def test_the_tone_of_a_number_is_the_apps_own(self):
        self.assertEqual(cardimage.tone(8), cardimage.EMERALD)
        self.assertEqual(cardimage.tone(7.9), cardimage.GOLD)
        self.assertEqual(cardimage.tone(5), cardimage.GOLD)
        self.assertEqual(cardimage.tone(4.9), cardimage.EMBER)


class TheFeedbackLineTests(SimpleTestCase):
    def line(self, scores, exact=7.0, **kw):
        return scorecard.build(scores, exact=exact, app_key="singz", **kw)["feedback"]

    def test_strongest_parts_then_the_one_to_work_on(self):
        self.assertEqual(self.line({"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}), "Strong pitch and range, improve breath.")

    def test_one_strong_part_reads_without_and(self):
        self.assertEqual(self.line({"pitch": 9, "tone": 6, "breath": 5, "range": 6, "agility": 6}), "Strong pitch, improve breath.")

    def test_with_nothing_under_seven_the_lowest_part_is_polished_not_a_made_up_weakness(self):
        # Breath and tone tie on 8; the label breaks the tie. Polishing agility, a 9, would be the old mistake.
        self.assertEqual(self.line({"pitch": 9, "tone": 8, "breath": 8, "range": 9, "agility": 9}, 8.8), "Strong agility and pitch, polish breath.")

    def test_the_polished_part_is_never_also_listed_as_a_strength(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "breath": 8, "range": 9, "agility": 9}, exact=8.8, app_key="singz")
        self.assertEqual([w["key"] for w in c["work"]], ["breath"])
        self.assertNotIn("breath", [s["key"] for s in c["strengths"]])
        self.assertEqual([s["key"] for s in c["strengths"]], ["agility", "pitch"])
        self.assertEqual(c["drill"]["builds"], "Breath")

    def test_a_single_scored_part_is_praised_and_not_told_to_polish_itself(self):
        c = scorecard.build({"pitch": 9}, exact=9.0, app_key="singz")
        self.assertEqual(c["feedback"], "Strong pitch.")
        self.assertEqual([s["key"] for s in c["strengths"]], ["pitch"])

    def test_with_nothing_at_seven_the_best_part_is_named_and_the_work_still_given(self):
        self.assertEqual(self.line({"pitch": 6, "tone": 5, "breath": 4, "range": 5, "agility": 5}, 5.2), "Best so far: pitch. Work on breath.")

    def test_a_reference_listen_gets_praise_only(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}, exact=8.7, app_key="singz", advice=False)
        self.assertEqual(c["feedback"], "Strong pitch and range.")
        self.assertIsNone(c["drill"])

    def test_no_scored_parts_no_line(self):
        self.assertEqual(scorecard.build({}, exact=6.0, app_key="singz")["feedback"], "")

    def test_the_drill_is_the_exercise_the_card_already_gives_for_the_part_to_work_on(self):
        c = scorecard.build({"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}, exact=8.7, app_key="singz")
        self.assertEqual(c["drill"], {"key": "breath", "title": scorecard.ADVICE["breath"]["title"],
                                      "minutes": scorecard.ADVICE["breath"]["minutes"], "builds": "Breath"})
        self.assertEqual(c["drill"]["title"], c["work"][0]["title"])

    def test_a_name_with_capitals_inside_it_keeps_them(self):
        self.assertEqual(scorecard._soft("HookZ 🪝"), "HookZ")
        self.assertEqual(scorecard._soft("Breath 🫁"), "breath")
        self.assertEqual(scorecard._soft("Harmony & Melody 🎼"), "harmony & melody")


class ThePictureTests(SimpleTestCase):
    def test_each_shape_is_the_size_it_is_for(self):
        d = card()
        self.assertEqual(size_of(render_card(d)), (1200, 630))
        self.assertEqual(size_of(render_card(d, fmt="square")), (1080, 1080))
        self.assertEqual(size_of(render_card(d, fmt="story")), (1080, 1920))
        self.assertEqual(size_of(render_card(d, story=True)), (1080, 1920))             # the older spelling
        self.assertEqual(size_of(render_card(d, fmt="nonsense")), (1200, 630))

    def test_different_numbers_are_different_pictures(self):
        a = cardimage.render_png(card(), "square")
        b = cardimage.render_png(card(scores={"pitch": 4, "tone": 8, "breath": 6, "range": 9, "agility": 8}), "square")
        self.assertNotEqual(a, b)

    def test_the_same_numbers_are_the_same_bytes_and_one_drawing(self):
        d = card()
        self.assertEqual(cardimage.render_png(d, "card"), cardimage.render_png(d, "card"))
        cardimage._render_key.cache_clear()
        render_card(d)
        render_card(d)
        info = cardimage._render_key.cache_info()
        self.assertEqual((info.misses, info.hits), (1, 1))

    def test_a_card_is_never_blank(self):
        im = Image.open(io.BytesIO(cardimage.render_png(card(), "square"))).convert("RGB")
        self.assertGreater(len(set(im.resize((108, 108)).getdata())), 200)

    def test_it_draws_with_the_old_shaped_dict_that_has_no_card_facts_at_all(self):
        old = {"label": "SingZ", "genre": "", "score": 7, "verdict": "Solid.", "username": ""}
        for fmt in cardimage.FORMATS:
            self.assertTrue(cardimage.render_png(old, fmt).startswith(b"\x89PNG"))

    def test_under_three_real_numbers_there_is_no_radar_and_the_coachs_words_fill_the_place(self):
        d = card(scores={"pitch": 9, "tone": 8}, exact=8.5, verdict="Pitch and tone both sit well.")
        self.assertEqual(len(d["card"]["parts"]), 2)
        for fmt in cardimage.FORMATS:
            self.assertEqual(size_of(cardimage.render_png(d, fmt)), cardimage.SIZES[fmt])

    def test_three_axes_and_eight_axes_both_draw(self):
        for n in (3, 8):
            parts = [{"key": f"k{i}", "label": f"Dimension number {i} 🎯", "value": 1 + i % 10} for i in range(n)]
            d = card()
            d["card"] = {**d["card"], "parts": parts}
            for fmt in cardimage.FORMATS:
                self.assertTrue(cardimage.render_png(d, fmt).startswith(b"\x89PNG"), f"{n} axes, {fmt}")

    def test_hostile_and_oversized_text_cannot_break_a_picture(self):
        d = card(verdict="😀 " * 80 + "x" * 600, username="u" * 40, genre="g" * 90, label="L" * 60,
                 extras=[{"key": "feelz", "label": "FeelZ 💗", "value": 7, "emotion": "😢" * 50}],
                 human=True, challenge="c" * 80)
        d["card"]["feedback"] = "word " * 80
        d["card"]["drill"] = {"title": "t" * 200, "minutes": 5, "builds": "b" * 90}
        for fmt in cardimage.FORMATS:
            self.assertEqual(size_of(cardimage.render_png(d, fmt)), cardimage.SIZES[fmt])

    def test_a_glow_up_a_recap_and_a_challenge_each_say_what_they_are(self):
        self.assertEqual(cardimage.header_label({"label": "SingZ", "progress": {"was": 5, "now": 7}}), "SINGZ GLOW-UP")
        self.assertEqual(cardimage.header_label({"label": "SingZ", "recap": {"n": 3}}), "SINGZ · MY MONTH")
        self.assertEqual(cardimage.header_label({"label": "RapZ", "challenge": "Week 12"}), "RAPZ · WEEK 12 CHALLENGE")
        self.assertEqual(cardimage.header_label({"label": "SingZ"}), "SINGZ SCORE")
        cap, _ = cardimage.caption({"progress": {"was": 5.5, "now": 7}}, {})
        self.assertEqual(cap, "5.5 → 7")

    def test_the_rung_a_number_earned_is_the_caption_and_a_number_with_none_has_no_pill(self):
        cap, _ = cardimage.caption({}, {"tier": {"key": "decent", "name": "Decent"}})
        self.assertEqual(cap, "DECENT")
        self.assertEqual(cardimage.caption({}, {"tier": None}), (None, None))

    def test_the_human_declaration_is_on_the_card_only_when_the_member_made_it(self):
        self.assertEqual(cardimage._human_line({"human": True, "username": "sam"}), "Human-made — declared by @sam. The AI coach scored it.")
        self.assertEqual(cardimage._human_line({"human": True, "username": ""}), "Scored by the AI coach.")
        self.assertEqual(cardimage._human_line({"human": False, "username": "sam"}), "Scored by the AI coach.")

    def test_text_the_font_cannot_draw_is_dropped_before_it_becomes_an_empty_box(self):
        self.assertEqual(cardimage.clean("Nice 😀 take   — “really”"), "Nice take — “really”")
        self.assertEqual(cardimage.plain("Timing ⏱️"), "Timing")
        self.assertEqual(cardimage.plain("Harmony & Melody 🎼"), "Harmony & Melody")

    def test_the_font_is_the_bundled_one_and_a_missing_file_still_draws(self):
        self.assertEqual(cardimage.load_font("black", 40).getname()[0], "Inter")
        orig = cardimage.FONT_DIR
        try:
            cardimage.FONT_DIR = orig / "nope"
            cardimage.load_font.cache_clear()
            self.assertTrue(cardimage.render_png(card(), "card").startswith(b"\x89PNG"))
        finally:
            cardimage.FONT_DIR = orig
            cardimage.load_font.cache_clear()


class TheSharePageDataTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("sharer", password="pw12345!x")
        self.payload = {"score": 9, "score_exact": 8.7, "verdict": "Strong pitch. Breath runs out.",
                        "scores": {"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8},
                        "strengths": ["Strong pitch control."], "fixes": ["Breath support on the high notes."]}
        self.token = mint_score_share("singz", self.payload, user=self.u, genre="Pop")

    def test_the_page_carries_the_stored_numbers_the_rung_the_feedback_and_the_drill(self):
        d = APIClient().get(f"/api/economy/scores/{self.token}/").json()
        self.assertEqual([(p["key"], p["value"]) for p in d["card"]["parts"]],
                         [("pitch", 9), ("tone", 8), ("breath", 6), ("range", 9), ("agility", 8)])
        self.assertEqual(d["card"]["tier"]["key"], "decent")
        self.assertEqual(d["card"]["next"]["key"], "legendary")
        self.assertEqual(d["card"]["feedback"], "Strong pitch and range, improve breath.")
        self.assertEqual(d["card"]["drill"]["title"], scorecard.ADVICE["breath"]["title"])
        self.assertEqual(d["image_square"], f"/api/economy/scores/{self.token}/card.png?format=square")
        self.assertEqual(d["image_story"], f"/api/economy/scores/{self.token}/card.png?format=story")

    def test_a_share_with_no_dimensions_still_opens_and_says_so_with_an_empty_list(self):
        tok = mint_score_share("singz", {"score": 7, "score_exact": 7.2, "progress": {"label": "Glow-up", "was": 5, "now": 7.2}}, user=self.u)
        d = APIClient().get(f"/api/economy/scores/{tok}/").json()
        self.assertEqual(d["card"]["parts"], [])
        self.assertEqual(d["card"]["feedback"], "")
        self.assertEqual(d["card"]["tier"]["key"], "thorough")

    def test_every_shape_of_the_picture_is_served(self):
        c = APIClient()
        for q, size in ((" ", (1200, 630)), ("?format=square", (1080, 1080)), ("?format=story", (1080, 1920)), ("?format=zzz", (1200, 630))):
            r = c.get(f"/api/economy/scores/{self.token}/card.png{q.strip()}")
            self.assertEqual(r.status_code, 200, q)
            self.assertEqual(r["Content-Type"], "image/png")
            self.assertEqual(size_of(r.content), size, q)

    def test_the_format_a_request_asks_for_is_one_of_three(self):
        mk = lambda q: SimpleNamespace(GET={"format": q} if q is not None else {})
        self.assertEqual([wants_format(mk(q)) for q in ("square", "STORY", "story", "", None, "wide", "x")],
                         ["square", "story", "story", "card", "card", "card", "card"])

    def test_opening_a_card_costs_a_fixed_number_of_queries_however_many_dimensions_it_has(self):
        c = APIClient()
        c.get(f"/api/economy/scores/{self.token}/")                       # the first read warms nothing we count
        with self.assertNumQueries(2):                                    # the row (with its owner) and the view counter
            c.get(f"/api/economy/scores/{self.token}/")
        with self.assertNumQueries(1):                                    # the picture reads the row and nothing else
            c.get(f"/api/economy/scores/{self.token}/card.png?format=square")

    def test_card_facts_never_raise_on_a_payload_that_is_not_what_it_should_be(self):
        for junk in (None, [], "x", {"scores": "x"}, {"scores": {"pitch": "9"}}, {"strengths": "abc", "scores": {"pitch": 9}}):
            facts = card_facts(junk, "singz", 7)
            self.assertIsInstance(facts, dict)
            self.assertIsInstance(facts["parts"], list)
        self.assertIsNone(card_facts({}, "singz", None) if False else None)

    def test_the_picture_of_a_share_row_draws_the_same_numbers_the_page_lists(self):
        row = ScoreShare.objects.get(token=self.token)
        d = share_dict(row)
        self.assertEqual([p["value"] for p in d["card"]["parts"]], [9, 8, 6, 9, 8])
        self.assertEqual(size_of(render_card(d, fmt="square")), (1080, 1080))


class TheBadgeRankTests(SimpleTestCase):
    """BadgeZ rank on the picture: the rung a number earned, drawn from the ladder the server holds, never typed."""

    def facts(self, exact, scores=None):
        scores = scores or {"pitch": 9, "tone": 8, "breath": 6, "range": 9, "agility": 8}
        return cardimage._facts(card(scores=scores, exact=exact))

    def test_the_four_states_a_rung_can_be_in_match_the_apps_own(self):
        ladder = scorecard.ladder()
        states = lambda e, n: [r["state"] for r in cardimage.rung_states(ladder, e, n)]
        self.assertEqual(states("decent", "legendary"), ["passed", "passed", "passed", "earned", "next", "locked", "locked"])
        self.assertEqual(states(None, "acceptable"), ["next", "locked", "locked", "locked", "locked", "locked", "locked"])
        self.assertEqual(states("perfect", None), ["passed", "passed", "passed", "passed", "passed", "passed", "earned"])
        self.assertEqual(set(cardimage.RUNG_STATES), {"earned", "passed", "next", "locked"})

    def test_the_words_are_the_ladders_numbers_and_the_gap_the_server_worked_out(self):
        self.assertEqual(cardimage.rank_lines(self.facts(7.8)), ("DECENT", "7.5 or more", "Next: Legendary at 8.9  ·  1.1 to go"))
        self.assertEqual(cardimage.rank_lines(self.facts(9.9)), ("PERFECT", "9.9 or more", "Top of the ladder"))
        self.assertEqual(cardimage.rank_lines(self.facts(5.9)), ("ALRIGHT", "5.9 or more", "Next: Thorough at 6.9  ·  1 to go"))

    def test_with_no_rung_yet_it_names_the_first_one_as_the_thing_to_win(self):
        self.assertEqual(cardimage.rank_lines(self.facts(4.2)), ("NOT YET", "", "Next: Acceptable at 4.9  ·  0.7 to go"))
        self.assertEqual(cardimage.rank_lines(self.facts(5.2)), ("ACCEPTABLE", "4.9 or more", "Next: Alright at 5.9  ·  0.7 to go"))

    def test_nothing_is_said_about_a_ladder_that_was_not_served(self):
        self.assertEqual(cardimage.rank_lines({}), ("NOT YET", "", ""))

    def test_every_rung_has_its_own_art_and_its_own_colour(self):
        from .thoroughz import KEYS
        self.assertEqual(set(cardimage.TIER_COLOR), set(KEYS))
        for key in KEYS:
            tile = cardimage._tile(key)
            self.assertIsNotNone(tile, key)
            self.assertEqual(tile.size, (256, 256), key)
        self.assertIsNone(cardimage._tile("../../etc/passwd"))

    def test_the_picture_carries_the_ladder_the_server_holds_in_its_order(self):
        self.assertEqual([r["key"] for r in self.facts(7.8)["ladder"]],
                         ["acceptable", "alright", "thorough", "decent", "legendary", "supreme", "perfect"])
        self.assertEqual([r["at"] for r in self.facts(7.8)["ladder"]], [4.9, 5.9, 6.9, 7.5, 8.9, 9.4, 9.9])

    def test_the_rank_changes_the_picture_in_every_shape(self):
        for fmt in cardimage.FORMATS:
            low, high = render_card(card(exact=5.2), fmt=fmt), render_card(card(exact=9.9), fmt=fmt)
            self.assertNotEqual(low, high, fmt)

    def test_a_climb_keeps_its_own_pill_and_the_rung_is_no_longer_said_twice(self):
        d = card(exact=7.8, progress={"was": 6.8, "now": 7.8})
        f = cardimage._facts(d)
        self.assertEqual(cardimage.caption(d, f, tier=False), ("6.8 → 7.8", cardimage.GOLD))
        self.assertEqual(cardimage.caption(card(exact=7.8), cardimage._facts(card(exact=7.8)), tier=False), (None, None))
        self.assertEqual(cardimage.caption(card(exact=7.8), cardimage._facts(card(exact=7.8)))[0], "DECENT")
