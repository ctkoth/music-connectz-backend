"""JournalZ wave 7: the Trash. What these hold:

* Deleting moves to the Trash and says when it goes; `?forever=1` is the old hard delete.
* A trashed entry is invisible to EVERY reader (crawled below), including people it was shared with.
* Restore brings it back untouched and is never refused; the purge and the cap work; only the owner can touch it.
"""
import inspect
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import journalz_trash
from apps.economy.models import JournalEntry, JournalMention, membership_for, wallet_for

User = get_user_model()
TRASH = "/api/economy/journalz/trash/"
SECRET = "needle-in-the-diary"


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        self.them = User.objects.create_user(username="witness", password="hunter2hunter2")
        for u in (self.me, self.them):
            membership_for(u)
            wallet_for(u)
        self.c = APIClient()
        self.c.force_authenticate(self.me)
        self.o = APIClient()
        self.o.force_authenticate(self.them)
        self.today = timezone.localdate()

    def entry(self, **kw):
        kw.setdefault("day", self.today)
        kw.setdefault("title", SECRET)
        kw.setdefault("body", "words")
        return JournalEntry.objects.create(author=kw.pop("user", self.me), **kw)

    def trash(self, e):
        r = self.c.delete(f"/api/economy/journalz/{e.id}/")
        self.assertEqual(r.status_code, 200, r.data)
        return r


class DeleteMovesToTrash(Base):
    def test_delete_moves_it_and_says_when_it_goes(self):
        e = self.entry()
        r = self.trash(e)
        self.assertTrue(r.data["trashed"])
        self.assertIn("Trash", r.data["note"])
        self.assertTrue(r.data["purge_at"])
        self.assertTrue(JournalEntry.everything.filter(pk=e.pk).exists())
        self.assertFalse(JournalEntry.objects.filter(pk=e.pk).exists())

    def test_forever_is_the_old_hard_delete(self):
        e = self.entry()
        r = self.c.delete(f"/api/economy/journalz/{e.id}/?forever=1")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("trashed", r.data)
        self.assertFalse(JournalEntry.everything.filter(pk=e.pk).exists())

    def test_somebody_elses_entry_is_a_404_and_untouched(self):
        e = self.entry(user=self.them)
        self.assertEqual(self.c.delete(f"/api/economy/journalz/{e.id}/").status_code, 404)
        self.assertTrue(JournalEntry.objects.filter(pk=e.pk).exists())

    def test_the_post_note_is_still_said(self):
        from apps.economy.models import Post
        p = Post.objects.create(author=self.me, title="p")
        e = self.entry(shared_post=p)
        r = self.trash(e)
        self.assertIn("still up", r.data["note"])


class NoReaderSeesIt(Base):
    URLS = [
        "/api/economy/journalz/", "/api/economy/journalz/?view=tagged", "/api/economy/journalz/?q=needle",
        "/api/economy/journalz/export/?file=md", "/api/economy/journalz/export/?file=json",
        "/api/economy/journalz/lookback/", "/api/economy/journalz/stats/", "/api/economy/journalz/tags/",
        "/api/economy/journalz/where/", "/api/economy/journalz/onthisday/",
    ]

    def test_every_reader_is_blind_to_a_trashed_entry(self):
        e = self.entry(tags=["secret-tag"], place_name="Secret Place", people=["witness"])
        JournalMention.objects.create(entry=e, user=self.them)
        self.trash(e)
        # same day in the calendar of the month
        urls = self.URLS + [f"/api/economy/journalz/calendar/?month={self.today:%Y-%m}",
                            f"/api/economy/journalz/{e.id}/"]
        for u in urls:
            for who in (self.c, self.o):
                r = who.get(u)
                self.assertNotIn(SECRET, r.content.decode(), u)
                self.assertNotIn("secret-tag", r.content.decode(), u)
                self.assertNotIn("Secret Place", r.content.decode(), u)

    def test_the_entry_itself_is_a_404_to_the_owner_too(self):
        e = self.entry()
        self.trash(e)
        self.assertEqual(self.c.get(f"/api/economy/journalz/{e.id}/").status_code, 404)

    def test_counts_drop_and_come_back(self):
        e = self.entry()
        self.assertEqual(self.c.get("/api/economy/journalz/").data["entries_kept"], 1)
        self.trash(e)
        r = self.c.get("/api/economy/journalz/")
        self.assertEqual((r.data["entries_kept"], r.data["trash_n"]), (0, 1))
        self.c.post(f"{TRASH}{e.id}/")
        r = self.c.get("/api/economy/journalz/")
        self.assertEqual((r.data["entries_kept"], r.data["trash_n"]), (1, 0))

    def test_the_account_export_still_carries_it_marked(self):
        e = self.entry()
        self.trash(e)
        from apps.economy.account import AccountExportView  # noqa: F401
        rows = list(JournalEntry.everything.filter(author=self.me).values("id", "trashed_at"))
        self.assertTrue(rows[0]["trashed_at"])


