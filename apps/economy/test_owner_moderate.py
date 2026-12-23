"""The owner edits or removes anyone's content at any age, with a reason, an audit row, and the author told."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.models import (Message, ModerationAction, Notification, Post, Report, SocialComment, profile_for)

URL = "/api/economy/owner/moderate/"


class OwnerModerateTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.owner = U.objects.create_user("boss", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        self.author = U.objects.create_user("author", password="pw-long-enough-1")
        self.peer = U.objects.create_user("peer", password="pw-long-enough-1")
        self.o = APIClient(); self.o.force_authenticate(self.owner)
        self.a = APIClient(); self.a.force_authenticate(self.author)
        self.comment = SocialComment.objects.create(user=self.author, item_id="post:1", body="rude words")
        SocialComment.objects.filter(pk=self.comment.pk).update(created_at=timezone.now() - timedelta(days=900))
        self.msg = Message.objects.create(sender=self.author, recipient=self.peer, body="threat")
        self.post = Post.objects.create(author=self.author, title="Song", description="bad text", visibility="public")

    def act(self, ref, action, client=None, **kw):
        return (client or self.o).post(URL, {"ref": ref, "action": action, **kw}, format="json")

    # -- who ---------------------------------------------------------------------------------------
    def test_only_the_owner_can_do_any_of_it(self):
        for ref in (f"comment:{self.comment.pk}", f"message:{self.msg.pk}", f"post:{self.post.pk}", "profile:author"):
            self.assertEqual(self.act(ref, "delete", client=self.a, reason="because").status_code, 403, ref)
        self.assertEqual(self.a.get(URL).status_code, 403)
        self.assertTrue(SocialComment.objects.filter(pk=self.comment.pk).exists())
        self.assertEqual(ModerationAction.objects.count(), 0)

    def test_logged_out_is_refused(self):
        self.assertIn(APIClient().post(URL, {}, format="json").status_code, (401, 403))

    # -- comments ----------------------------------------------------------------------------------
    def test_a_comment_is_editable_at_any_age_and_the_original_is_kept_and_marked(self):
        r = self.act(f"comment:{self.comment.pk}", "edit", text="[removed: abuse]", reason="Harassment")
        self.assertEqual(r.status_code, 200, r.data)         # 900 days old, far past any member's edit window
        c = SocialComment.objects.get(pk=self.comment.pk)
        self.assertEqual(c.body, "[removed: abuse]")
        self.assertIsNotNone(c.edited_at)
        self.assertEqual(c.edit_history[-1]["body"], "rude words")
        self.assertEqual(c.edit_history[-1]["by"], "owner")
        # ...and the reader's payload says so, instead of passing it off as the author's own edit.
        got = APIClient(); got.force_authenticate(self.peer)
        shown = got.get("/api/economy/social/?item=post:1").data
        mine = next(x for x in shown["comments"] if x["id"] == c.pk)
        self.assertTrue(mine["edited_by_owner"])
        # The original is kept for the record but is NOT served to other members: a redaction that leaves the redacted
        # text one request away is no redaction.
        self.assertNotIn("rude words", str(shown))
        self.assertEqual(mine["edit_history"][-1], {"at": mine["edit_history"][-1]["at"], "by": "owner"})
        self.assertEqual(ModerationAction.objects.get().before["text"], "rude words")

    def test_a_comment_can_be_removed_and_the_row_keeps_what_it_said(self):
        r = self.act(f"comment:{self.comment.pk}", "delete", reason="Harassment")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(SocialComment.objects.filter(pk=self.comment.pk).exists())
        a = ModerationAction.objects.get()
        self.assertEqual((a.kind, a.action, a.reason), ("comment", "delete", "Harassment"))
        self.assertEqual(a.before["text"], "rude words")
        self.assertEqual(a.target_user, self.author)
        self.assertEqual(a.owner, self.owner)

    def test_an_empty_edit_is_refused_not_a_silent_wipe(self):
        self.assertEqual(self.act(f"comment:{self.comment.pk}", "edit", text="  ", reason="spam").status_code, 400)
        self.assertEqual(SocialComment.objects.get(pk=self.comment.pk).body, "rude words")

    # -- the reason and the author ----------------------------------------------------------------
    def test_a_reason_is_required_and_nothing_changes_without_one(self):
        for bad in ("", " ", "x"):
            r = self.act(f"comment:{self.comment.pk}", "delete", reason=bad)
            self.assertEqual(r.status_code, 400)
        self.assertTrue(SocialComment.objects.filter(pk=self.comment.pk).exists())
        self.assertEqual(ModerationAction.objects.count(), 0)

    def test_the_author_is_told_what_happened_and_why_but_not_who_reported(self):
        reporter = get_user_model().objects.create_user("snitch", password="pw-long-enough-1")
        Report.objects.create(reporter=reporter, item_id=f"comment:{self.comment.pk}", reason="harassment", note="mean")
        self.act(f"comment:{self.comment.pk}", "delete", reason="Harassment of another member")
        n = Notification.objects.get(user=self.author, item_id=f"comment:{self.comment.pk}")
        self.assertIn("removed your comment", n.text)
        self.assertIn("Harassment of another member", n.text)
        self.assertNotIn("snitch", n.text)

    def test_acting_resolves_the_reports_on_that_item(self):
        reporter = get_user_model().objects.create_user("rep", password="pw-long-enough-1")
        ref = f"comment:{self.comment.pk}"
        Report.objects.create(reporter=reporter, item_id=ref, reason="spam")
        self.act(ref, "edit", text="ok", reason="Cleaned up")
        self.assertFalse(Report.objects.filter(item_id=ref, resolved=False).exists())

    def test_dismissing_a_report_changes_nothing_and_tells_nobody(self):
        reporter = get_user_model().objects.create_user("rep", password="pw-long-enough-1")
        ref = f"comment:{self.comment.pk}"
        Report.objects.create(reporter=reporter, item_id=ref, reason="spam")
        r = self.act(ref, "dismiss")
        self.assertEqual(r.data["dismissed"], 1)
        self.assertEqual(SocialComment.objects.get(pk=self.comment.pk).body, "rude words")
        self.assertFalse(Notification.objects.filter(user=self.author).exists())
        self.assertEqual(ModerationAction.objects.get().action, "dismiss")

    # -- private messages --------------------------------------------------------------------------
    def test_a_private_message_is_closed_until_it_is_reported(self):
        ref = f"message:{self.msg.pk}"
        g = self.o.get(URL + f"?ref={ref}")
        self.assertTrue(g.data["locked"])
        self.assertNotIn("text", g.data)
        self.assertEqual(self.act(ref, "delete", reason="harassing").status_code, 403)
        self.assertTrue(Message.objects.filter(pk=self.msg.pk).exists())

    def test_a_reported_message_can_be_read_edited_and_removed(self):
        ref = f"message:{self.msg.pk}"
        Report.objects.create(reporter=self.peer, item_id=ref, reason="harassment")
        g = self.o.get(URL + f"?ref={ref}")
        self.assertEqual(g.data["text"], "threat")
        self.assertEqual(self.act(ref, "edit", text="[removed]", reason="Threat").status_code, 200)
        m = Message.objects.get(pk=self.msg.pk)
        self.assertEqual((m.body, m.edit_history[-1]["body"], m.edit_history[-1]["by"]), ("[removed]", "threat", "owner"))
        self.assertEqual(self.act(ref, "delete", reason="Threat").status_code, 200)
        self.assertFalse(Message.objects.filter(pk=self.msg.pk).exists())
        # the evidence the report pointed at is still on record
        self.assertEqual(ModerationAction.objects.filter(ref=ref, action="delete").get().before["text"], "[removed]")

    # -- posts and profiles ------------------------------------------------------------------------
    def test_a_post_is_edited_with_the_old_text_kept_and_removed_on_request(self):
        ref = f"post:{self.post.pk}"
        self.assertEqual(self.act(ref, "edit", text="clean text", title="Song (fixed)", reason="Slur removed").status_code, 200)
        p = Post.objects.get(pk=self.post.pk)
        self.assertEqual((p.description, p.title), ("clean text", "Song (fixed)"))
        self.assertEqual(p.edit_history[-1]["description"], "bad text")
        self.assertEqual(p.edit_history[-1]["by"], "boss")
        # ...and what other members are served drops that earlier text.
        from apps.economy.owner_moderate import public_history
        self.assertNotIn("bad text", str(public_history(p.edit_history)))
        # an author's own ordinary edit history is untouched
        self.assertEqual(public_history([{"body": "mine", "at": "t"}]), [{"body": "mine", "at": "t"}])
        self.assertEqual(self.act(ref, "delete", reason="Stolen content").status_code, 200)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_public_profile_text_can_be_cleared_but_declarations_are_not_rewritten(self):
        p = profile_for(self.author)
        p.bio, p.headline = "buy followers!!", "spam"
        p.substances = {"weed": "daily"}
        p.save()
        r = self.act("profile:author", "edit", fields={"bio": "", "headline": "Singer"}, reason="Spam in the bio")
        self.assertEqual(r.status_code, 200, r.data)
        p.refresh_from_db()
        self.assertEqual((p.bio, p.headline), ("", "Singer"))
        bad = self.act("profile:author", "edit", fields={"substances": {}}, reason="not for the owner")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("declared", bad.data["detail"])
        p.refresh_from_db()
        self.assertEqual(p.substances, {"weed": "daily"})
        self.assertEqual(self.act("profile:author", "delete", reason="whole thing").status_code, 400)

    def test_user_is_another_name_for_profile(self):
        self.assertEqual(self.o.get(URL + "?ref=user:author").data["kind"], "profile")

    # -- the queue and the log ---------------------------------------------------------------------
    def test_the_queue_shows_what_each_report_points_at_and_the_log_follows(self):
        reporter = get_user_model().objects.create_user("rep", password="pw-long-enough-1")
        Report.objects.create(reporter=reporter, item_id=f"comment:{self.comment.pk}", reason="harassment", note="mean")
        Report.objects.create(reporter=self.peer, item_id=f"message:{self.msg.pk}", reason="harassment")
        Report.objects.create(reporter=reporter, item_id="routine:9", reason="spam")        # not something handled here
        q = self.o.get(URL).data["queue"]
        by = {x["ref"]: x for x in q}
        self.assertEqual(by[f"comment:{self.comment.pk}"]["item"]["text"], "rude words")
        self.assertEqual(by[f"message:{self.msg.pk}"]["item"]["text"], "threat")     # reported, so it can be read
        self.assertTrue(by[f"comment:{self.comment.pk}"]["actionable"])
        self.assertFalse(by["routine:9"]["actionable"])
        self.act(f"comment:{self.comment.pk}", "delete", reason="Harassment")
        data = self.o.get(URL).data
        self.assertNotIn(f"comment:{self.comment.pk}", [x["ref"] for x in data["queue"]])
        self.assertEqual(data["log"][0]["action"], "delete")

    def test_a_gone_item_is_a_404_not_a_crash(self):
        self.assertEqual(self.act("comment:99999", "delete", reason="gone already").status_code, 404)
        self.assertEqual(self.act("comment:abc", "delete", reason="junk id").status_code, 404)
        self.assertEqual(self.act("routine:1", "delete", reason="not handled").status_code, 400)
        self.assertEqual(self.act("comment:1", "nuke", reason="what").status_code, 400)

    def test_the_record_outlives_the_member(self):
        self.act(f"comment:{self.comment.pk}", "delete", reason="Harassment")
        self.author.delete()
        a = ModerationAction.objects.get()
        self.assertIsNone(a.target_user)
        self.assertEqual(a.before["text"], "rude words")


class SharedNoteModerationTests(TestCase):
    """A reported SentenceZ share can be read and taken down by the owner, with a reason, a record and the author told. The note itself stays."""
    def setUp(self):
        from apps.economy.models import NoteShare, WorkSave
        U = get_user_model()
        self.owner = U.objects.create_user("boss2", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        self.author = U.objects.create_user("writer", password="pw-long-enough-1")
        self.reporter = U.objects.create_user("reader", password="pw-long-enough-1")
        self.work = WorkSave.objects.create(owner=self.author, app="sentencez", wid="n1", name="Rant", data={"text": "bad words"}, updated_ms=1)
        self.share = NoteShare.objects.create(work=self.work, owner=self.author, token="tok123abc", title="Rant", text="bad words")
        self.ref = "note:tok123abc"
        self.o = APIClient(); self.o.force_authenticate(self.owner)
        self.r = APIClient(); self.r.force_authenticate(self.reporter)

    def test_a_member_can_report_a_shared_note_and_the_owner_sees_the_words(self):
        self.assertEqual(self.r.post("/api/economy/report/", {"item": self.ref, "reason": "abuse"}, format="json").status_code, 200)
        q = self.o.get(URL).json()["queue"]
        row = next(x for x in q if x["ref"] == self.ref)
        self.assertTrue(row["actionable"])
        self.assertEqual(row["item"]["text"], "bad words")
        self.assertEqual(row["item"]["author"], "writer")

    def test_taking_it_down_removes_the_link_not_the_note_and_tells_the_author_why(self):
        from apps.economy.models import NoteShare, WorkSave
        self.r.post("/api/economy/report/", {"item": self.ref, "reason": "abuse"}, format="json")
        res = self.o.post(URL, {"ref": self.ref, "action": "delete", "reason": "abusive language"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(NoteShare.objects.filter(token="tok123abc").exists())
        self.assertTrue(WorkSave.objects.filter(pk=self.work.pk).exists())
        self.assertEqual(ModerationAction.objects.get().kind, "note")
        self.assertTrue(Notification.objects.filter(user=self.author, text__contains="abusive language").exists())
        self.assertFalse(Report.objects.filter(item_id=self.ref, resolved=False).exists())

    def test_a_shared_note_is_not_edited_by_the_owner(self):
        res = self.o.post(URL, {"ref": self.ref, "action": "edit", "reason": "tidy", "text": "nicer"}, format="json")
        self.assertEqual(res.status_code, 400)
        from apps.economy.models import NoteShare
        self.assertEqual(NoteShare.objects.get(token="tok123abc").text, "bad words")

    def test_only_the_owner_acts(self):
        self.assertEqual(self.r.post(URL, {"ref": self.ref, "action": "delete", "reason": "because"}, format="json").status_code, 403)
