import datetime as dt
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import budgetz_rules as R
from .models import BudgetLine, BudgetRule, BudgetRulePost, membership_for

User = get_user_model()
URL = "/api/economy/budgetz/rules/"
TODAY = dt.date(2026, 10, 15)


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("saver", "s@e.com", "pw-Long-enough-1")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        p = mock.patch.object(R, "_today", return_value=TODAY); p.start(); self.addCleanup(p.stop)

    def rule(self, **kw):
        body = {"kind": "expense", "amount": "900", "category": "Housing", "note": "Rent", "cadence": "monthly",
                "day": 1, "starts": "2026-01-01", **kw}
        r = self.c.post(URL + "?month=2026-10", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return BudgetRule.objects.filter(user=self.u).order_by("-id").first()

    def statz(self):
        m = membership_for(self.u); m.tier = "statz"; m.save()


class DeclareTests(Base):
    def test_a_rule_makes_no_line_by_itself_and_says_what_is_still_due(self):
        self.rule()
        self.assertEqual(BudgetLine.objects.count(), 0)
        d = self.c.get(URL + "?month=2026-10").data
        self.assertEqual(d["rules"][0]["when"], "monthly on the 1st")
        self.assertEqual(d["rules"][0]["occurrences"], [{"on": "2026-10-01", "state": "pending"}])
        self.assertEqual(d["totals"]["still_due_out_cents"], 90000)
        self.assertEqual(d["totals"]["left_if_posted_cents"], -90000)
        self.assertIn("if each one", d["left_note"])

    def test_the_31st_is_the_months_last_day_and_weekly_lands_on_its_weekday(self):
        r = self.rule(day=31)
        self.assertEqual([o.isoformat() for o in R.occurrences(r, dt.date(2026, 4, 1))], ["2026-04-30"])
        w = self.rule(cadence="weekly", day=4, amount="50")      # Fridays
        self.assertEqual([o.isoformat() for o in R.occurrences(w, dt.date(2026, 10, 1))],
                         ["2026-10-02", "2026-10-09", "2026-10-16", "2026-10-23", "2026-10-30"])

    def test_a_rule_does_not_fall_before_it_starts_or_after_it_ends(self):
        r = self.rule(starts="2026-10-10", ends="2026-10-20", cadence="weekly", day=4)
        self.assertEqual([o.isoformat() for o in R.occurrences(r, dt.date(2026, 10, 1))], ["2026-10-16"])
        self.assertEqual(R.occurrences(r, dt.date(2026, 11, 1)), [])

    def test_bad_input_is_refused(self):
        for body in ({"amount": "0"}, {"amount": "x"}, {"kind": "gift"}, {"cadence": "daily"}, {"day": 32},
                     {"cadence": "weekly", "day": 7}, {"starts": "nope"}, {"ends": "2025-01-01"}):
            r = self.c.post(URL, {"amount": "5", "day": 1, "starts": "2026-01-01", **body}, format="json")
            self.assertEqual(r.status_code, 400, body)

    def test_the_cap_and_ownership(self):
        r = self.rule()
        other = User.objects.create_user("o", "o@e.com", "pw-Long-enough-1")
        oc = APIClient(); oc.force_authenticate(other)
        self.assertEqual(oc.patch(f"{URL}{r.id}/", {"amount": "1"}, format="json").status_code, 404)
        self.assertEqual(oc.delete(f"{URL}{r.id}/").status_code, 404)
        self.assertEqual(oc.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json").status_code, 404)
        with mock.patch.object(R, "MAX_RULES", 1):
            self.assertEqual(self.c.post(URL, {"amount": "5", "day": 1}, format="json").status_code, 400)

    def test_edit_and_login(self):
        r = self.rule()
        self.c.patch(f"{URL}{r.id}/", {"amount": "950", "active": False}, format="json")
        r.refresh_from_db()
        self.assertEqual((r.amount_cents, r.active), (95000, False))
        self.assertEqual(APIClient().get(URL).status_code, 401)


class PostTests(Base):
    def test_posting_a_due_one_makes_a_line_once_and_a_later_one_is_refused(self):
        r = self.rule()
        a = self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json")
        self.assertEqual(a.status_code, 200, a.data)
        line = BudgetLine.objects.get()
        self.assertEqual((line.amount_cents, line.source, line.on.isoformat(), line.note), (90000, "rule", "2026-10-01", "Rent"))
        self.assertEqual(self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json").status_code, 409)
        w = self.rule(cadence="weekly", day=4, amount="20")
        self.assertEqual(self.c.post(f"{URL}{w.id}/post/", {"on": "2026-10-23"}, format="json").status_code, 400)  # not due
        self.assertEqual(self.c.post(f"{URL}{w.id}/post/", {"on": "2026-10-22"}, format="json").status_code, 400)  # not a Friday

    def test_post_due_posts_what_is_due_and_not_what_is_later(self):
        self.rule()                                         # the 1st: due
        self.rule(cadence="weekly", day=4, amount="20")     # Fridays: 2, 9 due; 16, 23, 30 later
        d = self.c.post(URL + "post-due/", {"month": "2026-10"}, format="json").data
        self.assertEqual(d["posted"], 3)
        self.assertEqual(BudgetLine.objects.count(), 3)
        self.assertEqual(self.c.post(URL + "post-due/", {"month": "2026-10"}, format="json").data["posted"], 0)

    def test_a_deleted_line_stays_deleted_and_a_skip_is_never_posted(self):
        r = self.rule()
        self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json")
        BudgetLine.objects.get().delete()
        self.assertEqual(self.c.post(URL + "post-due/", {"month": "2026-10"}, format="json").data["posted"], 0)
        s = self.rule(day=2, amount="10")
        self.c.post(f"{URL}{s.id}/skip/", {"on": "2026-10-02"}, format="json")
        self.assertEqual(self.c.post(URL + "post-due/", {"month": "2026-10"}, format="json").data["posted"], 0)
        self.assertEqual(BudgetLine.objects.count(), 0)
        states = {o["on"]: o["state"] for x in self.c.get(URL + "?month=2026-10").data["rules"] for o in x["occurrences"]}
        self.assertEqual(states, {"2026-10-01": "posted", "2026-10-02": "skipped"})

    def test_an_inactive_rule_posts_nothing_and_is_not_still_due(self):
        r = self.rule()
        self.c.patch(f"{URL}{r.id}/", {"active": False}, format="json")
        self.assertEqual(self.c.post(URL + "post-due/", {"month": "2026-10"}, format="json").data["posted"], 0)
        self.assertEqual(self.c.get(URL + "?month=2026-10").data["totals"]["still_due_out_cents"], 0)

    def test_a_posted_line_can_be_corrected_in_full_and_the_rule_stays(self):
        r = self.rule()
        self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json")
        line = BudgetLine.objects.get()
        ok = self.c.patch(f"/api/economy/budgetz/line/{line.id}/", {"amount": "87.40", "on": "2026-10-03"}, format="json")
        self.assertEqual(ok.status_code, 200, ok.data)
        line.refresh_from_db(); r.refresh_from_db()
        self.assertEqual((line.amount_cents, r.amount_cents), (8740, 90000))

    def test_deleting_a_rule_keeps_the_lines_it_made(self):
        r = self.rule()
        self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json")
        self.c.delete(f"{URL}{r.id}/")
        self.assertEqual((BudgetLine.objects.count(), BudgetRulePost.objects.count()), (1, 0))

    def test_a_full_month_refuses_and_leaves_no_ledger_row(self):
        r = self.rule()
        with mock.patch.object(R, "MAX_LINES_PER_MONTH", 0):
            self.assertEqual(self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json").status_code, 409)
        self.assertEqual(BudgetRulePost.objects.count(), 0)

    def test_left_if_posted_counts_what_is_posted_already(self):
        self.c.post("/api/economy/budgetz/", {"kind": "income", "amount": "2000", "on": "2026-10-02"}, format="json")
        r = self.rule()
        self.rule(day=20, amount="100")
        self.c.post(f"{URL}{r.id}/post/", {"on": "2026-10-01"}, format="json")
        t = self.c.get(URL + "?month=2026-10").data["totals"]
        self.assertEqual((t["left_cents"], t["still_due_out_cents"], t["left_if_posted_cents"]), (110000, 10000, 100000))


class AutoTests(Base):
    def test_auto_is_statz_and_acts_on_open(self):
        self.rule()
        self.assertEqual(self.c.put(URL + "auto/", {"on": True}, format="json").status_code, 403)
        self.c.get("/api/economy/budgetz/?month=2026-10")
        self.assertEqual(BudgetLine.objects.count(), 0)
        self.statz()
        self.assertEqual(self.c.put(URL + "auto/", {"on": True}, format="json").status_code, 200)
        self.c.get("/api/economy/budgetz/?month=2026-10")
        self.assertEqual(BudgetLine.objects.count(), 1)
        self.c.get("/api/economy/budgetz/?month=2026-10")
        self.assertEqual(BudgetLine.objects.count(), 1)           # once

    def test_a_lapse_rests_it_keeps_the_setting_and_says_so(self):
        self.statz()
        self.rule()
        self.c.put(URL + "auto/", {"on": True}, format="json")
        m = membership_for(self.u); m.tier = "free"; m.save()
        d = self.c.get(URL + "?month=2026-10").data
        self.assertEqual((d["auto_on"], d["auto_running"]), (True, False))
        self.assertIn("rests", d["auto_note"])
        self.assertEqual(BudgetLine.objects.count(), 0)
        self.assertEqual(self.c.put(URL + "auto/", {"on": False}, format="json").status_code, 200)   # off is always allowed

    def test_auto_never_posts_a_future_month(self):
        self.statz()
        self.rule()
        self.c.put(URL + "auto/", {"on": True}, format="json")
        self.c.get("/api/economy/budgetz/?month=2026-11")
        self.assertEqual(BudgetLine.objects.count(), 0)


class FreeTests(Base):
    def test_the_module_spends_nothing(self):
        import inspect
        src = inspect.getsource(R)
        for name in ("spend_spinaz", "charge_ai_usage", "_bill(", "charge_skill_energy", "award_spinaz"):
            self.assertNotIn(name, src)
