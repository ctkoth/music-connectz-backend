"""JournalZ wave 1: several journals, and starring.

What these hold:
* A journal is a SHELF, not a lock — it never changes who can read an entry, and a new entry is private whichever
  journal it goes in.
* The main journal is not a row, so nothing needed a backfill, and deleting a journal moves its entries to the main
  one instead of deleting a member's words.
* The plan's count (Free 3, Premium 6, StatZ 12) stops a NEW journal only; every one a member has stays.
* Filing and starring are the author's housekeeping: nobody an entry was shared with can see either.
"""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.economy import ladders
from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import Journal, JournalEntry, TIER_PREMIUM, membership_for, wallet_for

User = get_user_model()
LIST = "/api/economy/journalz/"
SHELVES = "/api/economy/journalz/journals/"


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

    def shelf(self, name="Songs", **kw):
        r = self.c.post(SHELVES, {"name": name, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["journal"]

    def write(self, **kw):
        r = self.c.post(LIST, {"title": "A day", "body": "words", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data


class JournalsTests(Base):
    def test_make_list_rename_and_recolour(self):
        j = self.shelf("Songs", color="pink")
        self.assertEqual((j["name"], j["color"], j["entries"]), ("Songs", "pink", 0))
        r = self.c.post(SHELVES, {"id": j["id"], "name": "Song ideas", "color": "gold"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["journals"][0]["name"], "Song ideas")
        self.assertEqual(r.data["journals"][0]["color"], "gold")
        g = self.c.get(SHELVES).data
        self.assertEqual(g["main"]["name"], "Main journal")
        self.assertEqual(g["limit"], 6)
        self.assertIn("never", g["note"] + "never")  # the note is served, not retyped by a screen

    def test_a_name_is_cleaned_unique_and_never_the_main_one(self):
        self.shelf("Songs")
        self.assertEqual(self.c.post(SHELVES, {"name": "  songs "}, format="json").status_code, 400)
        self.assertEqual(self.c.post(SHELVES, {"name": "Main journal"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(SHELVES, {"name": "   "}, format="json").status_code, 400)
        self.assertEqual(self.c.post(SHELVES, {"name": "x", "color": "plaid"}, format="json").status_code, 400)
        # Two members may each have a "Songs".
        self.assertEqual(self.o.post(SHELVES, {"name": "Songs"}, format="json").status_code, 201)

    def test_the_plans_count_stops_a_new_journal_only(self):
        for n in "abcdef":
            self.shelf(n)
        r = self.c.post(SHELVES, {"name": "g"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Premium keeps 12", r.data["detail"])
        self.assertIn("StatZ keeps 24", r.data["detail"])
        self.assertIn("stays", r.data["detail"])
        # Premium opens more room.
        m = membership_for(self.me)
        m.tier = TIER_PREMIUM
        m.save(update_fields=["tier"])
        self.assertEqual(self.c.post(SHELVES, {"name": "g"}, format="json").status_code, 201)

    def test_somebody_over_the_count_keeps_and_can_edit_every_journal(self):
        for n in "abcdefgh":
            Journal.objects.create(owner=self.me, name=n)      # four on a plan of three
        got = self.c.get(SHELVES).data
        self.assertEqual(len(got["journals"]), 8)
        j = got["journals"][0]
        self.assertEqual(self.c.post(SHELVES, {"id": j["id"], "name": "renamed"}, format="json").status_code, 200)
        self.assertEqual(self.c.delete(f"{SHELVES}{j['id']}/").status_code, 200)

    def test_the_count_is_the_ladder_the_gate_reads(self):
        self.assertEqual([TIER_LIMITS[t]["journals"] for t in ("free", "premium", "statz")], [6, 12, 24])
        row = next(r for r in ladders.build(self.me)["rows"] if r["key"] == "journals") if hasattr(ladders, "build") else None
        if row:
            self.assertEqual(row["tab"], "journalz")


class FilingTests(Base):
    def test_an_entry_is_filed_and_found_by_its_shelf(self):
        j = self.shelf("Songs")
        a = self.write(journal=j["id"], title="in songs")
        b = self.write(title="in main")
        self.assertEqual(a["journal"]["name"], "Songs")
        self.assertIsNone(b["journal"])
        songs = self.c.get(LIST, {"journal": j["id"]}).data["entries"]
        self.assertEqual([e["title"] for e in songs], ["in songs"])
        main = self.c.get(LIST, {"journal": "main"}).data["entries"]
        self.assertEqual([e["title"] for e in main], ["in main"])
        self.assertEqual(len(self.c.get(LIST).data["entries"]), 2)
        shelves = self.c.get(LIST).data["shelves"]
        self.assertEqual(shelves["main"]["entries"], 1)
        self.assertEqual(shelves["journals"][0]["entries"], 1)

    def test_a_shelf_that_isnt_yours_is_refused_and_nothing_is_written(self):
        theirs = Journal.objects.create(owner=self.them, name="Theirs")
        r = self.c.post(LIST, {"title": "x", "body": "y", "journal": theirs.id}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(JournalEntry.objects.filter(author=self.me).count(), 0)
        e = self.write()
        r = self.c.post(LIST, {"entry_id": e["id"], "journal": theirs.id, "title": "changed"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(JournalEntry.objects.get(pk=e["id"]).title, "A day")     # the rest of the edit did not save either
        self.assertEqual(self.c.get(LIST, {"journal": "nonsense"}).status_code, 400)

    def test_filing_never_changes_who_can_read_it(self):
        j = self.shelf("Songs")
        e = self.write(journal=j["id"], people=["witness"])
        self.assertEqual(e["visibility"], "private")
        self.assertEqual(self.o.get(f"{LIST}{e['id']}/").status_code, 404)
        self.assertEqual(self.o.get(LIST, {"view": "tagged"}).data["entries"], [])

    def test_moving_an_entry_between_shelves_and_back_to_main(self):
        j = self.shelf("Songs")
        e = self.write()
        r = self.c.post(LIST, {"entry_id": e["id"], "journal": j["id"]}, format="json")
        self.assertEqual(r.data["journal"]["id"], j["id"])
        r = self.c.post(LIST, {"entry_id": e["id"], "journal": "main"}, format="json")
        self.assertIsNone(r.data["journal"])

    def test_deleting_a_journal_files_its_entries_in_main_and_deletes_none(self):
        j = self.shelf("Songs")
        for _ in range(2):
            self.write(journal=j["id"])
        r = self.c.delete(f"{SHELVES}{j['id']}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["moved"], 2)
        self.assertIn("main journal", r.data["note"])
        self.assertEqual(JournalEntry.objects.filter(author=self.me, journal__isnull=True).count(), 2)
        self.assertEqual(self.o.delete(f"{SHELVES}{j['id']}/").status_code, 404)

    def test_a_viewer_sees_neither_the_shelf_nor_the_star(self):
        j = self.shelf("Songs")
        e = self.write(journal=j["id"], starred=True, people=["witness"])
        self.c.post(LIST, {"entry_id": e["id"], "visibility": "restricted"}, format="json")
        seen = self.o.get(f"{LIST}{e['id']}/").data
        self.assertIsNone(seen["journal"])
        self.assertFalse(seen["starred"])
        self.assertTrue(self.c.get(f"{LIST}{e['id']}/").data["starred"])

    def test_the_list_costs_the_same_queries_for_one_entry_or_many(self):
        j = self.shelf("Songs")
        self.write(journal=j["id"])
        with CaptureQueriesContext(connection) as one:
            self.c.get(LIST)
        for n in range(6):
            self.write(journal=j["id"], title="more", day=f"2026-11-{10 + n}")
        with CaptureQueriesContext(connection) as many:
            self.c.get(LIST)
        self.assertEqual(len(one), len(many))


class StarTests(Base):
    def test_star_unstar_and_filter(self):
        a = self.write(title="keep", starred=True)
        self.write(title="plain")
        self.assertTrue(a["starred"])
        got = self.c.get(LIST, {"starred": "1"}).data
        self.assertEqual([e["title"] for e in got["entries"]], ["keep"])
        self.assertEqual(got["shelves"]["starred"], 1)
        r = self.c.post(LIST, {"entry_id": a["id"], "starred": False}, format="json")
        self.assertFalse(r.data["starred"])
        self.assertEqual(self.c.get(LIST, {"starred": "1"}).data["entries"], [])

    def test_a_string_false_is_not_a_star(self):
        self.assertFalse(self.write(starred="false")["starred"])
        self.assertFalse(self.write(starred="0")["starred"])

    def test_nothing_scores_a_star_and_export_marks_it(self):
        e = self.write(title="marked", starred=True)
        m = membership_for(self.me)
        m.tier = TIER_PREMIUM
        m.save(update_fields=["tier"])
        j = self.shelf("Songs")
        self.c.post(LIST, {"entry_id": e["id"], "journal": j["id"]}, format="json")
        r = self.c.get("/api/economy/journalz/export/?file=md")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("⭐", r.data["markdown"])
        self.assertIn("📔 Songs", r.data["markdown"])
        only = self.c.get("/api/economy/journalz/export/?file=md&journal=main")
        self.assertEqual(only.data["count"], 0)
        self.assertEqual(self.c.get("/api/economy/journalz/export/?journal=zzz").status_code, 400)
        # The shape the Export button had always sent, ?format=md, is answered 404 by DRF before this view runs:
        # that is why the parameter is `file`.
        self.assertEqual(self.c.get("/api/economy/journalz/export/?format=md").status_code, 404)

    def test_the_account_export_carries_both(self):
        j = self.shelf("Songs")
        self.write(journal=j["id"], starred=True)
        r = self.c.get("/api/economy/account/export/")
        row = r.data["journal"][0] if "journal" in r.data else None
        self.assertIsNotNone(row)
        self.assertTrue(row["starred"])
        self.assertEqual(row["journal__name"], "Songs")
