"""Warm-up, drop and to-failure sets: a label the member gives, and a warm-up left out of everything that measures."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .bodiez import SET_KINDS, lift_thoroughness, session_summary
from .models import BodieZExercise, BodieZRoutine, BodieZSession, BodieZSet


class SetKindTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("warm", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.ex = BodieZExercise.objects.filter(created_by__isnull=True).first()

    def session(self, days_ago, sets, finished=True, routine=None):
        t = timezone.now() - timedelta(days=days_ago)
        s = BodieZSession.objects.create(user=self.u, routine=routine)
        BodieZSession.objects.filter(id=s.id).update(started_at=t, ended_at=t + timedelta(hours=1) if finished else None)
        for i, (reps, w, kind) in enumerate(sets, 1):
            BodieZSet.objects.create(session=s, exercise=self.ex, set_number=i, reps=reps, weight_kg=w, kind=kind)
        s.refresh_from_db()
        return s

    def test_the_kinds_are_served_with_the_rule(self):
        r = self.c.get("/api/economy/bodiez/exercises/").json()
        self.assertEqual([k["key"] for k in r["set_kinds"]], list(SET_KINDS))
        self.assertIn("Warm-ups count in a session's totals", r["set_kinds_note"])

    def test_a_live_set_keeps_its_kind_and_junk_is_refused(self):
        s = self.session(0, [], finished=False)
        url = f"/api/economy/bodiez/sessions/{s.id}/sets/"
        r = self.c.post(url, {"exercise_id": self.ex.id, "reps": 10, "weight_kg": 20, "kind": "warmup"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["kind"], "warmup")
        self.assertEqual(self.c.post(url, {"exercise_id": self.ex.id, "reps": 5, "kind": "cheat"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(url, {"exercise_id": self.ex.id, "reps": 5}, format="json").json()["kind"], "")

    def test_a_set_in_the_open_session_can_be_relabelled_and_a_finished_one_cannot(self):
        s = self.session(0, [(10, 20, "")], finished=False)
        x = s.sets.first()
        r = self.c.patch(f"/api/economy/bodiez/sessions/{s.id}/sets/{x.id}/", {"kind": "warmup"}, format="json")
        self.assertEqual(r.json()["kind"], "warmup")
        x.refresh_from_db(); self.assertEqual((x.kind, x.reps, float(x.weight_kg)), ("warmup", 10, 20.0))
        done = self.session(1, [(10, 20, "")])
        y = done.sets.first()
        self.assertEqual(self.c.patch(f"/api/economy/bodiez/sessions/{done.id}/sets/{y.id}/", {"kind": "drop"},
                                      format="json").status_code, 400)

    def test_an_edit_of_a_finished_session_keeps_and_changes_kinds(self):
        s = self.session(1, [(10, 20, "warmup"), (5, 80, "")])
        rows = [{"id": x.id, "exercise_id": self.ex.id, "reps": x.reps, "weight_kg": float(x.weight_kg),
                 "kind": "failure" if x.kind == "" else x.kind} for x in s.sets.order_by("set_number")]
        r = self.c.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": rows}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sorted(s.sets.values_list("kind", flat=True)), ["failure", "warmup"])
        rows[0]["kind"] = "nope"
        self.assertEqual(self.c.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": rows}, format="json").status_code, 400)

    def test_a_warmup_neither_sets_a_record_nor_blocks_one(self):
        self.session(3, [(5, 120, "warmup"), (5, 80, "")])          # 120 was a warm-up (silly, but the label decides)
        now = self.session(0, [(5, 140, "warmup"), (5, 90, "")])
        rec = session_summary(now)["records"]
        heaviest = [r for r in rec if r["kind"] == "heaviest"]
        self.assertEqual(heaviest[0]["value_kg"], 90.0)              # 90 beat 80; the 140 warm-up set nothing
        self.assertEqual(heaviest[0]["previous_kg"], 80.0)           # and the earlier 120 warm-up was not the bar
        ex_row = session_summary(now)["exercises"][0]
        self.assertEqual((ex_row["sets"], ex_row["warmup_sets"]), (2, 1))
        self.assertEqual(session_summary(now)["volume_kg"], 5 * 140 + 5 * 90)   # totals keep the warm-up

    def test_warmups_do_not_complete_a_plan(self):
        r = BodieZRoutine.objects.create(user=self.u, title="Push", exercises=[{"exercise_id": self.ex.id, "sets": 3, "reps": 5}])
        s = self.session(0, [(10, 20, "warmup"), (10, 30, "warmup"), (5, 80, "")], routine=r)
        rep = session_summary(s)["report"]
        self.assertEqual((rep["sets_completed"], rep["sets_planned"], rep["warmup_sets"]), (1, 3, 2))

    def test_warmups_are_not_progress_or_brolic(self):
        self.session(2, [(5, 200, "warmup")])
        self.assertEqual(lift_thoroughness(BodieZSet.objects.filter(session__user=self.u).select_related("exercise", "session")), {})
        prog = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/").json()
        self.assertEqual(prog["sessions"], [])
        self.session(1, [(5, 200, "warmup"), (5, 100, "drop"), (3, 90, "failure")])
        prog = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/").json()
        self.assertEqual(prog["sessions"][-1]["top"]["weight_kg"], 100.0)   # drop and failure sets ARE working sets

    def test_last_time_skips_warmups(self):
        self.session(1, [(10, 20, "warmup"), (5, 80, "")])
        self.session(0, [(10, 25, "warmup")])                     # only warm-ups: not "last time" for the weight box
        r = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/history/").json()
        weights = [x["weight_kg"] for x in r["last_session"]["sets"]]
        self.assertEqual(weights, [80.0])
