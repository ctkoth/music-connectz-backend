"""RankZ (the Thorough ladder): the rungs, who wears them, and where they show.

The rating itself is `bodiez.thoroughness`, tested in test_bodiez. What is
pinned here is the layer above it: the rungs (Corey's numbers), one rung held
at a time, privacy, the batch reads on posts/collabs/venues, and the group.
"""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from . import thoroughz
from .models import (BADGES, Badge, BodieZExercise, BodieZSession, BodieZSet,
                     CollabDeal, Notification, Post, VenueEvent, grant_badge,
                     recheck_badges)

User = get_user_model()


def _train(user, lifts, sessions=8, sets=3, rising=True):
    """Finished sessions three days apart, inside the 28-day window."""
    now = timezone.now()
    for i in range(sessions):
        s = BodieZSession.objects.create(user=user)
        when = now - timedelta(days=3 * (sessions - 1 - i), hours=1)
        BodieZSession.objects.filter(pk=s.pk).update(started_at=when, ended_at=when + timedelta(hours=1))
        for ex in lifts:
            for n in range(sets):
                BodieZSet.objects.create(session=s, exercise=ex, set_number=n + 1, reps=8,
                                         weight_kg=40 + (5 * i if rising else 0))


def _lifts(n):
    return [BodieZExercise.objects.create(name=f"Thorough Lift {i}", muscle_group="chest",
                                          equipment="barbell") for i in range(n)]


