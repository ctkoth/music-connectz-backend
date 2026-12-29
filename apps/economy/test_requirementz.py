"""RequirementZ — what a poster asks of whoever joins: gender, PersonalitieZ letters and a skill type.

`gates.py` already enforced six ranges at every door. These pin the three CHOICES added beside them, and the one rule
that keeps them safe: no value is out, and a field a member hides from members is never read to let them in.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import gates
from apps.economy.gates import (
    CHOICE_KEYS,
    GENDERS,
    clean_gates,
    clean_genders,
    clean_mixes,
    clean_selectors,
    describe,
    failing_gate,
    gender_key,
    holdings,
    member_metrics,
    mix_text,
    refusal,
)
from apps.economy.models import Post, profile_for
from apps.economy.requirementz import stand

User = get_user_model()
PW = "hunter2hunter2"
URL = "/api/economy/requirementz/"


def member(name, *, gender="", personality="", personas=None, visibility=None):
    user = User.objects.create_user(name, f"{name}@e.com", PW)
    p = profile_for(user)
    p.gender = gender
    if personas is not None:
        p.personas = personas
    if visibility is not None:
        p.visibility = visibility
    p.save()
    # Through the queryset, not an assignment: test_personalityz holds the column to two writers and greps for the latter.
    type(p).objects.filter(pk=p.pk).update(personality=personality)
    return user


def metrics_of(user):
    return member_metrics(profile_for(user))


def rapper_producer():
    return [{"key": "indieartist", "name": "Independent Artist", "skills": [{"name": "boom_bap"}, {"name": "Trap 🏚️"}]},
            {"key": "producer", "name": "Beat Producer", "skills": [{"name": "Beat Making 🎚️"}]}]


class GenderTests(TestCase):
    def test_every_way_a_gender_was_ever_written_reads_as_one_key(self):
        for stored, key in (("man", "man"), ("Male", "man"), ("M", "man"), ("woman", "woman"), ("Female", "woman"),
                            ("Non-Binary", "nonbinary"), ("non binary", "nonbinary"), ("nonbinary", "nonbinary"),
                            ("NB", "nonbinary")):
            self.assertEqual(gender_key(stored), key, stored)

    def test_a_word_of_their_own_is_no_value_and_never_a_guess(self):
        for stored in ("", None, "prefer not to say", "agender", "x"):
            self.assertIsNone(gender_key(stored), stored)

    def test_a_requirement_keeps_only_real_genders_in_the_lists_own_order(self):
        self.assertEqual(clean_genders(["Female", "man", "x", "Male"]), ["man", "woman"])
        self.assertEqual(clean_genders("nonbinary, Woman"), ["woman", "nonbinary"])
        self.assertEqual(clean_genders([]), [])
        self.assertEqual(clean_genders(None), [])
        self.assertEqual(clean_genders(["agender"]), [])

    def test_the_labels_are_served_from_one_list(self):
        self.assertEqual([k for k, _ in GENDERS], ["man", "woman", "nonbinary"])


class PersonalityMixTests(TestCase):
    def test_one_letter_is_all_of_that_side(self):
        self.assertEqual(clean_mixes(["E"]), [{"ie": "E"}])
        self.assertEqual(clean_mixes(["p"]), [{"jp": "P"}])

    def test_letters_on_different_axes_make_one_mix_whatever_order_they_come_in(self):
        self.assertEqual(clean_mixes(["EJ"]), [{"ie": "E", "jp": "J"}])
        self.assertEqual(clean_mixes(["JE"]), [{"ie": "E", "jp": "J"}])
        self.assertEqual(clean_mixes([{"jp": "J", "ie": "E"}]), [{"ie": "E", "jp": "J"}])
        self.assertEqual(clean_mixes([["i", "p"]]), [{"ie": "I", "jp": "P"}])

    def test_a_whole_type_is_a_mix_of_four(self):
        self.assertEqual(clean_mixes(["INFP"]), [{"ie": "I", "ns": "N", "tf": "F", "jp": "P"}])

    def test_several_mixes_are_alternatives_and_repeats_fold(self):
        self.assertEqual(clean_mixes(["EJ", "IP", "je"]), [{"ie": "E", "jp": "J"}, {"ie": "I", "jp": "P"}])
        self.assertEqual(clean_mixes("EJ, IP"), [{"ie": "E", "jp": "J"}, {"ie": "I", "jp": "P"}])

    def test_both_letters_of_one_axis_constrain_nothing_on_it(self):
        self.assertEqual(clean_mixes(["EI"]), [])
        self.assertEqual(clean_mixes(["EIJ"]), [{"jp": "J"}])

    def test_a_blank_mix_never_widens_another_into_everyone(self):
        # "E and J" plus a blank second mix must still be "E and J", never "anybody".
        self.assertEqual(clean_mixes(["EJ", "", {}, [], "EI"]), [{"ie": "E", "jp": "J"}])
        self.assertEqual(clean_mixes(["", {}]), [])

    def test_junk_is_dropped_not_refused_and_the_count_is_bounded(self):
        self.assertEqual(clean_mixes(None), [])
        self.assertEqual(clean_mixes(42), [])
        self.assertEqual(clean_mixes(["zzz", "!!"]), [])
        many = [{"ie": "E", "ns": n, "tf": t, "jp": j} for n in "NS" for t in "TF" for j in "JP"] + ["E", "I", "N"]
        self.assertLessEqual(len(clean_mixes(many)), gates.MAX_MIXES)

    def test_a_mix_reads_the_way_the_poster_said_it(self):
        self.assertEqual(mix_text({"ie": "E"}), "E")
        self.assertEqual(mix_text({"ie": "E", "jp": "J"}), "E and J")
        self.assertEqual(mix_text({"ie": "I", "ns": "N", "tf": "F", "jp": "P"}), "INFP")


class SkillTypeCleaningTests(TestCase):
    def test_a_persona_a_group_and_a_skill_are_each_kept(self):
        got = clean_selectors([
            {"persona": "producer", "label": "🎚️ Beat Producer"},
            {"group": "Rapping", "keys": ["boom_bap", "trap", "boom_bap"]},
            {"skill": "violin", "label": "Violin 🎻"},
        ])
        self.assertEqual(got, [{"persona": "producer", "label": "🎚️ Beat Producer"},
                               {"group": "Rapping", "keys": ["boom_bap", "trap"]},
                               {"skill": "violin", "label": "Violin 🎻"}])

    def test_a_choice_that_names_nothing_is_dropped(self):
        self.assertEqual(clean_selectors([{}, {"skill": ""}, {"persona": ""}, {"group": "Empty", "keys": []},
                                          {"group": "", "keys": ["a"]}, "junk", None, 5]), [])
        self.assertEqual(clean_selectors(None), [])
        self.assertEqual(clean_selectors("producer"), [])

    def test_repeats_fold_and_the_row_is_bounded(self):
        self.assertEqual(len(clean_selectors([{"skill": "drill"}, {"skill": "drill", "label": "again"}])), 1)
        many = [{"skill": f"s{i}"} for i in range(50)]
        self.assertEqual(len(clean_selectors(many)), gates.MAX_SELECTORS)
        wide = clean_selectors([{"group": "Everything", "keys": [f"k{i}" for i in range(500)]}])
        self.assertEqual(len(wide[0]["keys"]), gates.MAX_GROUP_KEYS)

    def test_the_posters_label_is_one_short_clean_line(self):
        got = clean_selectors([{"skill": "x", "label": "  Boom\n   Bap   " + "y" * 200}])
        self.assertNotIn("\n", got[0]["label"])
        self.assertLessEqual(len(got[0]["label"]), 60)


class CleanGatesTests(TestCase):
    def test_the_three_choices_ride_beside_the_ranges(self):
        raw = {"rating": [7, None], "rank": "decent", "gender": ["woman"], "personality": ["EJ"],
               "skills": [{"skill": "boom_bap"}]}
        out = clean_gates(raw)
        self.assertEqual(set(out), {"rating", "rank", "gender", "personality", "skills"})
        self.assertEqual(out["gender"], ["woman"])
        self.assertEqual(out["personality"], [{"ie": "E", "jp": "J"}])

    def test_an_empty_choice_is_no_requirement_at_all(self):
        self.assertEqual(clean_gates({"gender": [], "personality": [""], "skills": []}), {})
        self.assertEqual(clean_gates({"gender": ["agender"]}), {})

    def test_cleaning_twice_changes_nothing(self):
        once = clean_gates({"gender": ["Female"], "personality": "EJ, IP",
                            "skills": [{"group": "Rapping", "keys": ["trap"]}, {"persona": "producer"}]})
        self.assertEqual(clean_gates(once), once)

    def test_the_numeric_key_list_is_unchanged(self):
        # test_gates round-trips GATE_KEYS and expects exactly those back: the choices must not leak into it.
        self.assertEqual(set(gates.GATE_KEYS) & set(CHOICE_KEYS), set())


class EvaluationTests(TestCase):
    """failing_gate on plain metrics, the way test_gates drives the ranges."""

    def test_gender_is_met_by_any_one_picked_and_a_missing_one_is_out(self):
        g = {"gender": ["woman", "nonbinary"]}
        self.assertIsNone(failing_gate({"gender": "woman"}, g))
        self.assertIsNone(failing_gate({"gender": "nonbinary"}, g))
        self.assertEqual(failing_gate({"gender": "man"}, g), "gender")
        self.assertEqual(failing_gate({"gender": None}, g), "gender")
        self.assertEqual(failing_gate({}, g), "gender")

    def test_picking_all_three_genders_still_needs_one_to_be_said(self):
        g = {"gender": ["man", "woman", "nonbinary"]}
        self.assertEqual(failing_gate({"gender": None}, g), "gender")
        self.assertIsNone(failing_gate({"gender": "man"}, g))

    def test_a_personality_mix_needs_every_letter_in_it_and_any_one_mix(self):
        g = {"personality": [{"ie": "E", "jp": "J"}, {"ie": "I", "jp": "P"}]}
        self.assertIsNone(failing_gate({"personality": "ENFJ"}, g))       # E and J
        self.assertIsNone(failing_gate({"personality": "INFP"}, g))       # I and P
        self.assertEqual(failing_gate({"personality": "ENFP"}, g), "personality")   # E but P: neither mix
        self.assertEqual(failing_gate({"personality": "INFJ"}, g), "personality")

    def test_one_letter_is_all_of_that_side(self):
        g = {"personality": [{"ie": "E"}]}
        self.assertIsNone(failing_gate({"personality": "ENFJ"}, g))
        self.assertIsNone(failing_gate({"personality": "E---"}, g))
        self.assertEqual(failing_gate({"personality": "INFJ"}, g), "personality")

    def test_an_axis_nobody_answered_cannot_meet_a_mix_that_asks_about_it(self):
        g = {"personality": [{"ie": "E", "jp": "J"}]}
        self.assertEqual(failing_gate({"personality": "E---"}, g), "personality")     # J never said
        self.assertEqual(failing_gate({"personality": ""}, g), "personality")
        self.assertEqual(failing_gate({"personality": None}, g), "personality")

    def test_a_skill_type_is_met_by_a_persona_a_group_or_a_skill(self):
        held = {"personas": {"indieartist"}, "skills": {"trap", "beat_making"}}
        persona = {"skills": [{"persona": "indieartist", "label": "🎤 Independent Artist"}]}
        group = {"skills": [{"group": "Rapping", "keys": ["boom_bap", "trap"]}]}
        skill = {"skills": [{"skill": "beat_making"}]}
        for g in (persona, group, skill):
            self.assertIsNone(failing_gate({"skills": held}, g), g)
        self.assertEqual(failing_gate({"skills": {"personas": set(), "skills": set()}}, group), "skills")
        self.assertEqual(failing_gate({"skills": None}, group), "skills")

    def test_a_skill_type_is_met_by_any_one_of_several(self):
        g = {"skills": [{"skill": "violin"}, {"group": "Rapping", "keys": ["trap"]}]}
        self.assertIsNone(failing_gate({"skills": {"personas": set(), "skills": {"trap"}}}, g))
        self.assertIsNone(failing_gate({"skills": {"personas": set(), "skills": {"violin"}}}, g))
        self.assertEqual(failing_gate({"skills": {"personas": set(), "skills": {"cello"}}}, g), "skills")

    def test_a_specific_skill_is_not_met_by_a_neighbour_in_its_group(self):
        # "Violin" asks for the violin. Holding "Cello" in the same group of strings is the group's requirement, not its.
        held = {"personas": set(), "skills": {"cello"}}
        self.assertEqual(failing_gate({"skills": held}, {"skills": [{"skill": "violin"}]}), "skills")
        self.assertIsNone(failing_gate({"skills": held}, {"skills": [{"group": "Strings", "keys": ["violin", "cello"]}]}))

    def test_the_choices_and_the_ranges_all_have_to_hold_together(self):
        g = {"rating": [7.0, None], "gender": ["woman"]}
        self.assertIsNone(failing_gate({"rating": 8, "gender": "woman"}, g))
        self.assertEqual(failing_gate({"rating": 8, "gender": "man"}, g), "gender")
        self.assertEqual(failing_gate({"rating": 3, "gender": "woman"}, g), "rating")


class DescribeTests(TestCase):
    G = {"gender": ["woman", "nonbinary"], "personality": [{"ie": "E", "jp": "J"}, {"ie": "I", "jp": "P"}],
         "skills": [{"persona": "producer", "label": "🎚️ Beat Producer"}, {"group": "Rapping", "keys": ["trap"]},
                    {"skill": "violin", "label": "Violin 🎻"}]}

    def test_each_choice_reads_as_the_poster_asked_for_it(self):
        self.assertEqual(describe("gender", self.G), "gender: woman or non-binary")
        self.assertEqual(describe("personality", self.G), "PersonalitieZ: E and J, or I and P")
        self.assertEqual(describe("skills", self.G),
                         "skill type: 🎚️ Beat Producer (any skill) or Rapping (any skill in it) or Violin 🎻")

    def test_a_refusal_names_the_requirement_and_what_it_asked(self):
        r = refusal("gender", self.G)
        self.assertEqual(r["detail"], "You're outside this one's RequirementZ — gender: woman or non-binary.")
        self.assertEqual(r["gate"], "gender")
        self.assertIn("RequirementZ", refusal("rating", {"rating": [7.0, None]})["detail"])

    def test_the_ranges_still_read_as_they_did(self):
        self.assertEqual(describe("rating", {"rating": [4.0, 8.0]}), "overall rating 4–8")
        self.assertEqual(describe("rank", {"rank": [7.5, None]}), "RankZ Decent 🥈 or higher")


class RealMembersTests(TestCase):
    """The same rules against profiles in the database: what a member declared, and what they hide."""

    def test_gender_is_read_however_it_was_stored(self):
        for stored in ("Male", "man"):
            u = member(f"m_{stored}", gender=stored)
            self.assertEqual(metrics_of(u).get("gender"), "man", stored)

    def test_personality_is_the_stored_code(self):
        u = member("ennie", personality="ENFJ")
        self.assertIsNone(failing_gate(metrics_of(u), {"personality": [{"ie": "E", "jp": "J"}]}))

    def test_a_skill_stored_under_its_label_or_its_key_is_the_same_skill(self):
        u = member("fretty", personas=rapper_producer())
        g = {"skills": [{"skill": "trap", "label": "Trap 🏚️"}]}
        self.assertIsNone(failing_gate(metrics_of(u), g))                   # stored "Trap 🏚️", asked "trap"
        g2 = {"skills": [{"skill": "Boom Bap 🥁"}]}
        self.assertIsNone(failing_gate(metrics_of(u), g2))                  # stored "boom_bap", asked by its label

    def test_a_persona_is_met_by_its_key_or_its_name(self):
        u = member("indie", personas=[{"key": "indieartist", "name": "Independent Artist", "skills": []}])
        for sel in ({"persona": "indieartist"}, {"persona": "independentartist", "label": "x"},
                    {"persona": "other", "label": "🎤 Independent Artist"}):
            self.assertIsNone(failing_gate(metrics_of(u), {"skills": [sel]}), sel)
        self.assertEqual(failing_gate(metrics_of(u), {"skills": [{"persona": "producer"}]}), "skills")

    def test_a_member_with_nothing_declared_meets_nothing(self):
        u = member("blank")
        for g in ({"gender": ["man", "woman", "nonbinary"]}, {"personality": [{"ie": "E"}]},
                  {"skills": [{"persona": "producer"}]}):
            self.assertIsNotNone(failing_gate(metrics_of(u), g), g)

    def test_a_hidden_field_meets_no_value_so_stepping_the_requirement_reveals_nothing(self):
        # The point of the rule. If a hidden gender were read to let somebody in, "woman" admitting her and "man"
        # refusing her would tell a poster what she chose to keep private. Hidden is out for EVERY value.
        for hidden in ({"gender": "private"}, {"gender": ["friends"]}):
            u = member(f"quiet{len(str(hidden))}", gender="woman", visibility=hidden)
            results = {k: failing_gate(metrics_of(u), {"gender": [k]}) for k, _ in GENDERS}
            self.assertEqual(set(results.values()), {"gender"}, hidden)

    def test_a_hidden_personality_and_hidden_personas_are_no_value_either(self):
        u = member("shy", personality="ENFJ", personas=rapper_producer(),
                   visibility={"personality": "private", "personas": "private"})
        self.assertEqual(failing_gate(metrics_of(u), {"personality": [{"ie": "E"}]}), "personality")
        self.assertEqual(failing_gate(metrics_of(u), {"skills": [{"persona": "producer"}]}), "skills")

    def test_shown_to_members_or_to_the_public_is_enough(self):
        for level in ("member", "public"):
            u = member(f"open_{level}", gender="female", visibility={"gender": level})
            self.assertIsNone(failing_gate(metrics_of(u), {"gender": ["woman"]}), level)

    def test_the_default_for_gender_personality_and_personas_is_shown_to_members(self):
        u = member("default", gender="woman", personality="ENFJ", personas=rapper_producer())
        g = {"gender": ["woman"], "personality": [{"ie": "E"}], "skills": [{"persona": "producer"}]}
        self.assertIsNone(failing_gate(metrics_of(u), g))

    def test_holdings_are_tokens_so_a_label_and_a_key_compare_equal(self):
        u = member("tokens", personas=rapper_producer())
        held = holdings(profile_for(u))
        self.assertTrue({"boom_bap", "trap", "beat_making"} <= held["skills"])
        self.assertTrue({"indieartist", "independentartist", "producer", "beatproducer"} <= held["personas"])


class StandingTests(TestCase):
    def test_a_member_is_told_what_hiding_costs_before_they_do_it(self):
        u = member("told", gender="woman", personality="EN--", personas=rapper_producer(),
                   visibility={"gender": "private"})
        s = stand(profile_for(u))
        self.assertEqual(s["gender"]["state"], "hidden")
        self.assertIn("skips you", s["gender"]["line"])
        self.assertEqual(s["personality"]["state"], "shown")
        self.assertIn("2 of 4", s["personality"]["line"])
        self.assertEqual(s["skills"]["state"], "shown")

    def test_nothing_set_says_so_and_says_what_follows(self):
        s = stand(profile_for(member("nothing")))
        for k in ("gender", "personality", "skills"):
            self.assertEqual(s[k]["state"], "empty", k)
            self.assertIn("skips you", s[k]["line"], k)


class EndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = member("lister", gender="woman")
        self.client.force_authenticate(self.user)

    def test_the_lists_a_poster_picks_from_are_served_not_retyped(self):
        d = self.client.get(URL).json()
        self.assertEqual(d["name"], "RequirementZ")
        self.assertEqual([o["key"] for o in d["genders"]["options"]], ["man", "woman", "nonbinary"])
        self.assertEqual(d["personality"]["max_mixes"], gates.MAX_MIXES)
        self.assertEqual(d["skills"]["max"], gates.MAX_SELECTORS)
        for k in ("gender", "personality", "skills"):
            self.assertIn("line", d["mine"][k])

    def test_it_is_for_members(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)


class EnforcedAtTheDoorTests(TestCase):
    """The poster's requirement is enforced where somebody tries to join, with the sentence they can act on."""

    def setUp(self):
        self.poster = member("poster")
        self.client = APIClient()

    def _restricted(self, gates_):
        return Post.objects.create(author=self.poster, title="Casting", visibility="restricted",
                                   gates=clean_gates(gates_))

    def test_a_gender_requirement_admits_who_it_asks_for_and_refuses_the_rest(self):
        post = self._restricted({"gender": ["woman"]})
        woman, man = member("wendy", gender="Female"), member("manny", gender="Male")
        self.client.force_login(woman)
        self.assertEqual(self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json").status_code, 200)
        self.client.force_login(man)
        r = self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["gate"], "gender")
        self.assertIn("RequirementZ", r.json()["detail"])

    def test_a_skill_type_requirement_meets_the_persona_the_member_declared(self):
        post = self._restricted({"skills": [{"persona": "producer", "label": "Beat Producer"}]})
        producer = member("pro", personas=rapper_producer())
        plain = member("plain", personas=[{"key": "actor", "name": "Actor", "skills": []}])
        self.client.force_login(producer)
        self.assertEqual(self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json").status_code, 200)
        self.client.force_login(plain)
        r = self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["gate"]), (403, "skills"))

    def test_a_personality_mix_requirement_is_enforced(self):
        post = self._restricted({"personality": ["EJ", "IP"]})
        ok, no = member("okay", personality="INFP"), member("nope", personality="ENFP")
        self.client.force_login(ok)
        self.assertEqual(self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json").status_code, 200)
        self.client.force_login(no)
        self.assertEqual(self.client.post(f"/api/economy/postz/{post.id}/join/", {}, format="json").json()["gate"],
                         "personality")

    def test_a_deal_names_the_member_who_is_outside_its_requirements(self):
        starter = member("starter", gender="woman")
        outsider = member("outsider", gender="man")
        self.client.force_login(starter)
        r = self.client.post("/api/economy/collab/", {
            "title": "Duet", "currency": "money", "gates": {"gender": ["woman"]},
            "participants": [{"username": "starter", "worth_cents": 0}, {"username": "outsider", "worth_cents": 0}],
        }, format="json")
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(r.json()["gate"], "gender")
        self.assertIn("@outsider is outside this deal's RequirementZ", r.json()["detail"])


class GenderIsDeclarableTests(TestCase):
    """A gender requirement means nothing unless a member can say one, through the writer the profile screen uses."""

    def test_the_profile_save_stores_a_chip_and_cuts_anything_longer_than_the_column(self):
        from apps.economy.social import clean_profile_field
        self.assertEqual(clean_profile_field("gender", " woman "), "woman")
        self.assertLessEqual(len(clean_profile_field("gender", "x" * 120)), 24)
        self.assertEqual(clean_profile_field("gender", ""), "")

    def test_a_member_who_says_one_through_the_profile_endpoint_can_meet_a_requirement(self):
        u = member("sayer")
        c = APIClient()
        c.force_authenticate(u)
        self.assertEqual(c.post("/api/economy/profile/", {"gender": "nonbinary"}, format="json").status_code, 200)
        self.assertIsNone(failing_gate(metrics_of(u), {"gender": ["nonbinary"]}))
        self.assertEqual(failing_gate(metrics_of(u), {"gender": ["man"]}), "gender")


class RankMinimumTests(TestCase):
    """A RankZ minimum is each rung as a floor, read from the rung a member WEARS."""

    def wear(self, user, key, visible=True):
        from apps.economy.models import Badge
        Badge.objects.create(user=user, key=key, visible=visible)

    def test_a_minimum_is_cleaned_to_a_floor_and_never_a_maximum(self):
        self.assertEqual(clean_gates({"rank": "decent"}), {"rank": [7.5, None]})
        self.assertEqual(clean_gates({"rank": [7.5, 9]}), {"rank": [7.5, None]})
        self.assertEqual(clean_gates({"rank": [4.9, None]}), {"rank": [4.9, None]})
        self.assertEqual(clean_gates({"rank": "mythic"}), {})
        self.assertEqual(clean_gates({"rank": True}), {})

    def test_it_reads_by_rung_name_not_number(self):
        self.assertEqual(describe("rank", {"rank": [7.5, None]}), "RankZ Decent 🥈 or higher")
        self.assertEqual(describe("rank", {"rank": [4.9, None]}), "RankZ Acceptable 👍 or higher")

    def test_a_higher_rung_meets_a_lower_minimum_and_not_the_other_way(self):
        legend, acceptable = member("legend"), member("accept")
        self.wear(legend, "legendary")
        self.wear(acceptable, "acceptable")
        g = {"rank": [7.5, None]}
        self.assertIsNone(failing_gate(metrics_of(legend), g))
        self.assertEqual(failing_gate(metrics_of(acceptable), g), "rank")
        self.assertIsNone(failing_gate(metrics_of(acceptable), {"rank": [4.9, None]}))

    def test_a_hidden_or_missing_rung_meets_no_minimum_so_the_floor_cannot_be_stepped_to_read_it(self):
        hidden, none = member("hider"), member("norung")
        self.wear(hidden, "perfect", visible=False)
        for u in (hidden, none):
            for floor in (4.9, 7.5, 9.9):
                self.assertEqual(failing_gate(metrics_of(u), {"rank": [floor, None]}), "rank", (u.username, floor))

    def test_the_member_search_takes_a_rank_minimum_and_costs_no_query_per_member(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        searcher = member("searcher")
        for i in range(3):
            self.wear(member(f"wearer{i}"), "decent")
        self.wear(member("lowly"), "acceptable")
        member("bare")
        c = APIClient()
        c.force_authenticate(searcher)
        names = {m["username"] for m in c.get("/api/economy/members/?rank_min=7.5").json()["members"]}
        self.assertEqual(names, {"wearer0", "wearer1", "wearer2"})
        with CaptureQueriesContext(connection) as few:
            c.get("/api/economy/members/?rank_min=7.5")
        for i in range(3, 9):
            self.wear(member(f"wearer{i}"), "decent")
        with CaptureQueriesContext(connection) as many:
            c.get("/api/economy/members/?rank_min=7.5")
        self.assertLessEqual(len(many), len(few) + 3)

    def test_the_ladder_is_served_with_the_rule_and_where_the_caller_stands(self):
        u = member("stander")
        self.wear(u, "alright")
        c = APIClient()
        c.force_authenticate(u)
        r = c.get("/api/economy/classz/").json()["ranks"]
        self.assertEqual([x["key"] for x in r["ladder"]][:2], ["acceptable", "alright"])
        self.assertIn("hides theirs", r["rule"])
        self.assertIn("Alright", r["mine"]["line"])
