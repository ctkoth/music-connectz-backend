"""A post's earnings are split among everyone credited on it."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .models import (CollabDeal, ItemRating, ListenProgress, Playlist, PlaylistItem, Post,
                     RoyaltyEntry, contributor_item_key, wallet_for)
from .playlistz import accrue_playlist_royalties_for_date
from .postsplit import post_shares

User = get_user_model()


def shares(post, cents):
    return {u.username: c for u, c, _ in post_shares(post, cents)}


class PostShares(TestCase):
    def setUp(self):
        self.a = User.objects.create_user(username="ann", password="pw")
        self.b = User.objects.create_user(username="ben", password="pw")
        self.c = User.objects.create_user(username="cal", password="pw")

    def _post(self, names, deal=None):
        return Post.objects.create(author=self.a, title="T", visibility="public",
                                   contributors=[{"username": n, "slot": ""} for n in names],
                                   source_deal=deal)

    def test_solo_post_pays_the_author(self):
        self.assertEqual(shares(self._post([]), 1000), {"ann": 1000})

    def test_credited_without_a_deal_is_equal_and_exact(self):
        s = shares(self._post(["ann", "ben", "cal"]), 1000)
        self.assertEqual(sum(s.values()), 1000)
        self.assertEqual(sorted(s.values()), [333, 333, 334])

    def _rate(self, subject, scores, skill="Independent Artist"):
        from .models import SkillRating
        for i, score in enumerate(scores):
            rater = User.objects.create_user(username=f"sr_{subject.username}_{skill[:3]}_{i}", password="pw")
            SkillRating.objects.create(rater=rater, subject=subject, skill=skill, item_id=f"post:{9000 + i}", score=score)

    def _audio_post(self, names):
        return Post.objects.create(author=self.a, title="T", visibility="public",
                                   contributors=[{"username": n, "slot": "audio"} for n in names])

    def test_credited_without_a_deal_splits_by_each_persons_rating_in_what_they_brought(self):
        self._rate(self.a, [8] * 5)
        self._rate(self.b, [4] * 5)
        out = post_shares(self._audio_post(["ann", "ben"]), 1000)
        self.assertEqual({u.username: c for u, c, _ in out}, {"ann": 667, "ben": 333})
        self.assertEqual({basis for _u, _c, basis in out}, {"rating"})

    def test_somebody_not_rated_yet_counts_at_five_beside_somebody_who_is(self):
        self._rate(self.a, [9] * 5)           # ben has no ratings: neither punished nor favoured
        s = shares(self._audio_post(["ann", "ben"]), 1000)
        self.assertEqual(s, {"ann": 643, "ben": 357})     # 9 : 5
        self.assertEqual(sum(s.values()), 1000)

    def test_fewer_than_five_ratings_is_not_a_rating_so_nothing_is_weighed(self):
        self._rate(self.a, [10] * 4)
        self.assertEqual(sorted(shares(self._audio_post(["ann", "ben"]), 1000).values()), [500, 500])

    def test_the_split_says_how_it_was_made_in_words(self):
        from .postsplit import BASIS_NOTE, basis_note
        self.assertEqual(basis_note(post_shares(self._post(["ann", "ben"]), 1000)), BASIS_NOTE["equal"])
        self._rate(self.a, [8] * 5)
        self.assertEqual(basis_note(post_shares(self._audio_post(["ann", "ben"]), 1000)), BASIS_NOTE["rating"])
        self.assertEqual(basis_note(post_shares(self._post([]), 1000)), "")          # solo: nothing to explain

    def test_the_quote_for_a_bought_post_carries_that_sentence_before_anything_is_paid(self):
        from rest_framework.test import APIClient
        self._rate(self.a, [8] * 5)
        post = self._audio_post(["ann", "ben"])
        post.price_cents = 1000
        post.save()
        buyer = User.objects.create_user(username="quoter", password="pw")
        c = APIClient()
        c.force_authenticate(buyer)
        d = c.get(f"/api/economy/postz/{post.id}/sale/").json()
        self.assertIn("rating", d["split_note"].lower())
        self.assertEqual({x["basis"] for x in d["paid_to"]}, {"rating"})

    def test_the_pot_is_moved_never_grown_or_cut(self):
        self._rate(self.a, [10] * 5)
        self._rate(self.b, [1] * 5)
        self._rate(self.c, [6] * 5)
        s = shares(self._audio_post(["ann", "ben", "cal"]), 1001)
        self.assertEqual(sum(s.values()), 1001)
        self.assertGreater(s["ann"], s["cal"])
        self.assertGreater(s["cal"], s["ben"])

    def _deal(self, worth):
        return CollabDeal.objects.create(initiator=self.a, title="D", participants=[
            {"username": u, "worth_cents": w, "receives_cents": w} for u, w in worth.items()])

    def test_from_a_deal_splits_on_agreed_worth_until_rated(self):
        deal = self._deal({"ann": 3000, "ben": 1000})
        self.assertEqual(shares(self._post(["ann", "ben"], deal), 1000), {"ann": 750, "ben": 250})

    def test_from_a_deal_splits_on_rating_once_three_outsiders_rate(self):
        deal = self._deal({"ann": 3000, "ben": 1000})
        for i in range(3):
            r = User.objects.create_user(username=f"rater{i}", password="pw")
            ItemRating.objects.create(user=r, item_id=contributor_item_key(deal.id, "ann"), score=4)
            ItemRating.objects.create(user=r, item_id=contributor_item_key(deal.id, "ben"), score=6)
        self.assertEqual(shares(self._post(["ann", "ben"], deal), 1000), {"ann": 400, "ben": 600})


class PaidOutToEveryone(TestCase):
    def setUp(self):
        self.a = User.objects.create_user(username="ann", password="pw")
        self.b = User.objects.create_user(username="ben", password="pw")
        self.buyer = User.objects.create_user(username="buy", password="pw")
        w = wallet_for(self.buyer); w.money_cents = 10000; w.save()
        self.post = Post.objects.create(author=self.a, title="Duet", visibility="public", price_cents=1000,
                                        contributors=[{"username": "ann", "slot": ""},
                                                      {"username": "ben", "slot": ""}])

    def test_a_purchase_pays_every_contributor(self):
        self.client.force_login(self.buyer)
        r = self.client.post(f"/api/economy/postz/{self.post.id}/sale/", {}, "application/json")
        self.assertEqual(r.status_code, 201)
        got_a, got_b = wallet_for(self.a).money_cents, wallet_for(self.b).money_cents
        self.assertGreater(got_b, 0)
        self.assertLessEqual(abs(got_a - got_b), 1)
        self.assertEqual(wallet_for(self.buyer).money_cents, 9000)

    def test_playlist_royalties_reach_every_contributor_but_not_their_own_plays(self):
        listener = User.objects.create_user(username="ear", password="pw")
        pl = Playlist.objects.create(owner=listener, title="Mix", visibility="public")
        PlaylistItem.objects.create(playlist=pl, kind=PlaylistItem.KIND_POST, post=self.post,
                                    position=0, title="Duet", added_by=listener)
        for i in range(4):
            u = User.objects.create_user(username=f"fan{i}", password="pw")
            ListenProgress.objects.create(user=u, item_id=f"post:{self.post.id}", seconds=30)
        ListenProgress.objects.create(user=self.b, item_id=f"post:{self.post.id}", seconds=30)
        accrue_playlist_royalties_for_date(timezone.now().date())
        users = set(RoyaltyEntry.objects.filter(kind=RoyaltyEntry.KIND_ACCRUAL).values_list("user__username", flat=True))
        self.assertEqual(users, {"ann", "ben"})


class GatesOnPostsAndLessons(TestCase):
    def setUp(self):
        from .models import profile_for
        self.author = User.objects.create_user(username="gauth", password="pw")
        self.adult = User.objects.create_user(username="gadult", password="pw")
        self.noage = User.objects.create_user(username="gnoage", password="pw")
        p = profile_for(self.adult); p.birthday = "1990-01-01"; p.verified_18plus = True; p.save()
        # LessonZ's own adult-verification gate (Profile.verified_18plus) is a
        # BLANKET check, separate from the per-offer age RANGE gate this test
        # exercises (gates={"age": [21, None]}). `gnoage` needs to clear the
        # blanket check and still have no declared birthday, so it's the
        # specific 21+ gate that refuses them, not the blanket one.
        np = profile_for(self.noage)
        np.verified_18plus = True
        np.save(update_fields=["verified_18plus"])

    def test_restricted_post_join_respects_gates(self):
        post = Post.objects.create(author=self.author, title="VIP", visibility="restricted",
                                   gates={"age": [21, None]})
        self.client.force_login(self.noage)
        r = self.client.post(f"/api/economy/postz/{post.id}/join/", {}, "application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["gate"], "age")
        self.client.force_login(self.adult)
        self.assertEqual(self.client.post(f"/api/economy/postz/{post.id}/join/", {}, "application/json").status_code, 200)

    def test_lesson_booking_respects_gates(self):
        from apps.lessonz.models import LessonOffer
        offer = LessonOffer.objects.create(teacher=self.author, skill="bars", title="Bars 101",
                                           gates={"age": [21, None]})
        self.client.force_login(self.noage)
        r = self.client.post("/api/lessonz/bookings/", {"offer": offer.id, "method": "remote"}, "application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["gate"], "age")

    def test_new_collab_deals_split_by_rating_unless_worth_is_chosen(self):
        from .models import CollabDeal
        other = User.objects.create_user(username="gpart", password="pw")
        self.client.force_login(self.author)
        base = {"title": "Song", "currency": "money",
                "participants": [{"username": "gauth", "worth_cents": 0}, {"username": "gpart", "worth_cents": 0}]}
        r = self.client.post("/api/economy/collab/", base, "application/json")
        self.assertIn(r.status_code, (200, 201), r.content)
        self.assertEqual(CollabDeal.objects.latest("id").split_mode, "rating")
        self.client.post("/api/economy/collab/", {**base, "split_mode": "worth"}, "application/json")
        self.assertEqual(CollabDeal.objects.latest("id").split_mode, "worth")
