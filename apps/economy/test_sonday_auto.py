"""Sonday wave 3: automations — closed lists, StatZ for whoever they act for, never a chain."""
import datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APIClient, APITestCase

from apps.economy.models import (
    Membership,
    Notification,
    SondayActivity,
    SondayAutomation,
    SondayBoard,
    SondayCard,
    SondayColumn,
    SondayPermission,
    membership_for,
)
from apps.economy import sonday_auto

User = get_user_model()


def statz(u, tier="statz"):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=tier)


class Base(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("sa_owner", "o@e.com", "pw12345!")
        self.mate = User.objects.create_user("sa_mate", "m@e.com", "pw12345!")
        self.stranger = User.objects.create_user("sa_stranger", "s@e.com", "pw12345!")
        statz(self.owner)
        self.board = SondayBoard.objects.create(user=self.owner, name="EP")
        self.draft = SondayColumn.objects.create(board=self.board, key="draft", label="Drafts", position=0)
        self.review = SondayColumn.objects.create(board=self.board, key="review", label="Review", position=1)
        self.done = SondayColumn.objects.create(board=self.board, key="done", label="Released", position=2)
        SondayPermission.objects.create(board=self.board, user=self.mate, role="editor")
        self.c = APIClient(); self.c.force_authenticate(self.owner)
        self.url = f"/api/economy/sonday/{self.board.id}/automations/"

    def add(self, client=None, **kw):
        return (client or self.c).post(self.url, kw, format="json")

    def make_card(self, col, **kw):
        return self.c.post("/api/economy/sonday/cards/", {"board_id": self.board.id, "column_id": col.id,
                                                          "title": "Mix", **kw}, format="json")


class RuleTests(Base):
    def test_a_rule_is_described_by_the_server_in_words(self):
        r = self.add(trigger="moved_to", trigger_column=self.review.id, action="notify", action_user="sa_mate")
        self.assertEqual(r.status_code, 201)
        row = r.data["rules"][0]
        self.assertEqual(row["sentence"], "When a card moves into “Review”, tell @sa_mate.")
        self.assertFalse(row["resting"])
        self.assertIn("sa_mate", r.data["people"])

    def test_only_this_boards_columns_and_people(self):
        other = SondayBoard.objects.create(user=self.stranger, name="theirs")
        theirs = SondayColumn.objects.create(board=other, key="x", label="X", position=0)
        self.assertEqual(self.add(trigger="moved_to", trigger_column=theirs.id, action="notify").status_code, 400)
        r = self.add(trigger="created", action="notify", action_user="sa_stranger")
        self.assertEqual(r.status_code, 400)
        self.assertIn("on this board", r.data["detail"])
        self.assertEqual(self.add(trigger="created", action="set_color", action_value="mauve").status_code, 400)
        self.assertEqual(self.add(trigger="created", action="due_in", action_value="-3").status_code, 400)
        self.assertEqual(self.add(trigger="when pigs fly", action="notify").status_code, 400)

    def test_a_rule_that_would_move_a_card_into_where_it_landed_is_refused(self):
        r = self.add(trigger="moved_to", trigger_column=self.review.id, action="move_to", action_column=self.review.id)
        self.assertEqual(r.status_code, 400)

    def test_statz_only_and_viewers_cannot_add(self):
        statz(self.owner, "free")
        r = self.add(trigger="created", action="notify")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(r.data["locked"])
        viewer = User.objects.create_user("sa_view", "v@e.com", "pw12345!")
        statz(viewer)
        SondayPermission.objects.create(board=self.board, user=viewer, role="viewer")
        v = APIClient(); v.force_authenticate(viewer)
        self.assertEqual(self.add(client=v, trigger="created", action="notify").status_code, 403)

    def test_a_stranger_sees_nothing(self):
        s = APIClient(); s.force_authenticate(self.stranger)
        self.assertEqual(s.get(self.url).status_code, 404)

    def test_the_board_cap(self):
        for _ in range(sonday_auto.MAX_PER_BOARD):
            SondayAutomation.objects.create(board=self.board, created_by=self.owner, trigger="created", action="notify")
        self.assertEqual(self.add(trigger="created", action="notify").status_code, 400)


class FiringTests(Base):
    def test_moving_a_card_tells_the_person_and_moves_it_on(self):
        self.add(trigger="moved_to", trigger_column=self.review.id, action="notify", action_user="sa_mate")
        self.add(trigger="moved_to", trigger_column=self.review.id, action="set_color", action_value="pink")
        card = SondayCard.objects.create(board=self.board, column=self.draft, title="Verse 2")
        r = self.c.post(f"/api/economy/sonday/cards/{card.id}/move/", {"column_id": self.review.id}, format="json")
        self.assertEqual(r.data["color"], "pink")
        n = Notification.objects.filter(user=self.mate).last()
        self.assertIn("Verse 2", n.text)
        self.assertEqual(n.item_id, f"sonday:{self.board.id}")

    def test_an_automation_never_sets_off_another(self):
        self.add(trigger="moved_to", trigger_column=self.review.id, action="move_to", action_column=self.done.id)
        self.add(trigger="moved_to", trigger_column=self.done.id, action="move_to", action_column=self.review.id)
        card = SondayCard.objects.create(board=self.board, column=self.draft, title="Loop")
        r = self.c.post(f"/api/economy/sonday/cards/{card.id}/move/", {"column_id": self.review.id}, format="json")
        self.assertEqual(r.data["column"], self.done.id)      # moved once, and stopped
        auto = SondayActivity.objects.filter(card=card, details__has_key="automation")
        self.assertEqual(auto.count(), 1)

    def test_created_rule_and_due_in(self):
        self.add(trigger="created", trigger_column=self.draft.id, action="due_in", action_value="7")
        r = self.make_card(self.draft)
        want = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        self.assertEqual(r.data["due_date"], want)
        r2 = self.make_card(self.review)                       # other column: untouched
        self.assertIsNone(r2.data["due_date"])

    def test_due_in_never_ends_a_span_before_it_starts(self):
        self.add(trigger="created", action="due_in", action_value="0")
        r = self.make_card(self.draft, start_date="2099-01-01")
        self.assertIsNone(r.data["due_date"])

    def test_a_rule_rests_when_its_author_loses_statz_and_says_why(self):
        self.add(trigger="moved_to", trigger_column=self.review.id, action="set_color", action_value="red")
        statz(self.owner, "free")
        card = SondayCard.objects.create(board=self.board, column=self.draft, title="T")
        r = self.c.post(f"/api/economy/sonday/cards/{card.id}/move/", {"column_id": self.review.id}, format="json")
        self.assertEqual(r.data["color"], "")
        row = self.c.get(self.url).data["rules"][0]
        self.assertTrue(row["resting"])
        self.assertIn("StatZ", row["resting_why"])
        # pausing and deleting stay free
        rid = row["id"]
        self.assertEqual(self.c.patch(f"{self.url}{rid}/", {"enabled": False}, format="json").status_code, 200)
        self.assertEqual(self.c.patch(f"{self.url}{rid}/", {"enabled": True}, format="json").status_code, 403)
        self.assertEqual(self.c.delete(f"{self.url}{rid}/").status_code, 200)

    def test_a_removed_member_is_never_reached(self):
        self.add(trigger="created", action="notify", action_user="sa_mate")
        SondayPermission.objects.filter(user=self.mate).delete()
        self.make_card(self.draft)
        self.assertFalse(Notification.objects.filter(user=self.mate, text__contains="Mix").exists())


class DateTests(Base):
    def test_due_today_fires_once_per_due_date_and_reaches_its_author(self):
        self.add(trigger="due_today", action="notify")
        today = datetime.date.today()
        SondayCard.objects.create(board=self.board, column=self.draft, title="Today", due_date=today)
        SondayCard.objects.create(board=self.board, column=self.draft, title="Later",
                                  due_date=today + datetime.timedelta(days=3))
        call_command("run_sonday_automations", stdout=open("/dev/null", "w"))
        call_command("run_sonday_automations", stdout=open("/dev/null", "w"))
        mine = Notification.objects.filter(user=self.owner, text__contains="Today")
        self.assertEqual(mine.count(), 1)
        self.assertFalse(Notification.objects.filter(text__contains="Later").exists())

    def test_overdue_moves_the_card_when_the_board_is_opened(self):
        self.add(trigger="overdue", action="move_to", action_column=self.review.id)
        card = SondayCard.objects.create(board=self.board, column=self.draft, title="Late",
                                         due_date=datetime.date.today() - datetime.timedelta(days=2))
        self.c.get(f"/api/economy/sonday/{self.board.id}/")
        card.refresh_from_db()
        self.assertEqual(card.column_id, self.review.id)


class ShapeTests(APITestCase):
    def test_it_spends_nothing(self):
        src = Path(sonday_auto.__file__).read_text()
        for name in ("spend_spinaz", "charge_ai_usage", "award_spinaz", "award_energy", "_bill"):
            self.assertNotIn(name, src)

    def test_the_sample_covers_it(self):
        from apps.economy.statz_trial import DRIVERS, FEATURES
        self.assertIn("sonday_automations", {f["key"] for f in FEATURES})
        self.assertIn("sonday_auto", next(d for d in DRIVERS if d["key"] == "sonday_automations")["modules"])
