"""Messages that arrive at once: the number that moves, typing, and attaching what you made."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import models as E

User = get_user_model()
M = "/api/economy/messages/"


class Base(TestCase):
    def setUp(self):
        self.ann, self.bob, self.cat = (User.objects.create_user(username=n, password="hunter2hunter2") for n in ("ann", "bob", "cat"))
        for u in (self.ann, self.bob, self.cat):
            E.wallet_for(u)
            E.Wallet.objects.filter(user=u).update(energy=100)

    def api(self, u):
        c = APIClient()
        c.force_authenticate(u)
        return c

    def do(self, u, path, body=None, method="post"):
        with self.captureOnCommitCallbacks(execute=True):
            r = getattr(self.api(u), method)(M + path, body or {}, format="json")
        self.assertLess(r.status_code, 300, r.data)
        return r.data

    def n(self, u, **more):
        return self.api(u).post(M + "pulse/", more, format="json").data["n"]


class PulseTests(Base):
    def test_everything_somebody_can_see_moves_it(self):
        m = self.do(self.ann, "", {"to": "bob", "body": "hey"})
        steps = [lambda: self.do(self.bob, "?with=ann", method="get"), lambda: self.do(self.bob, f"{m['id']}/react/", {"mood": "love"}),
                 lambda: self.do(self.bob, f"{m['id']}/react/", {"mood": ""}), lambda: self.do(self.ann, "", {"edit_id": m["id"], "body": "hey!"}),
                 lambda: self.do(self.ann, f"{m['id']}/pin/", {"pinned": True}), lambda: self.do(self.ann, f"{m['id']}/", method="delete")]
        for i, step in enumerate(steps):
            a, b = self.n(self.ann), self.n(self.bob)
            step()
            self.assertGreater(self.n(self.ann), a, i)
            self.assertGreater(self.n(self.bob), b, i)
        self.assertEqual(self.n(self.cat), 0)

    def test_looking_again_moves_nothing(self):
        self.do(self.ann, "", {"to": "bob", "body": "hey"})
        self.do(self.bob, "?with=ann", method="get")
        was = self.n(self.ann), self.n(self.bob)
        self.do(self.bob, "?with=ann", method="get")
        self.assertEqual((self.n(self.ann), self.n(self.bob)), was)

    def test_a_group_moves_for_who_is_in_it(self):
        chat = E.GroupChat.objects.create(name="Trio", owner=self.ann, adult_group=True)
        for u, s in ((self.ann, E.GroupChatMember.JOINED), (self.bob, E.GroupChatMember.JOINED), (self.cat, E.GroupChatMember.INVITED)):
            E.GroupChatMember.objects.create(chat=chat, user=u, state=s, joined_at=timezone.now())
        was = [self.n(u) for u in (self.ann, self.bob, self.cat)]
        m = self.do(self.ann, f"chats/{chat.id}/", {"body": "hi both"})
        self.do(self.bob, f"chats/{chat.id}/m/{m['id']}/", {"react": "fire"})
        now = [self.n(u) for u in (self.ann, self.bob, self.cat)]
        self.assertEqual([now[0] - was[0], now[1] - was[1], now[2] - was[2]], [2, 2, 0])
        # Typing in a group is for who is in it.
        self.api(self.bob).post(M + "pulse/", {"chat": chat.id, "typing": True}, format="json")
        self.assertEqual(self.api(self.ann).post(M + "pulse/", {"chat": chat.id}, format="json").data["typing"], ["bob"])
        self.assertEqual(self.api(self.cat).post(M + "pulse/", {"chat": chat.id}, format="json").data["typing"], [])

    def test_typing_is_said_to_the_one_person_and_runs_out(self):
        self.api(self.bob).post(M + "pulse/", {"with": "ann", "typing": True}, format="json")
        say = lambda u, w: self.api(u).post(M + "pulse/", {"with": w}, format="json").data["typing"]  # noqa: E731
        self.assertEqual((say(self.ann, "bob"), say(self.ann, "cat"), say(self.cat, "bob")), (["bob"], [], []))
        E.Profile.objects.update_or_create(user=self.bob, defaults={"dm_read_receipts": False})
        self.assertEqual(say(self.ann, "bob"), [])
        E.Profile.objects.filter(user=self.bob).update(dm_read_receipts=True)
        E.Block.objects.create(blocker=self.ann, blocked=self.bob)
        self.assertEqual(say(self.ann, "bob"), [])
        E.Block.objects.all().delete()
        E.ChatPulse.objects.filter(user=self.bob).update(typing_at=timezone.now() - timedelta(seconds=9))
        self.assertEqual(say(self.ann, "bob"), [])

    def test_asking_is_cheap_and_junk_is_nothing(self):
        self.do(self.ann, "", {"to": "bob", "body": "hey"})
        c = self.api(self.ann)
        with CaptureQueriesContext(connection) as q:
            c.post(M + "pulse/", {"with": "bob"}, format="json")
        self.assertLessEqual(len(q), 3)
        for bad in ({"chat": "x"}, {"chat": 999}, {"with": "nobody"}, {"with": ["a"]}, {"typing": True}, []):
            self.assertEqual(c.post(M + "pulse/", bad, format="json").data["typing"], [], bad)


class AttachTests(Base):
    def test_what_you_made_is_there_to_send(self):
        p = E.Post.objects.create(author=self.ann, title="Night drive", visibility="public")
        E.Post.objects.create(author=self.ann, title="Secret", visibility="private")
        E.Post.objects.create(author=self.bob, title="Not mine", visibility="public")
        o = E.Opportunity.objects.create(owner=self.ann, title="Need a drummer", skill="drumz", pay="free", up_since=timezone.now())
        E.Opportunity.objects.create(owner=self.ann, title="Closed one", skill="drumz", pay="free", up_since=timezone.now(), status="closed")
        u = E.Upload.objects.create(user=self.ann, name="hook.wav", content_type="audio/wav", size_bytes=9, file="uploads/1/hook.wav")
        E.Upload.objects.create(user=self.ann, name="run.exe", content_type="application/x-msdownload", size_bytes=9, file="uploads/1/run.exe")
        d = self.do(self.ann, "attach/", method="get")
        self.assertEqual(({t["item"] for t in d["things"]}, [f["title"] for f in d["files"]]), ({f"post:{p.id}", f"job:{o.id}"}, ["hook.wav"]))
        self.assertEqual([t["title"] for t in self.do(self.ann, "attach/?q=drum", method="get")["things"]], ["Need a drummer"])
        m = self.do(self.ann, "", {"to": "bob", "about": f"job:{o.id}", "items": [{"url": d["files"][0]["url"]}]})
        self.assertEqual((m["about"]["title"], m["items"][0]["title"]), ("Need a drummer", u.name))

    def test_lessons_and_notes_go_as_cards(self):
        from apps.economy.itemcards import cards
        from apps.lessonz.models import LessonPost
        up = LessonPost.objects.create(teacher=self.ann, title="Ten riffs", skill="guitarz", is_active=True)
        down = LessonPost.objects.create(teacher=self.ann, title="Draft", skill="guitarz", is_active=False)
        got = cards([f"lesson:{up.id}", f"lesson:{down.id}"], self.bob)
        self.assertEqual([c["path"] for c in got.values()], [f"/l/c{up.id}"])
