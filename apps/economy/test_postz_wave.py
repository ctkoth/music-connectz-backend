"""PostZ against X, Instagram and SoundCloud: a feed that can be followed, searched and read to the end, polls, posts
that wait for their time, saved posts, answers and mentions in comments."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from . import catalog, postdrafts, postpoll, postz
from .models import (Block, DailySubmission, Follow, Membership, Notification, Post, PostDraft, PostPollVote, PostSave,
                     Profile, SocialComment, wallet_for)

FEED = "/api/economy/postz/"
DRAFTS = "/api/economy/postz/drafts/"


def member(name, tier="free"):
    u = get_user_model().objects.create_user(name, f"{name}@x.com", "pw-Strong-123!")
    Membership.objects.update_or_create(user=u, defaults={"tier": tier})
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def soon(**kw):
    return (timezone.now() + timedelta(**(kw or {"hours": 2}))).isoformat()


class Base(TestCase):
    def setUp(self):
        self.ann, self.a = member("ann")
        self.ben, self.b = member("ben")

    def titles(self, c, qs=""):
        return [p["title"] for p in c.get(f"{FEED}?{qs}").json()["posts"]]


class FeedTests(Base):
    def test_following_shows_only_people_you_follow_and_never_an_anonymous_one(self):
        cat, _ = member("cat")
        Follow.objects.create(follower=self.ann, following=self.ben)
        Post.objects.create(author=self.ben, title="bens")
        Post.objects.create(author=self.ben, title="bens secret", anonymous=True)
        Post.objects.create(author=cat, title="cats")
        self.assertEqual(self.titles(self.a, "feed=following"), ["bens"])
        self.assertIn("bens secret", self.titles(self.a))

    def test_every_post_can_be_reached_once(self):
        Post.objects.bulk_create([Post(author=self.ben, title=f"t{i}") for i in range(23)])
        with mock.patch.object(postz, "WINDOW", 10):
            for sort in ("new", "hot", "top"):
                seen, nxt = [], {"w": 0, "offset": 0}
                while nxt:
                    d = self.a.get(FEED, {"sort": sort, "limit": 4, **nxt}).json()
                    seen += [p["title"] for p in d["posts"]]
                    nxt = d["next"]
                self.assertEqual(len(seen), 23, sort)
                self.assertEqual(len(set(seen)), 23, sort)

    def test_a_private_post_of_mine_comes_once_and_only_to_me(self):
        Post.objects.create(author=self.ann, title="mine only", visibility="private")
        self.assertEqual(self.titles(self.a), ["mine only"])
        self.assertEqual(self.titles(self.b), [])
        self.assertEqual(self.titles(self.a, "w=1"), [])

    def test_search(self):
        Post.objects.create(author=self.ben, title="Night Drive", description="a slow #trap one", genre="R&B")
        Post.objects.create(author=self.ann, title="Morning")
        Post.objects.create(author=self.ben, title="Hidden name", anonymous=True)
        for q, want in {"night": ["Night Drive"], "drive slow": ["Night Drive"], "#trap": ["Night Drive"], "@ben": ["Night Drive"],
                        "ben": ["Night Drive"], "night morning": [], "r&b": ["Night Drive"], "hidden": ["Hidden name"]}.items():
            got = [p["title"] for p in self.a.get(FEED, {"q": q, "sort": "new"}).json()["posts"]]
            self.assertEqual(got, want, q)

    def test_a_block_hides_named_posts_and_leaves_anonymous_ones(self):
        Post.objects.create(author=self.ben, title="named")
        Post.objects.create(author=self.ben, title="unnamed", anonymous=True)
        Block.objects.create(blocker=self.ann, blocked=self.ben)
        self.assertEqual(self.titles(self.a), ["unnamed"])
        Block.objects.all().delete()
        Block.objects.create(blocker=self.ben, blocked=self.ann)
        self.assertEqual(self.titles(self.a), ["unnamed"])

    def test_a_boost_leads_the_main_feed_and_nothing_else(self):
        Post.objects.create(author=self.ben, title="older paid night", boosted_until=timezone.now() + timedelta(hours=2))
        Post.objects.create(author=self.ben, title="newer night")
        self.assertEqual(self.titles(self.a, "sort=new")[0], "older paid night")
        self.assertEqual(self.titles(self.a, "sort=new&q=night")[0], "newer night")

    def test_mine_is_every_one_of_mine(self):
        Post.objects.bulk_create([Post(author=self.ann, title=f"t{i}") for i in range(130)])
        self.assertEqual(len(self.titles(self.a, "mine=1")), 130)

    def test_the_cost_does_not_grow_with_polls_and_saves(self):
        def cost():
            with CaptureQueriesContext(connection, ) as q:
                self.a.get(FEED)
            return len(q)
        poll = {"options": ["a", "b"], "closes_at": soon(days=1)}
        for i in range(2):
            PostSave.objects.create(user=self.ann, post=Post.objects.create(author=self.ben, title=f"p{i}", poll=poll))
        self.a.get(FEED)
        two = cost()
        for i in range(20):
            PostSave.objects.create(user=self.ann, post=Post.objects.create(author=self.ben, title=f"q{i}", poll=poll))
        self.assertEqual(cost(), two)

    def test_saved(self):
        p = Post.objects.create(author=self.ben, title="keep")
        Post.objects.create(author=self.ben, title="other")
        url = f"{FEED}{p.id}/save/"
        self.assertEqual(self.a.post(url, {"saved": True}, format="json").json(), {"id": p.id, "saved": True})
        self.a.post(url, {"saved": True}, format="json")
        self.assertEqual(self.titles(self.a, "feed=saved"), ["keep"])
        self.assertEqual(self.titles(self.b, "feed=saved"), [])
        self.assertTrue(self.a.get(FEED, {"q": "keep"}).json()["posts"][0]["saved"])
        self.assertEqual(self.a.post(url, {"saved": "yes"}, format="json").status_code, 400)
        Post.objects.filter(pk=p.id).update(visibility="private")
        self.assertEqual(self.titles(self.a, "feed=saved"), [])
        self.assertEqual(self.a.post(url, {"saved": False}, format="json").json()["saved"], False)
        self.assertEqual(self.a.post(url, {"saved": True}, format="json").status_code, 404)
        self.assertFalse(Notification.objects.filter(user=self.ben, actor=self.ann).exists())


class WordsTests(Base):
    def test_statz_writes_as_much_as_they_like_and_nothing_is_cut(self):
        _u, c = member("stan", "statz")
        r = c.post(FEED, {"title": "long", "description": "x" * 9000}, format="json")
        self.assertEqual(len(r.json()["description"]), 9000)
        r = c.post(FEED, {"edit_id": r.json()["id"], "title": "long", "description": "y" * 9500}, format="json")
        self.assertEqual(len(r.json()["description"]), 9500)

    def test_over_the_plan_is_said_and_posts_nothing(self):
        r = self.a.post(FEED, {"title": "long", "description": "x" * (catalog.limits_for("free")["char_limit"] + 1)}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Post.objects.exists())

    def test_a_refused_post_costs_nothing(self):
        w = wallet_for(self.ann)
        w.energy = 50
        w.save()
        with mock.patch.object(postz, "post_cost_cents", return_value=(20, [])):
            r = self.a.post(FEED, {"title": "c", "derived": {"id": 999, "kind": "cover"}}, format="json")
            self.assertEqual(r.status_code, 400)
            r = self.a.post(FEED, {"title": "c", "poll": {"options": ["one"]}}, format="json")
            self.assertEqual(r.status_code, 400)
        w.refresh_from_db()
        self.assertEqual(w.energy, 50)


class PollTests(Base):
    def poll(self, **kw):
        r = self.b.post(FEED, {"title": "Which hook?", "poll": {"options": ["A", "B", "C"], "days": 1}, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def vote(self, c, pid, choice):
        return c.post(f"{FEED}{pid}/poll/", {"choice": choice}, format="json")

    def test_counts_show_after_a_vote_and_a_vote_can_move(self):
        p = self.poll()
        before = self.a.get(FEED).json()["posts"][0]["poll"]
        self.assertEqual([o["votes"] for o in before["options"]], [None] * 3)
        got = self.vote(self.a, p["id"], 1).json()
        self.assertEqual(([o["votes"] for o in got["options"]], got["mine"]), ([0, 1, 0], 1))
        got = self.vote(self.a, p["id"], 0).json()
        self.assertEqual(([o["votes"] for o in got["options"]], got["total"]), ([1, 0, 0], 1))
        # The author can't see how it's going before voting either.
        mine = self.b.get(FEED).json()["posts"][0]["poll"]
        self.assertEqual((mine["total"], mine["options"][0]["votes"]), (1, None))

    def test_closed_shows_everybody_and_takes_no_vote(self):
        p = self.poll()
        self.vote(self.a, p["id"], 2)
        row = Post.objects.get(pk=p["id"])
        row.poll["closes_at"] = (timezone.now() - timedelta(minutes=1)).isoformat()
        row.save()
        self.assertEqual(self.vote(self.a, p["id"], 0).status_code, 409)
        self.assertEqual(self.b.get(FEED).json()["posts"][0]["poll"]["options"][2]["votes"], 1)

    def test_refusals(self):
        p = self.poll()
        for bad in (3, -1, True, "1", None):
            self.assertEqual(self.vote(self.a, p["id"], bad).status_code, 400, bad)
        Post.objects.filter(pk=p["id"]).update(visibility="private")
        self.assertEqual(self.vote(self.a, p["id"], 1).status_code, 404)
        self.assertEqual(self.vote(self.a, 9999, 1).status_code, 404)
        self.assertFalse(PostPollVote.objects.exists())

    def test_an_edit_cannot_change_the_answers(self):
        p = self.poll()
        r = self.b.post(FEED, {"edit_id": p["id"], "title": "New", "poll": {"options": ["X", "Y"], "days": 1}}, format="json")
        self.assertEqual([o["text"] for o in r.json()["poll"]["options"]], ["A", "B", "C"])

    def test_the_public_page_does_not_break_on_one(self):
        p = self.poll()
        self.vote(self.a, p["id"], 1)
        r = APIClient().get(f"/api/economy/postz/{p['id']}/")
        self.assertEqual((r.status_code, r.json()["poll"]["total"], r.json()["poll"]["options"][1]["votes"]), (200, 1, None))


class DraftTests(Base):
    def keep(self, c=None, payload=None, **kw):
        return (c or self.a).post(DRAFTS, {"payload": payload or {"title": "Later", "description": "words"}, **kw}, format="json")

    def due(self, pk):
        PostDraft.objects.filter(pk=pk).update(post_at=timezone.now() - timedelta(minutes=1))

    def test_nobody_sees_one_until_it_goes_out_and_then_it_is_an_ordinary_post(self):
        r = self.keep(payload={"title": "Later", "poll": {"options": ["A", "B"], "days": 1}}, post_at=soon())
        pk = r.json()["saved"]["id"]
        self.assertEqual(self.titles(self.b), [])
        self.assertEqual(postdrafts.send_due(), 0)
        self.due(pk)
        self.assertEqual(self.titles(self.b), ["Later"])          # somebody else looking is what sends it
        self.assertFalse(PostDraft.objects.exists())
        p = Post.objects.get()
        self.assertEqual(p.author, self.ann)
        self.assertGreater(p.poll["closes_at"], (timezone.now() + timedelta(hours=23)).isoformat())
        self.assertTrue(Notification.objects.filter(user=self.ann, item_id=f"post:{p.id}").exists())
        self.assertEqual(postdrafts.send_due(), 0)

    def test_the_command(self):
        self.due(self.keep(post_at=soon()).json()["saved"]["id"])
        call_command("send_scheduled_posts", stdout=mock.Mock())
        self.assertEqual(Post.objects.count(), 1)

    def test_a_draft_with_no_time_never_goes_out(self):
        self.keep()
        self.assertEqual(postdrafts.send_due(), 0)

    def test_one_that_can_not_go_out_comes_back_with_the_reason(self):
        pk = self.keep(payload={"title": "Track", "media_url": "/api/economy/media/1/a.mp3", "media_type": "audio"},
                       post_at=soon()).json()["saved"]["id"]
        self.due(pk)
        with mock.patch.object(postz, "submissions_used_today", return_value=999):
            self.assertEqual(postdrafts.send_due(), 0)
        d = self.a.get(DRAFTS).json()
        self.assertEqual((len(d["scheduled"]), len(d["drafts"])), (0, 1))
        self.assertIn("limit reached", d["drafts"][0]["note"])
        self.assertEqual(Notification.objects.filter(user=self.ann, item_id="postz:drafts").count(), 1)
        self.assertEqual(postdrafts.send_due(), 0)
        self.assertFalse(Post.objects.exists())

    def test_a_crash_while_posting_loses_nothing(self):
        pk = self.keep(post_at=soon()).json()["saved"]["id"]
        self.due(pk)
        with mock.patch.object(postz, "create_post", side_effect=RuntimeError("boom")), self.assertLogs("apps.economy.postdrafts", "ERROR"):
            self.assertEqual(postdrafts.send_due(), 0)
        self.assertTrue(PostDraft.objects.filter(pk=pk, post_at=None).exists())

    def test_the_plan_says_how_many_wait_and_takes_none_away(self):
        cap = catalog.limits_for("free")["scheduled_posts"]
        for _ in range(cap):
            self.assertEqual(self.keep(post_at=soon()).status_code, 200)
        r = self.keep(post_at=soon())
        self.assertEqual((r.status_code, r.json()["at_limit"]), (402, True))
        self.assertEqual(self.keep().status_code, 200)
        first = PostDraft.objects.filter(post_at__isnull=False).first()
        r = self.a.put(f"{DRAFTS}{first.id}/", {"post_at": soon(hours=5)}, format="json")
        self.assertEqual((r.status_code, r.json()["used"]), (200, cap))

    def test_times(self):
        for bad in ("nonsense", "2027-13-40T10:00:00Z", soon(minutes=1), soon(days=200), "2027-01-10T10:00:00"):
            self.assertEqual(self.keep(post_at=bad).status_code, 400, bad)
        self.assertFalse(PostDraft.objects.exists())

    def test_what_is_kept(self):
        for bad in ({}, {"title": " "}, {"title": "a", "media_url": "blob:http://x/1"}, {"title": "a", "poll": {"options": ["one"]}}, "x"):
            self.assertEqual(self.a.post(DRAFTS, {"payload": bad}, format="json").status_code, 400, bad)
        got = self.keep(payload={"title": "t", "score": {"score": 10}, "coach_token": "x", "author": "ben"}).json()["saved"]["payload"]
        self.assertEqual(set(got), {"title", "description"})
        self.assertEqual(self.keep(payload={"description": "no title"}, post_at=soon()).status_code, 400)

    def test_only_your_own(self):
        pk = self.keep().json()["saved"]["id"]
        for m, kw in (("put", {"payload": {"title": "x"}}), ("delete", {}), ("post", {})):
            self.assertEqual(getattr(self.b, m)(f"{DRAFTS}{pk}/", kw, format="json").status_code, 404)
        self.b.post(FEED, {"title": "x", "draft_id": pk}, format="json")
        self.assertTrue(PostDraft.objects.filter(pk=pk).exists())
        self.assertEqual(self.b.get(DRAFTS).json()["drafts"], [])

    def test_post_now_and_posting_it_from_the_composer(self):
        pk = self.keep(post_at=soon()).json()["saved"]["id"]
        r = self.a.post(f"{DRAFTS}{pk}/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["post"]["title"], r.json()["used"]), (201, "Later", 0))
        pk = self.keep(post_at=soon()).json()["saved"]["id"]
        self.a.post(FEED, {"title": "Changed", "draft_id": pk}, format="json")
        self.assertFalse(PostDraft.objects.exists())

    def test_anonymous_on_a_plan_without_it_is_said_when_scheduling(self):
        r = self.keep(payload={"title": "x", "anonymous": True}, post_at=soon())
        self.assertEqual(r.status_code, 400)
        self.assertIn("Premium", r.json()["detail"])


class CommentTests(Base):
    def setUp(self):
        super().setUp()
        self.cat, self.c = member("cat")
        self.p = Post.objects.create(author=self.ben, title="song")
        Post.objects.filter(pk=self.p.pk).update(created_at=timezone.now() - timedelta(hours=1))
        self.item = f"post:{self.p.id}"

    def say(self, c, body, **kw):
        return c.post("/api/economy/social/comment/", {"item": self.item, "body": body, **kw}, format="json")

    def told(self, u, words):
        return Notification.objects.filter(user=u, text__contains=words).count()

    def test_an_answer_sits_under_the_comment_and_tells_its_writer(self):
        first = self.say(self.a, "great hook here").json()["comments"][0]
        r = self.say(self.c, "agreed on that", reply_to=first["id"]).json()
        ans = next(c for c in r["comments"] if c["user"] == "cat")
        self.assertEqual((ans["parent"], ans["mine"], r["comments_total"]), (first["id"], True, 2))
        self.assertEqual(self.told(self.ann, "replied to your comment"), 1)
        # An answer to an answer stays under the same comment, and tells the one it answers.
        r = self.say(self.a, "and the bridge", reply_to=ans["id"]).json()
        self.assertEqual(sorted(c["parent"] or 0 for c in r["comments"]), [0, first["id"], first["id"]])
        self.assertEqual(self.told(self.cat, "replied to your comment"), 1)

    def test_answering_one_that_is_gone_posts_nothing(self):
        for bad in (9999, "x"):
            self.assertEqual(self.say(self.a, "hello there", reply_to=bad).status_code, 404)
        other = SocialComment.objects.create(user=self.ann, item_id="post:77", body="elsewhere")
        self.assertEqual(self.say(self.a, "hello there", reply_to=other.id).status_code, 404)

    def test_take_your_own_back_and_the_answers_stay(self):
        first = self.say(self.a, "great hook here").json()["comments"][0]["id"]
        self.say(self.c, "agreed on that", reply_to=first)
        kill = lambda c: c.post("/api/economy/social/comment/", {"item": self.item, "comment_id": first, "delete": True}, format="json")
        self.assertEqual(kill(self.c).status_code, 404)
        left = kill(self.a).json()["comments"]
        self.assertEqual([(c["user"], c["parent"]) for c in left], [("cat", None)])

    def test_a_name_in_a_comment_or_a_post_is_told_once(self):
        self.say(self.a, "listen to this @cat and @ben and @nobody")
        self.assertEqual(self.told(self.cat, "mentioned you in a comment"), 1)
        self.assertEqual(self.told(self.ben, "mentioned you"), 0)       # already told somebody commented
        self.a.post(FEED, {"title": "for @cat", "description": "made with @ben @ben"}, format="json")
        self.assertEqual(self.told(self.cat, "mentioned you in a post"), 1)
        self.assertEqual(self.told(self.ben, "mentioned you in a post"), 1)

    def test_nobody_is_told_across_a_block_or_an_age_group_or_from_a_private_post(self):
        Block.objects.create(blocker=self.cat, blocked=self.ann)
        Profile.objects.update_or_create(user=self.ben, defaults={"birthday": (timezone.now() - timedelta(days=15 * 365)).date()})
        self.a.post(FEED, {"title": "hey @cat @ben"}, format="json")
        self.b.post(FEED, {"title": "secret @cat", "visibility": "private"}, format="json")
        self.assertEqual(Notification.objects.filter(text__contains="mentioned you").count(), 0)

    def test_the_writer_of_an_anonymous_post_is_never_named_by_answering(self):
        Post.objects.filter(pk=self.p.pk).update(anonymous=True)
        first = self.say(self.a, "who wrote this").json()["comments"][0]["id"]
        self.say(self.b, "a friend of @cat", reply_to=first)
        self.assertEqual(self.told(self.cat, "mentioned"), 0)
        n = Notification.objects.get(user=self.ann, text__contains="replied to your comment")
        self.assertEqual(n.actor, None)
        self.assertNotIn("ben", n.text)


class SpendsNothingTests(TestCase):
    def test_the_new_modules_touch_no_wallet(self):
        import inspect

        from . import mentionz
        for m in (postdrafts, postpoll, mentionz):
            src = inspect.getsource(m)
            for word in ("award_", "spend_", "wallet", "log_resource"):
                self.assertNotIn(word, src, f"{m.__name__}: {word}")
