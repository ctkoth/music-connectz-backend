"""JournalZ wave 9: several attachments on an entry, and the page that shows them all. What these hold:

* The media page is one row per attachment, own live entries only, newest first, in the entry's own order.
* Counts are the whole diary's whatever kind or page is asked for, and paging visits everything once.
* `missing` is the upload's own mark, read in one query, and never another member's.
* An entry with two pictures can be published (it used to be refused), as an album, and the quote says so first.
"""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import journalz_media
from apps.economy.models import Journal, JournalEntry, Post, Upload, membership_for, wallet_for

User = get_user_model()
URL = "/api/economy/journalz/media/"


def pic(n, kind="image"):
    return {"url": f"https://x.test/{kind}{n}.bin", "type": kind, "title": f"{kind} {n}", "lyrics": ""}


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        membership_for(self.me)
        wallet_for(self.me)
        self.c = APIClient()
        self.c.force_authenticate(self.me)
        self.today = timezone.localdate()

    def entry(self, *items, back=0, **kw):
        kw.setdefault("author", self.me)
        return JournalEntry.objects.create(day=self.today - timezone.timedelta(days=back), items=list(items), **kw)

    def get(self, **q):
        r = self.c.get(URL, q)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data


class MediaPage(Base):
    def test_every_picture_newest_first_in_the_entrys_order(self):
        old = self.entry(pic(3), back=5, title="Old")
        new = self.entry(pic(2), pic(9, "audio"), pic(1), {"url": "", "type": "text", "lyrics": "la"})
        d = self.get()
        self.assertEqual([r["title"] for r in d["items"]], ["image 2", "image 1", "image 3"])
        self.assertEqual([r["entry_id"] for r in d["items"]], [new.id, new.id, old.id])
        self.assertEqual({k["key"]: k["count"] for k in d["kinds"]}, {"image": 3, "video": 0, "audio": 1})
        self.assertFalse(d["more"])
        self.assertEqual([r["title"] for r in self.get(kind="audio")["items"]], ["audio 9"])

    def test_not_somebody_elses_and_not_the_trash(self):
        other = User.objects.create_user(username="other", password="hunter2hunter2")
        self.entry(pic(1), author=other, visibility="public")
        self.entry(pic(2), trashed_at=timezone.now())
        self.assertEqual(self.get()["items"], [])

    def test_pages_visit_everything_once(self):
        n = journalz_media.MEDIA_PAGE * 2 + 3
        for i in range(n // 3 + 1):
            self.entry(*[pic(f"{i}-{j}") for j in range(3)], back=i)
        seen, off = [], 0
        while off is not None:
            d = self.get(offset=off)
            seen += [r["key"] for r in d["items"]]
            off = d["next_offset"]
        self.assertEqual(len(seen), (n // 3 + 1) * 3)
        self.assertEqual(len(set(seen)), len(seen))
        self.assertEqual(self.get(offset=99999)["items"], [])
        self.assertFalse(self.get(offset=99999)["more"])

    def test_a_journal_narrows_it(self):
        j = Journal.objects.create(owner=self.me, name="Tour")
        self.entry(pic(1), journal=j)
        self.entry(pic(2))
        self.assertEqual([r["title"] for r in self.get(journal=j.id)["items"]], ["image 1"])
        self.assertEqual([r["title"] for r in self.get(journal="main")["items"]], ["image 2"])

    def test_junk_is_refused(self):
        for q in ({"kind": "hologram"}, {"kind": "text"}, {"offset": "-1"}, {"offset": "²"}, {"journal": "x"}):
            self.assertEqual(self.c.get(URL, q).status_code, 400, q)
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_a_malformed_item_is_skipped(self):
        self.entry("junk", {"type": "image"}, {"url": "u"}, pic(1))
        self.assertEqual(len(self.get()["items"]), 1)

    def test_missing_is_the_uploads_own_mark(self):
        other = User.objects.create_user(username="other", password="hunter2hunter2")
        mk = lambda u, gone: Upload.objects.create(user=u, file="uploads/a.png", name="a.png",
                                                   missing_since=timezone.now() if gone else None)
        ups = [mk(self.me, True), mk(self.me, False), mk(other, True)]
        self.entry(*[{**pic(i), "url": f"https://x.test/api/economy/media/{u.id}/a.png"} for i, u in enumerate(ups)])
        self.assertEqual([r["missing"] for r in self.get()["items"]], [True, False, False])

    def test_the_cost_does_not_grow(self):
        def cost():
            with CaptureQueriesContext(connection) as q:
                self.get()
            return len(q)
        self.entry({**pic(1), "url": "https://x.test/media/1/a.png"})
        one = cost()
        for i in range(12):
            self.entry({**pic(i), "url": f"https://x.test/media/{i}/a.png"}, back=i)
        self.assertEqual(cost(), one)


class PublishingSeveral(Base):
    def share(self, e):
        return self.c.post(f"/api/economy/journalz/{e.id}/share/", {"visibility": "public"}, format="json")

    def test_two_pictures_publish_as_an_album_and_the_quote_says_so(self):
        e = self.entry(pic(1), pic(2), title="Load in")
        q = self.c.get(f"/api/economy/journalz/{e.id}/share/").data
        self.assertTrue(q["album"])
        self.assertEqual(q["attachments"], 2)
        r = self.share(e)
        self.assertEqual(r.status_code, 201, r.data)
        p = Post.objects.get(pk=r.data["post_id"])
        self.assertTrue(p.is_album)
        self.assertEqual([i["title"] for i in p.items], ["image 1", "image 2"])

    def test_one_of_each_is_still_not_an_album(self):
        e = self.entry(pic(1), pic(1, "audio"), title="Take")
        self.assertFalse(self.c.get(f"/api/economy/journalz/{e.id}/share/").data["album"])
        r = self.share(e)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(Post.objects.get(pk=r.data["post_id"]).is_album)
