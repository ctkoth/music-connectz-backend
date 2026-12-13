"""Parcel Primate wave 2: segments of your followers, and an A/B subject line with an honest verdict."""
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (TIER_PREMIUM, CollabDeal, CollabParticipant, Follow, Membership, Message, ParcelCampaign,
                     ParcelClick, Post, SocialComment)
from .parcel import AB_MIN_EACH, _segments, ab_verdict, variant_of

User = get_user_model()
URL = "/api/economy/parcel/"


def user(name):
    return User.objects.create_user(name, f"{name}@e.com", "pw12345!")


class SegmentTests(TestCase):
    def setUp(self):
        self.me = user("seg_me")
        self.old, self.new, self.talker, self.partner = (user(n) for n in ("seg_old", "seg_new", "seg_talk", "seg_part"))
        for u in (self.old, self.new, self.talker, self.partner):
            Follow.objects.create(follower=u, following=self.me)
        Follow.objects.filter(follower__in=[self.old, self.talker, self.partner]).update(
            created_at=timezone.now() - timedelta(days=90))
        post = Post.objects.create(author=self.me, title="t", visibility="public")
        SocialComment.objects.create(user=self.talker, item_id=f"post:{post.id}", body="love it")
        self.stranger = user("seg_stranger")            # comments and collabs but does not follow
        SocialComment.objects.create(user=self.stranger, item_id=f"post:{post.id}", body="hi")
        deal = CollabDeal.objects.create(initiator=self.me, title="d")
        for u in (self.me, self.partner, self.stranger):
            CollabParticipant.objects.get_or_create(deal=deal, user=u)

    def test_each_segment_is_a_slice_of_followers(self):
        s = _segments(self.me)
        self.assertEqual(s["new"], {self.new.id})
        self.assertEqual(s["commenters"], {self.talker.id})
        self.assertEqual(s["collaborators"], {self.partner.id})
        for k, v in s.items():
            self.assertNotIn(self.stranger.id, v, k)
            self.assertLessEqual(v, s["followers"], k)

    def test_old_comments_and_cancelled_deals_do_not_count(self):
        SocialComment.objects.update(created_at=timezone.now() - timedelta(days=40))
        CollabDeal.objects.update(status="cancelled")
        s = _segments(self.me)
        self.assertEqual((s["commenters"], s["collaborators"]), (set(), set()))

    def test_get_describes_every_audience_and_counts_it(self):
        c = APIClient(); c.force_authenticate(self.me)
        g = c.get(URL).data
        self.assertEqual([a["key"] for a in g["audience_info"]],
                         ["followers", "fans", "friends", "new", "commenters", "collaborators"])
        self.assertEqual((g["audiences"]["new"], g["audiences"]["commenters"], g["audiences"]["collaborators"]), (1, 1, 1))

    def test_a_segment_send_reaches_only_it(self):
        Membership.objects.create(user=self.me, tier=TIER_PREMIUM)
        c = APIClient(); c.force_authenticate(self.me)
        r = c.post(URL, {"subject": "s", "body": "b", "channels": ["message"], "audience": "commenters"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(list(Message.objects.values_list("recipient_id", flat=True)), [self.talker.id])


class ABTests(TestCase):
    def setUp(self):
        self.me = user("ab_me")
        Membership.objects.create(user=self.me, tier=TIER_PREMIUM)
        self.fans = [user(f"ab_f{i}") for i in range(40)]
        Follow.objects.bulk_create([Follow(follower=f, following=self.me) for f in self.fans])
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def send(self, **kw):
        return self.c.post(URL, {"subject": "Subject A", "subject_b": "Subject B", "body": "go https://example.com/x",
                                 "channels": ["post", "message"], **kw}, format="json")

    def test_each_person_gets_their_variant_and_the_post_gets_a(self):
        r = self.send()
        self.assertEqual(r.status_code, 201, r.data)
        cid = r.data["campaign"]["id"]
        vc = ParcelCampaign.objects.get(id=cid).variant_counts
        self.assertEqual(vc["a"] + vc["b"], 40)
        self.assertTrue(vc["a"] and vc["b"])
        for m in Message.objects.all():
            want = "Subject B" if variant_of(cid, m.recipient_id) == "b" else "Subject A"
            self.assertTrue(m.body.startswith(f"📣 {want}"))
        self.assertEqual(Post.objects.get().title, "Subject A")

    def test_results_split_clicks_by_variant(self):
        cid = self.send().data["campaign"]["id"]
        b_fan = next(f for f in self.fans if variant_of(cid, f.id) == "b")
        dm = Message.objects.get(recipient=b_fan).body
        self.client.get(re.search(r"/api/economy/parcel/c/[^/]+/", dm).group(0))
        ab = self.c.get(URL).data["history"][0]["results"]["ab"]
        by = {v["key"]: v for v in ab["variants"]}
        self.assertEqual((by["a"]["people"], by["b"]["people"]), (0, 1))
        self.assertEqual(ab["verdict"], "too_few")       # 40 people split in two is under AB_MIN_EACH each
        self.assertIsNone(ab["leader"])
        self.assertEqual(ParcelClick.objects.count(), 1)

    def test_post_only_cannot_ab_and_a_b_equal_to_a_is_no_test(self):
        self.assertEqual(self.send(channels=["post"]).status_code, 400)
        r = self.send(subject_b="Subject A")
        self.assertEqual(r.data["campaign"]["subject_b"], "")
        self.assertNotIn("ab", r.data["campaign"]["results"])

    def test_drafts_keep_subject_b_and_preview_shows_both(self):
        r = self.send(action="draft")
        self.assertEqual(r.data["campaign"]["subject_b"], "Subject B")
        p = self.c.post(f"{URL}preview/", {"subject": "A", "subject_b": "B", "body": "x", "channels": ["message"]},
                        format="json").data
        self.assertEqual((p["message"].split("\n")[0], p["message_b"].split("\n")[0]), ("📣 A", "📣 B"))

    def test_the_split_is_about_half_and_fixed(self):
        picks = [variant_of(7, u) for u in range(2000)]
        self.assertTrue(900 < picks.count("b") < 1100)
        self.assertEqual(picks, [variant_of(7, u) for u in range(2000)])


class VerdictTests(TestCase):
    def test_too_few_no_difference_and_ahead(self):
        self.assertEqual(ab_verdict(AB_MIN_EACH - 1, 5, 100, 1)["verdict"], "too_few")
        self.assertEqual(ab_verdict(100, 10, 100, 12)["verdict"], "no_clear_difference")
        v = ab_verdict(200, 10, 200, 40)
        self.assertEqual((v["verdict"], v["leader"]), ("ahead", "b"))
        self.assertEqual(ab_verdict(100, 0, 100, 0)["verdict"], "no_clear_difference")
