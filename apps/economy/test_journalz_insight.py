"""JournalZ wave 2: the calendar, the stats, and the tag manager.

What these hold:
* Counts of what happened, never a score — and words written is not counted at all.
* A tag rewrite is preview-first, never grows an entry's tags, never touches `edited_at`, and only reaches the
  member's own entries.
"""
import inspect
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import journalz_insight
from apps.economy.models import Journal, JournalEntry, membership_for, wallet_for

User = get_user_model()
CAL = "/api/economy/journalz/calendar/"
STATS = "/api/economy/journalz/stats/"
TAGS = "/api/economy/journalz/tags/"


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        self.them = User.objects.create_user(username="witness", password="hunter2hunter2")
        for u in (self.me, self.them):
            membership_for(u)
            wallet_for(u)
        self.c = APIClient()
        self.c.force_authenticate(self.me)
        self.today = timezone.localdate()

    def entry(self, day, user=None, **kw):
        kw.setdefault("body", "b")
        return JournalEntry.objects.create(author=user or self.me, day=day, title="t", **kw)


class CalendarTests(Base):
    def test_days_counts_and_stars_for_one_month(self):
        self.entry(date(2026, 3, 5))
        self.entry(date(2026, 3, 5), starred=True)
        self.entry(date(2026, 3, 20))
        self.entry(date(2026, 4, 1))
        r = self.c.get(CAL, {"month": "2026-03"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([(d["day"], d["count"], d["starred"]) for d in r.data["days"]],
                         [("2026-03-05", 2, True), ("2026-03-20", 1, False)])
        self.assertEqual((r.data["entries"], r.data["days_kept"], r.data["days_in_month"]), (3, 2, 31))
        self.assertEqual(r.data["first_weekday"], date(2026, 3, 1).weekday())

    def test_prev_and_next_skip_empty_months(self):
        self.entry(date(2026, 1, 10))
        self.entry(date(2026, 6, 2))
        r = self.c.get(CAL, {"month": "2026-03"})
        self.assertEqual((r.data["prev"], r.data["next"], r.data["entries"]), ("2026-01", "2026-06", 0))
        self.assertIsNone(self.c.get(CAL, {"month": "2026-06"}).data["next"])

    def test_december_rolls_into_the_next_year(self):
        self.entry(date(2026, 12, 31))
        self.entry(date(2027, 1, 1))
        r = self.c.get(CAL, {"month": "2026-12"})
        self.assertEqual((r.data["entries"], r.data["days_in_month"], r.data["next"]), (1, 31, "2027-01"))

    def test_only_my_entries_and_my_shelf(self):
        j = Journal.objects.create(owner=self.me, name="Songs", color="cyan")
        self.entry(date(2026, 3, 5), journal=j)
        self.entry(date(2026, 3, 6))
        self.entry(date(2026, 3, 7), user=self.them)
        self.assertEqual(self.c.get(CAL, {"month": "2026-03"}).data["entries"], 2)
        self.assertEqual(self.c.get(CAL, {"month": "2026-03", "journal": str(j.id)}).data["entries"], 1)
        self.assertEqual(self.c.get(CAL, {"month": "2026-03", "journal": "main"}).data["entries"], 1)

    def test_junk_is_refused_not_guessed(self):
        self.assertEqual(self.c.get(CAL, {"month": "march"}).status_code, 400)
        self.assertEqual(self.c.get(CAL, {"month": "2026-13"}).status_code, 400)
        self.assertEqual(self.c.get(CAL, {"journal": "x"}).status_code, 400)

    def test_default_is_this_month_and_a_quiet_one_is_an_empty_list(self):
        r = self.c.get(CAL)
        self.assertEqual((r.data["month"], r.data["days"]), (self.today.strftime("%Y-%m"), []))

    def test_signed_out_is_refused(self):
        self.assertIn(APIClient().get(CAL).status_code, (401, 403))


class StatsTests(Base):
    def test_every_month_present_and_counts_add_up(self):
        self.entry(self.today)
        self.entry(self.today)
        self.entry(self.today - timedelta(days=1), mood="great", tags=["a", "b"])
        r = self.c.get(STATS)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data["months"]), 12)
        self.assertEqual(r.data["months"][-1]["month"], self.today.strftime("%Y-%m"))
        self.assertEqual(sum(m["entries"] for m in r.data["months"]) <= r.data["entries"], True)
        self.assertEqual((r.data["entries"], r.data["days_kept"]), (3, 2))
        self.assertEqual(sum(w["entries"] for w in r.data["weekdays"]), 3)
        self.assertEqual(r.data["moods"], [{"key": "great", "label": "Great 😄", "count": 1}])
        self.assertEqual(r.data["mood_unset"], 2)
        self.assertEqual(r.data["tags_used"], 2)

    def test_longest_run_beats_the_current_one(self):
        for n in (30, 29, 28, 27, 26):
            self.entry(self.today - timedelta(days=n))
        self.entry(self.today)
        r = self.c.get(STATS)
        self.assertEqual((r.data["longest_streak"], r.data["streak"]), (5, 1))
        self.assertEqual(r.data["longest_streak_ends"], (self.today - timedelta(days=26)).isoformat())

    def test_today_not_written_yet_does_not_break_the_current_streak(self):
        self.entry(self.today - timedelta(days=1))
        self.entry(self.today - timedelta(days=2))
        self.assertEqual(self.c.get(STATS).data["streak"], 2)

    def test_nothing_written_is_zero_and_none_not_a_made_up_date(self):
        r = self.c.get(STATS)
        self.assertEqual((r.data["entries"], r.data["longest_streak"], r.data["first_day"]), (0, 0, None))

    def test_words_are_not_counted_and_nothing_is_scored(self):
        src = inspect.getsource(journalz_insight)
        self.assertNotIn("len(e.body", src)
        self.assertNotIn("len(body", src)
        r = self.c.get(STATS)
        for k in ("words", "score", "rating", "depth", "words_written"):
            self.assertNotIn(k, r.data)
        self.assertIn("Words written is not counted", r.data["note"])

    def test_one_query_for_the_rows_however_many_entries(self):
        for n in range(20):
            self.entry(self.today - timedelta(days=n), tags=["x"])
        with CaptureQueriesContext(connection) as q:
            self.c.get(STATS)
        small = len(q)
        for n in range(20, 60):
            self.entry(self.today - timedelta(days=n), tags=["x"])
        with CaptureQueriesContext(connection) as q:
            self.c.get(STATS)
        self.assertEqual(len(q), small)


