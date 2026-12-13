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

    def comment_result(self, user, text="a proper comment, more than twenty characters", post=None):
        """Make a real comment, then hand it to the promotion as the view does. Returns the result dict."""
        from .models import SocialComment
        post = post or self.post
        made = SocialComment.objects.create(user=user, item_id=f"post:{post.pk}", body=text)
        res = promoz.on_action_result(user, f"post:{post.pk}", "comment", "1.2.3.4", len(text), text, made.pk)
        res["comment"] = made
        return res

    def comment(self, user, text="a proper comment, more than twenty characters"):
        """The 🍥 RESERVED for the comment (a comment is held, so nothing is paid until release)."""
        return self.comment_result(user, text)["held"]

    def release(self, minutes=promoz.HOLD_MINUTES + 1):
        PromoPayout.objects.filter(state="held").update(release_at=timezone.now() - timedelta(minutes=1))
        return promoz.release_due()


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
        self.assertEqual(coins(self.fan), 1)          # the comment is HELD: only the listen has paid
        self.assertEqual(self.comment(self.fan, "and a second comment, about something else"), 0)
        self.release()
        self.assertEqual(coins(self.fan), 3)
        c = PromoCampaign.objects.get()
        self.assertEqual(c.left, 197)
        self.assertEqual(c.budget - c.left, coins(self.fan))   # a transfer: nothing was created

    def test_the_comment_answer_says_what_is_held_not_paid(self):
        Post.objects.filter(pk=self.post.pk).update(created_at=timezone.now() - timedelta(hours=1))
        r = self.as_(self.fan).post("/api/economy/social/comment/", {"item": f"post:{self.post.pk}",
                                    "body": "a proper comment, more than twenty characters"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data.get("promo_held"), 2)
        self.assertEqual(r.data.get("promo_hold_minutes"), promoz.HOLD_MINUTES)
        self.assertNotIn("promo_paid", r.data)        # nothing has been paid yet, and the answer does not claim it
        self.assertEqual(coins(self.fan), 0)
        r = self.as_(self.fan).post("/api/economy/social/comment/", {"item": f"post:{self.post.pk}",
                                    "body": "another comment, again well over twenty characters"}, format="json")
        self.assertNotIn("promo_held", r.data)        # already counted once: nothing is claimed
        self.release()
        self.assertEqual(coins(self.fan), 2)

    def test_a_comment_that_is_not_a_comment_reserves_nothing_and_says_why(self):
        for text, bit in (("aaaaaaaaaaaaaaaaaaaaaaaa", "words"), ("asdf asdf asdf asdf asdf", "filler")):
            res = self.comment_result(self.fan, text)
            self.assertEqual((res["paid"], res["held"]), (0, 0))
            self.assertIn(bit, res["why"])
        self.assertEqual(PromoCampaign.objects.get().left, 200)      # no budget was reserved
        first = self.comment_result(self.fan, "love the bounce on this one, properly")
        self.assertEqual(first["held"], 2)
        # repeating is checked per member (two people may both say "love this track"); the same member repeating is caught, in any case
        other = User.objects.create_user("copier", "c2@x.test", PW)
        give(other, 0)
        self.assertEqual(self.comment_result(other, "love the bounce on this one, properly")["held"], 2)
        again = self.comment_result(self.fan, "Love the bounce on this one, properly")
        self.assertEqual(again["held"], 0)

    def test_a_removed_comment_never_pays_and_its_budget_comes_back(self):
        res = self.comment_result(self.fan)
        self.assertEqual(PromoCampaign.objects.get().left, 198)
        res["comment"].delete()
        self.assertEqual(self.release(), 1)
        self.assertEqual(coins(self.fan), 0)
        self.assertEqual(PromoCampaign.objects.get().left, 200)
        self.assertEqual(PromoPayout.objects.get().state, "void")

    def test_nothing_is_released_before_the_hold_ends_and_never_twice(self):
        self.comment(self.fan)
        self.assertEqual(promoz.release_due(), 0)
        self.assertEqual(coins(self.fan), 0)
        self.assertEqual(self.release(), 1)
        self.assertEqual(self.release(), 0)
        self.assertEqual(coins(self.fan), 2)

    def test_the_promoter_can_decline_a_held_comment_and_only_a_held_one(self):
        self.comment(self.fan)
        st = self.as_(self.author).get(f"/api/economy/postz/{self.post.pk}/promote/").data
        held = st["held_comments"]
        self.assertEqual((len(held), held[0]["user"], held[0]["amount"]), (1, "fan", 2))
        self.assertIn("proper comment", held[0]["body"])
        pid = held[0]["id"]
        # a stranger cannot decline it
        r = self.as_(self.fan).post(f"/api/economy/postz/{self.post.pk}/promote/decline/", {"payout": pid}, format="json")
        self.assertEqual(r.status_code, 404)
        r = self.as_(self.author).post(f"/api/economy/postz/{self.post.pk}/promote/decline/", {"payout": pid}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(PromoCampaign.objects.get().left, 200)
        self.assertEqual(coins(self.fan), 0)
        self.assertEqual(self.release(), 0)                            # nothing left to pay
        self.assertEqual(self.as_(self.author).post(f"/api/economy/postz/{self.post.pk}/promote/decline/",
                                                    {"payout": pid}, format="json").status_code, 409)
        from .models import SocialComment
        self.assertEqual(SocialComment.objects.filter(user=self.fan).count(), 1)   # the comment itself stays
        # and the next member sees how many were declined before they comment
        other = User.objects.create_user("later", "l@x.test", PW)
        card = promoz.promos_for([self.post], other)[self.post.pk]
        self.assertEqual((card["comments_declined"], card["comments_total"]), (1, 1))

    def test_declining_after_the_campaign_closed_hands_the_budget_to_the_promoter(self):
        self.comment(self.fan)
        before = coins(self.author)
        c = PromoCampaign.objects.get()
        promoz.close(c, PromoCampaign.STOPPED)                         # hands back `left` (198), not the held 2
        self.assertEqual(coins(self.author), before + 198)
        pid = PromoPayout.objects.get().pk
        ok, _ = promoz.decline(self.author, self.post, pid)
        self.assertTrue(ok)
        self.assertEqual(coins(self.author), before + 200)             # the held 2 came back too: nothing was lost

    def test_deleting_the_post_returns_what_was_held(self):
        self.comment(self.fan)
        before = coins(self.author)
        self.post.delete()
        self.assertEqual(coins(self.author), before + 200)
        self.assertEqual(coins(self.fan), 0)

    def test_held_counts_toward_the_daily_ceiling_and_a_void_one_does_not(self):
        self.comment(self.fan)
        self.assertEqual(promoz._earned_today(self.fan), 2)
        PromoPayout.objects.update(state="void")
        self.assertEqual(promoz._earned_today(self.fan), 0)

    def test_the_owner_reads_held_apart_from_paid(self):
        self.listen(self.fan)
        self.comment(self.fan)
        c = promoz._campaign_dict(PromoCampaign.objects.get())
        self.assertEqual((c["paid"], c["held"], c["comments"], c["declined"]), (1, 2, 1, 0))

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
