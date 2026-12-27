"""MessageZ: group chats, files on a message, search, reading back and taking a message back."""
from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import (Block, Follow, GroupChat, GroupMessage, Message, Notification, Post, Profile, Report,
                                 Upload, Wallet)
from apps.economy.test_boardz import member

U = "/api/economy/messages/"
C = U + "chats/"


class Case(TestCase):
    def setUp(self):
        self.a, self.ca = member("ann")
        self.b, self.cb = member("bobby")
        self.d, self.cd = member("dee")
        for u in (self.b, self.d):
            Follow.objects.create(follower=u, following=self.a)

    def do(self, c, url, code=200, how="post", **body):
        r = getattr(c, how)(url, body, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.json()

    def chat(self, *names, c=None):
        return self.do(c or self.ca, C, 201, name="Band", people=list(names or ["bobby"]))["id"]

    def joined(self, *who):
        pk = self.chat(*[u.username for u, _ in who])
        for _, c in who:
            self.do(c, f"{C}{pk}/answer/", join=True)
        return pk

    def say(self, c, pk, body="hi", code=201, **kw):
        return self.do(c, f"{C}{pk}/", code, body=body, **kw)

    def read(self, c, pk, **q):
        r = c.get(f"{C}{pk}/", q)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def bodies(self, c, pk):
        return [m["body"] for m in self.read(c, pk)["messages"]]

    def upload(self, user, name="take.wav", kind="audio/wav"):
        u = Upload(user=user, name=name, content_type=kind, size_bytes=4)
        u.file.save(name, ContentFile(b"RIFF"))
        return {"url": f"https://evil.example/api/economy/media/{u.id}/{name}"}, u


class Joining(Case):
    def test_being_asked_is_not_being_in(self):
        pk = self.chat("bobby")
        self.say(self.ca, pk, "before")
        self.assertEqual(self.cb.get(f"{C}{pk}/").status_code, 404)
        self.say(self.cb, pk, code=404)
        inv = self.cb.get(U).json()
        self.assertEqual([(i["id"], i["by"]) for i in inv["invites"]], [(pk, "ann")])
        self.assertEqual(inv["chats"], [])
        self.do(self.cb, f"{C}{pk}/answer/", join=True)
        self.say(self.ca, pk, "after")
        self.assertEqual(self.bodies(self.cb, pk), ["after"])       # from when they joined
        self.assertEqual(self.bodies(self.ca, pk), ["before", "after"])

    def test_a_no_is_kept_and_leaving_is_not_a_no(self):
        pk = self.chat("bobby", "dee")
        self.do(self.cb, f"{C}{pk}/answer/", join=False)
        r = self.do(self.ca, f"{C}{pk}/people/", people=["bobby"])
        self.assertEqual(r["asked"], [])
        self.do(self.cd, f"{C}{pk}/answer/", join=True)
        self.do(self.cd, f"{C}{pk}/", how="delete")
        self.assertEqual(self.do(self.ca, f"{C}{pk}/people/", people=["dee"])["asked"], ["dee"])

    def test_a_stranger_a_block_and_the_other_age_group_get_one_sentence(self):
        member("stranger")
        kid, _ = member("kiddo", minor=True)
        Follow.objects.create(follower=kid, following=self.a)
        Block.objects.create(blocker=self.d, blocked=self.a)
        said = []
        for n in ("stranger", "kiddo", "dee"):
            r = self.do(self.ca, C, 400, name="Band", people=[n])
            said.append(r["detail"].replace(n, "X"))
        self.assertEqual(len(set(said)), 1)
        self.assertEqual(GroupChat.objects.count(), 0)              # a chat nobody could be asked into is not made

    def test_somebody_blocked_by_a_person_already_in_it_cannot_be_asked(self):
        pk = self.joined((self.b, self.cb))
        Block.objects.create(blocker=self.b, blocked=self.d)
        self.assertEqual(self.do(self.ca, f"{C}{pk}/people/", people=["dee"])["asked"], [])

    def test_a_changed_age_group_is_out(self):
        pk = self.joined((self.b, self.cb))
        from datetime import date, timedelta
        Profile.objects.update_or_create(user=self.b, defaults={"birthday": (date.today() - timedelta(days=365 * 15)).isoformat()})
        self.cb.force_authenticate(type(self.b).objects.get(pk=self.b.pk))
        self.assertEqual(self.cb.get(f"{C}{pk}/").status_code, 404)
        self.assertEqual(self.cb.get(U).json()["chats"], [])
        self.say(self.ca, pk, "anybody?")
        self.assertEqual([p["user"] for p in self.read(self.ca, pk)["chat"]["people"]], ["ann"])

    def test_the_plan_says_how_many_you_run_and_takes_none_back(self):
        for i in range(TIER_LIMITS["free"]["group_chats"]):
            self.chat("bobby")
        r = self.do(self.ca, C, 402, name="One more", people=["bobby"])
        self.assertIn("Premium runs 12 chats", r["detail"])
        self.assertEqual(GroupChat.objects.count(), TIER_LIMITS["free"]["group_chats"])


class Running(Case):
    def test_only_whoever_runs_it_renames_and_removes(self):
        pk = self.joined((self.b, self.cb), (self.d, self.cd))
        self.do(self.cb, f"{C}{pk}/", 403, "patch", name="Mine")
        self.do(self.cb, f"{C}{pk}/people/", 403, "delete", user="dee")
        self.assertEqual(self.do(self.ca, f"{C}{pk}/", 200, "patch", name=" New  name ")["name"], "New name")
        self.do(self.ca, f"{C}{pk}/people/", 200, "delete", user="dee")
        self.assertEqual(self.cd.get(f"{C}{pk}/").status_code, 404)

    def test_leaving_hands_it_on_and_an_empty_one_goes(self):
        pk = self.joined((self.b, self.cb))
        self.do(self.ca, f"{C}{pk}/", how="delete")
        self.assertTrue(self.read(self.cb, pk)["chat"]["runs"])
        self.do(self.cb, f"{C}{pk}/", how="delete")
        self.assertFalse(GroupChat.objects.filter(pk=pk).exists())

    def test_a_deleted_account_leaves_like_anybody(self):
        pk = self.joined((self.b, self.cb))
        with self.captureOnCommitCallbacks(execute=True):
            self.a.delete()
        self.assertTrue(self.read(self.cb, pk)["chat"]["runs"])
        with self.captureOnCommitCallbacks(execute=True):
            self.b.delete()
        self.assertFalse(GroupChat.objects.exists())


class Talking(Case):
    def test_blocked_people_never_read_each_other(self):
        pk = self.joined((self.b, self.cb), (self.d, self.cd))
        Block.objects.create(blocker=self.b, blocked=self.d)
        self.say(self.cd, pk, "from dee")
        self.assertEqual(self.bodies(self.cb, pk), [])
        self.assertEqual(self.cb.get(U).json()["chats"][0]["unread"], 0)
        self.assertEqual(self.bodies(self.ca, pk), ["from dee"])
        self.assertFalse(Notification.objects.filter(user=self.b, item_id=f"chat:{pk}", text__contains="from dee").exists())

    def test_one_notice_a_chat_until_it_is_opened_and_none_when_muted(self):
        pk = self.joined((self.b, self.cb), (self.d, self.cd))
        self.do(self.cd, f"{C}{pk}/", 200, "patch", muted=True)
        n = lambda u: Notification.objects.filter(user=u, item_id=f"chat:{pk}", read=False).count()
        self.say(self.ca, pk)
        self.say(self.ca, pk)
        self.assertEqual((n(self.b), n(self.d)), (1, 0))
        self.assertEqual(self.cb.get(U).json()["chats"][0]["unread"], 2)
        self.read(self.cb, pk)
        self.assertEqual((n(self.b), self.cb.get(U).json()["chats"][0]["unread"]), (0, 0))

    def test_seen_follows_the_one_receipts_setting_both_ways(self):
        pk = self.joined((self.b, self.cb), (self.d, self.cd))
        self.say(self.ca, pk)
        self.read(self.cb, pk)
        self.assertEqual(self.read(self.ca, pk)["messages"][0]["status"]["seen"], 1)
        Profile.objects.update_or_create(user=self.b, defaults={"dm_read_receipts": False})
        self.assertEqual(self.read(self.ca, pk)["messages"][0]["status"]["seen"], 0)
        Profile.objects.update_or_create(user=self.a, defaults={"dm_read_receipts": False})
        self.assertIsNone(self.read(self.ca, pk)["messages"][0]["status"])

    def test_react_pin_edit_and_quote(self):
        pk = self.joined((self.b, self.cb))
        m = self.say(self.ca, pk, "first")["id"]
        one = f"{C}{pk}/m/{m}/"
        self.assertEqual(self.do(self.cb, one, react="love")["reactions"], {"counts": {"love": 1}, "mine": "love"})
        self.assertEqual(self.do(self.cb, one, react="love")["reactions"]["counts"], {})
        self.do(self.cb, one, pinned=True)
        self.assertEqual([p["id"] for p in self.read(self.ca, pk)["pinned"]], [m])
        self.assertEqual(self.say(self.cb, pk, "yes", reply_to=m)["reply_to"]["body"], "first")
        self.assertEqual(self.say(self.ca, pk, "better", 200, edit_id=m)["body"], "better")
        self.say(self.cb, pk, "not mine", 404, edit_id=m)

    def test_a_message_of_another_chat_is_out_of_reach(self):
        one, two = self.joined((self.b, self.cb)), self.joined((self.d, self.cd))
        m = self.say(self.ca, two, "private")["id"]
        self.do(self.cb, f"{C}{one}/m/{m}/", 404, react="love")
        self.do(self.cb, f"{C}{two}/m/{m}/", 404, report="spam")
        self.say(self.cb, one, "x", 400, reply_to=m)

    def test_it_pays_and_costs_nothing(self):
        pk = self.joined((self.b, self.cb))
        before = list(Wallet.objects.order_by("id").values_list("energy", "spinaz"))
        self.say(self.cb, pk)
        self.assertEqual(list(Wallet.objects.order_by("id").values_list("energy", "spinaz")), before)

    def test_the_list_and_a_chat_cost_the_same_however_long(self):
        def cost(c, url):
            with CaptureQueriesContext(connection) as q:
                c.get(url)
            return len(q)
        pk = self.joined((self.b, self.cb))
        self.say(self.ca, pk, items=[self.upload(self.a)[0]])
        self.cb.get(U)
        few = cost(self.cb, U), cost(self.cb, f"{C}{pk}/")
        for i in range(4):
            other = self.joined((self.b, self.cb))
            self.say(self.ca, other)
            self.say(self.ca, pk, items=[self.upload(self.a, f"t{i}.wav")[0]])
            self.do(self.ca, U, 201, to="bobby", body="hey")
        self.cb.get(f"{C}{pk}/")
        self.assertLessEqual(cost(self.cb, U) - few[0], 1)
        self.assertLessEqual(cost(self.cb, f"{C}{pk}/"), few[1])


class Files(Case):
    def test_only_your_own_and_only_by_our_address(self):
        it, u = self.upload(self.a)
        m = self.do(self.ca, U, 201, to="bobby", items=[it])
        self.assertEqual(m["items"][0]["type"], "audio")
        self.assertNotIn("evil", m["items"][0]["url"])
        self.do(self.cb, U, 400, to="ann", items=[it])
        self.do(self.ca, U, 400, to="bobby", items=[{"url": "https://evil.example/x.png"}])
        self.assertEqual(self.cb.get(U).json()["conversations"][0]["last"], "Sent a recording")
        u.delete()
        self.assertTrue(self.cb.get(U, {"with": "ann"}).json()["messages"][0]["items"][0]["gone"])

    def test_a_document_is_a_download_and_a_program_is_refused(self):
        it, _ = self.upload(self.a, "split sheet.pdf", "application/pdf")
        url = self.do(self.ca, U, 201, to="bobby", items=[it])["items"][0]["url"]
        r = self.client.get(url)
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertEqual(r["Content-Type"], "application/octet-stream")
        self.assertEqual(self.client.get(url[:-4] + "xxx/").status_code, 403)
        for name, kind in (("fun.exe", "audio/wav"), ("page.html", "image/png")):
            self.do(self.ca, U, 400, to="bobby", items=[self.upload(self.a, name, kind)[0]])
        svg, _ = self.upload(self.a, "logo.svg", "image/svg+xml")
        self.assertEqual(self.do(self.ca, U, 201, to="bobby", items=[svg])["items"][0]["type"], "file")

    def test_a_card_opens_for_whoever_may_open_it(self):
        p = Post.objects.create(author=self.a, title="My song", visibility="public")
        m = self.do(self.ca, U, 201, to="bobby", about=f"post:{p.id}")
        self.assertEqual(m["about"]["title"], "My song")
        Post.objects.filter(pk=p.pk).update(visibility="private")
        self.assertTrue(self.cb.get(U, {"with": "ann"}).json()["messages"][0]["about"]["gone"])
        self.do(self.ca, U, 400, to="bobby", about=f"post:{p.id}")


class Reading(Case):
    def test_an_old_chat_stays_on_the_list(self):
        Message.objects.create(sender=self.d, recipient=self.a, body="old one")
        Message.objects.bulk_create([Message(sender=self.b, recipient=self.a, body=str(i)) for i in range(510)])
        got = {c["user"]: c["unread"] for c in self.ca.get(U).json()["conversations"]}
        self.assertEqual(got, {"bobby": 510, "dee": 1})

    def test_reading_back(self):
        Message.objects.bulk_create([Message(sender=self.b, recipient=self.a, body=str(i)) for i in range(50)])
        first = self.ca.get(U, {"with": "bobby", "limit": 30}).json()
        self.assertTrue(first["more"])
        rest = self.ca.get(U, {"with": "bobby", "limit": 30, "before": first["messages"][0]["id"]}).json()
        self.assertFalse(rest["more"])
        self.assertEqual([int(m["body"]) for m in rest["messages"] + first["messages"]], list(range(50)))

    def test_a_pin_older_than_the_page_is_still_pinned(self):
        from django.utils import timezone
        m = Message.objects.create(sender=self.b, recipient=self.a, body="the address", pinned_at=timezone.now())
        Message.objects.bulk_create([Message(sender=self.b, recipient=self.a, body=str(i)) for i in range(40)])
        self.assertEqual([p["id"] for p in self.ca.get(U, {"with": "bobby", "limit": 20}).json()["pinned"]], [m.id])

    def test_search_reads_only_what_you_can(self):
        pk = self.joined((self.b, self.cb))
        self.say(self.ca, pk, "Rehearsal on Friday")
        self.do(self.ca, U, 201, to="dee", body="friday rehearsal with you?")
        find = lambda c: [(r.get("chat"), r.get("user")) for r in c.get(U + "search/", {"q": "FRIDAY rehearsal"}).json()["results"]]
        self.assertEqual(sorted(find(self.ca), key=str), sorted([(pk, None), (None, "dee")], key=str))
        self.assertEqual(find(self.cb), [(pk, None)])
        self.assertEqual(find(self.cd), [(None, "ann")])

    def test_opening_a_chat_reads_its_notice(self):
        self.do(self.ca, U, 201, to="bobby", body="hi")
        self.cb.get(U, {"with": "ann"})
        self.assertFalse(Notification.objects.filter(user=self.b, item_id="dm:ann", read=False).exists())


class TakingBack(Case):
    def test_your_own_only_for_everybody(self):
        m = self.do(self.ca, U, 201, to="bobby", body="oops")["id"]
        self.do(self.cb, f"{U}{m}/", 404, "delete")
        self.do(self.ca, f"{U}{m}/", 200, "delete")
        got = self.cb.get(U, {"with": "ann"}).json()["messages"][0]
        self.assertEqual((got["body"], got["deleted"]), ("", True))
        self.assertEqual(Message.objects.get(pk=m).body, "")
        self.do(self.cb, f"{U}{m}/react/", 404, mood="love")

    def test_a_reported_one_stays_on_record(self):
        pk = self.joined((self.b, self.cb))
        m = self.say(self.ca, pk, "nasty")["id"]
        self.do(self.cb, f"{C}{pk}/m/{m}/", report="harassment")
        self.do(self.ca, f"{C}{pk}/m/{m}/", 200, "delete")
        self.assertEqual(self.read(self.cb, pk)["messages"][0]["body"], "")
        self.assertEqual(self.cb.get(U + "search/", {"q": "nasty"}).json()["results"], [])
        self.assertEqual(GroupMessage.objects.get(pk=m).body, "nasty")
        boss, cz = member("boss")
        boss.is_superuser = boss.is_staff = True
        boss.save()
        row = cz.get("/api/economy/owner/moderate/", {"ref": f"chat:{m}"}).json()
        self.assertEqual((row["text"], row["taken_back"]), ("nasty", True))
        Report.objects.all().delete()
        self.assertTrue(cz.get("/api/economy/owner/moderate/", {"ref": f"chat:{m}"}).json()["locked"])