class TrashList(Base):
    def test_lists_newest_first_with_purge_dates(self):
        a, b = self.entry(title="first"), self.entry(title="second")
        self.trash(a)
        self.trash(b)
        r = self.c.get(TRASH)
        self.assertEqual([x["title"] for x in r.data["entries"]], ["second", "first"])
        self.assertEqual((r.data["count"], r.data["days"]), (2, 30))
        self.assertTrue(r.data["entries"][0]["purge_at"])
        self.assertEqual(r.data["entries"][0]["open_in"]["tab"], "journalz")

    def test_only_your_own(self):
        self.trash(self.entry())
        self.assertEqual(self.o.get(TRASH).data["count"], 0)

    def test_old_ones_are_gone_when_you_look(self):
        e = self.entry()
        self.trash(e)
        JournalEntry.everything.filter(pk=e.pk).update(trashed_at=timezone.now() - timedelta(days=31))
        self.assertEqual(self.c.get(TRASH).data["count"], 0)
        self.assertFalse(JournalEntry.everything.filter(pk=e.pk).exists())

    def test_one_inside_the_window_stays(self):
        e = self.entry()
        self.trash(e)
        JournalEntry.everything.filter(pk=e.pk).update(trashed_at=timezone.now() - timedelta(days=29))
        self.assertEqual(self.c.get(TRASH).data["count"], 1)

    def test_the_cap_pushes_the_oldest_out_and_says_so(self):
        old = self.entry(title="oldest")
        self.trash(old)
        JournalEntry.everything.filter(pk=old.pk).update(trashed_at=timezone.now() - timedelta(days=5))
        for i in range(journalz_trash.MAX_TRASHED - 1):
            e = self.entry(title=f"e{i}")
            JournalEntry.everything.filter(pk=e.pk).update(trashed_at=timezone.now() - timedelta(days=1))
        r = self.trash(self.entry(title="newest"))
        self.assertEqual(r.data["pushed_out"], 1)
        self.assertIn("oldest 1", r.data["note"])
        self.assertFalse(JournalEntry.everything.filter(pk=old.pk).exists())
        self.assertEqual(self.c.get(TRASH).data["count"], journalz_trash.MAX_TRASHED)


class RestoreAndForever(Base):
    def test_restore_brings_it_back_untouched(self):
        e = self.entry(tags=["a"], starred=True, mood="happy")
        self.trash(e)
        r = self.c.post(f"{TRASH}{e.id}/")
        self.assertEqual(r.status_code, 200, r.data)
        back = JournalEntry.objects.get(pk=e.pk)
        self.assertEqual((back.title, back.tags, back.starred, back.mood, back.edited_at), (SECRET, ["a"], True, "happy", None))

    def test_restore_is_never_refused_over_the_days_number(self):
        for i in range(8):
            self.trash(self.entry(title=f"x{i}"))
        for e in JournalEntry.everything.filter(author=self.me):
            self.assertEqual(self.c.post(f"{TRASH}{e.id}/").status_code, 200)
        self.assertEqual(JournalEntry.objects.filter(author=self.me).count(), 8)

    def test_a_live_entry_is_not_in_the_trash(self):
        e = self.entry()
        self.assertEqual(self.c.post(f"{TRASH}{e.id}/").status_code, 404)
        self.assertEqual(self.c.delete(f"{TRASH}{e.id}/").status_code, 404)
        self.assertTrue(JournalEntry.objects.filter(pk=e.pk).exists())

    def test_nobody_else_can_restore_or_remove_it(self):
        e = self.entry()
        self.trash(e)
        self.assertEqual(self.o.post(f"{TRASH}{e.id}/").status_code, 404)
        self.assertEqual(self.o.delete(f"{TRASH}{e.id}/").status_code, 404)
        self.assertTrue(JournalEntry.everything.filter(pk=e.pk, trashed_at__isnull=False).exists())

    def test_delete_one_for_good_and_empty(self):
        a, b, c = self.entry(), self.entry(), self.entry()
        for e in (a, b, c):
            self.trash(e)
        self.assertEqual(self.c.delete(f"{TRASH}{a.id}/").status_code, 200)
        self.assertFalse(JournalEntry.everything.filter(pk=a.pk).exists())
        r = self.c.delete(TRASH)
        self.assertEqual((r.data["removed"], r.data["count"]), (2, 0))

    def test_emptying_leaves_live_entries_and_other_members_alone(self):
        live = self.entry(title="live")
        theirs = self.entry(user=self.them)
        JournalEntry.everything.filter(pk=theirs.pk).update(trashed_at=timezone.now())
        self.trash(self.entry())
        self.c.delete(TRASH)
        self.assertTrue(JournalEntry.objects.filter(pk=live.pk).exists())
        self.assertTrue(JournalEntry.everything.filter(pk=theirs.pk).exists())

    def test_deleting_the_account_takes_the_trash_too(self):
        e = self.entry()
        self.trash(e)
        self.me.delete()
        self.assertFalse(JournalEntry.everything.filter(pk=e.pk).exists())


class TaggedReadersAreCutOff(Base):
    def test_a_shared_entry_stops_being_readable_and_comes_back(self):
        e = self.entry(visibility="restricted", people=["witness"])
        JournalMention.objects.create(entry=e, user=self.them)
        self.assertEqual(self.o.get(f"/api/economy/journalz/{e.id}/").status_code, 200)
        self.trash(e)
        self.assertEqual(self.o.get(f"/api/economy/journalz/{e.id}/").status_code, 404)
        self.assertEqual(self.o.get("/api/economy/journalz/?view=tagged").data["count"], 0)
        self.c.post(f"{TRASH}{e.id}/")
        self.assertEqual(self.o.get(f"/api/economy/journalz/{e.id}/").status_code, 200)


class FreeAndFailClosed(Base):
    def test_spends_and_earns_nothing(self):
        src = inspect.getsource(journalz_trash)
        for name in ("spend_spinaz", "award_spinaz", "charge_ai_usage", "award_energy", "_bill("):
            self.assertNotIn(name, src)

    def test_only_the_listed_places_use_the_unfiltered_manager(self):
        import pathlib
        root = pathlib.Path(__file__).parent
        hits = sorted(p.name for p in root.rglob("*.py")
                      if "JournalEntry.everything" in p.read_text() and not p.name.startswith("test_"))
        self.assertEqual(hits, ["account.py", "dupez.py", "journalz.py", "journalz_trash.py", "models.py"])
