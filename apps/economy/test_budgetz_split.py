import datetime as dt

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import budgetz_split
from .models import BudgetLine, membership_for, wallet_for

U = get_user_model()
DAY = dt.date(2026, 12, 10)


class SplitTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("splitter", "sp@x.com", "pw12345!")
        membership_for(self.u); wallet_for(self.u)
        self.c = APIClient(); self.c.force_authenticate(self.u)
        BudgetLine.objects.create(user=self.u, kind="income", category="Other", amount_cents=50000, on=DAY, source="manual")
        self.line = BudgetLine.objects.create(user=self.u, kind="expense", category="Other", amount_cents=12000, on=DAY,
                                              note="Guitar Center", source="bank", ext_id="bk_1")

    def url(self, pk=None):
        return f"/api/economy/budgetz/line/{pk or self.line.id}/split/"

    def month(self):
        return self.c.get("/api/economy/budgetz/?month=2026-12").data

    def test_split_keeps_every_total_and_the_bank_id(self):
        before = self.month()
        r = self.c.post(self.url(), {"parts": [{"category": "Gear", "amount": "80"}, {"category": "Food", "amount": "40", "note": "lunch"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        after = self.month()
        for k in ("income_cents", "spent_cents", "left_cents"):
            self.assertEqual(before[k], after[k])
        self.line.refresh_from_db()
        self.assertEqual((self.line.category, self.line.amount_cents, self.line.ext_id, self.line.source), ("Gear", 8000, "bk_1", "split"))
        other = BudgetLine.objects.get(category="Food")
        self.assertEqual((other.amount_cents, other.on, other.kind, other.note, other.ext_id), (4000, DAY, "expense", "lunch", ""))
        self.assertEqual(BudgetLine.objects.filter(user=self.u, source="split").count(), 2)

    def test_last_part_may_take_the_rest(self):
        r = self.c.post(self.url(), {"parts": [{"category": "Gear", "amount": "70.25"}, {"category": "Food"}]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(sorted(BudgetLine.objects.filter(source="split").values_list("amount_cents", flat=True)), [4975, 7025])

    def test_the_parts_must_add_up_and_nothing_changes_when_they_do_not(self):
        r = self.c.post(self.url(), {"parts": [{"category": "Gear", "amount": "80"}, {"category": "Food", "amount": "30"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("$10.00 short", r.data["detail"])
        r = self.c.post(self.url(), {"parts": [{"category": "Gear", "amount": "80"}, {"category": "Food", "amount": "50"}]}, format="json")
        self.assertIn("$10.00 over", r.data["detail"])
        self.line.refresh_from_db()
        self.assertEqual((self.line.amount_cents, self.line.source), (12000, "bank"))
        self.assertEqual(BudgetLine.objects.filter(user=self.u).count(), 2)

    def test_refusals(self):
        bad = [[{"category": "A", "amount": "120"}], [], "x", [{"category": "A", "amount": "0"}, {"category": "B", "amount": "120"}],
               [{"category": "A", "amount": "120"}, {"category": "B"}],
               [{"category": str(i), "amount": "1"} for i in range(9)]]
        for parts in bad:
            r = self.c.post(self.url(), {"parts": parts}, format="json")
            self.assertEqual(r.status_code, 400, parts)
        self.assertEqual(BudgetLine.objects.filter(user=self.u).count(), 2)

    def test_it_is_only_the_owners_line(self):
        other = U.objects.create_user("nosy", "n@x.com", "pw12345!")
        c = APIClient(); c.force_authenticate(other)
        parts = {"parts": [{"category": "A", "amount": "100"}, {"category": "B", "amount": "20"}]}
        self.assertEqual(c.post(self.url(), parts, format="json").status_code, 404)
        self.assertEqual(c.get(self.url()).status_code, 404)

    def test_a_full_month_refuses_the_whole_split(self):
        old = budgetz_split.MAX_LINES_PER_MONTH
        budgetz_split.MAX_LINES_PER_MONTH = 2
        try:
            r = self.c.post(self.url(), {"parts": [{"category": "A", "amount": "100"}, {"category": "B", "amount": "20"}]}, format="json")
        finally:
            budgetz_split.MAX_LINES_PER_MONTH = old
        self.assertEqual(r.status_code, 400)
        self.line.refresh_from_db()
        self.assertEqual(self.line.amount_cents, 12000)

    def test_parts_are_the_members_own_to_edit(self):
        self.c.post(self.url(), {"parts": [{"category": "Gear", "amount": "80"}, {"category": "Food", "amount": "40"}]}, format="json")
        food = BudgetLine.objects.get(category="Food")
        r = self.c.patch(f"/api/economy/budgetz/line/{food.id}/", {"amount": "45"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(BudgetLine.objects.get(pk=food.id).amount_cents, 4500)

    def test_it_spends_nothing(self):
        import inspect
        src = inspect.getsource(budgetz_split)
        for w in ("spend_spinaz", "award_spinaz", "charge_ai_usage", "_bill"):
            self.assertNotIn(w + "(", src)

    def test_a_rule_line_keeps_its_ledger_id_in_part_one(self):
        rl = BudgetLine.objects.create(user=self.u, kind="expense", category="Bills", amount_cents=9000, on=DAY, source="rule", ext_id="rule:1:2026-12-10")
        self.c.post(self.url(rl.id), {"parts": [{"category": "Bills", "amount": "60"}, {"category": "Fun", "amount": "30"}]}, format="json")
        rl.refresh_from_db()
        self.assertEqual(rl.ext_id, "rule:1:2026-12-10")
