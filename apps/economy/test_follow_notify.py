from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.follow_notify import ALL, FOLLOW_NOTIFY_KINDS, clean_kinds, fan_out
from apps.economy.models import Follow, Notification

User = get_user_model()


class FollowNotifyTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="author_x", password="x-Pass-123")
        self.fan = User.objects.create_user(username="fan_x", password="x-Pass-123")
        self.quiet = User.objects.create_user(username="quiet_x", password="x-Pass-123")
        Follow.objects.create(follower=self.fan, following=self.author)           # default: newpost on
        Follow.objects.create(follower=self.quiet, following=self.author, notify_kinds=[])  # switched off

    def test_new_post_reaches_followers_with_it_on_only(self):
        self.assertEqual(fan_out(self.author, "newpost", "@author_x posted", item_id="post:1"), 1)
        self.assertTrue(Notification.objects.filter(user=self.fan, kind="newpost").exists())
        self.assertFalse(Notification.objects.filter(user=self.quiet).exists())

    def test_never_tells_the_author_themselves(self):
        Follow.objects.create(follower=self.author, following=self.author)  # should be refused by the view; be safe anyway
        fan_out(self.author, "newpost", "x")
        self.assertFalse(Notification.objects.filter(user=self.author).exists())

    def test_blocked_follower_is_not_told(self):
        from apps.economy.models import Block
        Block.objects.create(blocker=self.author, blocked=self.fan)
        fan_out(self.author, "newpost", "x")
        self.assertFalse(Notification.objects.filter(user=self.fan).exists())

    def test_kinds_are_cleaned_and_all_expands(self):
        self.assertEqual(clean_kinds(["bogus", "like", "like"]), ["like"])
        self.assertEqual(clean_kinds([ALL]), list(FOLLOW_NOTIFY_KINDS))

    def test_member_sets_their_switches_through_the_follow_endpoint(self):
        c = APIClient()
        c.force_authenticate(self.quiet)
        r = c.post("/api/economy/follow/", {"username": "author_x", "action": "notify", "kinds": ["newpost", "like"]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["notify_kinds"], ["newpost", "like"])
        self.assertEqual(Follow.objects.get(follower=self.quiet, following=self.author).notify_kinds, ["newpost", "like"])
        r = c.post("/api/economy/follow/", {"username": "author_x", "action": "notify", "kinds": [ALL]}, format="json")
        self.assertEqual(r.data["notify_kinds"], list(FOLLOW_NOTIFY_KINDS))

    def test_cannot_set_switches_without_following(self):
        c = APIClient()
        c.force_authenticate(self.author)
        r = c.post("/api/economy/follow/", {"username": "fan_x", "action": "notify", "kinds": ["newpost"]}, format="json")
        self.assertEqual(r.status_code, 400)


class FollowNotifyActionTests(TestCase):
    """Each wired action reaches the followers who switched that kind on, and only them."""

    def setUp(self):
        self.actor = User.objects.create_user(username="actor_y", password="x-Pass-123")
        self.fan = User.objects.create_user(username="fan_y", password="x-Pass-123")
        self.off = User.objects.create_user(username="off_y", password="x-Pass-123")
        Follow.objects.create(follower=self.fan, following=self.actor, notify_kinds=["newpost", "like", "comment", "rate"])
        Follow.objects.create(follower=self.off, following=self.actor, notify_kinds=["newpost"])

    def test_like_comment_and_rate_fan_out_to_switched_on_followers(self):
        for kind in ("like", "comment", "rate"):
            fan_out(self.actor, kind, f"@actor_y did {kind}", item_id="post:9")
        kinds = set(Notification.objects.filter(user=self.fan).values_list("kind", flat=True))
        self.assertEqual(kinds, {"like", "comment", "rate"})
        self.assertFalse(Notification.objects.filter(user=self.off).exists())

    def test_every_offered_kind_is_now_live(self):
        from apps.economy.follow_notify import FOLLOW_NOTIFY_KINDS
        self.assertEqual({k for k, v in FOLLOW_NOTIFY_KINDS.items() if not v["live"]}, {"partnerz"})
