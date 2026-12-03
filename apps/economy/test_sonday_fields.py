"""Sonday wave 4: custom fields (closed kinds, the owner's plan, nothing remapped) and @mentions
(board members only, one sentence for everybody who can't be reached)."""
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.economy.models import (
    Block, Membership, Notification, SondayBoard, SondayCard, SondayColumn, SondayComment,
    SondayField, SondayPermission, membership_for,
)
from apps.economy import sonday_fields

User = get_user_model()


def tier(u, t):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=t)


class Base(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("sf_owner", "o@e.com", "pw12345!")
        self.mate = User.objects.create_user("sf_mate", "m@e.com", "pw12345!")
        self.viewer = User.objects.create_user("sf_view", "v@e.com", "pw12345!")
        self.stranger = User.objects.create_user("sf_stranger", "s@e.com", "pw12345!")
        self.board = SondayBoard.objects.create(user=self.owner, name="EP")
        self.col = SondayColumn.objects.create(board=self.board, key="draft", label="Drafts", position=0)
        SondayPermission.objects.create(board=self.board, user=self.mate, role="editor")
        SondayPermission.objects.create(board=self.board, user=self.viewer, role="viewer")
        self.c = APIClient(); self.c.force_authenticate(self.owner)
        self.m = APIClient(); self.m.force_authenticate(self.mate)
        self.card = SondayCard.objects.create(board=self.board, column=self.col, title="Mix", created_by=self.owner)
        tier(self.owner, "statz")
        self.url = f"/api/economy/sonday/{self.board.id}/fields/"

    def field(self, **kw):
        r = self.c.post(self.url, kw, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["fields"][-1]["id"]

    def patch_values(self, values, client=None, card=None):
        return (client or self.c).patch(f"/api/economy/sonday/cards/{(card or self.card).id}/", {"values": values}, format="json")


class FieldTests(Base):
    def test_kinds_are_closed_and_a_pick_one_needs_options(self):
        self.assertEqual(self.c.post(self.url, {"label": "x", "kind": "formula"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url, {"label": "x", "kind": "select", "options": []}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url, {"label": "", "kind": "text"}, format="json").status_code, 400)
        r = self.c.post(self.url, {"label": "Stage", "kind": "select", "options": ["Idea", "idea", " Mix ", "Done"]}, format="json")
        self.assertEqual(r.data["fields"][0]["options"], ["Idea", "Mix", "Done"])      # repeats folded

    def test_values_are_checked_against_the_field(self):
        n = self.field(label="Cost", kind="number")
        s = self.field(label="Stage", kind="select", options=["Idea", "Mix"])
        p = self.field(label="Owner", kind="person")
        k = self.field(label="Paid", kind="checkbox")
        d = self.field(label="Ship", kind="date")
        r = self.patch_values({str(n): 12.5, str(s): "mix", str(p): "sf_mate", str(k): True, str(d): "2026-12-20"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["values"], {str(n): 12.5, str(s): "Mix", str(p): "sf_mate", str(k): True, str(d): "2026-12-20"})
        for bad in ({str(n): "lots"}, {str(n): True}, {str(n): 10 ** 15}, {str(s): "Nope"}, {str(p): "sf_stranger"},
                    {str(k): "yes"}, {str(d): "2026-13-40"}, {"9999": "x"}):
            self.assertEqual(self.patch_values(bad).status_code, 400, bad)

    def test_a_blank_clears_a_value(self):
        n = self.field(label="Cost", kind="number")
        self.patch_values({str(n): 5})
        self.assertEqual(self.patch_values({str(n): ""}).data["values"], {})

    def test_a_person_who_left_is_not_shown_and_an_option_taken_away_is_not_remapped(self):
        p = self.field(label="Owner", kind="person")
        s = self.field(label="Stage", kind="select", options=["Idea", "Mix"])
        self.patch_values({str(p): "sf_mate", str(s): "Mix"})
        SondayPermission.objects.filter(user=self.mate).delete()
        self.c.patch(f"{self.url}{s}/", {"options": ["Idea"]}, format="json")
        self.assertEqual(self.c.get(f"/api/economy/sonday/cards/{self.card.id}/").data["values"], {})
        self.card.refresh_from_db()
        self.assertEqual(self.card.field_values[str(s)], "Mix")        # kept until somebody edits it

    def test_the_kind_cannot_change_and_deleting_takes_the_values(self):
        n = self.field(label="Cost", kind="number")
        self.patch_values({str(n): 5})
        self.c.patch(f"{self.url}{n}/", {"kind": "text", "label": "Price"}, format="json")
        f = SondayField.objects.get(pk=n)
        self.assertEqual((f.kind, f.label), ("number", "Price"))
        self.assertEqual(self.c.delete(f"{self.url}{n}/").status_code, 200)
        self.card.refresh_from_db()
        self.assertEqual(self.card.field_values, {})

    def test_the_owners_plan_sets_how_many_and_nothing_is_lost_over_it(self):
        tier(self.owner, "free")
        for i in range(sonday_fields.FIELDS["free"]):
            self.field(label=f"f{i}", kind="text")
        r = self.c.post(self.url, {"label": "one more", "kind": "text"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("Every field it has stays", r.data["detail"])
        # an EDITOR on a StatZ-plan board does not lift the owner's ceiling
        tier(self.mate, "statz")
        self.assertEqual(self.m.post(self.url, {"label": "x", "kind": "text"}, format="json").status_code, 403)
        tier(self.owner, "statz")
        self.assertEqual(self.c.post(self.url, {"label": "now", "kind": "text"}, format="json").status_code, 201)

    def test_viewers_and_strangers(self):
        v = APIClient(); v.force_authenticate(self.viewer)
        self.assertEqual(v.get(self.url).status_code, 200)
        self.assertEqual(v.post(self.url, {"label": "x", "kind": "text"}, format="json").status_code, 403)
        s = APIClient(); s.force_authenticate(self.stranger)
        self.assertEqual(s.get(self.url).status_code, 404)

    def test_the_board_carries_fields_people_and_a_summary_with_its_coverage(self):
        n = self.field(label="Cost", kind="number")
        s = self.field(label="Stage", kind="select", options=["Idea", "Mix"])
        other = SondayCard.objects.create(board=self.board, column=self.col, title="Cover")
        third = SondayCard.objects.create(board=self.board, column=self.col, title="Kit")
        self.patch_values({str(n): 10, str(s): "Mix"})
        self.patch_values({str(n): 2.5, str(s): "Mix"}, card=other)
        b = self.c.get(f"/api/economy/sonday/{self.board.id}/").data
        self.assertEqual(b["field_summary"][str(n)], {"cards": 2, "of": 3, "sum": 12.5})
        self.assertEqual(b["field_summary"][str(s)]["counts"], {"Idea": 0, "Mix": 2})
        self.assertIn("sf_mate", b["people"])
        self.assertEqual(b["field_quota"]["used"], 2)

    def test_the_board_read_costs_the_same_for_one_card_or_many(self):
        self.field(label="Cost", kind="number")
        def cost():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                self.c.get(f"/api/economy/sonday/{self.board.id}/")
            return len(q)
        base = cost()
        for i in range(8):
            SondayCard.objects.create(board=self.board, column=self.col, title=f"c{i}")
        self.assertEqual(cost(), base)


class MentionTests(Base):
    def post(self, text, client=None, card=None):
        return (client or self.c).post(f"/api/economy/sonday/cards/{(card or self.card).id}/comments/", {"text": text}, format="json")

    def test_a_mention_tells_a_board_member_and_only_them(self):
        r = self.post("hey @sf_mate and @SF_VIEW, also @sf_stranger and me @sf_owner")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(sorted(r.data["told"]), ["sf_mate", "sf_view"])
        n = Notification.objects.get(user=self.mate)
        self.assertIn("Mix", n.text)
        self.assertEqual(n.item_id, f"sonday:{self.board.id}")
        self.assertTrue(Notification.objects.filter(user=self.viewer).exists())
        self.assertFalse(Notification.objects.filter(user=self.stranger).exists())
        self.assertFalse(Notification.objects.filter(user=self.owner).exists())        # never the author

    def test_not_on_the_board_and_blocked_read_exactly_alike(self):
        Block.objects.create(blocker=self.mate, blocked=self.owner)
        r = self.post("@sf_stranger @sf_mate")
        self.assertEqual(len(r.data["not_told"]), 2)
        self.assertEqual(r.data["not_told"][0].replace("@sf_stranger", "@x"), r.data["not_told"][1].replace("@sf_mate", "@x"))
        self.assertFalse(Notification.objects.filter(user=self.mate).exists())

    def test_an_email_address_is_not_a_mention_and_the_number_told_is_bounded(self):
        r = self.post("mail me at sf_mate@e.com")
        self.assertEqual(r.data["told"], [])
        self.assertEqual(r.data["not_told"], [])
        for i in range(sonday_fields.MAX_MENTIONS + 3):
            u = User.objects.create_user(f"mem_user_{i}", f"u{i}@e.com", "pw12345!")
            SondayPermission.objects.create(board=self.board, user=u, role="editor")
        r = self.post(" ".join(f"@mem_user_{i}" for i in range(sonday_fields.MAX_MENTIONS + 3)))
        self.assertEqual(len(r.data["told"]), sonday_fields.MAX_MENTIONS)
        self.assertEqual(len(r.data["not_told"]), 3)

    def test_who_may_write_read_and_delete(self):
        v = APIClient(); v.force_authenticate(self.viewer)
        self.assertEqual(self.post("hi", client=v).status_code, 403)
        c = self.post("from the mate", client=self.m).data["comment"]
        got = v.get(f"/api/economy/sonday/cards/{self.card.id}/comments/").data
        self.assertEqual([x["text"] for x in got["comments"]], ["from the mate"])
        self.assertFalse(got["can_write"])
        self.assertIn("sf_mate", got["people"])
        s = APIClient(); s.force_authenticate(self.stranger)
        self.assertEqual(s.get(f"/api/economy/sonday/cards/{self.card.id}/comments/").status_code, 404)
        self.assertEqual(self.post("x", client=s).status_code, 404)
        # the author or the board's owner may delete; another editor may not
        third = User.objects.create_user("sf_third", "t@e.com", "pw12345!")
        SondayPermission.objects.create(board=self.board, user=third, role="editor")
        t = APIClient(); t.force_authenticate(third)
        url = f"/api/economy/sonday/cards/{self.card.id}/comments/{c['id']}/"
        self.assertEqual(t.delete(url).status_code, 403)
        self.assertEqual(self.c.delete(url).status_code, 204)

    def test_an_empty_note_and_an_over_long_one_are_refused(self):
        self.assertEqual(self.post("   ").status_code, 400)
        self.assertEqual(self.post("x" * (sonday_fields.COMMENT_BOUND + 1)).status_code, 400)

    def test_the_card_counts_its_notes_and_a_deleted_account_takes_its_notes(self):
        self.post("one"); self.post("two", client=self.m)
        self.assertEqual(self.c.get(f"/api/economy/sonday/{self.board.id}/").data["cards"][0]["comments_n"], 2)
        self.mate.delete()
        self.assertEqual(SondayComment.objects.filter(card=self.card).count(), 1)


class ShapeTests(APITestCase):
    def test_it_spends_nothing(self):
        from pathlib import Path
        src = Path(sonday_fields.__file__).read_text()
        for name in ("spend_spinaz", "charge_ai_usage", "award_spinaz", "award_energy", "_bill"):
            self.assertNotIn(name, src)

    def test_the_ladder_has_a_row_at_coreys_numbers(self):
        from apps.economy.ladders import ladders
        row = next(r for r in ladders() if r["key"] == "sonday_fields")
        self.assertTrue(row["coreys_numbers"], row["values"])
