"""BudgetZ wave 6: category rules. Declared, first match wins, only a line still in Other moves, and only the category changes."""
import datetime as dt
import re
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .budgetz_catrules import file_under
from .models import BudgetBank, BudgetCatRule, BudgetLine, TIER_STATZ, membership_for, wallet_for

U = get_user_model()
URL = "/api/economy/budgetz/catrules/"
APPLY = URL + "apply/"


class Base(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("sorter", "s@x.com", "pw12345!")
        membership_for(self.u); wallet_for(self.u)
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def rule(self, contains, category, kind=""):
        r = self.c.post(URL, {"contains": contains, "category": category, "kind": kind}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["rules"][-1]["id"]

    def line(self, note, kind="expense", category="Other", cents=1250, source="bank"):
        return BudgetLine.objects.create(user=self.u, kind=kind, category=category, amount_cents=cents,
                                         on=dt.date(2026, 12, 3), note=note, source=source)


class MatchingTests(TestCase):
    def mk(self, *specs):
        return [BudgetCatRule(id=i, contains=c, category=cat, kind=k) for i, (c, cat, k) in enumerate(specs, 1)]

    def test_case_blind_plain_text_first_match_wins(self):
        rules = self.mk(("spotify", "Software", ""), ("spot", "Fun", ""))
        self.assertEqual(file_under(rules, "SPOTIFY  USA   1234", "expense"), ("Software", 1))
        self.assertEqual(file_under(rules, "Parking spot", "expense"), ("Fun", 2))
        self.assertEqual(file_under(rules, "Coffee", "expense"), ("Other", None))

    def test_a_pattern_is_just_text_so_it_cannot_match_everything(self):
        rules = self.mk((".*", "Fun", ""),)
        self.assertEqual(file_under(rules, "Coffee", "expense"), ("Other", None))
        self.assertEqual(file_under(rules, "a .* b", "expense"), ("Fun", 1))

    def test_kind_narrows_a_rule(self):
        rules = self.mk(("venmo", "Gear", "expense"),)
        self.assertEqual(file_under(rules, "Venmo sam", "expense")[0], "Gear")
        self.assertEqual(file_under(rules, "Venmo sam", "income")[0], "Other")

    def test_only_a_line_still_in_other_can_move(self):
        rules = self.mk(("spotify", "Software", ""),)
        self.assertEqual(file_under(rules, "Spotify", "expense", "Fun"), ("Fun", None))
        self.assertEqual(file_under(rules, "Spotify", "expense", ""), ("Software", 1))


class RuleApiTests(Base):
    def test_make_list_edit_move_delete(self):
        a = self.rule("Spotify", "Software")
        b = self.rule("uber", "Transport", "expense")
        r = self.c.get(URL).data
        self.assertEqual([x["contains"] for x in r["rules"]], ["spotify", "uber"])      # stored folded
        self.assertEqual(r["rules"][1]["kind_label"], "money out only")
        r = self.c.patch(f"{URL}{b}/", {"move": "up"}, format="json").data
        self.assertEqual([x["contains"] for x in r["rules"]], ["uber", "spotify"])
        self.assertEqual(self.c.patch(f"{URL}{b}/", {"move": "up"}, format="json").status_code, 200)   # at the edge: no-op
        self.assertEqual(self.c.patch(f"{URL}{b}/", {"move": "sideways"}, format="json").status_code, 400)
        r = self.c.patch(f"{URL}{a}/", {"category": "Bills"}, format="json").data
        self.assertEqual({x["contains"]: x["category"] for x in r["rules"]}["spotify"], "Bills")
        self.assertEqual(len(self.c.delete(f"{URL}{a}/").data["rules"]), 1)

    def test_junk_is_refused_with_a_sentence(self):
        for body in ({"contains": "ab", "category": "Fun"}, {"contains": "", "category": "Fun"},
                     {"contains": "spotify", "category": "Other"}, {"contains": "spotify", "category": ""},
                     {"contains": "spotify", "category": "Fun", "kind": "weird"}):
            r = self.c.post(URL, body, format="json")
            self.assertEqual(r.status_code, 400, body)
            self.assertTrue(r.data["detail"])
        self.rule("spotify", "Fun")
        self.assertEqual(self.c.post(URL, {"contains": " SPOTIFY ", "category": "Bills"}, format="json").status_code, 400)

    def test_the_plan_count_only_stops_a_new_one(self):
        from .catalog import TIER_LIMITS
        cap = TIER_LIMITS["free"]["budget_cat_rules"]
        for i in range(cap):
            self.rule(f"payee{i:02d}", "Fun")
        r = self.c.post(URL, {"contains": "onemore", "category": "Fun"}, format="json")
        self.assertEqual(r.status_code, 400); self.assertIn("stays", r.data["detail"])
        self.assertEqual(len(self.c.get(URL).data["rules"]), cap)
        first = self.c.get(URL).data["rules"][0]["id"]       # a held rule is still editable and deletable
        self.assertEqual(self.c.patch(f"{URL}{first}/", {"category": "Bills"}, format="json").status_code, 200)
        self.assertEqual(self.c.delete(f"{URL}{first}/").status_code, 200)
        self.assertEqual(self.c.post(URL, {"contains": "onemore", "category": "Fun"}, format="json").status_code, 201)

    def test_somebody_elses_rule_is_not_found(self):
        o = U.objects.create_user("o", "o@x.com", "pw12345!")
        r = BudgetCatRule.objects.create(user=o, contains="abc", category="Fun")
        self.assertEqual(self.c.patch(f"{URL}{r.id}/", {"category": "Bills"}, format="json").status_code, 404)
        self.assertEqual(self.c.delete(f"{URL}{r.id}/").status_code, 404)
        self.assertEqual(self.c.get(URL).data["rules"], [])

    def test_each_rule_says_how_many_lines_it_would_take(self):
        self.rule("spotify", "Software"); self.rule("uber", "Transport")
        self.line("Spotify one"); self.line("spotify two"); self.line("Uber trip"); self.line("Rent")
        self.line("Spotify filed", category="Fun")
        d = self.c.get(URL).data
        self.assertEqual([x["would_file"] for x in d["rules"]], [2, 1])
        self.assertEqual(d["unfiled"], 4)


class ApplyTests(Base):
    def test_preview_first_and_only_the_category_moves(self):
        self.rule("spotify", "Software"); self.rule("uber", "Transport", "expense")
        a = self.line("Spotify"); b = self.line("Uber ride"); c = self.line("Rent"); d = self.line("Uber refund", kind="income")
        e = self.line("Spotify (mine)", category="Fun")
        before = {x.id: (x.amount_cents, x.on, x.kind, x.note) for x in (a, b, c, d, e)}
        r = self.c.post(APPLY, {}, format="json").data                      # no dry key: it is the preview
        self.assertTrue(r["dry"]); self.assertEqual(r["would_move"], 2)
        self.assertNotIn("moved", r)
        self.assertEqual(sorted(BudgetLine.objects.filter(user=self.u).values_list("category", flat=True)),
                         ["Fun", "Other", "Other", "Other", "Other"])        # nothing moved
        r = self.c.post(APPLY, {"dry": False}, format="json").data
        self.assertEqual((r["moved"], r["unfiled"]), (2, 2))
        cats = {x.id: x.category for x in BudgetLine.objects.filter(user=self.u)}
        self.assertEqual((cats[a.id], cats[b.id], cats[c.id], cats[d.id], cats[e.id]), ("Software", "Transport", "Other", "Other", "Fun"))
        for x in BudgetLine.objects.filter(user=self.u):
            self.assertEqual((x.amount_cents, x.on, x.kind, x.note), before[x.id])
        self.assertEqual(self.c.post(APPLY, {"dry": False}, format="json").data["moved"], 0)      # idempotent

    def test_a_junk_dry_value_is_the_preview_not_a_write(self):
        self.rule("spotify", "Software"); self.line("Spotify")
        self.assertTrue(self.c.post(APPLY, {"dry": "false"}, format="json").data["dry"])
        self.assertEqual(BudgetLine.objects.get(note="Spotify").category, "Other")

    def test_the_months_in_out_and_left_do_not_move(self):
        self.rule("spotify", "Software"); self.line("Spotify", cents=999)
        before = self.c.get("/api/economy/budgetz/?month=2026-12").data
        self.c.post(APPLY, {"dry": False}, format="json")
        after = self.c.get("/api/economy/budgetz/?month=2026-12").data
        for k in ("in_cents", "out_cents", "left_cents"):
            if k in before:
                self.assertEqual(before[k], after[k], k)


class ImportAndSyncTests(Base):
    CSV = "Date,Amount,Description\n2026-12-01,-9.99,Spotify USA\n2026-12-02,-14.00,Uber trip\n2026-12-03,-30.00,Rent\n"

    def test_the_import_preview_shows_the_rule_result_and_adding_matches_it(self):
        self.rule("spotify", "Software")
        r = self.c.post("/api/economy/budgetz/import/", {"csv": self.CSV}, format="json").data
        self.assertEqual(r["filed_by_rules"], 1)
        self.assertEqual({s["note"]: s["category"] for s in r["sample"]}["Spotify USA"], "Software")
        self.assertEqual(BudgetLine.objects.count(), 0)
        r = self.c.post("/api/economy/budgetz/import/", {"csv": self.CSV, "dry": False}, format="json").data
        self.assertEqual(r["added"], 3)
        self.assertEqual(dict(BudgetLine.objects.values_list("note", "category"))["Spotify USA"], "Software")
        self.assertEqual(dict(BudgetLine.objects.values_list("note", "category"))["Rent"], "Other")

    def test_a_category_the_file_names_is_never_overridden(self):
        self.rule("spotify", "Software")
        csv = "Date,Amount,Description,Category\n2026-12-01,-9.99,Spotify USA,Fun\n"
        self.c.post("/api/economy/budgetz/import/", {"csv": csv, "dry": False}, format="json")
        self.assertEqual(BudgetLine.objects.get().category, "Fun")

    def test_bank_sync_files_by_rule(self):
        m = membership_for(self.u); m.tier = TIER_STATZ; m.save()
        BudgetBank.objects.create(user=self.u, stripe_account="fca_1")
        self.rule("spotify", "Software")
        tx = [{"id": "t1", "amount": -999, "transacted_at": 1764720000, "description": "SPOTIFY"},
              {"id": "t2", "amount": -500, "transacted_at": 1764720000, "description": "Mystery"}]

        class Stripe:
            class financial_connections:
                class Transaction:
                    @staticmethod
                    def list(**kw):
                        class It(list):
                            def auto_paging_iter(self): return iter(self)
                        return It(tx)
        with patch("apps.economy.budgetz._stripe", return_value=Stripe):
            r = self.c.post("/api/economy/budgetz/bank/sync/")
        self.assertEqual(r.status_code, 200, getattr(r, "data", None))
        self.assertEqual(dict(BudgetLine.objects.values_list("note", "category")), {"SPOTIFY": "Software", "Mystery": "Other"})


class FreeAndReadOnlyTests(TestCase):
    def test_it_spends_and_earns_nothing_and_only_budget_modules_write_the_table(self):
        here = Path(__file__).parent
        src = (here / "budgetz_catrules.py").read_text()
        for name in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bump_wallet"):
            self.assertNotIn(name, src)
        # nothing but this module and the models names the rule table
        offenders = [p.name for p in here.glob("*.py") if not p.name.startswith("test_") and p.name not in ("budgetz_catrules.py", "models.py", "urls.py")
                     and re.search(r"BudgetCatRule", p.read_text(errors="ignore"))]
        self.assertEqual(offenders, [])
