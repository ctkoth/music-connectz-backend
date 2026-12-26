"""A post populates a release — nothing gets retyped.

The four slots a post carries ARE the four assets a distributor asks for:
the lyrics, the song, the music video and the cover art. What's left is only
what a post genuinely can't know — the date, the ISRC, the explicit flag.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Post, Release, TIER_STATZ, membership_for, profile_for

User = get_user_model()
PW = "hunter2hunter2"
RELEASES = "/api/economy/distributez/releases/"

AUDIO = {"url": "/u/song.mp3", "type": "audio", "title": "song", "lyrics": ""}
VIDEO = {"url": "/u/clip.mp4", "type": "video", "title": "clip", "lyrics": ""}
COVER = {"url": "/u/cover.png", "type": "image", "title": "cover", "lyrics": ""}
SCRIPT = {"url": "", "type": "text", "title": "script", "lyrics": "rain on the roof"}


class ReleaseBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="maker", password=PW)
        m = membership_for(self.user)
        m.tier = TIER_STATZ
        m.save(update_fields=["tier", "updated_at"])
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def make_post(self, items=(AUDIO, VIDEO, COVER, SCRIPT), **kw):
        r = self.client.post("/api/economy/postz/",
                             {"title": "Midnight", "genre": "Trap",
                              "items": list(items), **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def distribute(self, pk):
        return self.client.post(f"/api/economy/postz/{pk}/distribute/", {}, format="json")


class AutoPopulateTests(ReleaseBase):
    def test_the_four_slots_become_the_four_assets(self):
        r = self.distribute(self.make_post())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["audio_url"], "/u/song.mp3")     # the song
        self.assertEqual(r.data["video_url"], "/u/clip.mp4")     # the music video
        self.assertEqual(r.data["artwork_url"], "/u/cover.png")  # the cover
        self.assertEqual(r.data["lyrics"], "rain on the roof")   # the txt lyrics

    def test_the_title_and_genre_come_across_too(self):
        r = self.distribute(self.make_post())
        self.assertEqual(r.data["title"], "Midnight")
        self.assertEqual(r.data["genre"], "Trap")

    def test_the_artist_name_is_the_members_display_name(self):
        p = profile_for(self.user)
        p.display_name = "K-Oth"
        p.save(update_fields=["display_name"])
        r = self.distribute(self.make_post())
        self.assertEqual(r.data["artist_name"], "K-Oth")

    def test_it_falls_back_to_the_username_when_there_is_no_display_name(self):
        r = self.distribute(self.make_post())
        self.assertEqual(r.data["artist_name"], "maker")

    def test_a_complete_post_is_ready_with_nothing_missing(self):
        r = self.distribute(self.make_post())
        self.assertEqual(r.data["missing"], [])
        self.assertTrue(r.data["ready"])
        self.assertEqual(r.data["status"], Release.STATUS_READY)

    def test_the_release_points_back_at_the_post(self):
        pk = self.make_post()
        r = self.distribute(pk)
        self.assertEqual(r.data["source_post"]["id"], pk)
        # Posts live in PostZ at their own address — not SocialiZeZ.
        self.assertEqual(r.data["source_post"]["open_in"], "postz")
        self.assertEqual(r.data["source_post"]["url"], f"/p/{pk}")


class SaysWhatIsMissingTests(ReleaseBase):
    def test_no_cover_art_is_named_before_anyone_sends_it(self):
        # Every store rejects a release with no artwork, and learning that from
        # the distributor tomorrow is the worst place to learn it.
        r = self.distribute(self.make_post(items=(AUDIO,)))
        self.assertIn("cover art", r.data["missing"])
        self.assertFalse(r.data["ready"])
        self.assertEqual(r.data["status"], Release.STATUS_DRAFT)

    def test_no_song_is_named_too(self):
        r = self.distribute(self.make_post(items=(COVER,)))
        self.assertIn("the song itself", r.data["missing"])

    def test_the_preview_answers_before_anything_is_created(self):
        # So a Distribute button can say what it will still need, rather than
        # creating a draft to find out.
        pk = self.make_post(items=(AUDIO,))
        r = self.client.get(f"/api/economy/postz/{pk}/distribute/")
        self.assertFalse(r.data["exists"])
        self.assertIn("cover art", r.data["release"]["missing"])
        self.assertEqual(Release.objects.count(), 0)

    def test_submitting_an_incomplete_release_is_refused_by_name(self):
        pk = self.make_post(items=(AUDIO,))
        rel = self.distribute(pk).data
        r = self.client.post(f"{RELEASES}{rel['id']}/submit/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("cover art", r.data["detail"])
        self.assertIn("cover art", r.data["missing"])


class OneReleasePerPostTests(ReleaseBase):
    def test_pressing_distribute_twice_returns_the_same_release(self):
        pk = self.make_post()
        first = self.distribute(pk)
        second = self.distribute(pk)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(Release.objects.count(), 1)

    def test_repopulating_does_not_overwrite_an_edit(self):
        # The post is where the assets come from, not an authority over what
        # someone fixed on the release afterwards.
        pk = self.make_post()
        rel = self.distribute(pk).data
        self.client.patch(f"{RELEASES}{rel['id']}/", {"title": "Midnight (Radio Edit)"},
                          format="json")
        again = self.distribute(pk)
        self.assertEqual(again.data["title"], "Midnight (Radio Edit)")

    def test_a_gap_left_on_the_release_is_filled_on_the_next_pass(self):
        pk = self.make_post(items=(AUDIO,))
        rel = self.distribute(pk).data
        self.assertFalse(rel["artwork_url"])
        Post.objects.filter(pk=pk).update(items=[AUDIO, COVER])
        again = self.distribute(pk)
        self.assertEqual(again.data["artwork_url"], "/u/cover.png")
        self.assertTrue(again.data["ready"])


class TheFieldsAPostCannotKnowTests(ReleaseBase):
    def test_date_isrc_and_explicit_are_editable(self):
        rel = self.distribute(self.make_post()).data
        r = self.client.patch(f"{RELEASES}{rel['id']}/",
                              {"release_date": "2026-09-01", "isrc": "USRC17607839",
                               "explicit": True}, format="json")
        self.assertEqual(r.data["release_date"], "2026-09-01")
        self.assertEqual(r.data["isrc"], "USRC17607839")
        self.assertTrue(r.data["explicit"])

    def test_a_bad_date_is_refused_in_plain_words(self):
        rel = self.distribute(self.make_post()).data
        r = self.client.patch(f"{RELEASES}{rel['id']}/", {"release_date": "next tuesday"},
                              format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("YYYY-MM-DD", r.data["detail"])


class SubmittedIsFinalTests(ReleaseBase):
    def submitted(self):
        rel = self.distribute(self.make_post()).data
        r = self.client.post(f"{RELEASES}{rel['id']}/submit/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_submitting_stamps_the_time(self):
        s = self.submitted()
        self.assertEqual(s["status"], Release.STATUS_SUBMITTED)
        self.assertTrue(s["submitted_at"])

    def test_a_sent_release_cannot_be_deleted_or_resent(self):
        s = self.submitted()
        self.assertEqual(self.client.delete(f"{RELEASES}{s['id']}/").status_code, 409)
        self.assertEqual(self.client.post(f"{RELEASES}{s['id']}/submit/", {},
                                          format="json").status_code, 409)

    def test_but_it_stays_editable_because_stores_accept_changes(self):
        # Refusing every edit after release would be stricter than the shops
        # we send to, which take an updated cover and corrected lyrics for
        # years afterwards.
        s = self.submitted()
        r = self.client.patch(f"{RELEASES}{s['id']}/",
                              {"title": "Midnight (Radio Edit)", "artwork_url": "/u/new.png"},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["title"], "Midnight (Radio Edit)")
        self.assertEqual(r.data["status"], Release.STATUS_SUBMITTED)   # still out


class MineOnlyTests(ReleaseBase):
    def test_i_cannot_distribute_someone_elses_post(self):
        other = User.objects.create_user(username="stranger", password=PW)
        post = Post.objects.create(author=other, title="theirs")
        self.assertEqual(self.distribute(post.pk).status_code, 404)

    def test_the_list_is_mine_and_states_what_a_release_requires(self):
        self.distribute(self.make_post())
        r = self.client.get(RELEASES)
        self.assertEqual(len(r.data["releases"]), 1)
        self.assertEqual(r.data["ready"], 1)
        self.assertIn("cover art", r.data["required"])

    def test_dropping_a_release_leaves_the_post_up(self):
        pk = self.make_post()
        rel = self.distribute(pk).data
        r = self.client.delete(f"{RELEASES}{rel['id']}/")
        self.assertTrue(r.data["deleted"])
        self.assertTrue(Post.objects.filter(pk=pk).exists())


class QuotaAndQueueTests(ReleaseBase):
    """How many a calendar month, what one more costs, and the owner's queue."""

    def ready_release(self):
        # These tests are about the MONTHLY release quota. Each release needs a post, and a post spends one of the
        # day's submissions (3 / 6 / 12), so the day's count is cleared between them rather than made part of the story.
        from apps.economy.models import DailySubmission
        DailySubmission.objects.filter(user=self.user).delete()
        return self.distribute(self.make_post()).data

    def test_free_sends_three_a_month_and_is_told_before_and_after(self):
        m = membership_for(self.user); m.tier = "free"; m.save(update_fields=["tier", "updated_at"])
        q = self.client.get(RELEASES).data["quota"]
        self.assertEqual((q["per_month"], q["left"], q["next_per_month"]), (3, 3, 6))
        for _ in range(3):
            rel = self.ready_release()
            self.assertEqual(self.client.post(f"{RELEASES}{rel['id']}/submit/", {}, format="json").status_code, 200)
        second = self.ready_release()
        r = self.client.post(f"{RELEASES}{second['id']}/submit/", {}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.data["quota"]["left"], 0)
        self.assertEqual(Release.objects.get(pk=second["id"]).status, Release.STATUS_READY)

    def test_the_ladder_is_3_6_and_statz_and_the_owner_are_uncapped(self):
        for tier, cap in (("free", 3), ("premium", 6), ("statz", None)):
            m = membership_for(self.user); m.tier = tier; m.save(update_fields=["tier", "updated_at"])
            self.assertEqual(self.client.get(RELEASES).data["quota"]["per_month"], cap, tier)
        m = membership_for(self.user); m.tier = "debug"; m.save(update_fields=["tier", "updated_at"])
        self.assertIsNone(self.client.get(RELEASES).data["quota"]["per_month"])

    def over_the_count(self):
        """Premium with this month's six already sent, one more ready."""
        from django.utils import timezone
        m = membership_for(self.user); m.tier = "premium"; m.save(update_fields=["tier", "updated_at"])
        for i in range(6):
            Release.objects.create(user=self.user, title=f"r{i}", status=Release.STATUS_SUBMITTED, submitted_at=timezone.now())
        return self.ready_release()["id"]

    def send(self, pk, **body):
        return self.client.post(f"{RELEASES}{pk}/submit/", body, format="json")

    def money(self, cents=None):
        from apps.economy.models import Wallet, wallet_for
        wallet_for(self.user)
        if cents is not None:
            Wallet.objects.filter(user=self.user).update(money_cents=cents)
        return Wallet.objects.get(user=self.user).money_cents

    def test_past_six_premium_pays_five_dollars_and_is_told_first(self):
        from apps.economy.models import Transaction
        pk = self.over_the_count()
        self.money(1200)
        d = self.client.get(RELEASES).data
        self.assertEqual((d["quota"]["left"], d["quota"]["extra_cents"], d["quota"]["next_unlimited"], d["balance_cents"]), (0, 500, True, 1200))
        r = self.send(pk)                                       # no price agreed: nothing moves
        self.assertEqual((r.status_code, r.data["extra_cents"], self.money()), (402, 500, 1200))
        self.assertEqual(self.send(pk, pay_cents=100).status_code, 402)
        r = self.send(pk, pay_cents=500)
        self.assertEqual((r.status_code, r.data["paid_cents"], self.money()), (200, 500, 700))
        self.assertEqual(self.send(pk, pay_cents=500).status_code, 409)     # pressed twice: sent once, charged once
        self.assertEqual(self.money(), 700)
        self.assertEqual(Transaction.objects.filter(user=self.user, app_key="distributez").values_list("amount", flat=True).get(), -500)

    def test_the_seventh_on_premium_and_the_fourth_on_free_are_shown_statz_with_its_price(self):
        self.over_the_count()
        quota = lambda: self.client.get(RELEASES).data["quota"]
        self.assertEqual(quota()["statz"], {"cents": 1050, "then_cents": 1050, "target": "membershipz-founding"})
        with self.settings(STRIPE_SECRET_KEY="sk_test_x"):
            m = membership_for(self.user); m.last_payment_ref, m.last_payment_kind = "sub_1", "premium_month"; m.save()
            self.assertEqual(quota()["statz"], {"cents": 350, "then_cents": 1050, "target": "membershipz-upgrade"})     # the difference
        m.tier = "free"; m.save()
        self.assertEqual(quota()["statz"]["cents"], 1050)
        Release.objects.filter(user=self.user, title__in=["r0", "r1", "r2", "r3"]).delete()
        self.assertIsNone(quota()["statz"])                      # room left: nothing is sold

    def test_too_little_in_the_wallet_sends_nothing_and_takes_nothing(self):
        pk = self.over_the_count()
        self.money(499)
        r = self.send(pk, pay_cents=500)
        self.assertEqual((r.status_code, r.data["balance_cents"], self.money()), (402, 499, 499))
        self.assertEqual(Release.objects.get(pk=pk).status, Release.STATUS_READY)

    def test_inside_the_six_nothing_is_ever_taken(self):
        m = membership_for(self.user); m.tier = "premium"; m.save(update_fields=["tier", "updated_at"])
        self.money(1000)
        r = self.send(self.ready_release()["id"], pay_cents=500)
        self.assertEqual((r.status_code, r.data["paid_cents"], self.money()), (200, 0, 1000))

    def test_past_three_free_pays_ten(self):
        pk = self.over_the_count()
        m = membership_for(self.user); m.tier = "free"; m.save(update_fields=["tier", "updated_at"])
        self.money(1000)
        r = self.send(pk, pay_cents=500)                        # Premium's price isn't theirs
        self.assertEqual((r.status_code, r.data["extra_cents"], self.money()), (402, 1000, 1000))
        self.assertEqual((self.send(pk, pay_cents=1000).status_code, self.money()), (200, 0))

    def test_statz_never_pays_and_never_runs_out(self):
        pk = self.over_the_count()
        m = membership_for(self.user); m.tier = "statz"; m.save(update_fields=["tier", "updated_at"])
        for i in range(8):
            Release.objects.create(user=self.user, title=f"s{i}", status=Release.STATUS_SUBMITTED)
        self.money(1000)
        self.assertEqual((self.send(pk).status_code, self.money()), (200, 1000))

    def test_the_list_says_what_submitting_actually_does(self):
        self.assertIn("RoyaltieZ", self.client.get(RELEASES).data["how_it_works"])

    def test_the_owner_is_told_and_sees_the_queue_and_nobody_else_does(self):
        from apps.economy.models import Notification
        owner = User.objects.create_user(username="koth", password=PW, is_staff=True, is_superuser=True)
        rel = self.ready_release()
        self.client.post(f"{RELEASES}{rel['id']}/submit/", {}, format="json")
        self.assertTrue(Notification.objects.filter(user=owner, item_id=f"release:{rel['id']}").exists())
        self.assertEqual(self.client.get("/api/economy/distributez/queue/").status_code, 403)
        c = APIClient(); c.force_authenticate(owner)
        rows = c.get("/api/economy/distributez/queue/").data["releases"]
        self.assertEqual([(r["id"], r["username"]) for r in rows], [(rel["id"], "maker")])


class MyPostsFeedTests(ReleaseBase):
    def test_mine_lists_only_my_posts(self):
        pk = self.make_post()
        other = User.objects.create_user(username="other", password=PW)
        c = APIClient(); c.force_authenticate(other)
        c.post("/api/economy/postz/", {"title": "Theirs", "genre": "Trap", "items": [AUDIO]}, format="json")
        ids = [p["id"] for p in self.client.get("/api/economy/postz/?mine=1").data["posts"]]
        self.assertEqual(ids, [pk])