class TheRungs(TestCase):
    def test_corey_numbers(self):
        self.assertEqual([thoroughz.tier_for(r) for r in (None, 1, 4.8, 4.9, 5, 5.8, 5.9, 6, 6.8, 6.9, 7.4, 7.5, 8.8, 8.9, 9.4, 9.8, 9.9, 10)],
                         [None, None, None, "acceptable", "acceptable", "acceptable", "alright", "alright", "alright", "thorough",
                          "thorough", "decent", "decent", "legendary", "supreme", "supreme", "perfect", "perfect"])

    def test_nothing_below_4_9_means_anything(self):
        # 5.5 used to round to 6 and wear a badge; the rungs read the unrounded mean, and the first one is 4.9 ("≥4.9", Corey's art).
        self.assertIsNone(thoroughz.tier_for(4.89))
        self.assertEqual(thoroughz.tier_for(4.9), "acceptable")
        self.assertEqual(thoroughz.FIRST_RUNG, 4.9)

    def test_thorough_itself_still_starts_at_6_9_with_the_rungs_under_it(self):
        self.assertEqual(thoroughz.tier_for(6.89), "alright")
        self.assertEqual(thoroughz.tier_for(5.89), "acceptable")
        self.assertEqual(thoroughz.tier_for(6.9), "thorough")
        self.assertEqual(thoroughz.THOROUGH_AND_UP, ("perfect", "supreme", "legendary", "decent", "thorough"))

    def test_the_title_an_exact_rating_earned_names_its_floor(self):
        self.assertIsNone(thoroughz.title_for(4.8))
        self.assertEqual(thoroughz.title_for(5.2), {"key": "acceptable", "name": "Acceptable", "emoji": "👍", "at": 4.9})
        self.assertEqual(thoroughz.title_for(6.2), {"key": "alright", "name": "Alright", "emoji": "🆗", "at": 5.9})
        self.assertEqual(thoroughz.title_for(7.5)["key"], "decent")

    def test_next_rung_below_the_ladder_is_the_first_and_none_at_the_top(self):
        self.assertEqual(thoroughz.next_rung(None)["key"], "acceptable")
        self.assertEqual(thoroughz.next_rung(4.0), {"rating": 4.9, "label": "Acceptable 👍", "key": "acceptable", "name": "Acceptable", "emoji": "👍"})
        self.assertEqual(thoroughz.next_rung(5.0)["key"], "alright")
        self.assertEqual(thoroughz.next_rung(6.0)["key"], "thorough")
        self.assertIsNone(thoroughz.next_rung(9.9))

    def test_the_ladder_sentence_is_read_off_the_rungs(self):
        self.assertEqual(thoroughz.ladder_text(),
                         "Acceptable 👍 from 4.9, Alright 🆗 from 5.9, Thorough 💯 from 6.9, Decent 🥈 from 7.5, Legendary 🥇 from 8.9, "
                         "Supreme 🌟 from 9.4, Perfect 💎 from 9.9")

    def test_the_placeholder_emoji(self):
        self.assertEqual({k: BADGES[k]["emoji"] for k in thoroughz.KEYS},
                         {"perfect": "💎", "supreme": "🌟", "legendary": "🥇",
                          "decent": "🥈", "thorough": "💯", "alright": "🆗", "acceptable": "👍"})
        # Not ⭐: that is XP everywhere else in the app, whatever the star in the art says.
        self.assertNotIn("⭐", {t[3] for t in thoroughz.TIERS})

    def test_the_group_is_called_rankz_and_only_the_label_moved(self):
        # What a member reads is RankZ. The API path, the module and every stored badge key keep their old names, because a
        # live client and a stored row are not renamed for a label (the rung called "Thorough" is still a rung inside it).
        self.assertEqual(thoroughz.GROUP_NAME, "RankZ")
        self.assertEqual(thoroughz.GROUP_EMOJI, "🪜")
        self.assertIn("RankZ", thoroughz.CAVEAT)
        self.assertEqual(thoroughz.KEYS, ("perfect", "supreme", "legendary", "decent", "thorough", "alright", "acceptable"))
        c = APIClient()
        c.force_authenticate(User.objects.create_user("peek", password="pw"))
        r = c.get("/api/economy/thoroughz/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["group"]["name"], "RankZ")
        self.assertEqual([t["key"] for t in r.data["tiers"]], list(thoroughz.KEYS))

    def test_the_only_thing_a_rung_pays_is_corey_royalty_formula_at_its_floor_and_never_less_than_nothing(self):
        # Corey's call: (score - 5) x 10% on track royalties, gated on outside raters (see test_royaltyfactor). Nothing
        # else: no Energy, SpinaZ or price. At 4.9 the formula says -1%; an achievement does not take pay from the member who
        # holds it, so the bottom rung pays nothing extra rather than less.
        from . import royaltyfactor as rf
        for floor, k, _n, _e in thoroughz.TIERS:
            expect = max(0, round((rf.curve(floor) - 1) * 100))
            self.assertEqual(thoroughz.royalty_bonus_for(floor), expect, k)
            self.assertEqual(BADGES[k]["effects"].get("royalty_bonus_pct", 0), expect, k)
            self.assertTrue(BADGES[k]["effects"]["achievement"], k)
            self.assertTrue(BADGES[k]["temporary"], k)
        self.assertEqual([BADGES[k]["effects"].get("royalty_bonus_pct", 0)
                          for k in ("acceptable", "alright", "thorough", "decent", "legendary", "supreme", "perfect")],
                         [0, 9, 19, 25, 39, 44, 49])
        self.assertLess(rf.curve(4.9), 1.0, "the formula itself does say less than nothing at 4.9: that is why it is floored")
        self.assertNotIn("royalty_bonus_pct", BADGES["acceptable"]["effects"], "no key at all: nothing to read, nothing to cut")


class EarningIt(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("lifter", password="pw")

    def test_thorough_training_on_three_lifts_is_perfect(self):
        _train(self.u, _lifts(3))
        self.assertEqual(thoroughz.member_rating(self.u)["rating"], 10)
        recheck_badges(self.u)
        self.assertEqual(set(Badge.objects.filter(user=self.u).values_list("key", flat=True))
                         & set(thoroughz.KEYS), {"perfect"})

    def test_two_lifts_are_not_enough_however_hard(self):
        _train(self.u, _lifts(2))
        self.assertEqual(thoroughz.member_rating(self.u), {"rating": None, "exact": None, "lifts": 2})
        recheck_badges(self.u)
        self.assertFalse(Badge.objects.filter(user=self.u, key__in=thoroughz.KEYS).exists())

    def test_finishing_a_session_moves_the_ladder(self):
        lifts = _lifts(3)
        _train(self.u, lifts, sessions=7)
        s = BodieZSession.objects.create(user=self.u)
        for ex in lifts:
            for n in range(3):
                BodieZSet.objects.create(session=s, exercise=ex, set_number=n + 1, reps=8, weight_kg=90)
        c = APIClient()
        c.force_authenticate(self.u)
        r = c.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(Badge.objects.filter(user=self.u, key__in=thoroughz.KEYS).exists())

    def test_one_rung_at_a_time_and_climbing_is_not_a_lapse(self):
        with mock.patch.object(thoroughz, "badge_key_for", return_value="decent"):
            recheck_badges(self.u)
        with mock.patch.object(thoroughz, "badge_key_for", return_value="legendary"):
            recheck_badges(self.u)
        keys = set(Badge.objects.filter(user=self.u).values_list("key", flat=True))
        self.assertIn("legendary", keys)
        self.assertNotIn("decent", keys)
        self.assertFalse(Notification.objects.filter(user=self.u, text__contains="lapsed").exists())

    def test_going_quiet_takes_it_back_and_says_so(self):
        with mock.patch.object(thoroughz, "badge_key_for", return_value="decent"):
            recheck_badges(self.u)
        with mock.patch.object(thoroughz, "badge_key_for", return_value=None):
            recheck_badges(self.u)
        self.assertFalse(Badge.objects.filter(user=self.u, key__in=thoroughz.KEYS).exists())
        self.assertTrue(Notification.objects.filter(user=self.u, text__contains="lapsed").exists())

    def test_the_sweep_takes_down_a_lapsed_mark(self):
        from django.core.management import call_command
        grant_badge(self.u, "supreme")
        call_command("refresh_badges", stdout=open("/dev/null", "w"))
        self.assertFalse(Badge.objects.filter(user=self.u, key="supreme").exists())


class WhereItShows(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("aa", password="pw")
        self.b = User.objects.create_user("bb", password="pw")
        self.c = APIClient()
        self.c.force_authenticate(self.b)
        grant_badge(self.a, "legendary")

    def test_a_hidden_badge_is_worn_nowhere(self):
        Badge.objects.filter(user=self.a).update(visible=False)
        self.assertEqual(thoroughz.marks_for([self.a.id]), {})

    def test_on_a_post_in_the_feed(self):
        Post.objects.create(author=self.a, title="Song", visibility="public")
        r = self.c.get("/api/economy/postz/")
        self.assertEqual(r.status_code, 200)
        row = next(p for p in r.data["posts"] if p["author"] == "aa")
        self.assertEqual(row["author_mark"]["emoji"], "🥇")
        self.assertEqual(row["author_mark"]["label"], "Legendary 🥇")

    def test_on_a_contributor_of_a_collab_post(self):
        Post.objects.create(author=self.b, title="Ours", visibility="public",
                            contributors=[{"username": "aa", "slot": "beat"}])
        r = self.c.get("/api/economy/postz/")
        row = next(p for p in r.data["posts"] if p["title"] == "Ours")
        self.assertIsNone(row["author_mark"])
        self.assertEqual(row["contributor_marks"]["aa"]["key"], "legendary")

    def test_the_feed_pays_the_same_queries_for_one_post_or_many(self):
        Post.objects.create(author=self.a, title="one", visibility="public")
        self.c.get("/api/economy/postz/")          # first-call caches, not per-card cost
        with CaptureQueriesContext(connection) as one:
            self.c.get("/api/economy/postz/")
        for i in range(6):
            who = User.objects.create_user(f"m{i}", password="pw")
            grant_badge(who, "decent")
            Post.objects.create(author=who, title=f"p{i}", visibility="public")
        with CaptureQueriesContext(connection) as many:
            self.c.get("/api/economy/postz/")
        self.assertEqual(len(one), len(many))

    def test_on_a_collab_deal(self):
        CollabDeal.objects.create(initiator=self.b, title="Deal",
                                  participants=[{"username": "bb"}, {"username": "aa"}])
        r = self.c.get("/api/economy/collab/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["deals"][0]["marks"]["aa"]["emoji"], "🥇")
        self.assertNotIn("bb", r.data["deals"][0]["marks"])

    def test_on_a_venue(self):
        VenueEvent.objects.create(host=self.a, kind=VenueEvent.KIND_FREE, title="Jam", area="Denver",
                                  starts_at=timezone.now() + timedelta(days=1), skills=[], hours=1)
        r = self.c.get("/api/economy/venuez/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["venues"][0]["host_mark"]["key"], "legendary")

    def test_on_the_member_card_as_a_worn_badge(self):
        r = self.c.get("/api/economy/members/aa/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("legendary", [b["key"] for b in r.data["badges"]])


class TheGroup(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", password="pw")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def test_grouped_by_rung_with_posts_on_top(self):
        top = User.objects.create_user("top", password="pw")
        mid = User.objects.create_user("mid", password="pw")
        hid = User.objects.create_user("hid", password="pw")
        grant_badge(top, "perfect")
        grant_badge(mid, "thorough")
        grant_badge(hid, "supreme")
        Badge.objects.filter(user=hid).update(visible=False)
        Post.objects.create(author=top, title="Top's track", visibility="public")
        Post.objects.create(author=hid, title="hidden", visibility="public")
        Post.objects.create(author=mid, title="secret", visibility="private")

        r = self.c.get("/api/economy/thoroughz/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["group"]["name"], "RankZ")
        self.assertEqual(list(r.data)[:3], ["group", "caveat", "min_lifts"])
        tiers = {t["key"]: t for t in r.data["tiers"]}
        self.assertEqual([t["key"] for t in r.data["tiers"]], list(thoroughz.KEYS))
        self.assertEqual(tiers["perfect"]["members"], ["top"])
        self.assertEqual(tiers["thorough"]["members"], ["mid"])
        self.assertEqual(tiers["supreme"]["members"], [])
        self.assertEqual(r.data["members"], 2)
        self.assertEqual([p["title"] for p in r.data["posts"]], ["Top's track"])
        self.assertEqual(r.data["posts"][0]["mark"]["emoji"], "💎")

    def test_mine_says_what_the_next_rung_takes(self):
        r = self.c.get("/api/economy/thoroughz/")
        self.assertIsNone(r.data["mine"]["rating"])
        self.assertEqual(r.data["mine"]["next"], {"rating": 4.9, "label": "Acceptable 👍"})
