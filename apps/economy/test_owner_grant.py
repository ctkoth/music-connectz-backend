"""The owner gives a member resources with a message: owner only, ledgered, bounded, and never XP."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import owner_grant
from apps.economy.models import Notification, Transaction, wallet_for

URL = "/api/economy/owner/grant/"


class OwnerGrantTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.owner = U.objects.create_user("boss", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        self.member = U.objects.create_user("fan", password="pw-long-enough-1")
        self.other = U.objects.create_user("other", password="pw-long-enough-1")
        self.o = APIClient(); self.o.force_authenticate(self.owner)
        self.m = APIClient(); self.m.force_authenticate(self.member)

    def give(self, give, message="", user="fan", client=None):
        return (client or self.o).post(URL, {"username": user, "give": give, "message": message}, format="json")

    def test_the_owner_gives_and_the_balances_move_by_exactly_that(self):
        before = {k: v for k, v in owner_grant._balances(self.member).items()}
        r = self.give({"spinaz": 500, "energy": 50, "promptz": 3, "money_cents": 250})
        self.assertEqual(r.status_code, 201, r.data)
        after = owner_grant._balances(self.member)
        self.assertEqual(after["spinaz"] - before["spinaz"], 500)
        self.assertEqual(after["energy"] - before["energy"], 50)
        self.assertEqual(after["promptz"] - before["promptz"], 3)
        self.assertEqual(after["money_cents"] - before["money_cents"], 250)
        self.assertEqual(r.data["balances"], after)

    def test_a_member_cannot_give_anything_even_to_themselves(self):
        before = wallet_for(self.member).spinaz
        self.assertEqual(self.give({"spinaz": 500}, user="fan", client=self.m).status_code, 403)
        self.assertEqual(self.give({"spinaz": 500}, user="other", client=self.m).status_code, 403)
        self.assertEqual(wallet_for(self.member).spinaz, before)
        self.assertEqual(self.m.get(URL + "?username=fan").status_code, 403)

    def test_logged_out_is_refused(self):
        self.assertIn(APIClient().post(URL, {}, format="json").status_code, (401, 403))

    def test_every_resource_writes_its_own_ledger_row_with_the_message(self):
        self.give({"spinaz": 500, "energy": 50}, "Welcome — enjoy!")
        rows = Transaction.objects.filter(user=self.member, app_key="ownergift")
        self.assertEqual(rows.count(), 2)
        self.assertEqual({r.resource: r.amount for r in rows}, {"spinaz": 500, "energy": 50})
        for r in rows:
            self.assertIn("Gift from @boss", r.note)
            self.assertIn("Welcome — enjoy!", r.note)

    def test_the_member_is_told_who_gave_what_and_why(self):
        self.give({"spinaz": 500}, "Thanks for joining")
        n = Notification.objects.get(user=self.member, item_id="gift")
        self.assertEqual(n.actor, self.owner)
        self.assertIn("+500 🍥", n.text)
        self.assertIn("Thanks for joining", n.text)

    def test_a_gift_with_no_message_is_still_explained(self):
        self.give({"energy": 10})
        self.assertEqual(Transaction.objects.get(user=self.member, app_key="ownergift").note, "Gift from @boss")

    def test_money_is_shown_in_dollars_and_lands_in_cents(self):
        r = self.give({"money_cents": 1050})
        self.assertIn("$10.50", r.data["summary"])
        self.assertEqual(wallet_for(self.member).money_cents, 1050)
        t = Transaction.objects.get(user=self.member, resource="money", app_key="ownergift")
        self.assertEqual(t.amount_cents, 1050)

    def test_xp_is_refused_with_the_reason(self):
        r = self.give({"xp": 500})
        self.assertEqual(r.status_code, 400)
        self.assertIn("progress", r.data["detail"])
        self.assertFalse(Transaction.objects.filter(user=self.member, app_key="ownergift").exists())

    def test_a_typo_cannot_mint_a_fortune_and_nothing_partial_lands(self):
        # a good amount beside a bad one: neither lands
        before = owner_grant._balances(self.member)
        r = self.give({"spinaz": 500, "money_cents": 10_000_000})
        self.assertEqual(r.status_code, 400)
        self.assertIn("at most $1,000.00", r.data["detail"])
        self.assertEqual(owner_grant._balances(self.member), before)

    def test_junk_amounts_are_refused_not_guessed(self):
        for bad in (0, -5, "lots", None, True, 1.5):
            r = self.give({"spinaz": bad})
            self.assertEqual(r.status_code, 400, (bad, r.data))
        self.assertEqual(self.give({}).status_code, 400)
        self.assertEqual(self.give({"gold": 5}).status_code, 400)
        self.assertEqual(wallet_for(self.member).spinaz, 0)

    def test_an_unknown_member_is_a_404_and_gives_nothing(self):
        self.assertEqual(self.give({"spinaz": 5}, user="nobody").status_code, 404)

    def test_the_username_is_case_insensitive(self):
        self.assertEqual(self.give({"spinaz": 5}, user="FAN").status_code, 201)

    def test_the_message_is_cleaned_and_cut(self):
        r = self.give({"spinaz": 5}, "  hi\n\n   there  " + "x" * 400)
        self.assertEqual(len(r.data["message"]), owner_grant.MESSAGE_MAX)
        self.assertTrue(r.data["message"].startswith("hi there x"))

    def test_the_owner_reads_what_a_member_holds_and_the_limits_first(self):
        self.give({"spinaz": 40})
        g = self.o.get(URL + "?username=fan")
        self.assertEqual(g.status_code, 200)
        self.assertEqual(g.data["balances"]["spinaz"], 40)
        self.assertEqual({r["key"] for r in g.data["resources"]}, {"energy", "spinaz", "promptz", "money_cents"})
        self.assertIn("Costs you nothing", g.data["cost"])
        self.assertIn("XP", g.data["not_giftable"])
        self.assertEqual(self.o.get(URL + "?username=ghost").status_code, 404)
