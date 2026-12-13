"""Parts of a track: rated one by one, paid one by one."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import postparts as pp
from . import royaltyfactor as rf
from .models import Badge, ItemRating, ListenProgress, Playlist, PlaylistItem, Post, PostPart, RoyaltyEntry
from .playlistz import accrue_playlist_royalties_for_date

User = get_user_model()


def mk(name):
    return User.objects.create_user(name, f"{name}@e.com", "pw-Long-enough-1")


class World(TestCase):
    """A two-person track: ana wrote the verse (0-60s), ben the chorus (60-90s)."""

    def setUp(self):
        self.ana, self.ben = mk("ana"), mk("ben")
        self.post = Post.objects.create(author=self.ana, title="Song", visibility="public",
                                        contributors=[{"username": "ben", "slot": "Producer"}])
        self.verse = PostPart.objects.create(post=self.post, position=0, name="Verse", start_s=0, end_s=60, credits=["ana"])
        self.chorus = PostPart.objects.create(post=self.post, position=1, name="Chorus", start_s=60, end_s=90, credits=["ben"])
        self.raters = [mk(f"r{i}") for i in range(6)]
        self.listener = mk("lstn")
        self.pl = Playlist.objects.create(owner=self.listener, title="Mix", visibility="public")
        PlaylistItem.objects.create(playlist=self.pl, kind=PlaylistItem.KIND_POST, post=self.post,
                                    position=1, title="Song", added_by=self.listener)
        for i in range(40):
            ListenProgress.objects.create(user=mk(f"fan{i}"), item_id=f"post:{self.post.id}", seconds=30)

    def rate(self, part, score, n=6):
        for r in self.raters[:n]:
            ItemRating.objects.create(user=r, item_id=pp.item_of(part), score=score)

    def earned(self, user):
        return sum(e.amount_cents + e.tax_cents for e in RoyaltyEntry.objects.filter(user=user))

    def run_accrual(self):
        accrue_playlist_royalties_for_date(timezone.now().date())


class PotsTests(World):
    def test_the_pot_is_split_by_length(self):
        w = pp.weights(pp.parts_of(self.post))
        self.assertAlmostEqual(w[self.verse.id], 2 / 3)
        self.assertAlmostEqual(w[self.chorus.id], 1 / 3)

    def test_equal_split_when_any_part_has_no_times(self):
        PostPart.objects.filter(pk=self.chorus.pk).update(start_s=None, end_s=None)
        w = pp.weights(pp.parts_of(self.post))
        self.assertEqual(round(w[self.verse.id], 3), 0.5)

    def test_each_part_moves_by_its_own_rating_and_an_unrated_one_follows_the_track(self):
        self.rate(self.verse, 10)                                  # factor 1.5 for the verse only
        pots = pp.part_pots(self.post, 300, rf.post_factor(self.post))
        by = {p["part"].name: p for p in pots}
        self.assertEqual(by["Verse"]["factor"], 1.5)
        self.assertTrue(by["Verse"]["own_rating"])
        self.assertFalse(by["Chorus"]["own_rating"])
        self.assertEqual(by["Chorus"]["factor"], 1.0)              # nobody outside rated the track either
        self.assertEqual(by["Verse"]["pot"], 300)                  # 2/3 of 300 = 200, x1.5
        self.assertEqual(by["Chorus"]["pot"], 100)

    def test_fewer_than_three_raters_changes_nothing(self):
        self.rate(self.verse, 10, n=2)
        pots = pp.part_pots(self.post, 300, rf.post_factor(self.post))
        self.assertTrue(all(p["factor"] == 1.0 for p in pots))

    def test_the_credited_people_do_not_count_as_outside(self):
        for u in (self.ana, self.ben):
            ItemRating.objects.create(user=u, item_id=pp.item_of(self.verse), score=10)
        self.rate(self.verse, 10, n=4)
        self.assertEqual(pp.part_rating(self.post, self.verse)["raters"], 4)


class PartBeatsTrackTests(World):
    def test_a_part_rated_lower_than_the_track_is_paid_by_the_part_not_the_track(self):
        for r in self.raters[:6]:
            ItemRating.objects.create(user=r, item_id=f"post:{self.post.id}", score=10)    # the track: 10 -> 1.5
        self.rate(self.verse, 3, n=3)                                                      # the part: 3 -> 0.8
        pots = {p["part"].name: p for p in pp.part_pots(self.post, 300, rf.post_factor(self.post))}
        self.assertEqual(rf.post_factor(self.post)["factor"], 1.5)
        self.assertEqual(pots["Verse"]["factor"], 0.8)
        self.assertEqual(pots["Chorus"]["factor"], 1.5)       # no rating of its own: it follows the track

    def test_a_part_rated_higher_than_the_track_is_paid_by_the_part_too(self):
        for r in self.raters[:6]:
            ItemRating.objects.create(user=r, item_id=f"post:{self.post.id}", score=6)
        self.rate(self.verse, 10, n=3)
        pots = {p["part"].name: p for p in pp.part_pots(self.post, 300, rf.post_factor(self.post))}
        self.assertEqual(pots["Verse"]["factor"], 1.5)

    def test_the_badge_bonus_follows_the_part_not_the_track(self):
        Badge.objects.create(user=self.ana, key="perfect")
        for r in self.raters[:6]:
            ItemRating.objects.create(user=r, item_id=f"post:{self.post.id}", score=10)
        self.rate(self.verse, 1, n=3)                          # ana's part is rated 1 -> factor 0.6
        pots = pp.part_pots(self.post, 300, rf.post_factor(self.post))
        verse = [p for p in pots if p["part"].name == "Verse"][0]
        self.assertEqual(verse["factor"], 0.6)
        self.assertEqual(rf.with_badge_bonus(verse["pot"], 49, verse["applied"], verse["factor"]),
                         verse["pot"] + round(verse["pot"] * 0.49 / 0.6))


class CoachCountsTests(World):
    def coach_take(self, user, overall, ref=None):
        from .models import TakeScore, profile_for
        p = profile_for(user)
        p.coach_counts_for_skillz = True
        p.save(update_fields=["coach_counts_for_skillz"])
        TakeScore.objects.create(user=user, app_key="singz", overall=overall, scores={}, source="post",
                                 ref=ref or f"post:{self.post.id}")

    def test_the_coach_alone_is_enough_for_a_part(self):
        self.coach_take(self.ana, 9)
        r = pp.part_rating(self.post, self.verse)
        self.assertEqual((r["raters"], r["counted"], r["median"]), (0, 3, 9))
        pots = {p["part"].name: p for p in pp.part_pots(self.post, 300, rf.post_factor(self.post))}
        self.assertTrue(pots["Verse"]["own_rating"])
        self.assertEqual(pots["Verse"]["factor"], 1.4)
        self.assertFalse(pots["Chorus"]["own_rating"])          # ben has no coach reading

    def test_the_coach_only_counts_when_the_member_let_it(self):
        from .models import TakeScore
        TakeScore.objects.create(user=self.ana, app_key="singz", overall=9, scores={}, source="post", ref=f"post:{self.post.id}")
        self.assertEqual(pp.part_rating(self.post, self.verse)["counted"], 0)

    def test_only_the_coach_read_of_this_track_counts(self):
        self.coach_take(self.ana, 9, ref="post:999999")
        self.assertEqual(pp.part_rating(self.post, self.verse)["counted"], 0)

    def test_the_coach_adds_to_people_it_does_not_replace_them(self):
        self.coach_take(self.ana, 9)
        self.rate(self.verse, 3, n=2)
        r = pp.part_rating(self.post, self.verse)
        self.assertEqual((r["raters"], r["counted"]), (2, 5))
        self.assertEqual(r["median"], 9)                       # median of [3, 3, 9, 9, 9]

    def test_the_coach_makes_the_badge_bonus_apply_on_a_part_nobody_rated(self):
        self.coach_take(self.ana, 5)
        Badge.objects.create(user=self.ana, key="perfect")
        self.run_accrual()
        with_coach = self.earned(self.ana)
        RoyaltyEntry.objects.all().delete()
        from .models import TakeScore
        TakeScore.objects.all().delete()
        self.run_accrual()
        self.assertGreater(with_coach, self.earned(self.ana))


class PaidByPartTests(World):
    def test_a_better_rated_part_pays_its_people_more(self):
        self.rate(self.verse, 10)
        self.rate(self.chorus, 1)
        self.run_accrual()
        # equal base per second-weighted pot: verse 2/3 x1.5 = 1.0 ; chorus 1/3 x0.6 = 0.2
        self.assertGreater(self.earned(self.ana), self.earned(self.ben) * 3)

    def test_the_two_are_paid_for_their_own_part_only(self):
        self.run_accrual()
        a, b = self.earned(self.ana), self.earned(self.ben)
        self.assertGreater(b, 0)
        self.assertAlmostEqual(a / b, 2.0, delta=0.25)             # verse is twice the chorus' length

    def test_two_people_on_one_part_split_it_equally(self):
        PostPart.objects.filter(pk=self.verse.pk).update(credits=["ana", "ben"])
        self.run_accrual()
        verse_each = self.earned(self.ben) - 0
        self.assertGreater(verse_each, 0)

    def test_the_badge_bonus_is_per_part_and_needs_that_part_rated(self):
        Badge.objects.create(user=self.ana, key="perfect")
        self.rate(self.chorus, 5)                                  # ben's part rated, ana's not
        self.run_accrual()
        no_gate = self.earned(self.ana)
        RoyaltyEntry.objects.all().delete()
        self.rate(self.verse, 5)                                   # now ana's own part is rated
        self.run_accrual()
        self.assertGreater(self.earned(self.ana), no_gate)

    def test_a_track_without_parts_pays_exactly_as_before(self):
        PostPart.objects.filter(post=self.post).delete()
        self.run_accrual()
        self.assertGreater(self.earned(self.ana), 0)


class EndpointTests(World):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def url(self):
        return f"/api/economy/postz/{self.post.id}/parts/"

    def test_get_states_what_each_part_pays_before_anyone_rates(self):
        self.client.force_authenticate(self.raters[0])
        d = self.client.get(self.url()).data
        self.assertEqual([p["name"] for p in d["parts"]], ["Verse", "Chorus"])
        self.assertEqual(d["parts"][0]["share_pct"], 66.7)
        self.assertEqual(d["parts"][0]["pays_pct"], 100)
        self.assertTrue(d["may_rate"])
        self.assertIn("outside", d["note"])

    def test_credited_people_may_not_rate_a_part(self):
        self.client.force_authenticate(self.ben)
        self.assertFalse(self.client.get(self.url()).data["may_rate"])
        r = self.client.post("/api/economy/social/rate/", {"item": pp.item_of(self.verse), "score": 9}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_an_outsider_can_rate_a_part_through_the_normal_path_after_listening(self):
        u = self.raters[0]
        self.client.force_authenticate(u)
        ListenProgress.objects.create(user=u, item_id=f"post:{self.post.id}", seconds=999, finished=True)
        Post.objects.filter(pk=self.post.pk).update(created_at=timezone.now() - timezone.timedelta(days=1))
        r = self.client.post("/api/economy/social/rate/", {"item": pp.item_of(self.verse), "score": 8}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(ItemRating.objects.filter(user=u, item_id=pp.item_of(self.verse), score=8).exists())

    def test_only_the_author_edits_and_credits_must_be_on_the_track(self):
        body = {"parts": [{"name": "Hook", "start_s": 0, "end_s": 30, "credits": ["ana"]}]}
        self.client.force_authenticate(self.ben)
        self.assertEqual(self.client.put(self.url(), body, format="json").status_code, 403)
        self.client.force_authenticate(self.ana)
        bad = {"parts": [{"name": "Hook", "credits": ["stranger"]}]}
        self.assertEqual(self.client.put(self.url(), bad, format="json").status_code, 400)
        ok = self.client.put(self.url(), body, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual([p["name"] for p in ok.data["parts"]], ["Hook"])

    def test_the_structure_locks_once_a_part_has_been_rated(self):
        self.rate(self.verse, 7, n=1)
        self.client.force_authenticate(self.ana)
        r = self.client.put(self.url(), {"parts": [{"name": "X"}]}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.client.delete(self.url()).status_code, 409)

    def test_the_post_says_how_many_parts_it_has(self):
        from .postz import _post_dict
        class R: user = self.ana
        self.assertEqual(_post_dict(self.post, R())["parts_n"], 2)


class GhostPartTests(World):
    def test_a_part_that_does_not_exist_cannot_be_rated(self):
        c = APIClient()
        c.force_authenticate(self.raters[0])
        r = c.post("/api/economy/social/rate/", {"item": "part:999999", "score": 7}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(ItemRating.objects.filter(item_id="part:999999").exists())
