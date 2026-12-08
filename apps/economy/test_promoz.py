"""Promote a post (promoz.py): a budget that is a TRANSFER, paid only for what the platform saw."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import promoz
from .models import Post, PromoCampaign, PromoPayout, Wallet, wallet_for

User = get_user_model()
PW = "hunter2hunter2"


def coins(u):
    return wallet_for(u).spinaz


def give(u, n):
    w = wallet_for(u)
    w.spinaz = n
    w.save(update_fields=["spinaz"])


class Base(TestCase):
    def setUp(self):
        self.author = User.objects.create_user("promoter", "p@x.test", PW)
        self.fan = User.objects.create_user("fan", "f@x.test", PW)
        self.post = Post.objects.create(author=self.author, title="My track", visibility="public", genre="drill")
        give(self.author, 500)
        give(self.fan, 0)

    def as_(self, u):
        c = APIClient()
        c.force_authenticate(u)
        return c

    def start(self, budget=200, **kw):
        return self.as_(self.author).post(f"/api/economy/postz/{self.post.pk}/promote/",
                                          {"budget": budget, **kw}, format="json")

    def listen(self, user, post=None):
        return promoz.on_action(user, f"post:{(post or self.post).pk}", "listen", "1.2.3.4")

    def comment(self, user, text="a proper comment, more than twenty characters"):
        return promoz.on_action(user, f"post:{self.post.pk}", "comment", "1.2.3.4", len(text))


class StartingTests(Base):
    def test_the_budget_leaves_the_promoter_and_the_price_is_stated_before(self):
        g = self.as_(self.author).get(f"/api/economy/postz/{self.post.pk}/promote/").data
        self.assertTrue(g["can"])
        self.assertEqual((g["min"], g["max"]), (100, 2000))
        self.assertEqual(g["pays"], {"listen": 1, "comment": 2, "comment_min_chars": 20})
        self.assertIn("comes back", g["gain"])
        r = self.start(200)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(coins(self.author), 300)
        c = PromoCampaign.objects.get()
        self.assertEqual((c.budget, c.left), (200, 200))

    def test_a_refused_start_costs_nothing(self):
        self.assertEqual(self.start(50).status_code, 400)
        self.assertEqual(self.start(5000).status_code, 400)
        give(self.author, 150)
        r = self.start(200)
        self.assertEqual(r.status_code, 402)
        self.assertEqual(coins(self.author), 150)
        self.assertFalse(PromoCampaign.objects.exists())

    def test_one_campaign_a_post_and_only_the_author_on_a_public_post(self):
        self.start(100)
        self.assertEqual(self.start(100).status_code, 400)
        r = self.as_(self.fan).post(f"/api/economy/postz/{self.post.pk}/promote/", {"budget": 100}, format="json")
        self.assertEqual(r.status_code, 400)
        private = Post.objects.create(author=self.author, title="p", visibility="private")
        r = self.as_(self.author).post(f"/api/economy/postz/{private.pk}/promote/", {"budget": 100}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("public", r.data["detail"])
        self.assertEqual(coins(self.author), 400)


class PayingTests(Base):
    def setUp(self):
        super().setUp()
        self.start(200)

    def test_a_listen_pays_one_and_a_comment_two_once_each_out_of_the_budget(self):
        self.assertEqual(self.listen(self.fan), 1)
        self.assertEqual(self.listen(self.fan), 0)
        self.assertEqual(self.comment(self.fan), 2)
        self.assertEqual(self.comment(self.fan), 0)
        self.assertEqual(coins(self.fan), 3)
        c = PromoCampaign.objects.get()
        self.assertEqual(c.left, 197)
        self.assertEqual(c.budget - c.left, coins(self.fan))   # a transfer: nothing was created

    def test_the_comment_answer_reports_what_was_actually_paid(self):
        from datetime import timedelta
        from django.utils import timezone
        Post.objects.filter(pk=self.post.pk).update(created_at=timezone.now() - timedelta(hours=1))
        r = self.as_(self.fan).post("/api/economy/social/comment/", {"item": f"post:{self.post.pk}",
                                    "body": "a proper comment, more than twenty characters"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data.get("promo_paid"), 2)
        r = self.as_(self.fan).post("/api/economy/social/comment/", {"item": f"post:{self.post.pk}",
                                    "body": "another comment, again well over twenty characters"}, format="json")
        self.assertNotIn("promo_paid", r.data)   # already paid once: nothing is claimed
        self.assertEqual(coins(self.fan), 2)

    def test_a_short_comment_pays_nothing_and_a_rating_is_never_paid(self):
        self.assertEqual(self.comment(self.fan, "nice"), 0)
        self.assertEqual(promoz.on_action(self.fan, f"post:{self.post.pk}", "rate"), 0)
        self.assertEqual(coins(self.fan), 0)

    def test_the_author_and_a_credited_collaborator_earn_nothing(self):
        self.assertEqual(self.listen(self.author), 0)
        collab = User.objects.create_user("cred", "c@x.test", PW)
        Post.objects.filter(pk=self.post.pk).update(contributors=[{"username": "cred", "slot": "x"}])
        self.assertEqual(self.listen(collab), 0)

    def test_genre_targeting_is_exclusive(self):
        PromoCampaign.objects.update(genres=["jazz"])
        self.assertEqual(self.listen(self.fan), 0)
        from .models import profile_for
        p = profile_for(self.fan)
        p.genres = ["Jazz"]
        p.save()
        self.assertEqual(self.listen(self.fan), 1)

    def test_a_daily_cap_and_an_address_ceiling_hold(self):
        for i in range(promoz.PROMO_PER_IP_DAY + 2):
            u = User.objects.create_user(f"u{i}", f"u{i}@x.test", PW)
            self.listen(u)
        self.assertEqual(PromoPayout.objects.count(), promoz.PROMO_PER_IP_DAY)
        busy = User.objects.create_user("busy", "b@x.test", PW)
        PromoPayout.objects.all().delete()
        PromoCampaign.objects.update(left=100)
        other = Post.objects.create(author=self.author, title="o", visibility="public")
        for i in range(promoz.PROMO_DAILY_EARN_CAP):
            PromoPayout.objects.create(campaign=PromoCampaign.objects.get(), user=busy, kind=f"k{i}"[:8], amount=1)
        self.assertEqual(self.listen(busy), 0)

    def test_it_never_pays_past_what_is_left_and_closes_when_spent(self):
        PromoCampaign.objects.update(left=1)
        self.assertEqual(self.listen(self.fan), 1)
        self.assertEqual(self.comment(self.fan), 0)
        c = PromoCampaign.objects.get()
        self.assertEqual((c.left, c.status), (0, PromoCampaign.SPENT))


class EndingTests(Base):
    def setUp(self):
        super().setUp()
        self.start(200)
        self.listen(self.fan)

    def test_stopping_returns_what_is_unspent_exactly_once(self):
        r = self.as_(self.author).delete(f"/api/economy/postz/{self.post.pk}/promote/")
        self.assertEqual(r.data["returned"], 199)
        self.assertEqual(coins(self.author), 300 + 199)
        self.assertEqual(self.as_(self.author).delete(f"/api/economy/postz/{self.post.pk}/promote/").status_code, 404)
        self.assertEqual(self.listen(User.objects.create_user("late", "l@x.test", PW)), 0)

    def test_an_expired_campaign_refunds_when_the_owner_looks(self):
        PromoCampaign.objects.update(ends_at=timezone.now() - timedelta(minutes=1))
        self.as_(self.author).get("/api/economy/promoz/open/")
        self.assertEqual(coins(self.author), 300 + 199)
        self.assertEqual(PromoCampaign.objects.get().status, PromoCampaign.ENDED)

    def test_deleting_the_post_hands_the_budget_back(self):
        self.post.delete()
        self.assertEqual(coins(self.author), 300 + 199)


class SeenTests(Base):
    def test_a_listener_sees_what_it_pays_on_the_card_and_in_the_open_list(self):
        self.start(200, genres=["drill"])
        self.assertEqual(self.as_(self.fan).get("/api/economy/promoz/open/").data["open"], [])  # genre not declared
        from .models import profile_for
        p = profile_for(self.fan)
        p.genres = ["drill"]
        p.save()
        d = self.as_(self.fan).get("/api/economy/promoz/open/").data
        self.assertEqual(len(d["open"]), 1)
        self.assertIn("you are paid", d["earn_note"])  # worded for the earner, not the promoter
        row = d["open"][0]
        self.assertEqual((row["listen"], row["comment"], row["author"]), (1, 2, "promoter"))
        self.assertEqual(row["open_in"], {"tab": "postz", "target": f"post:{self.post.pk}"})
        feed = self.as_(self.fan).get("/api/economy/postz/").data
        posts = feed["posts"] if isinstance(feed, dict) else feed
        card = next(x for x in posts if x["id"] == self.post.pk)
        self.assertEqual(card["promo"]["listen"], 1)
        self.assertTrue(card["promo"]["eligible"])
        self.assertEqual(self.as_(self.author).get("/api/economy/promoz/open/").data["open"], [])
