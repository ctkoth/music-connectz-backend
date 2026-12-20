from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.economy import newpost_notify as nn
from apps.economy.models import Block, Notification, Post, profile_for

U = get_user_model()


def post(author, **kw):
    return Post.objects.create(author=author, title=kw.pop("title", "My song"), visibility=kw.pop("visibility", "public"), **kw)


class NewPostTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user("author", password="x")
        self.b = U.objects.create_user("bee", password="x")
        self.c = U.objects.create_user("cee", password="x")

    def got(self, u):
        return Notification.objects.filter(user=u, kind="newpost").exclude(text__startswith="Your post").count()

    def test_the_author_is_told_their_post_is_live_with_its_link(self):
        p = post(self.a); nn.announce(p)
        n = Notification.objects.get(user=self.a, kind="newpost")
        self.assertEqual(n.item_id, f"post:{p.pk}")
        self.assertTrue(n.text.startswith("Your post is live"))
        self.assertTrue(Notification.objects.filter(user=self.b, item_id=f"post:{p.pk}").exists())

    def test_every_other_member_is_told_and_the_author_is_not(self):
        self.assertEqual(nn.announce(post(self.a)), 2)
        self.assertEqual((self.got(self.b), self.got(self.c), self.got(self.a)), (1, 1, 0))

    def test_only_public_and_never_anonymous(self):
        self.assertEqual(nn.announce(post(self.a, visibility="restricted")), 0)
        self.assertEqual(nn.announce(post(self.a, anonymous=True)), 0)
        self.assertEqual(self.got(self.b), 0)

    def test_blocks_and_the_age_wall_are_respected(self):
        Block.objects.create(blocker=self.b, blocked=self.a)
        p = profile_for(self.c); p.birthday = timezone.now().date().replace(year=timezone.now().year - 14); p.save()
        self.assertEqual(nn.announce(post(self.a)), 0)

    def test_a_posting_spree_is_one_entry_until_it_is_read(self):
        nn.announce(post(self.a)); nn.announce(post(self.a, title="again"))
        self.assertEqual(self.got(self.b), 1)
        Notification.objects.filter(user=self.b).update(read=True)
        nn.announce(post(self.a, title="third"))
        self.assertEqual(self.got(self.b), 2)

    def test_a_big_platform_only_tells_followers(self):
        from apps.economy.models import Follow
        Follow.objects.create(follower=self.b, following=self.a)
        orig = nn.BROADCAST_MAX; nn.BROADCAST_MAX = 1
        try:
            self.assertEqual(nn.announce(post(self.a)), 1)
        finally:
            nn.BROADCAST_MAX = orig
        self.assertEqual((self.got(self.b), self.got(self.c)), (1, 0))

    def test_push_is_off_by_default_and_it_costs_nothing(self):
        from apps.economy.push import KINDS
        self.assertFalse(KINDS["newpost"][1])
        import inspect
        for w in ("award_spinaz", "spend_spinaz", "award_energy"):
            self.assertNotIn(w, inspect.getsource(nn))


class OtherAppsTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user("host", password="x")
        self.b = U.objects.create_user("bee", password="x")
        self.c = U.objects.create_user("cee", password="x")

    def test_a_thing_made_in_another_app_tells_everyone_with_its_target(self):
        self.assertEqual(nn.announce_item(self.a, "@host is hosting a battle: x", "battle:7", own_text="Your battle is open: x"), 2)
        self.assertEqual(Notification.objects.get(user=self.b, kind="newpost").item_id, "battle:7")
        self.assertEqual(Notification.objects.get(user=self.a, kind="newpost").text, "Your battle is open: x")

    def test_a_collab_tells_only_the_members_named_on_it(self):
        self.assertEqual(nn.announce_item(self.a, "@host started a collab with you: x", "collab:1", own_text="Your collab is started: x", to=[self.b]), 1)
        self.assertEqual(Notification.objects.filter(user=self.c, kind="newpost").count(), 0)

    def test_different_kinds_from_one_author_do_not_collapse_into_each_other(self):
        nn.announce_item(self.a, "battle", "battle:1"); nn.announce_item(self.a, "playlist", "playlist:1")
        self.assertEqual(Notification.objects.filter(user=self.b, kind="newpost").count(), 2)