class TagTests(Base):
    def test_list_is_every_tag_uncapped_with_counts(self):
        for n in range(45):
            self.entry(self.today - timedelta(days=n), tags=[f"t{n:02d}"])
        self.entry(self.today, tags=["t00"])
        r = self.c.get(TAGS)
        self.assertEqual(r.data["total"], 45)
        self.assertEqual(r.data["tags"][0], {"tag": "t00", "count": 2})

    def test_a_rename_without_dry_false_only_counts(self):
        e = self.entry(self.today, tags=["bristol", "gig"])
        r = self.c.post(TAGS, {"action": "rename", "tag": "bristol", "to": "bristle"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data["dry"])
        self.assertEqual(r.data["entries"], 1)
        e.refresh_from_db()
        self.assertEqual(e.tags, ["bristol", "gig"])

    def test_rename_applies_and_does_not_touch_edited_at(self):
        e = self.entry(self.today, tags=["bristol", "gig"])
        r = self.c.post(TAGS, {"action": "rename", "tag": "#Bristol", "to": "#BRISTOL-UK", "dry": False}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        e.refresh_from_db()
        self.assertEqual(e.tags, ["bristol-uk", "gig"])
        self.assertIsNone(e.edited_at)
        self.assertIn("bristol-uk", [t["tag"] for t in r.data["tags"]])

    def test_a_merge_keeps_one_copy_and_never_grows_a_list(self):
        both = self.entry(self.today, tags=["a", "b"])
        one = self.entry(self.today - timedelta(days=1), tags=["a"])
        pre = self.c.post(TAGS, {"action": "rename", "tag": "a", "to": "b"}, format="json").data
        self.assertEqual((pre["entries"], pre["merged"]), (2, 1))
        self.c.post(TAGS, {"action": "rename", "tag": "a", "to": "b", "dry": False}, format="json")
        both.refresh_from_db(); one.refresh_from_db()
        self.assertEqual(both.tags, ["b"])
        self.assertEqual(one.tags, ["b"])

    def test_delete_removes_only_that_tag(self):
        e = self.entry(self.today, tags=["a", "b"], body="my words")
        self.c.post(TAGS, {"action": "delete", "tag": "a", "dry": False}, format="json")
        e.refresh_from_db()
        self.assertEqual((e.tags, e.body), (["b"], "my words"))

    def test_the_preview_says_how_many_are_shared(self):
        self.entry(self.today, tags=["a"], visibility=JournalEntry.VIS_PUBLIC)
        self.entry(self.today - timedelta(days=1), tags=["a"])
        r = self.c.post(TAGS, {"action": "delete", "tag": "a"}, format="json")
        self.assertEqual((r.data["entries"], r.data["shared"]), (2, 1))
        self.assertIn("1 of them shared", r.data["summary"])

    def test_it_never_reaches_somebody_elses_entries(self):
        theirs = self.entry(self.today, user=self.them, tags=["a"])
        mine = self.entry(self.today, tags=["a"])
        self.c.post(TAGS, {"action": "rename", "tag": "a", "to": "z", "dry": False}, format="json")
        theirs.refresh_from_db(); mine.refresh_from_db()
        self.assertEqual((theirs.tags, mine.tags), (["a"], ["z"]))

    def test_refusals(self):
        self.entry(self.today, tags=["a"])
        post = lambda **b: self.c.post(TAGS, b, format="json")
        self.assertEqual(post(action="explode", tag="a").status_code, 400)
        self.assertEqual(post(action="rename", tag="").status_code, 400)
        self.assertEqual(post(action="rename", tag="a").status_code, 400)
        self.assertEqual(post(action="rename", tag="a", to="a").status_code, 400)
        self.assertEqual(post(action="delete", tag="nope").status_code, 400)
        self.assertEqual(post(action="rename", tag="a", to="x", dry="false").data["dry"], False)


class OnThisDayTests(Base):
    URL = "/api/economy/journalz/onthisday/"

    def test_earlier_years_only_and_only_mine(self):
        self.entry(date(2024, 12, 20), body="two years back")
        self.entry(date(2025, 12, 20))
        self.entry(date(2026, 12, 20))            # today itself is not "on this day"
        self.entry(date(2025, 12, 21))
        self.entry(date(2025, 12, 20), user=self.them)
        r = self.c.get(self.URL, {"day": "2026-12-20"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([(e["year"], e["years_ago"]) for e in r.data["entries"]], [(2025, 1), (2024, 2)])
        self.assertEqual(r.data["entries"][1]["snippet"], "two years back")

    def test_nothing_is_an_empty_list_and_junk_is_refused(self):
        self.assertEqual(self.c.get(self.URL, {"day": "2026-12-20"}).data["entries"], [])
        self.assertEqual(self.c.get(self.URL, {"day": "nope"}).status_code, 400)
        self.assertEqual(self.c.get(self.URL, {"journal": "x"}).status_code, 400)


class WhereTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("wh6", "wh6@mcz.test", "pw12345!")
        self.o = User.objects.create_user("wh6o", "wh6o@mcz.test", "pw12345!")
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def mk(self, day, place="", people=(), user=None):
        return JournalEntry.objects.create(author=user or self.u, day=day, title="t", place_name=place, people=list(people))

    def test_places_and_people_are_counted_case_insensitively_with_the_last_day(self):
        self.mk(date(2026, 1, 5), "Bristol", ["sam", "Alex"])
        self.mk(date(2026, 3, 9), "bristol", ["sam"])
        self.mk(date(2026, 2, 1), "Home")
        r = self.c.get("/api/economy/journalz/where/").data
        self.assertEqual([(x["name"].lower(), x["count"], x["last"]) for x in r["places"]],
                         [("bristol", 2, "2026-03-09"), ("home", 1, "2026-02-01")])
        self.assertEqual(r["places"][0]["name"].lower(), "bristol")
        self.assertEqual([(x["name"], x["count"]) for x in r["people"]], [("sam", 2), ("alex", 1)])
        self.assertNotIn("lat", str(r))

    def test_only_my_entries_and_the_shelf_scope_and_a_junk_shelf_is_a_400(self):
        self.mk(date(2026, 1, 5), "Mine")
        self.mk(date(2026, 1, 5), "Theirs", user=self.o)
        self.assertEqual([x["name"] for x in self.c.get("/api/economy/journalz/where/").data["places"]], ["Mine"])
        self.assertEqual(self.c.get("/api/economy/journalz/where/", {"journal": "nope"}).status_code, 400)

    def test_the_list_filters_by_place_exactly_and_without_case(self):
        a = self.mk(date(2026, 1, 5), "Bristol"); self.mk(date(2026, 1, 6), "Bath")
        r = self.c.get("/api/economy/journalz/", {"place": "BRISTOL"})
        self.assertEqual([e["id"] for e in r.data["entries"]], [a.id])
