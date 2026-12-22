"""Baseline dates on Sonday cards: the agreed plan, kept apart from the live dates.

The rules these pin:
- a baseline is set only by an explicit press, never by an edit;
- a slip is arithmetic on the two dates, shown as days, never a judgement;
- a card with no date cannot be baselined;
- only someone who may edit can set or clear one.
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.economy.models import (
    Membership, SondayActivity, SondayBoard, SondayCard, SondayColumn, SondayPermission,
    TIER_PREMIUM, Wallet,
)

User = get_user_model()
URL = "/api/economy/sonday/cards/{}/baseline/"


class SondayBaselineTests(APITestCase):

    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(username="owner", email="o@example.com", password="pw12345!")
        Membership.objects.create(user=self.owner, tier=TIER_PREMIUM)
        Wallet.objects.create(user=self.owner, spinaz=1000)
        self.viewer = User.objects.create_user(username="viewer", email="v@example.com", password="pw12345!")
        Membership.objects.create(user=self.viewer, tier=TIER_PREMIUM)
        Wallet.objects.create(user=self.viewer, spinaz=1000)
        self.board = SondayBoard.objects.create(user=self.owner, name="Album")
        SondayPermission.objects.create(board=self.board, user=self.viewer, role="viewer")
        self.col = SondayColumn.objects.create(board=self.board, key="draft", label="Draft", position=0, is_default=True)
        self.start = date(2027, 1, 4)
        self.due = date(2027, 1, 18)
        self.card = SondayCard.objects.create(
            board=self.board, column=self.col, title="Mix the EP",
            start_date=self.start, due_date=self.due, created_by=self.owner,
        )

    def _press(self, user, body=None):
        self.client.force_authenticate(user=user)
        return self.client.post(URL.format(self.card.id), body or {}, format="json")

    def test_baseline_copies_the_live_dates_and_stamps_when(self):
        r = self._press(self.owner)
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.card.refresh_from_db()
        self.assertEqual(self.card.baseline_start, self.start)
        self.assertEqual(self.card.baseline_due, self.due)
        self.assertIsNotNone(self.card.baseline_set_at)
        self.assertEqual(r.data["baseline_due"], "2027-01-18")
        self.assertEqual(r.data["due_slip_days"], 0)
        self.assertEqual(r.data["start_slip_days"], 0)

    def test_an_edit_moves_the_live_date_and_the_slip_shows_it(self):
        self._press(self.owner)
        self.client.force_authenticate(user=self.owner)
        r = self.client.patch(f"/api/economy/sonday/cards/{self.card.id}/",
                              {"due_date": "2027-01-25"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        # The plan did not move with the edit.
        self.card.refresh_from_db()
        self.assertEqual(self.card.baseline_due, self.due)
        self.assertEqual(r.data["baseline_due"], "2027-01-18")
        self.assertEqual(r.data["due_slip_days"], 7)
        self.assertEqual(r.data["start_slip_days"], 0)

    def test_an_early_finish_is_a_negative_slip(self):
        self._press(self.owner)
        self.client.force_authenticate(user=self.owner)
        r = self.client.patch(f"/api/economy/sonday/cards/{self.card.id}/",
                              {"due_date": "2027-01-11"}, format="json")
        self.assertEqual(r.data["due_slip_days"], -7)

    def test_editing_before_any_baseline_shows_no_slip(self):
        self.client.force_authenticate(user=self.owner)
        r = self.client.patch(f"/api/economy/sonday/cards/{self.card.id}/",
                              {"due_date": "2027-02-01"}, format="json")
        self.assertIsNone(r.data["baseline_due"])
        self.assertIsNone(r.data["due_slip_days"])
        self.assertIsNone(r.data["start_slip_days"])

    def test_rebaselining_moves_the_plan_to_the_new_dates(self):
        self._press(self.owner)
        self.client.force_authenticate(user=self.owner)
        self.client.patch(f"/api/economy/sonday/cards/{self.card.id}/", {"due_date": "2027-01-25"}, format="json")
        r = self._press(self.owner)
        self.assertEqual(r.data["baseline_due"], "2027-01-25")
        self.assertEqual(r.data["due_slip_days"], 0)

    def test_a_card_with_no_dates_cannot_be_baselined(self):
        self.card.start_date = self.card.due_date = None
        self.card.save()
        r = self._press(self.owner)
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.baseline_set_at)

    def test_a_card_with_only_a_due_date_baselines_that_date(self):
        self.card.start_date = None
        self.card.save()
        r = self._press(self.owner)
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertIsNone(r.data["baseline_start"])
        self.assertEqual(r.data["baseline_due"], "2027-01-18")
        self.assertIsNone(r.data["start_slip_days"])

    def test_a_viewer_cannot_set_a_baseline(self):
        r = self._press(self.viewer)
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.baseline_set_at)

    def test_a_stranger_gets_the_same_answer_as_a_missing_card(self):
        stranger = User.objects.create_user(username="stranger", email="s@example.com", password="pw12345!")
        Membership.objects.create(user=stranger, tier=TIER_PREMIUM)
        r = self._press(stranger)
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(r.data["detail"], "Card not found")

    def test_clear_removes_the_plan(self):
        self._press(self.owner)
        r = self._press(self.owner, {"clear": True})
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.baseline_start)
        self.assertIsNone(self.card.baseline_due)
        self.assertIsNone(self.card.baseline_set_at)
        self.assertIsNone(r.data["due_slip_days"])

    def test_setting_and_clearing_are_logged(self):
        self._press(self.owner)
        self._press(self.owner, {"clear": True})
        details = list(SondayActivity.objects.filter(card=self.card, action=SondayActivity.ACTION_UPDATED)
                       .values_list("details", flat=True))
        self.assertIn({"baseline": "set"}, details)
        self.assertIn({"baseline": "cleared"}, details)

    def test_the_board_read_carries_the_baseline(self):
        self._press(self.owner)
        self.client.force_authenticate(user=self.owner)
        r = self.client.get(f"/api/economy/sonday/{self.board.id}/")
        card = next(c for c in r.data["cards"] if c["id"] == self.card.id)
        self.assertEqual(card["baseline_due"], "2027-01-18")
        self.assertEqual(card["due_slip_days"], 0)
