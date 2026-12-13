import csv
import io

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import BudgetLine

User = get_user_model()
URL = "/api/economy/budgetz/"

BANK = """Date,Description,Amount
10/03/2026,COFFEE SHOP,-4.50
10/03/2026,COFFEE SHOP,-4.50
10/04/2026,GIG PAYOUT,"1,200.00"
10/05/2026,=HYPERLINK("x"),-9.99
not a date,BROKEN,-1.00
10/06/2026,NOAMOUNT,
"""


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("saver", "s@e.com", "pw-Long-enough-1")
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def add(self, **kw):
        r = self.c.post(URL, {"on": "2026-10-05", "kind": "expense", "amount": "10", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return BudgetLine.objects.filter(user=self.u).order_by("-id").first()


class EditTests(Base):
    def test_a_typed_line_can_be_changed_in_full(self):
        l = self.add(category="Food", note="lunch")
        r = self.c.patch(f"{URL}line/{l.id}/", {"amount": "12.50", "kind": "income", "category": "Gigs",
                                               "note": "refund", "on": "2026-10-09"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        l.refresh_from_db()
        self.assertEqual((l.amount_cents, l.kind, l.category, l.note, l.on.isoformat()),
                         (1250, "income", "Gigs", "refund", "2026-10-09"))

    def test_an_arrived_line_keeps_its_amount_date_and_direction_but_can_be_filed(self):
        l = self.add()
        BudgetLine.objects.filter(pk=l.pk).update(source="bank")
        for body in ({"amount": "1"}, {"on": "2026-10-01"}, {"kind": "income"}):
            self.assertEqual(self.c.patch(f"{URL}line/{l.id}/", body, format="json").status_code, 400, body)
        r = self.c.patch(f"{URL}line/{l.id}/", {"category": "Gear", "note": "mic", "amount": "10",
                                               "on": "2026-10-05", "kind": "expense"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        l.refresh_from_db()
        self.assertEqual((l.category, l.note), ("Gear", "mic"))

    def test_bad_values_and_other_peoples_lines(self):
        l = self.add()
        self.assertEqual(self.c.patch(f"{URL}line/{l.id}/", {"amount": "-3"}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(f"{URL}line/{l.id}/", {"on": "2026-13-40"}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(f"{URL}line/{l.id}/", {"kind": "gift"}, format="json").status_code, 400)
        other = User.objects.create_user("o", "o@e.com", "pw-Long-enough-1")
        oc = APIClient(); oc.force_authenticate(other)
        self.assertEqual(oc.patch(f"{URL}line/{l.id}/", {"note": "x"}, format="json").status_code, 404)

    def test_moving_into_a_full_month_is_refused(self):
        from . import budgetz
        l = self.add()
        with self.settings():
            old = budgetz.MAX_LINES_PER_MONTH
            budgetz.MAX_LINES_PER_MONTH = 1
            try:
                self.add(on="2026-11-02")
                r = self.c.patch(f"{URL}line/{l.id}/", {"on": "2026-11-15"}, format="json")
                self.assertEqual(r.status_code, 400)
            finally:
                budgetz.MAX_LINES_PER_MONTH = old


class SearchTests(Base):
    def test_search_narrows_lines_never_the_totals(self):
        self.add(category="Food", note="tacos", amount="20")
        self.add(category="Gear", note="cable", amount="30")
        d = self.c.get(f"{URL}?month=2026-10&q=taco").data
        self.assertEqual([l["note"] for l in d["lines"]], ["tacos"])
        self.assertEqual((d["spent_cents"], d["matched"], d["lines_in_month"]), (5000, 1, 2))
        d = self.c.get(f"{URL}?month=2026-10&category=Gear").data
        self.assertEqual(len(d["lines"]), 1)
        d = self.c.get(f"{URL}?month=2026-10").data
        self.assertNotIn("matched", d)


class ExportTests(Base):
    def test_csv_round_trips_and_a_formula_is_a_literal(self):
        self.add(note="=SUM(A1)", amount="5")
        r = self.c.get(f"{URL}export/?month=2026-10&file=csv").data
        self.assertEqual(r["count"], 1)
        rows = list(csv.DictReader(io.StringIO(r["text"])))
        self.assertTrue(rows[0]["note"].startswith("'"))
        self.assertEqual(rows[0]["amount"], "5.00")
        self.assertEqual(self.c.get(f"{URL}export/?file=json&month=all").data["content_type"], "application/json")
        self.assertEqual(self.c.get(f"{URL}export/?file=xml").status_code, 400)

    def test_only_the_callers_lines_and_the_month_bound(self):
        self.add()
        self.add(on="2026-09-30")
        other = User.objects.create_user("o", "o@e.com", "pw-Long-enough-1")
        BudgetLine.objects.create(user=other, kind="expense", category="Food", amount_cents=1, on="2026-10-05")
        self.assertEqual(self.c.get(f"{URL}export/?month=2026-10").data["count"], 1)
        self.assertEqual(self.c.get(f"{URL}export/?month=all").data["count"], 2)


class CompareTests(Base):
    def test_no_earlier_month_is_no_comparison(self):
        self.add()
        d = self.c.get(f"{URL}compare/?month=2026-10").data
        self.assertIsNone(d["prev"])
        self.assertIn("why_none", d)

    def test_it_is_subtraction_and_orders_by_the_biggest_move(self):
        self.add(on="2026-09-10", category="Food", amount="100")
        self.add(on="2026-09-11", category="Gear", amount="10")
        self.add(on="2026-10-10", category="Food", amount="60")
        self.add(on="2026-10-11", category="Gear", amount="15")
        d = self.c.get(f"{URL}compare/?month=2026-10").data
        self.assertEqual(d["change"]["spent_cents"], 7500 - 11000)
        self.assertEqual([c["category"] for c in d["categories"]], ["Food", "Gear"])
        self.assertEqual(d["categories"][0]["change_cents"], -4000)


class ImportTests(Base):
    def post(self, text, **kw):
        return self.c.post(f"{URL}import/", {"csv": text, **kw}, format="json")

    def test_it_previews_by_default_and_adds_nothing(self):
        r = self.post(BANK)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data["dry"])
        self.assertEqual((r.data["read"], r.data["new"], r.data["rejected_n"]), (4, 4, 2))
        self.assertEqual(r.data["income_cents"], 120000)
        self.assertEqual(BudgetLine.objects.count(), 0)

    def test_importing_keeps_two_identical_purchases_and_never_doubles(self):
        r = self.post(BANK, dry=False)
        self.assertEqual(r.data["added"], 4)
        self.assertEqual(BudgetLine.objects.filter(note="COFFEE SHOP").count(), 2)
        again = self.post(BANK, dry=False)
        self.assertEqual((again.data["added"], again.data["already_in"]), (0, 4))
        self.assertEqual(BudgetLine.objects.count(), 4)
        self.assertTrue(all(l.source == "csv" for l in BudgetLine.objects.all()))

    def test_a_flipped_sign_convention_is_one_switch_and_the_preview_says_which(self):
        csvtext = "Date,Description,Amount\n2026-10-03,RENT,900.00\n"
        r = self.post(csvtext, negative_is_expense=False)
        self.assertEqual(r.data["spent_cents"], 90000)
        self.assertIn("flipped", r.data["sign_note"])
        r = self.post(csvtext)
        self.assertEqual(r.data["income_cents"], 90000)

    def test_debit_and_credit_columns(self):
        t = "Posted Date,Memo,Debit,Credit\n2026-10-03,Rent,900.00,\n2026-10-04,Pay,,50.00\n"
        r = self.post(t)
        self.assertEqual((r.data["spent_cents"], r.data["income_cents"]), (90000, 5000))

    def test_unreadable_files_are_told_why(self):
        self.assertEqual(self.post("").status_code, 400)
        self.assertEqual(self.post("a,b\n1,2\n").status_code, 400)
        self.assertEqual(self.post("x" * 600000).status_code, 400)

    def test_a_formula_note_is_stored_as_typed_and_neutralised_only_on_export(self):
        self.post(BANK, dry=False)
        self.assertTrue(BudgetLine.objects.filter(note__startswith="=HYPERLINK").exists())
        text = self.c.get(f"{URL}export/?month=2026-10&file=csv").data["text"]
        self.assertIn("'=HYPERLINK", text)

    def test_login_required(self):
        self.assertEqual(APIClient().post(f"{URL}import/", {"csv": BANK}, format="json").status_code, 401)


class FreeTests(Base):
    def test_the_module_spends_nothing(self):
        import inspect
        from . import budgetz
        src = inspect.getsource(budgetz)
        for name in ("spend_spinaz", "charge_ai_usage", "_bill(", "charge_skill_energy", "award_spinaz"):
            self.assertNotIn(name, src)
