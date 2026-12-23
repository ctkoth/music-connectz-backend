"""SentenceZ: pin, folders under the plan's number, tags, and search of the words inside a note (worksaves.py)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import Membership

User = get_user_model()
B = "/api/economy/works/"


def put(c, wid, text, stamp=1, name="N"):
    return c.put(f"{B}sentencez/{wid}/", {"name": name, "data": {"text": text}, "updated": stamp}, format="json")


def meta(c, wid, **kw):
    return c.patch(f"{B}sentencez/{wid}/meta/", kw, format="json")


def listing(c, **qs):
    q = "&".join(f"{k}={v}" for k, v in qs.items())
    return c.get(f"{B}?app=sentencez" + (f"&{q}" if q else "")).data


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="writer", password="x-test-only-1")
        Membership.objects.update_or_create(user=self.me, defaults={"tier": "free"})
        self.c = APIClient()
        self.c.force_authenticate(self.me)


class OrganiseTests(Base):
    def test_pinned_notes_lead_the_list(self):
        put(self.c, "a", "one", 1); put(self.c, "b", "two", 2)
        self.assertEqual([w["wid"] for w in listing(self.c)["works"]], ["b", "a"])
        self.assertTrue(meta(self.c, "a", pinned=True).data["pinned"])
        self.assertEqual([w["wid"] for w in listing(self.c)["works"]], ["a", "b"])
        self.assertEqual(len(listing(self.c, pinned=1)["works"]), 1)

    def test_a_save_never_undoes_the_organising(self):
        put(self.c, "a", "one", 1)
        meta(self.c, "a", pinned=True, folder="Album", tags=["hook"])
        put(self.c, "a", "one two", 5)
        w = listing(self.c)["works"][0]
        self.assertEqual((w["pinned"], w["folder"], w["tags"]), (True, "Album", ["hook"]))

    def test_search_reads_the_body_and_says_where(self):
        put(self.c, "a", "walking down the midnight road", 1, name="Road")
        put(self.c, "b", "nothing here", 2, name="Other")
        r = listing(self.c, q="midnight")
        self.assertEqual([w["wid"] for w in r["works"]], ["a"])
        self.assertIn("midnight", r["matches"]["a"])
        self.assertEqual(listing(self.c, q="road midnight")["works"][0]["wid"], "a")   # every word, anywhere
        self.assertEqual(listing(self.c, q="road zebra")["works"], [])

    def test_search_is_plain_text_never_a_pattern(self):
        put(self.c, "a", "a.c", 1)
        self.assertEqual(len(listing(self.c, q="a.c")["works"]), 1)
        self.assertEqual(listing(self.c, q=".*")["works"], [])

    def test_a_title_or_tag_hit_has_no_snippet(self):
        put(self.c, "a", "words", 1, name="Zebra")
        meta(self.c, "a", tags=["bridge"])
        self.assertEqual(listing(self.c, q="zebra")["matches"], {})
        self.assertEqual(len(listing(self.c, q="bridge")["works"]), 1)

    def test_tags_are_cleaned_never_refused(self):
        put(self.c, "a", "x", 1)
        r = meta(self.c, "a", tags=["#Hook", "hook", "  ", "x" * 60, *[f"t{i}" for i in range(20)]])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["tags"][0], "Hook")
        self.assertEqual(len(r.data["tags"]), 6)
        self.assertTrue(all(len(t) <= 24 for t in r.data["tags"]))
        self.assertEqual(listing(self.c, tag="hook")["works"][0]["wid"], "a")
        self.assertEqual(listing(self.c)["tags"][0], {"name": "Hook", "count": 1})

    def test_folders_filter_and_count(self):
        for w in ("a", "b", "c"):
            put(self.c, w, "x", 1)
        meta(self.c, "a", folder="Album"); meta(self.c, "b", folder="album")   # same folder, spelt differently
        r = listing(self.c)
        self.assertEqual(r["folders"], [{"name": "Album", "count": 2}])
        self.assertEqual(len(listing(self.c, folder="Album")["works"]), 2)
        self.assertEqual([w["wid"] for w in listing(self.c, folder="none")["works"]], ["c"])


class FolderRungTests(Base):
    def test_the_rung_is_3_6_12_unlimited(self):
        self.assertEqual([TIER_LIMITS[t]["note_folders"] for t in ("free", "premium", "statz")], [6, 12, 24])

    def test_a_new_folder_past_the_number_is_held_and_nothing_is_taken(self):
        cap = TIER_LIMITS["free"]["note_folders"]
        for i in range(cap):
            put(self.c, f"n{i}", "x", 1)
            self.assertEqual(meta(self.c, f"n{i}", folder=f"F{i}").status_code, 200)
        put(self.c, "extra", "x", 1)
        r = meta(self.c, "extra", folder="One more")
        self.assertEqual(r.status_code, 402)
        self.assertIn("Premium keeps 12 folders", r.data["detail"])
        self.assertEqual(len(listing(self.c)["folders"]), cap)
        self.assertEqual(meta(self.c, "extra", folder="f0").data["folder"], "F0")   # an existing one is always allowed

    def test_someone_over_the_number_keeps_every_folder(self):
        for i in range(8):
            put(self.c, f"n{i}", "x", 1)
        Membership.objects.filter(user=self.me).update(tier="premium")
        for i in range(8):
            meta(self.c, f"n{i}", folder=f"F{i}")
        Membership.objects.filter(user=self.me).update(tier="free")
        r = listing(self.c)
        self.assertEqual(len(r["folders"]), 8)
        self.assertEqual(meta(self.c, "n0", folder="").data["folder"], "")      # can still remove
        self.assertEqual(meta(self.c, "n0", folder="F1").status_code, 200)       # and re-file into one it has

    def test_limits_are_published_before_anything_is_pressed(self):
        r = listing(self.c)
        self.assertEqual(r["folder_limit"], 6)
        self.assertIn("StatZ keeps 24 folders", r["folder_note"])

    def test_not_yours_and_not_this_app(self):
        other = User.objects.create_user(username="other", password="x-test-only-1")
        oc = APIClient(); oc.force_authenticate(other)
        put(self.c, "a", "x", 1)
        self.assertEqual(meta(oc, "a", pinned=True).status_code, 404)
        self.assertEqual(self.c.patch(f"{B}journalz/a/meta/", {"pinned": True}, format="json").status_code, 400)
        self.assertEqual(meta(self.c, "a", pinned="yes").status_code, 400)


class LinkTests(Base):
    def links(self, wid):
        return self.c.get(f"{B}sentencez/{wid}/links/").data

    def test_out_and_back_by_title(self):
        put(self.c, "a", "see [[Chorus]] and [[Nowhere]] and [[chorus]]", 1, name="Verse")
        put(self.c, "b", "la la", 1, name="Chorus")
        r = self.links("a")
        self.assertEqual(r["out"], [{"title": "Chorus", "wid": "b"}, {"title": "Nowhere", "wid": None}])
        self.assertEqual(self.links("b")["back"], [{"wid": "a", "name": "Verse"}])

    def test_a_rename_carries_the_links(self):
        put(self.c, "a", "see [[Chorus]]", 1, name="Verse")
        put(self.c, "b", "la la", 1, name="Chorus")
        put(self.c, "b", "la la", 2, name="Hook")
        self.assertEqual(self.c.get(f"{B}sentencez/a/").data["data"]["text"], "see [[Hook]]")
        self.assertEqual(self.links("a")["out"], [{"title": "Hook", "wid": "b"}])

    def test_only_yours_and_only_notes(self):
        other = User.objects.create_user(username="o2", password="x-test-only-1")
        oc = APIClient(); oc.force_authenticate(other)
        put(self.c, "a", "[[X]]", 1)
        self.assertEqual(oc.get(f"{B}sentencez/a/links/").status_code, 404)
        self.assertEqual(self.c.get(f"{B}journalz/a/links/").status_code, 400)
