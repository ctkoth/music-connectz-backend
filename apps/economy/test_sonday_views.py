"""Sonday wave 2: a card carries both ends of its span, so the timeline and the
calendar can draw it — and a card with no date is never given one."""
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.economy.models import SondayBoard, SondayCard, SondayColumn
from apps.economy.sonday import VIEWS

User = get_user_model()


class StartDateTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("sv_owner", "sv@e.com", "pw12345!")
        self.board = SondayBoard.objects.create(user=self.owner, name="b")
        self.col = SondayColumn.objects.create(board=self.board, key="draft", label="Draft", position=0)
        self.c = APIClient(); self.c.force_authenticate(self.owner)

    def make(self, **kw):
        return self.c.post("/api/economy/sonday/cards/",
                           {"board_id": self.board.id, "title": "t", **kw}, format="json")

    def test_a_card_carries_both_ends(self):
        r = self.make(start_date="2026-12-01", due_date="2026-12-09")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data["start_date"], r.data["due_date"]), ("2026-12-01", "2026-12-09"))

    def test_no_dates_stays_no_dates(self):
        r = self.make()
        self.assertIsNone(r.data["start_date"]); self.assertIsNone(r.data["due_date"])

    def test_a_span_that_ends_before_it_starts_is_refused_not_swapped(self):
        r = self.make(start_date="2026-12-09", due_date="2026-12-01")
        self.assertEqual(r.status_code, 400)
        self.assertIn("after the due date", r.data["detail"])
        self.assertFalse(SondayCard.objects.exists())

    def test_a_partial_edit_is_checked_against_the_stored_other_end(self):
        card = SondayCard.objects.create(board=self.board, column=self.col, title="x",
                                         due_date="2026-12-05")
        url = f"/api/economy/sonday/cards/{card.id}/"
        self.assertEqual(self.c.patch(url, {"start_date": "2026-12-06"}, format="json").status_code, 400)
        r = self.c.patch(url, {"start_date": "2026-12-02"}, format="json")
        self.assertEqual(r.status_code, 200); self.assertEqual(r.data["start_date"], "2026-12-02")
        # moving the due date before the stored start is refused too
        self.assertEqual(self.c.patch(url, {"due_date": "2026-12-01"}, format="json").status_code, 400)
        # clearing the start frees the due date
        self.c.patch(url, {"start_date": ""}, format="json")
        self.assertEqual(self.c.patch(url, {"due_date": "2026-12-01"}, format="json").status_code, 200)

    def test_a_bad_date_is_refused(self):
        self.assertEqual(self.make(start_date="2026-13-40").status_code, 400)
        self.assertEqual(self.make(start_date="next week").status_code, 400)

    def test_the_board_serves_the_dates_and_meta_serves_the_views(self):
        SondayCard.objects.create(board=self.board, column=self.col, title="x",
                                  start_date="2026-12-01", due_date="2026-12-03")
        b = self.c.get(f"/api/economy/sonday/{self.board.id}/").data
        self.assertEqual(b["cards"][0]["start_date"], "2026-12-01")
        m = self.c.get("/api/economy/sonday/meta/").data
        self.assertEqual([v["key"] for v in m["views"]], [v["key"] for v in VIEWS])
        self.assertIn("No date", m["views_note"])
