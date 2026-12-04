"""BudgetZ wave 3: trends over months, and rollover on a category limit. Arithmetic over the member's own lines, never a score.

Pinned:
  * Trends are plain sums, one grouped query, every month in the window present (a quiet month is a visible zero), and an
    average is only over months that had lines — a month with nothing entered is not a month of spending nothing.
  * Rollover starts from the month it is turned on and never reaches back; unspent carries, overspending is NOT taken off, a month
    with nothing spent carries the whole limit, and it is capped at 12 months back.
  * Setting rollover needs a limit; a limit change alone does not touch it; junk is refused rather than guessed.
  * It spends and earns nothing.
"""
import datetime as dt
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from . import budgetz as B
from .models import BudgetLimit, BudgetLine

User = get_user_model()
D = dt.date


def line(u, on, cents, cat="Food", kind="expense"):
    return BudgetLine.objects.create(user=u, kind=kind, category=cat, amount_cents=cents, on=on)


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("budtrend", "bt@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)


class TrendsTests(Base):
    def test_every_month_is_present_and_sums_are_plain_addition(self):
        line(self.u, D(2026, 10, 3), 10000); line(self.u, D(2026, 10, 9), 5000)
        line(self.u, D(2026, 12, 1), 7000, cat="Gear"); line(self.u, D(2026, 12, 2), 90000, cat="Gigs", kind="income")
        d = self.c.get("/api/economy/budgetz/trends/?months=3&month=2026-12").data
        self.assertEqual(d["months"], ["2026-10", "2026-11", "2026-12"])
        self.assertEqual([m["spent_cents"] for m in d["totals"]], [15000, 0, 7000])           # November is a visible zero
        self.assertEqual(d["totals"][2]["left_cents"], 83000)
        food = next(r for r in d["categories"] if r["category"] == "Food")
        self.assertEqual((food["by_month"], food["total_cents"]), ([15000, 0, 0], 15000))
        self.assertEqual([r["category"] for r in d["categories"]], ["Food", "Gear"])            # biggest first; income is not a category row
        self.assertEqual(d["active_months"], 2)                                               # November had no lines, so it is not averaged in
        self.assertIn("not good or bad", d["note"])

    def test_a_junk_window_is_six_and_the_choices_are_served(self):
        self.assertEqual(self.c.get("/api/economy/budgetz/trends/?months=7").data["months_n"], 6)
        self.assertEqual(self.c.get("/api/economy/budgetz/trends/?months=abc").data["months_n"], 6)
        self.assertEqual(self.c.get("/api/economy/budgetz/trends/?months=12").data["choices"], [3, 6, 12])
        self.assertEqual(len(self.c.get("/api/economy/budgetz/trends/?months=12&month=2026-03").data["months"]), 12)

    def test_it_is_one_grouped_query_however_many_lines(self):
        for i in range(30):
            line(self.u, D(2026, 12, 1 + i % 25), 100 + i)
        with CaptureQueriesContext(connection) as few:
            self.c.get("/api/economy/budgetz/trends/?months=6&month=2026-12")
        for i in range(60):
            line(self.u, D(2026, 11, 1 + i % 25), 100 + i, cat=f"C{i % 7}")
        with CaptureQueriesContext(connection) as many:
            self.c.get("/api/economy/budgetz/trends/?months=6&month=2026-12")
        self.assertEqual(len(few), len(many))

    def test_it_is_only_the_members_own_lines(self):
        other = User.objects.create_user("budother", "bo@mcz.test", "pw12345!")
        line(other, D(2026, 12, 1), 99999)
        d = self.c.get("/api/economy/budgetz/trends/?months=3&month=2026-12").data
        self.assertEqual(sum(m["spent_cents"] for m in d["totals"]), 0)


class RolloverTests(Base):
    def _set(self, **body):
        return self.c.put("/api/economy/budgetz/limit/?month=2026-12", {"category": "Food", **body}, format="json")

    def _food(self, month):
        d = self.c.get(f"/api/economy/budgetz/?month={month}").data
        return next(c for c in d["categories"] if c["category"] == "Food")

    def test_it_starts_from_the_month_it_is_turned_on_and_carries_unspent_only(self):
        with patch.object(B, "_today", return_value=D(2026, 10, 15)):
            self.assertEqual(self._set(amount="100", rollover=True).status_code, 200)
        line(self.u, D(2026, 10, 5), 4000)        # October: 60.00 unspent
        line(self.u, D(2026, 11, 5), 15000)       # November: overspent by 50.00 — NOT taken off
        f = self._food("2026-12")
        self.assertEqual(f["carried_cents"], 6000)                      # 6000 + max(0, 10000-15000)=0
        self.assertEqual(f["available_cents"], 16000)
        self.assertTrue(f["rollover"])
        self.assertEqual(self._food("2026-10")["carried_cents"], 0)    # the month it started carries nothing in
        self.assertEqual(self._food("2026-11")["carried_cents"], 6000)

    def test_a_month_with_nothing_spent_carries_the_whole_limit_and_over_uses_what_is_available(self):
        with patch.object(B, "_today", return_value=D(2026, 10, 15)):
            self._set(amount="100", rollover=True)
        f = self._food("2026-12")                                        # Oct and Nov both empty: 100 + 100 carried
        self.assertEqual((f["carried_cents"], f["available_cents"]), (20000, 30000))
        line(self.u, D(2026, 12, 2), 25000)
        self.assertFalse(self._food("2026-12")["over"])                  # 250 spent against 300 available
        line(self.u, D(2026, 12, 3), 6000)
        self.assertTrue(self._food("2026-12")["over"])

    def test_it_never_reaches_back_before_it_was_turned_on(self):
        line(self.u, D(2026, 9, 5), 1000)
        with patch.object(B, "_today", return_value=D(2026, 11, 20)):
            self._set(amount="100", rollover=True)
        self.assertEqual(self._food("2026-12")["carried_cents"], 10000)  # only November counts, not September or October

    def test_the_look_back_is_capped_at_twelve_months(self):
        with patch.object(B, "_today", return_value=D(2020, 1, 10)):
            self._set(amount="10", rollover=True)
        self.assertEqual(self._food("2026-12")["carried_cents"], 12 * 1000)

    def test_turning_it_off_clears_it_and_a_limit_change_alone_does_not_touch_it(self):
        with patch.object(B, "_today", return_value=D(2026, 10, 15)):
            self._set(amount="100", rollover=True)
        self._set(amount="120")                                          # new amount, rollover untouched
        row = BudgetLimit.objects.get(user=self.u, category="Food")
        self.assertTrue(row.rollover)
        self.assertEqual(row.rollover_since, D(2026, 10, 1))
        self._set(rollover=False)
        row.refresh_from_db()
        self.assertFalse(row.rollover)
        self.assertIsNone(row.rollover_since)
        self.assertEqual(self._food("2026-12")["carried_cents"], 0)

    def test_rollover_needs_a_limit_and_junk_is_refused_not_guessed(self):
        self.assertEqual(self._set(rollover=True).status_code, 400)            # no limit yet
        self._set(amount="50")
        self.assertEqual(self._set(rollover="maybe").status_code, 400)
        self.assertFalse(BudgetLimit.objects.get(user=self.u, category="Food").rollover)
        self.assertEqual(self.c.put("/api/economy/budgetz/limit/", {"category": "Food"}, format="json").status_code, 400)

    def test_clearing_the_limit_still_works(self):
        self._set(amount="50")
        self._set(amount="")
        self.assertFalse(BudgetLimit.objects.filter(user=self.u, category="Food").exists())


class FreeTests(TestCase):
    def test_it_spends_and_earns_nothing(self):
        import inspect
        src = inspect.getsource(B.trends) + inspect.getsource(B._carried) + inspect.getsource(B.BudgetLimitView)
        for word in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bill"):
            self.assertNotIn(word, src)
