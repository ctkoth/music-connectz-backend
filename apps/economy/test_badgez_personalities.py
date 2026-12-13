"""BadgeZ: PersonalitieZ — sixteen badges, one per declared type.

What these pin is the line `badgez_personalities.py` draws: a badge for a DECLARATION is allowed
because there is no good side to say, so it must pay nothing, infer nothing, need all four letters
and be exactly as private as the field.
"""
import pathlib

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import badgez_personalities as P
from .models import (BADGES, Badge, Notification, grant_badge, membership_for, profile_for,
                     recheck_badges)
from .personalityz import AXES

User = get_user_model()
HERE = pathlib.Path(__file__).parent
ME = "/api/economy/profile/"


def held(user):
    return sorted(Badge.objects.filter(user=user, key__in=P.KEYS).values_list("key", flat=True))


def declare(user, code, **extra):
    p = profile_for(user)
    p.personality = code
    p.save(update_fields=["personality"])
    return p


class TheSixteen(TestCase):
    def test_they_are_exactly_every_combination_of_the_four_axes(self):
        combos = [""]
        for axis in AXES:
            combos = [c + s["code"] for c in combos for s in (axis["left"], axis["right"])]
        self.assertEqual(set(P.TYPES), set(combos))
        self.assertEqual(len(P.KEYS), 16)
        self.assertTrue(P.KEYS <= set(BADGES))

    def test_every_one_has_a_distinct_name_and_a_place_for_art(self):
        specs = P.specs()
        names = [s["name"] for s in specs.values()]
        self.assertEqual(len(set(names)), 16)
        for key, s in specs.items():
            self.assertEqual(s["icon"], f"badge_{key}.png")
            self.assertTrue(s["emoji"] and s["desc"] and s["how"] and s["effect_note"])
            self.assertIn(s["personality"], s["name"])
            self.assertLessEqual(len(key), 40)             # Badge.key is varchar(40)

    def test_the_art_colours_follow_the_middle_letters(self):
        colour = {c: BADGES[P.key_of(c)]["color"] for c in P.TYPES}
        for code in ("INTJ", "INTP", "ENTJ", "ENTP"):
            self.assertEqual(colour[code], "purple")
        for code in ("INFJ", "INFP", "ENFJ", "ENFP"):
            self.assertEqual(colour[code], "green")
        for code in ("ISTJ", "ISFJ", "ESTJ", "ESFJ"):
            self.assertEqual(colour[code], "cyan")
        for code in ("ISTP", "ISFP", "ESTP", "ESFP"):
            self.assertEqual(colour[code], "gold")


class ItPaysNothingAndCannotBeWornAsATitle(TestCase):
    def test_the_only_effect_is_the_achievement(self):
        for key in P.KEYS:
            self.assertEqual(BADGES[key]["effects"], {"achievement": True}, key)
            self.assertFalse(BADGES[key].get("gifted"))

    def test_there_is_no_title_to_wear_beside_a_name(self):
        # badge_title is public by default, so a title would publish the type of a member whose
        # personality is private.
        for key in P.KEYS:
            self.assertEqual(BADGES[key]["title"], "")

    def test_nothing_that_measures_or_pays_names_them(self):
        allowed = {"badgez_personalities.py", "models.py", "visibility.py", "badgez.py", "publicz.py", "personalityz.py"}
        for f in HERE.glob("*.py"):
            if f.name.startswith("test_") or f.name in allowed:
                continue
            text = f.read_text()
            self.assertNotIn("badgez_personalities", text, f.name)
            for key in P.KEYS:
                self.assertNotRegex(text, rf"""['"]{key}['"]""", f.name)

    def test_holding_one_moves_no_number(self):
        u = User.objects.create_user("quiet", password="pw")
        from .models import badge_effects
        before = badge_effects(u)
        declare(u, "INTJ")
        self.assertEqual(held(u), ["personality_intj"])
        self.assertEqual({k: v for k, v in badge_effects(u).items() if k != "achievement"},
                         {k: v for k, v in before.items() if k != "achievement"})


