"""JournalZ wave 8: older entries, and entries with a picture, recording, video or script. What these hold:

* The list used to stop at the newest 200 with no sign of the rest, while the count above it read the true total.
  `offset` walks the whole diary, newest first, once each, and `more` says honestly whether another page exists.
* `has=` filters on the attachment's own type, before the page is cut (so a rare kind is found from anywhere in
  the diary, not only the newest 200), and composes with the tag and person scans and with `offset`.
* Junk in either is refused, never read as "everything" or "the first page again".
* Reading is free and writes nothing.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import journalz
from apps.economy.models import JournalEntry, membership_for, wallet_for

User = get_user_model()
URL = "/api/economy/journalz/"


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        membership_for(self.me)
        wallet_for(self.me)
        self.c = APIClient()
        self.c.force_authenticate(self.me)
        self.today = timezone.localdate()

    def make(self, n, **kw):
        """n entries on n consecutive days back from today, titled "e0" (newest) … "e{n-1}"."""
        out = []
        for i in range(n):
            out.append(JournalEntry(author=self.me, day=self.today - timedelta(days=i),
                                    title=f"e{i}", body="words", **kw))
        JournalEntry.objects.bulk_create(out)

    def get(self, **q):
        r = self.c.get(URL, q)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data


class OlderEntries(Base):
    def setUp(self):
        super().setUp()
        self.old = journalz.PAGE
        journalz.PAGE = 5  # a small page, so the test does not write two hundred rows
        self.addCleanup(lambda: setattr(journalz, "PAGE", self.old))

    def test_a_short_diary_says_there_is_no_more(self):
        self.make(3)
        d = self.get()
        self.assertEqual(d["count"], 3)
        self.assertFalse(d["more"])
        self.assertIsNone(d["next_offset"])

    def test_exactly_one_page_is_not_more(self):
        self.make(5)
        d = self.get()
        self.assertEqual(d["count"], 5)
        self.assertFalse(d["more"])

    def test_one_over_a_page_says_more_and_where_it_starts(self):
        self.make(6)
        d = self.get()
        self.assertEqual([e["title"] for e in d["entries"]], ["e0", "e1", "e2", "e3", "e4"])
        self.assertTrue(d["more"])
        self.assertEqual(d["next_offset"], 5)
        # the extra row that proved there was a page is read and never served
        self.assertEqual(d["count"], 5)

    def test_walking_the_pages_gives_every_entry_once_in_order(self):
        self.make(12)
        seen, off = [], 0
        for _ in range(10):
            d = self.get(offset=off)
            seen += [e["title"] for e in d["entries"]]
            if not d["more"]:
                break
            off = d["next_offset"]
        self.assertEqual(seen, [f"e{i}" for i in range(12)])

    def test_the_total_kept_is_unchanged_by_paging(self):
        self.make(12)
        self.assertEqual(self.get(offset=5)["entries_kept"], 12)

    def test_an_offset_past_the_end_is_an_empty_page_not_an_error(self):
        self.make(3)
        d = self.get(offset=50)
        self.assertEqual(d["entries"], [])
        self.assertFalse(d["more"])

    def test_junk_offsets_are_refused(self):
        for bad in ("-1", "abc", "1.5", "5; drop"):
            r = self.c.get(URL, {"offset": bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn("offset", r.data["detail"])

    def test_a_blank_offset_is_the_first_page(self):
        self.make(6)
        self.assertEqual(self.get(offset="")["entries"][0]["title"], "e0")

    def test_trashed_entries_are_not_counted_in_a_page(self):
        self.make(7)
        JournalEntry.everything.filter(title="e1").update(trashed_at=timezone.now())
        d = self.get()
        self.assertNotIn("e1", [e["title"] for e in d["entries"]])
        self.assertEqual(d["count"], 5)
        self.assertEqual(self.get(offset=5)["entries"][0]["title"], "e6")


class HasAttachment(Base):
    def setUp(self):
        super().setUp()
        self.old = journalz.PAGE
        journalz.PAGE = 5
        self.addCleanup(lambda: setattr(journalz, "PAGE", self.old))

    def item(self, kind):
        return [{"url": f"/api/economy/media/1/f.{kind}", "type": kind, "title": "", "lyrics": ""}]

    def test_filters_on_the_attachments_own_type(self):
        self.make(4)
        for title, kind in (("e0", "image"), ("e1", "audio"), ("e2", "video"), ("e3", "text")):
            JournalEntry.objects.filter(title=title).update(items=self.item(kind))
        for kind, title in (("image", "e0"), ("audio", "e1"), ("video", "e2"), ("text", "e3")):
            d = self.get(has=kind)
            self.assertEqual([e["title"] for e in d["entries"]], [title], kind)

    def test_an_entry_with_several_attachments_matches_any_of_its_kinds(self):
        self.make(1)
        JournalEntry.objects.update(items=self.item("image") + self.item("audio"))
        self.assertEqual(self.get(has="audio")["count"], 1)
        self.assertEqual(self.get(has="image")["count"], 1)
        self.assertEqual(self.get(has="video")["count"], 0)

    def test_a_rare_kind_is_found_from_beyond_the_first_page(self):
        # Filtering after the cut would search only the newest page and say "none", the failure the tag scan
        # already guards against. The one entry with a recording is the OLDEST of twelve.
        self.make(12)
        JournalEntry.objects.filter(title="e11").update(items=self.item("audio"))
        d = self.get(has="audio")
        self.assertEqual([e["title"] for e in d["entries"]], ["e11"])

    def test_has_pages_over_the_filtered_list_not_the_whole_diary(self):
        self.make(14)
        JournalEntry.objects.filter(title__in=["e0", "e2", "e4", "e6", "e8", "e10", "e12"]).update(
            items=self.item("image"))
        first = self.get(has="image")
        self.assertEqual([e["title"] for e in first["entries"]], ["e0", "e2", "e4", "e6", "e8"])
        self.assertTrue(first["more"])
        second = self.get(has="image", offset=first["next_offset"])
        self.assertEqual([e["title"] for e in second["entries"]], ["e10", "e12"])
        self.assertFalse(second["more"])

    def test_it_composes_with_a_tag(self):
        self.make(3)
        JournalEntry.objects.filter(title__in=["e0", "e1"]).update(items=self.item("image"))
        JournalEntry.objects.filter(title__in=["e1", "e2"]).update(tags=["gig"])
        self.assertEqual([e["title"] for e in self.get(has="image", tag="gig")["entries"]], ["e1"])

    def test_junk_kinds_are_refused_not_read_as_everything(self):
        self.make(2)
        for bad in ("hologram", "images", "<b>"):
            r = self.c.get(URL, {"has": bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn("has must be one of", r.data["detail"])

    def test_an_entry_with_no_attachments_never_matches(self):
        self.make(2)
        self.assertEqual(self.get(has="image")["count"], 0)

    def test_it_never_shows_somebody_elses_attachments(self):
        other = User.objects.create_user(username="other", password="hunter2hunter2")
        JournalEntry.objects.create(author=other, day=self.today, title="theirs", items=self.item("image"))
        self.assertEqual(self.get(has="image")["count"], 0)


class WhatTheScreenReads(Base):
    def test_the_list_serves_its_own_wording_and_kinds(self):
        d = self.get()
        self.assertEqual(d["page_size"], journalz.PAGE)
        self.assertIn("newest first", d["older_note"])
        self.assertEqual([k["key"] for k in d["has_kinds"]], ["image", "audio", "video", "text"])
        self.assertTrue(all(k["label"] for k in d["has_kinds"]))

    def test_reading_writes_nothing_and_charges_nothing(self):
        self.make(3)
        w = wallet_for(self.me)
        before = (w.energy, w.spinaz, JournalEntry.everything.count())
        self.get(offset=1, has="image")
        w.refresh_from_db()
        self.assertEqual((w.energy, w.spinaz, JournalEntry.everything.count()), before)
