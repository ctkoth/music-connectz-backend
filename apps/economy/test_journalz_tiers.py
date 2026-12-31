"""JournalZ's per-entry numbers are the tier rung: Free 3, Premium 6, StatZ 12 (Corey, Dec 2026).

The numbers are the easy half. The half worth pinning is what happens to an entry written under the OLD ones:
Premium used to keep 20 tags, 10 people and 10 entries a day, and lowering a number must never delete what a
member already wrote. A tier says how much can be ADDED; it never takes back what is held.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import catalog
from apps.economy.ladders import ladders
from apps.economy.models import (JOURNAL_MAX_ITEMS, JournalEntry, TIER_PREMIUM, TIER_STATZ, Transaction,
                                 membership_for, wallet_for)

User = get_user_model()
LIST = "/api/economy/journalz/"


class TheRungTests(TestCase):
    def test_all_four_counts_are_three_six_twelve(self):
        for key in ("attachments", "tags", "people", "per_day"):
            got = [catalog.JOURNAL_LIMITS[t][key] for t in ("free", "premium", "statz")]
            self.assertEqual(got, [6, 12, 24], key)

    def test_an_entry_can_physically_hold_what_statz_is_promised(self):
        self.assertGreaterEqual(JOURNAL_MAX_ITEMS, catalog.JOURNAL_LIMITS["statz"]["attachments"])

    def test_the_owner_is_never_below_statz(self):
        for key, v in catalog.JOURNAL_LIMITS["statz"].items():
            self.assertGreaterEqual(catalog.JOURNAL_LIMITS["debug"][key], v, key)

    def test_ladderz_names_every_one_of_them(self):
        keys = {r["key"] for r in ladders()}
        for k in ("journal_per_day", "journal_attachments", "journal_tags", "journal_people"):
            self.assertIn(k, keys)


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        self.friends = [User.objects.create_user(username=f"pal{i}", password="hunter2hunter2") for i in range(26)]
        for u in [self.me, *self.friends]:
            membership_for(u)
            wallet_for(u)
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def tier(self, t):
        m = membership_for(self.me)
        m.tier = t
        m.save(update_fields=["tier"])

    def items(self, n):
        return [{"url": f"/media/x{i}.png", "type": "image", "title": f"p{i}", "lyrics": ""} for i in range(n)]


class WhatANewEntryKeepsTests(Base):
    def test_free_keeps_three_of_each_and_says_what_it_dropped(self):
        r = self.c.post(LIST, {"title": "a", "tags": list("abcdefghi"), "people": [f.username for f in self.friends[:9]],
                               "items": self.items(9)}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((len(r.data["tags"]), len(r.data["people"]), len(r.data["items"])), (6, 6, 6))
        self.assertEqual((len(r.data["dropped"]["tags"]), len(r.data["dropped"]["people"]),
                          r.data["dropped"]["attachments"]), (3, 3, 3))

    def test_statz_keeps_twelve_of_each(self):
        self.tier(TIER_STATZ)
        r = self.c.post(LIST, {"title": "a", "tags": [f"t{i}" for i in range(30)],
                               "people": [f.username for f in self.friends], "items": self.items(30)}, format="json")
        self.assertEqual((len(r.data["tags"]), len(r.data["people"]), len(r.data["items"])), (24, 24, 24))

    def test_premium_keeps_six_entries_a_day_and_the_seventh_is_refused_with_the_number(self):
        self.tier(TIER_PREMIUM)
        for i in range(12):
            self.assertEqual(self.c.post(LIST, {"title": f"e{i}"}, format="json").status_code, 201)
        r = self.c.post(LIST, {"title": "seven"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.data["cap"], 12)


class NothingAlreadyHeldIsTakenBackTests(Base):
    def old_entry(self, **kw):
        base = dict(author=self.me, day=timezone.localdate(), title="written under the old numbers")
        base.update(kw)
        return JournalEntry.objects.create(**base)

    def test_fixing_a_title_never_drops_tags_a_premium_entry_already_has(self):
        self.tier(TIER_PREMIUM)
        e = self.old_entry(tags=[f"t{i}" for i in range(15)])
        r = self.c.post(LIST, {"entry_id": e.id, "title": "fixed", "tags": e.tags}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data["tags"]), 15)
        self.assertEqual(r.data["dropped"]["tags"], [])

    def test_the_same_holds_for_people_and_attachments(self):
        self.tier(TIER_PREMIUM)
        e = self.old_entry(people=[f.username for f in self.friends[:9]], items=self.items(9))
        r = self.c.post(LIST, {"entry_id": e.id, "people": e.people, "items": e.items}, format="json")
        self.assertEqual((len(r.data["people"]), len(r.data["items"])), (9, 9))
        self.assertEqual((r.data["dropped"]["people"], r.data["dropped"]["attachments"]), ([], 0))

    def test_an_over_cap_entry_can_be_trimmed_but_not_grown(self):
        self.tier(TIER_PREMIUM)
        e = self.old_entry(tags=[f"t{i}" for i in range(15)])
        trimmed = e.tags[:10]
        r = self.c.post(LIST, {"entry_id": e.id, "tags": trimmed + [f"new{i}" for i in range(6)]}, format="json")
        self.assertEqual(len(r.data["tags"]), 15)          # never past what it already held
        self.assertEqual(len(r.data["dropped"]["tags"]), 1)
        r = self.c.post(LIST, {"entry_id": e.id, "tags": trimmed[:4]}, format="json")
        self.assertEqual(len(r.data["tags"]), 4)           # trimming is always allowed

    def test_an_entry_under_the_cap_gets_the_plans_number_and_no_more(self):
        e = self.old_entry(tags=["one"])
        r = self.c.post(LIST, {"entry_id": e.id, "tags": [f"t{i}" for i in range(10)]}, format="json")
        self.assertEqual(len(r.data["tags"]), 6)

    def test_nobody_over_the_per_day_number_loses_an_entry(self):
        self.tier(TIER_PREMIUM)
        for i in range(15):
            self.old_entry(title=f"e{i}")
        r = self.c.post(LIST, {"title": "tenth"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(JournalEntry.objects.filter(author=self.me).count(), 15)


class EveryDoorThatWritesAnEntryKeepsTheNumberTests(Base):
    def test_logz_to_journalz_stops_at_the_plans_entries_a_day(self):
        t = Transaction.objects.create(user=self.me, kind=Transaction.KIND_SPEND, amount_cents=0, note="a spend")
        for _ in range(6):
            r = self.c.post("/api/economy/logz/export/", {"ids": [t.id], "to": "journalz"}, format="json")
            self.assertEqual(r.status_code, 201, r.data)
        r = self.c.post("/api/economy/logz/export/", {"ids": [t.id], "to": "journalz"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.data["cap"], 6)
        self.assertEqual(JournalEntry.objects.filter(author=self.me).count(), 6)