class ItFollowsWhatTheMemberSays(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("saysso", password="pw")
        membership_for(self.u)

    def test_all_four_letters_hold_it(self):
        declare(self.u, "ENFP")
        self.assertEqual(held(self.u), ["personality_enfp"])

    def test_two_answered_axes_are_not_a_type(self):
        declare(self.u, "IN--")
        self.assertEqual(held(self.u), [])
        declare(self.u, "-NFP")
        self.assertEqual(held(self.u), [])

    def test_changing_an_answer_moves_it_and_never_says_it_lapsed(self):
        declare(self.u, "INTJ")
        Notification.objects.filter(user=self.u).delete()
        declare(self.u, "INTP")
        self.assertEqual(held(self.u), ["personality_intp"])
        self.assertFalse(Notification.objects.filter(user=self.u, text__contains="lapsed").exists())
        self.assertTrue(Notification.objects.filter(user=self.u, text__contains="You earned").exists())

    def test_clearing_the_declaration_takes_it_back_quietly(self):
        declare(self.u, "ESFJ")
        Notification.objects.filter(user=self.u).delete()
        declare(self.u, "")
        self.assertEqual(held(self.u), [])
        self.assertFalse(Notification.objects.filter(user=self.u).exists())

    def test_a_save_that_does_not_name_personality_cannot_have_changed_it(self):
        p = declare(self.u, "ISTP")
        Badge.objects.filter(user=self.u).delete()
        p.bio = "hello"
        p.save(update_fields=["bio"])
        self.assertEqual(held(self.u), [])           # the signal stayed out of it

    def test_recheck_heals_drift_both_ways_and_without_a_lapse_notice(self):
        declare(self.u, "ISFP")
        Badge.objects.filter(user=self.u).delete()               # the signal "failed"
        recheck_badges(self.u)
        self.assertEqual(held(self.u), ["personality_isfp"])
        grant_badge(self.u, "personality_estp")                  # a stale second one
        Notification.objects.filter(user=self.u).delete()
        recheck_badges(self.u)
        self.assertEqual(held(self.u), ["personality_isfp"])
        self.assertFalse(Notification.objects.filter(user=self.u, text__contains="lapsed").exists())

    def test_holders_of_it_are_not_in_the_hourly_temporary_sweep(self):
        # Every member who declares a type would otherwise have every badge check re-run hourly.
        for key in P.KEYS:
            self.assertFalse(BADGES[key].get("temporary"), key)
            self.assertTrue(BADGES[key].get("declared"), key)

    def test_asking_never_creates_a_profile(self):
        from .models import Profile
        stranger = User.objects.create_user("noprofile", password="pw")
        Profile.objects.filter(user=stranger).delete()
        self.assertEqual(P.held_code(stranger), "")
        self.assertFalse(Profile.objects.filter(user=stranger).exists())


class EveryWriterOfTheFieldReachesIt(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("writer", password="pw")
        membership_for(self.u)
        self.api = APIClient()
        self.api.force_authenticate(self.u)

    def test_the_profile_post(self):
        r = self.api.post(ME, {"personality": "INFJ"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(held(self.u), ["personality_infj"])
        self.assertIn("personality_infj", [b["key"] for b in r.data["badges"]])

    def test_auth_me(self):
        r = self.api.patch("/api/auth/me/", {"personality": "ENTJ"}, format="json")
        self.assertEqual(r.status_code, 200, getattr(r, "data", None))
        self.assertEqual(held(self.u), ["personality_entj"])

    def test_the_questionnaire(self):
        from .personalityz import questions
        answers = {}
        for q in questions("basic"):
            # lean every answer toward the first letter of its axis
            left = next(a for a in AXES if a["key"] == q["axis"])["left"]["code"]
            answers[q["id"]] = 2 if q["side"] == left else -2
        r = self.api.post("/api/economy/personalityz/test/", {"answers": answers}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["code"], "INTJ")
        self.assertEqual(held(self.u), ["personality_intj"])

    def test_the_result_a_visitor_carried_into_signup(self):
        from apps.accounts.views import _keep_test_result
        _keep_test_result(self.u, {"code": "ESTP", "clarity": {}, "depth": "basic"})
        self.assertEqual(held(self.u), ["personality_estp"])


class ItIsExactlyAsPrivateAsTheField(TestCase):
    """A badge saying "Architect INTJ" beside a personality set to Private is the setting
    doing nothing."""

    def setUp(self):
        self.owner = User.objects.create_user("hidden", password="pw")
        self.viewer = User.objects.create_user("looker", password="pw")
        for u in (self.owner, self.viewer):
            membership_for(u)
            profile_for(u)
        self.p = declare(self.owner, "INTJ")
        self.api = APIClient()
        self.api.force_authenticate(self.viewer)

    def level(self, *levels):
        self.p.visibility = {"personality": list(levels)}
        self.p.save(update_fields=["visibility"])

    def chips(self, username):
        card = self.api.get(f"/api/economy/members/{username}/").data
        return [b["key"] for b in card["badges"]]

    def test_members_see_it_by_default(self):
        self.assertIn("personality_intj", self.chips("hidden"))

    def test_private_hides_it_from_the_card_and_the_owner_still_sees_theirs(self):
        self.level("private")
        self.assertNotIn("personality_intj", self.chips("hidden"))
        own = APIClient()
        own.force_authenticate(self.owner)
        self.assertIn("personality_intj", [b["key"] for b in own.get(f"/api/economy/members/hidden/").data["badges"]])

    def test_other_badges_are_untouched_when_it_is_hidden(self):
        grant_badge(self.owner, "ear")
        self.level("private")
        self.assertIn("ear", self.chips("hidden"))

    def test_member_search_follows_the_same_rule(self):
        def keys():
            cards = self.api.get("/api/economy/members/").data["members"]
            return [b["key"] for c in cards if c["username"] == "hidden" for b in c["badges"]]
        self.assertIn("personality_intj", keys())
        self.level("private")
        self.assertNotIn("personality_intj", keys())

    def test_the_logged_out_card_only_shows_it_when_the_field_is_public(self):
        anon = APIClient()
        url = "/api/economy/public/members/hidden/"
        self.assertNotIn("personality_intj", [b["key"] for b in anon.get(url).data["badges"]])   # member by default
        self.level("public")
        self.assertIn("personality_intj", [b["key"] for b in anon.get(url).data["badges"]])
        self.level("private")
        self.assertNotIn("personality_intj", [b["key"] for b in anon.get(url).data["badges"]])

    def test_somebody_elses_badgez_page(self):
        def keys():
            return [b["key"] for b in self.api.get("/api/economy/badgez/?username=hidden").data["badges"]]
        self.assertIn("personality_intj", keys())
        self.level("private")
        self.assertNotIn("personality_intj", keys())

    def test_the_holders_list_names_only_who_the_viewer_may_see(self):
        def holders():
            return self.api.get("/api/economy/badgez/holders/?key=personality_intj").data
        self.assertEqual([h["username"] for h in holders()["holders"]], ["hidden"])
        self.level("private")
        d = holders()
        self.assertEqual(d["holders"], [])
        self.assertEqual(d["count"], 0)             # a private declaration is not even counted

    def test_the_holders_count_never_sits_under_the_list_it_heads(self):
        d = self.api.get("/api/economy/badgez/holders/?key=personality_intj").data
        self.assertGreaterEqual(d["count"], len(d["holders"]))

    def test_the_badges_own_switch_still_works_on_top(self):
        Badge.objects.filter(user=self.owner, key="personality_intj").update(visible=False)
        self.assertNotIn("personality_intj", self.chips("hidden"))

    def test_it_cannot_be_worn_as_a_title(self):
        owner = APIClient()
        owner.force_authenticate(self.owner)
        d = owner.get("/api/economy/badgez/").data
        self.assertNotIn("Architect INTJ", d["titles"])
        r = owner.patch("/api/economy/badgez/", {"title": "Architect INTJ"}, format="json")
        self.assertEqual(r.status_code, 403)


class TheTestResultOffersTheBadge(TestCase):
    URL = "/api/economy/personalityz/test/"

    def answers_for(self, code):
        from .personalityz import questions
        a = {}
        for q in questions("basic"):
            want = code["ie ns tf jp".split().index(q["axis"])]
            a[q["id"]] = 2 if q["side"] == want else -2
        return a

    def test_a_logged_out_visitor_is_shown_the_badge_their_account_would_keep(self):
        r = APIClient().post(self.URL, {"answers": self.answers_for("INTJ")}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(r.data["saved"])
        b = r.data["badge"]
        self.assertEqual((b["key"], b["color"]), ("personality_intj", "purple"))
        self.assertTrue(b["icon"] and b["desc"] and b["effect_note"])
        self.assertNotIn("check", b)
        self.assertFalse(Badge.objects.filter(key="personality_intj").exists())   # nothing granted to a stranger

    def test_a_member_taking_it_holds_the_badge_the_response_names(self):
        u = User.objects.create_user("taker", password="pw")
        c = APIClient(); c.force_authenticate(u)
        r = c.post(self.URL, {"answers": self.answers_for("ENFP")}, format="json")
        self.assertTrue(r.data["saved"])
        self.assertEqual(r.data["badge"]["key"], "personality_enfp")
        self.assertEqual(held(u), ["personality_enfp"])

    def test_a_partial_result_offers_nothing(self):
        r = APIClient().post(self.URL, {"answers": {}}, format="json")
        self.assertIsNone(r.data["badge"])

    def test_the_badge_a_visitor_keeps_by_signing_up_is_the_one_they_were_shown(self):
        from apps.accounts.views import _keep_test_result
        shown = APIClient().post(self.URL, {"answers": self.answers_for("ISFJ")}, format="json").data["badge"]["key"]
        u = User.objects.create_user("joiner", password="pw")
        _keep_test_result(u, {"code": "ISFJ", "clarity": {}, "depth": "basic"})
        self.assertEqual(held(u), [shown])

class TeensMayHoldItAndTheHoldersListStaysInTheirAgeGroup(TestCase):
    """PersonalitieZ has no age gate (it is a declaration with no good side), so a teen can hold a badge.
    What a tap on it lists is member discovery, and that stays within an age group."""

    def member(self, name, birthday):
        u = User.objects.create_user(name, password="pw")
        membership_for(u)
        p = profile_for(u)
        p.birthday = birthday
        p.save()
        declare(u, "INFP")
        return u

    def holders(self, viewer):
        c = APIClient(); c.force_authenticate(viewer)
        return [h["username"] for h in c.get("/api/economy/badgez/holders/?key=personality_infp").data["holders"]]

    def test_a_teen_can_hold_it(self):
        teen = self.member("teen1", "2011-06-01")
        self.assertEqual(held(teen), ["personality_infp"])

    def test_an_adult_does_not_see_teens_in_the_list_and_a_teen_does_not_see_adults(self):
        teen = self.member("teen1", "2011-06-01")
        teen2 = self.member("teen2", "2010-03-01")
        adult = self.member("adult1", "1990-01-01")
        adult2 = self.member("adult2", "1985-05-05")
        self.assertEqual(sorted(self.holders(adult)), ["adult1", "adult2"])
        self.assertEqual(sorted(self.holders(teen)), ["teen1", "teen2"])

    def test_an_adult_who_reaches_a_teens_profile_still_sees_their_type_and_badge(self):
        teen = self.member("teenp", "2011-06-01")
        adult = self.member("adultp", "1990-01-01")
        c = APIClient(); c.force_authenticate(adult)
        r = c.get("/api/economy/members/teenp/")
        self.assertEqual(r.status_code, 200, getattr(r, "data", None))
        self.assertEqual(r.data["personality"], "INFP")
        self.assertIn("personality_infp", [b["key"] for b in r.data["badges"]])
        # ...and the teen's own setting still decides: private hides it from the adult too.
        p = profile_for(teen); p.visibility = {"personality": ["private"]}; p.save(update_fields=["visibility"])
        r = c.get("/api/economy/members/teenp/")
        self.assertEqual(r.data["personality"], "")
        self.assertNotIn("personality_infp", [b["key"] for b in r.data["badges"]])
