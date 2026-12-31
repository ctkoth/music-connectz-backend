"""BoardZ: votes, answers, polls, marks, notices, files and a card for anything made here."""
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.economy.models import Block, BoardPost, Notification, Post, Upload, Wallet
from apps.economy.test_boardz import member

B = "/api/economy/boardz/"


class Case(TestCase):
    def setUp(self):
        self.a, self.ca = member("ann")
        self.b, self.cb = member("bobby")

    def post(self, c, url, code=201, **body):
        r = c.post(B + url, body, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.json()

    def thread(self, c=None, title="Which mic?", **kw):
        return self.post(c or self.ca, "gear/", title=title, **{"body": "Under $200.", **kw})["id"]

    def reply(self, c, tid, body="SM57", **kw):
        return self.post(c, f"thread/{tid}/", body=body, **kw)["id"]

    def read(self, c, tid):
        return c.get(f"{B}thread/{tid}/").json()

    def list(self, c, key="gear", **q):
        return c.get(B + key + "/", q).json()["threads"]


class VotesAndOrder(Case):
    def test_a_vote_sorts_and_is_never_your_own(self):
        one, two = self.thread(title="First one"), self.thread(title="Second one")
        self.post(self.ca, f"post/{one}/vote/", 403, value=1)
        self.assertEqual(self.post(self.cb, f"post/{one}/vote/", 200, value=1), {"id": one, "score": 1, "my_vote": 1})
        self.assertEqual([t["id"] for t in self.list(self.cb, sort="top")], [one, two])
        self.assertEqual([t["id"] for t in self.list(self.cb, sort="new")], [two, one])
        self.assertEqual(self.post(self.cb, f"post/{one}/vote/", 200, value=0)["score"], 0)
        self.post(self.cb, f"post/{one}/vote/", 400, value=5)

    def test_votes_pay_nobody(self):
        t = self.thread()
        before = list(Wallet.objects.order_by("id").values_list("energy", "spinaz"))
        self.post(self.cb, f"post/{t}/vote/", 200, value=1)
        self.reply(self.cb, t)
        self.assertEqual(list(Wallet.objects.order_by("id").values_list("energy", "spinaz")), before)

    def test_unanswered_and_the_lists_that_cross_boards(self):
        quiet, busy = self.thread(title="Quiet one"), self.thread(title="Busy one")
        self.reply(self.cb, busy)
        self.assertEqual([t["id"] for t in self.list(self.ca, sort="unanswered")], [quiet])
        self.assertEqual([t["id"] for t in self.list(self.cb, "mine")], [busy])
        self.cb.patch(f"{B}thread/{quiet}/", {"saved": True}, format="json")
        self.assertEqual([t["id"] for t in self.list(self.cb, "saved")], [quiet])
        self.assertEqual(self.list(self.ca, "saved"), [])
        self.assertEqual(self.cb.get(B + "gear/", {"sort": "hot"}).status_code, 400)

    def test_a_longer_list_costs_no_more_queries(self):
        def cost():
            with CaptureQueriesContext(connection, ) as q:
                self.list(self.cb)
            return len(q)
        self.reply(self.cb, self.thread())
        few = cost()
        for i in range(8):
            self.reply(self.cb, self.thread(title=f"Thread {i} here"))
        self.assertEqual(cost(), few)


class Replies(Case):
    def test_an_answer_to_an_answer_and_a_deleted_one_keeps_its_place(self):
        t = self.thread()
        r = self.reply(self.cb, t)
        self.reply(self.ca, t, "Thanks", reply_to=r)
        self.assertEqual(self.cb.delete(f"{B}post/{r}/").status_code, 200)
        got = self.read(self.ca, t)["replies"]
        self.assertEqual([(x["body"], x["user"], x["deleted"]) for x in got], [("", "", True), ("Thanks", "ann", False)])
        self.post(self.ca, f"thread/{t}/", 409, body="More", reply_to=r)         # the one it answers is gone
        other = self.reply(self.cb, self.thread(title="Another one"))
        self.post(self.ca, f"thread/{t}/", 409, body="Wrong thread", reply_to=other)

    def test_an_edit_is_marked_and_only_the_author_makes_it(self):
        t = self.thread()
        self.assertEqual(self.cb.patch(f"{B}post/{t}/", {"body": "x"}, format="json").status_code, 404)
        r = self.ca.patch(f"{B}post/{t}/", {"title": "Which mic now?", "body": "Under $300."}, format="json").json()
        self.assertEqual((r["title"], r["body"], bool(r["edited_at"])), ("Which mic now?", "Under $300.", True))
        self.assertEqual(self.ca.patch(f"{B}post/{t}/", {"body": ""}, format="json").status_code, 400)

    def test_the_asker_picks_the_answer_and_the_owner_closes(self):
        t = self.thread()
        r = self.reply(self.cb, t)
        patch = lambda c, **b: c.patch(f"{B}thread/{t}/", b, format="json").status_code
        self.assertEqual((patch(self.cb, answer=r), patch(self.ca, answer=t), patch(self.ca, answer=r)), (403, 400, 200))
        self.assertTrue(self.list(self.cb)[0]["answered"])
        self.assertEqual(patch(self.ca, locked=True), 403)
        self.a.is_staff = True
        self.a.save()
        self.assertEqual(patch(self.ca, locked=True), 200)
        self.post(self.cb, f"thread/{t}/", 409, body="Late")

    def test_new_since_you_last_looked(self):
        t = self.thread()
        self.reply(self.cb, t)
        self.assertEqual(self.list(self.ca)[0]["new"], 1)
        self.assertTrue(self.read(self.ca, t)["replies"][0]["new"])
        self.assertEqual(self.list(self.ca)[0]["new"], 0)
        self.assertEqual(self.list(self.cb)[0]["new"], 0)                       # your own is never new


class Telling(Case):
    def notes(self, u):
        return list(Notification.objects.filter(user=u, kind="board_reply").order_by("id").values_list("text", "item_id"))

    def test_the_people_it_is_for_are_told_once_until_they_look(self):
        t = self.thread()
        r = self.reply(self.cb, t)
        self.reply(self.cb, t, "And a stand")
        self.assertEqual(self.notes(self.a), [("@bobby replied to your thread: Which mic?", f"board:{t}:{r}")])
        self.read(self.ca, t)                                                   # reading it clears the notice
        self.assertFalse(Notification.objects.filter(user=self.a, kind="board_reply", read=False).exists())
        self.ca.patch(f"{B}thread/{t}/", {"follow": False}, format="json")
        self.reply(self.cb, t, "One more")
        self.assertEqual(len(self.notes(self.a)), 1)

    def test_a_name_that_cannot_be_told_says_the_same_thing_whatever_the_reason(self):
        kid, _ = member("kiddo", minor=True)
        wall, _ = member("walled")
        Block.objects.create(blocker=wall, blocked=self.a)
        r = self.post(self.ca, "gear/", title="Hello there", body="@kiddo @walled @nobodyhere @bobby")
        self.assertEqual(r["untold"], [f"@{n} can't be told about this one." for n in ("kiddo", "walled", "nobodyhere")])
        self.assertEqual((len(self.notes(self.b)), self.notes(kid), self.notes(wall)), (1, [], []))


class Polls(Case):
    def test_the_counts_show_after_you_vote_and_not_who(self):
        t = self.thread(poll={"options": ["SM57", "SM58"], "days": 3})
        self.assertEqual([o["votes"] for o in self.read(self.cb, t)["thread"]["poll"]["options"]], [None, None])
        self.post(self.cb, f"thread/{t}/poll/", 200, choice=0)
        got = self.post(self.cb, f"thread/{t}/poll/", 200, choice=1)            # changed, not added
        self.assertEqual(([o["votes"] for o in got["options"]], got["total"], got["mine"]), ([0, 1], 1, 1))
        self.assertNotIn("bobby", str(got))
        p = BoardPost.objects.get(pk=t)
        p.poll["closes_at"] = (timezone.now() - timedelta(minutes=1)).isoformat()
        p.save()
        self.post(self.ca, f"thread/{t}/poll/", 409, choice=0)
        self.assertEqual([o["votes"] for o in self.read(self.ca, t)["thread"]["poll"]["options"]], [0, 1])

    def test_a_poll_needs_different_answers(self):
        for bad in ({"options": ["one"]}, {"options": ["a", "A"]}, {"options": ["a", "b"], "days": 5}):
            self.post(self.ca, "gear/", 400, title="Pick one now", poll=bad)


class WhatCanGoOn(Case):
    def test_only_your_own_files(self):
        up = Upload.objects.create(user=self.a, name="take.wav", content_type="audio/wav", size_bytes=4)
        up.file.save("take.wav", ContentFile(b"RIFF"))
        from apps.economy.media import stable_media_url
        url = f"/api/economy/media/{up.id}/take.wav"
        t = self.thread(items=[{"type": "image", "url": "https://evil.test" + url}])     # our own address is kept, never the one sent
        self.assertEqual(self.read(self.cb, t)["thread"]["items"], [{"type": "audio", "url": "http://testserver" + stable_media_url(up), "title": "take.wav"}])
        self.post(self.cb, "gear/", 400, title="Not mine at all", items=[{"url": url}])
        self.post(self.ca, "gear/", 400, title="From elsewhere", items=[{"url": "https://evil.test/x.png"}])

    def test_somebody_elses_work_by_its_card_and_they_are_told(self):
        p = Post.objects.create(author=self.b, title="Night drive")
        t = self.thread(body="", about=f"post:{p.id}")
        card = self.read(self.ca, t)["thread"]["about"]
        self.assertEqual((card["title"], card["by"], card["path"]), ("Night drive", "bobby", f"/p/{p.id}"))
        self.assertIn("put your work on a board", Notification.objects.get(user=self.b, kind="board_reply").text)
        p.visibility = "private"
        p.save()
        self.assertIsNone(self.read(self.ca, t)["thread"]["about"])             # it stops being shown when it stops being open
        self.post(self.cb, "gear/", 400, title="My private one", about=f"post:{p.id}")

    def test_a_hidden_a_teens_and_an_anonymous_work_are_all_the_same_no(self):
        kid, _ = member("kiddo", minor=True)
        wall, _ = member("walled")
        Block.objects.create(blocker=wall, blocked=self.a)
        ids = [Post.objects.create(author=u, title="x", **kw).id for u, kw in ((kid, {}), (wall, {}), (self.b, {"anonymous": True}))]
        said = {self.post(self.ca, "gear/", 400, title="Look at this", about=f"post:{i}")["detail"] for i in [*ids, 999999]}
        self.assertEqual(len(said), 1)


class Search(Case):
    def test_words_and_names_across_threads_and_replies(self):
        t = self.thread(title="Ribbon mics", body="Royer or cheaper")
        self.reply(self.cb, t, "Try a used Royer one day")
        hit = lambda q: [(r["reply"], r["user"]) for r in self.cb.get(B + "search/", {"q": q}).json()["results"]]
        self.assertEqual(sorted(hit("royer")), [(False, "ann"), (True, "bobby")])
        self.assertEqual(hit("royer @bobby"), [(True, "bobby")])
        self.assertEqual((hit("royer nothing"), hit(""), hit("a")), ([], [], []))
        Block.objects.create(blocker=self.a, blocked=self.b)
        self.assertEqual(hit("ribbon"), [])
