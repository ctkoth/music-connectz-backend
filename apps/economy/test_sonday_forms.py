"""Sonday wave 5: forms (a link that puts a card on a board, one sentence for every way it can be closed,
caps that hold) and the dashboard (counts that partition the cards), plus the people-list privacy fix."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.economy import sonday_forms
from apps.economy.models import (
    Block, Membership, Notification, SondayActivity, SondayBoard, SondayCard, SondayColumn, SondayField,
    SondayForm, SondayFormEntry, SondayPermission, membership_for,
)

User = get_user_model()


def tier(u, t):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=t)


class Base(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("sfm_owner", "o@e.com", "pw12345!")
        self.mate = User.objects.create_user("sfm_mate", "m@e.com", "pw12345!")
        self.viewer = User.objects.create_user("sfm_view", "v@e.com", "pw12345!")
        self.guest = User.objects.create_user("sfm_guest", "g@e.com", "pw12345!")
        self.board = SondayBoard.objects.create(user=self.owner, name="EP")
        self.todo = SondayColumn.objects.create(board=self.board, key="todo", label="To do", position=0)
        self.doing = SondayColumn.objects.create(board=self.board, key="doing", label="Doing", position=1)
        self.done = SondayColumn.objects.create(board=self.board, key="done", label="Done", position=2)
        SondayPermission.objects.create(board=self.board, user=self.mate, role="editor")
        SondayPermission.objects.create(board=self.board, user=self.viewer, role="viewer")
        self.c = APIClient(); self.c.force_authenticate(self.owner)
        self.m = APIClient(); self.m.force_authenticate(self.mate)
        self.v = APIClient(); self.v.force_authenticate(self.viewer)
        self.g = APIClient(); self.g.force_authenticate(self.guest)
        self.url = f"/api/economy/sonday/{self.board.id}/forms/"

    def make(self, **kw):
        r = self.c.post(self.url, {"title": "Requests", **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["forms"][-1]

    def fill_url(self, f):
        return f"/api/economy/sonday/forms/{f['token']}/"


class ManageTests(Base):
    def test_a_new_form_asks_for_a_title_and_details_and_has_a_link(self):
        f = self.make()
        self.assertEqual([q["target"] for q in f["questions"]], ["title", "description"])
        self.assertTrue(f["questions"][0]["required"])
        self.assertGreaterEqual(len(f["token"]), 16)

    def test_the_title_is_always_asked_and_always_required(self):
        r = self.c.post(self.url, {"title": "x", "questions": [{"target": "description"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        f = self.make(questions=[{"target": "title", "required": False}])
        self.assertTrue(f["questions"][0]["required"])

    def test_questions_are_a_closed_list_and_a_person_field_is_not_on_it(self):
        p = SondayField.objects.create(board=self.board, label="Owner", kind="person")
        for bad in ({"target": "created_by"}, {"target": f"field:{p.id}"}, {"target": "field:9999"}):
            r = self.c.post(self.url, {"title": "x", "questions": [{"target": "title"}, bad]}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        r = self.c.post(self.url, {"title": "x", "questions": [{"target": "title"}, {"target": "title"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertNotIn(f"field:{p.id}", [t["target"] for t in self.c.get(self.url).data["targets"]])

    def test_the_column_must_be_on_this_board(self):
        other = SondayBoard.objects.create(user=self.owner, name="Other")
        col = SondayColumn.objects.create(board=other, key="x", label="X", position=0)
        r = self.c.post(self.url, {"title": "x", "column_id": col.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_only_owner_and_editors_manage_forms_and_a_stranger_cannot_tell_the_board_exists(self):
        self.assertEqual(self.m.post(self.url, {"title": "x"}, format="json").status_code, 201)
        self.assertEqual(self.v.get(self.url).status_code, 403)
        self.assertEqual(self.v.post(self.url, {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(self.g.get(self.url).status_code, 404)

    def test_the_count_is_the_owners_plan_and_nothing_is_lost_when_it_moves(self):
        tier(self.owner, "free")
        for i in range(3):
            self.make(title=f"F{i}")
        r = self.c.post(self.url, {"title": "one more"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("3 forms", r.data["detail"])
        self.assertIn("stays", r.data["detail"])
        tier(self.owner, "premium")
        self.assertEqual(self.c.post(self.url, {"title": "four"}, format="json").status_code, 201)
        tier(self.owner, "free")        # back under: all four stay, only a new one is refused
        self.assertEqual(len(self.c.get(self.url).data["forms"]), 4)

    def test_rotating_the_link_kills_the_old_one(self):
        f = self.make()
        old = self.fill_url(f)
        self.assertEqual(self.g.get(old).status_code, 200)
        r = self.c.patch(f"{self.url}{f['id']}/", {"rotate": True}, format="json")
        self.assertNotEqual(r.data["forms"][0]["token"], f["token"])
        self.assertEqual(self.g.get(old).status_code, 404)

    def test_delete_removes_the_form_and_keeps_the_cards_it_made(self):
        f = self.make()
        self.g.post(self.fill_url(f), {"answers": {"title": "Fix the snare"}}, format="json")
        self.c.delete(f"{self.url}{f['id']}/")
        self.assertEqual(SondayForm.objects.count(), 0)
        self.assertTrue(SondayCard.objects.filter(title="Fix the snare").exists())

    def test_a_deleted_field_drops_its_question_and_says_so(self):
        fld = SondayField.objects.create(board=self.board, label="Cost", kind="number")
        f = self.make(questions=[{"target": "title"}, {"target": f"field:{fld.id}"}])
        self.assertEqual(len(f["questions"]), 2)
        fld.delete()
        got = self.c.get(self.url).data["forms"][0]
        self.assertEqual([q["target"] for q in got["questions"]], ["title"])
        self.assertEqual(got["questions_dropped"], 1)
        self.assertEqual(self.g.post(self.fill_url(f), {"answers": {"title": "ok"}}, format="json").status_code, 201)


class FillTests(Base):
    def test_the_screen_says_what_it_costs_and_who_sees_it_before_anything_is_sent(self):
        f = self.make(column_id=self.doing.id, intro="Tell us what you need")
        r = self.g.get(self.fill_url(f))
        self.assertEqual(r.status_code, 200)
        self.assertIn("Free", r.data["cost"])
        self.assertIn("username", r.data["cost"])
        self.assertEqual(r.data["owner"], "sfm_owner")
        self.assertEqual(r.data["lands_in"], "Doing")
        self.assertEqual(r.data["left_today"], sonday_forms.PER_PERSON_DAILY)
        self.assertIn("refused", r.data["failed"])

    def test_an_answer_makes_a_card_in_the_chosen_column_with_the_submitter_on_it(self):
        n = SondayField.objects.create(board=self.board, label="Budget", kind="number")
        s = SondayField.objects.create(board=self.board, label="Kind", kind="select", options=["Mix", "Master"])
        f = self.make(column_id=self.doing.id, questions=[
            {"target": "title"}, {"target": "description"}, {"target": "due_date"},
            {"target": f"field:{n.id}"}, {"target": f"field:{s.id}"}])
        r = self.g.post(self.fill_url(f), {"answers": {
            "title": "  Mix my  single ", "description": "Needs a vocal lift", "due_date": "2026-12-24",
            f"field:{n.id}": 150, f"field:{s.id}": "mix"}}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        card = SondayCard.objects.get(title="Mix my single")
        self.assertEqual(card.column_id, self.doing.id)
        self.assertEqual(card.created_by_id, self.guest.id)
        self.assertEqual(str(card.due_date), "2026-12-24")
        self.assertEqual(card.field_values, {str(n.id): 150, str(s.id): "Mix"})
        act = SondayActivity.objects.get(card=card)
        self.assertEqual(act.details, {"via": "form", "form": SondayForm.objects.get().id})
        self.assertEqual(SondayFormEntry.objects.count(), 1)

    def test_it_lands_in_the_first_column_when_none_was_chosen_or_the_column_was_deleted(self):
        f = self.make(column_id=self.doing.id)
        self.g.post(self.fill_url(f), {"answers": {"title": "A"}}, format="json")
        self.doing.delete()
        self.g.post(self.fill_url(f), {"answers": {"title": "B"}}, format="json")
        self.assertEqual(SondayCard.objects.get(title="B").column_id, self.todo.id)

    def test_a_refused_answer_sends_nothing_and_uses_none_of_the_day(self):
        f = self.make(questions=[{"target": "title"}, {"target": "due_date", "required": True}])
        for ans in ({}, {"title": "x"}, {"title": "x", "due_date": "soon"}, {"title": "x", "due_date": "2026-12-01", "nope": 1}):
            r = self.g.post(self.fill_url(f), {"answers": ans}, format="json")
            self.assertEqual(r.status_code, 400, ans)
        self.assertEqual(SondayCard.objects.count(), 0)
        self.assertEqual(self.g.get(self.fill_url(f)).data["left_today"], sonday_forms.PER_PERSON_DAILY)

    def test_a_required_tickbox_must_be_ticked(self):
        k = SondayField.objects.create(board=self.board, label="I own the stems", kind="checkbox")
        f = self.make(questions=[{"target": "title"}, {"target": f"field:{k.id}", "required": True}])
        self.assertTrue(self.g.get(self.fill_url(f)).data["questions"][1]["must_tick"])
        self.assertEqual(self.g.post(self.fill_url(f), {"answers": {"title": "x", f"field:{k.id}": False}}, format="json").status_code, 400)
        self.assertEqual(self.g.post(self.fill_url(f), {"answers": {"title": "x", f"field:{k.id}": True}}, format="json").status_code, 201)

    def test_one_person_gets_a_few_a_day_and_the_refusal_says_nothing_was_sent(self):
        f = self.make()
        for i in range(sonday_forms.PER_PERSON_DAILY):
            self.assertEqual(self.g.post(self.fill_url(f), {"answers": {"title": f"t{i}"}}, format="json").status_code, 201)
        r = self.g.post(self.fill_url(f), {"answers": {"title": "one too many"}}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Nothing was sent", r.data["detail"])
        self.assertFalse(SondayCard.objects.filter(title="one too many").exists())
        self.assertEqual(self.g.get(self.fill_url(f)).data["left_today"], 0)
        # somebody else is unaffected, and the window rolls
        self.assertEqual(self.v.post(self.fill_url(f), {"answers": {"title": "mine"}}, format="json").status_code, 201)
        SondayFormEntry.objects.filter(user=self.guest).update(created_at=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.g.post(self.fill_url(f), {"answers": {"title": "later"}}, format="json").status_code, 201)

    def test_the_form_itself_has_a_daily_ceiling(self):
        f = self.make()
        form = SondayForm.objects.get()
        for i in range(sonday_forms.PER_FORM_DAILY):
            SondayFormEntry.objects.create(form=form, user=self.mate)
        self.assertTrue(self.g.get(self.fill_url(f)).data["full_today"])
        r = self.g.post(self.fill_url(f), {"answers": {"title": "x"}}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertFalse(SondayCard.objects.exists())

    def test_every_way_a_link_can_be_closed_answers_the_same_sentence(self):
        f = self.make()
        url = self.fill_url(f)
        outs = []
        outs.append(self.g.get("/api/economy/sonday/forms/not-a-real-token-123/"))
        self.c.patch(f"{self.url}{f['id']}/", {"enabled": False}, format="json")
        outs.append(self.g.get(url))
        self.c.patch(f"{self.url}{f['id']}/", {"enabled": True}, format="json")
        Block.objects.create(blocker=self.owner, blocked=self.guest)
        outs.append(self.g.get(url))
        Block.objects.all().delete()
        self.board.deleted_at = timezone.now(); self.board.save()
        outs.append(self.g.get(url))
        for r in outs:
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r.data["detail"], sonday_forms.CLOSED)

    def test_an_adult_cannot_reach_a_minors_board_through_a_form(self):
        from unittest import mock
        f = self.make()
        with mock.patch("apps.economy.sonday_forms.may_contact", return_value=False):
            r = self.g.get(self.fill_url(f))
        self.assertEqual((r.status_code, r.data["detail"]), (404, sonday_forms.CLOSED))

    def test_anonymous_cannot_fill_it(self):
        f = self.make()
        self.assertIn(APIClient().get(self.fill_url(f)).status_code, (401, 403))

    def test_the_owner_is_told_of_the_first_few_answers_only(self):
        f = self.make()
        people = [User.objects.create_user(f"sfm_p{i}", f"p{i}@e.com", "pw12345!") for i in range(sonday_forms.NOTIFY_FIRST + 2)]
        for p in people:
            cl = APIClient(); cl.force_authenticate(p)
            self.assertEqual(cl.post(self.fill_url(f), {"answers": {"title": f"from {p.username}"}}, format="json").status_code, 201)
        told = Notification.objects.filter(user=self.owner, kind="sonday_form").count()
        self.assertEqual(told, sonday_forms.NOTIFY_FIRST)

    def test_a_card_from_a_form_fires_the_boards_created_rules(self):
        from apps.economy.models import SondayAutomation
        tier(self.owner, "statz")
        SondayAutomation.objects.create(board=self.board, created_by=self.owner, trigger="created",
                                        action="set_color", action_value="red")
        f = self.make()
        self.g.post(self.fill_url(f), {"answers": {"title": "Fix"}}, format="json")
        self.assertEqual(SondayCard.objects.get(title="Fix").color, "red")

    def test_the_form_never_serves_its_token_to_somebody_filling_it_in_beyond_what_they_hold(self):
        f = self.make()
        self.assertNotIn("token", self.g.get(self.fill_url(f)).data)
        self.assertNotIn("id", self.g.get(self.fill_url(f)).data)


class DashboardTests(Base):
    def card(self, col, **kw):
        return SondayCard.objects.create(board=self.board, column=col, created_by=self.owner, title=kw.pop("title", "c"), **kw)

    def test_the_date_buckets_partition_every_card(self):
        today = timezone.now().date()
        self.card(self.todo, due_date=today - timedelta(days=2))            # overdue
        self.card(self.doing, due_date=today + timedelta(days=3))           # this week
        self.card(self.doing, due_date=today + timedelta(days=30))          # later
        self.card(self.todo)                                                 # no date
        self.card(self.done, due_date=today - timedelta(days=9))            # finished, not overdue
        d = self.c.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertEqual(d["total"], 5)
        self.assertEqual({k: d["dates"][k] for k in ("finished", "overdue", "due_week", "due_later", "no_date")},
                         {"finished": 1, "overdue": 1, "due_week": 1, "due_later": 1, "no_date": 1})
        self.assertEqual(d["partition_total"], d["total"])
        self.assertIn("Done", d["dates"]["rule"])
        self.assertEqual([c["cards"] for c in d["columns"]], [2, 2, 1])

    def test_a_board_with_one_column_has_nothing_finished(self):
        b = SondayBoard.objects.create(user=self.owner, name="Solo")
        col = SondayColumn.objects.create(board=b, key="a", label="A", position=0)
        SondayCard.objects.create(board=b, column=col, title="x", due_date=timezone.now().date() - timedelta(days=1))
        d = self.c.get(f"/api/economy/sonday/{b.id}/dashboard/").data
        self.assertIsNone(d["last_column"])
        self.assertEqual((d["dates"]["finished"], d["dates"]["overdue"]), (0, 1))
        self.assertIn("one column", d["dates"]["rule"])

    def test_an_empty_board_is_all_zeros_never_an_error_or_a_score(self):
        d = self.c.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertEqual(d["total"], 0)
        self.assertEqual(len(d["created"]["per_day"]), sonday_forms.DASH_DAYS)
        self.assertNotIn("score", str(d.keys()).lower())

    def test_created_moved_and_deleted_cards_are_counted_honestly(self):
        a = self.card(self.todo)
        b = self.card(self.todo)
        old = self.card(self.todo)
        SondayCard.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=20))
        gone = self.card(self.todo); gone.deleted_at = timezone.now(); gone.save()
        self.c.post(f"/api/economy/sonday/cards/{a.id}/move/", {"column_id": self.doing.id}, format="json")
        d = self.c.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertEqual(d["total"], 3)
        self.assertEqual((d["created"]["last_7"], d["created"]["last_30"]), (2, 3))
        self.assertEqual(d["moved_last_7"], 1)

    def test_field_figures_say_how_many_cards_they_cover(self):
        n = SondayField.objects.create(board=self.board, label="Cost", kind="number")
        s = SondayField.objects.create(board=self.board, label="Kind", kind="select", options=["Mix", "Master"])
        self.card(self.todo, field_values={str(n.id): 10, str(s.id): "Mix"})
        self.card(self.todo, field_values={str(n.id): 5})
        self.card(self.todo)
        rows = {r["label"]: r for r in self.c.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data["fields"]}
        self.assertEqual((rows["Cost"]["sum"], rows["Cost"]["cards"], rows["Cost"]["of"]), (15, 2, 3))
        self.assertEqual(rows["Kind"]["counts"], {"Mix": 1, "Master": 0})

    def test_a_visitor_to_a_public_board_sees_counts_and_never_who_is_on_it(self):
        p = SondayField.objects.create(board=self.board, label="Owner", kind="person")
        self.card(self.todo, field_values={str(p.id): self.mate.id})
        self.board.is_public = True; self.board.save()
        mine = self.c.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertEqual(mine["fields"][0]["by_person"], {"sfm_mate": 1})
        self.assertTrue(mine["member"])
        d = self.g.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertFalse(d["member"])
        self.assertEqual(d["fields"], [])
        self.assertIsNone(d["from_forms_last_30"])
        self.assertNotIn("sfm_mate", str(d))

    def test_a_private_board_is_a_404_to_a_stranger(self):
        self.assertEqual(self.g.get(f"/api/economy/sonday/{self.board.id}/dashboard/").status_code, 404)

    def test_answers_through_forms_are_counted_for_members_only(self):
        f = self.make()
        self.g.post(self.fill_url(f), {"answers": {"title": "x"}}, format="json")
        d = self.m.get(f"/api/economy/sonday/{self.board.id}/dashboard/").data
        self.assertEqual(d["from_forms_last_30"], 1)


class PeoplePrivacyTests(Base):
    """The wave-4 gap: a public board served its members' usernames to anybody who opened it."""

    def setUp(self):
        super().setUp()
        self.p = SondayField.objects.create(board=self.board, label="Owner", kind="person")
        self.card_ = SondayCard.objects.create(board=self.board, column=self.todo, title="Mix", created_by=self.owner,
                                               field_values={str(self.p.id): self.mate.id})
        self.board.is_public = True; self.board.save()

    def test_a_stranger_on_a_public_board_gets_no_people_list_and_no_names_on_person_fields(self):
        d = self.g.get(f"/api/economy/sonday/{self.board.id}/").data
        self.assertEqual(d["people"], [])
        self.assertEqual(d["cards"][0]["values"], {})
        lst = self.g.get(f"/api/economy/sonday/cards/?board_id={self.board.id}").data
        self.assertEqual(lst[0]["values"], {})
        one = self.g.get(f"/api/economy/sonday/cards/{self.card_.id}/").data
        self.assertEqual(one["values"], {})
        notes = self.g.get(f"/api/economy/sonday/cards/{self.card_.id}/comments/").data
        self.assertEqual(notes["people"], [])

    def test_members_still_see_everything(self):
        for cl in (self.c, self.m, self.v):
            d = cl.get(f"/api/economy/sonday/{self.board.id}/").data
            self.assertIn("sfm_mate", d["people"])
            self.assertEqual(d["cards"][0]["values"], {str(self.p.id): "sfm_mate"})
        self.assertIn("sfm_mate", self.v.get(f"/api/economy/sonday/cards/{self.card_.id}/comments/").data["people"])
