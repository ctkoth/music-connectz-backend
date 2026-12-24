"""RPE: how hard a set felt, in the member's own number. Declared, optional, never read by anything that measures."""
import re
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .bodiez import RPE_UNSET, _clean_rpe, lift_thoroughness, session_summary
from .models import BodieZExercise, BodieZSession, BodieZSet


class CleanRpeTests(TestCase):
    def test_blank_and_halves_pass_and_everything_else_does_not(self):
        for raw in (None, "", "  "):
            self.assertEqual(_clean_rpe(raw), (True, None))
        for raw, want in ((1, 1), ("8", 8), (8.5, 8.5), ("10", 10), ("6.0", 6)):
            ok, v = _clean_rpe(raw)
            self.assertTrue(ok); self.assertEqual(float(v), float(want))
        for raw in (0, 0.5, 10.5, 11, 7.3, "x", True, "nan", "inf", -2):
            self.assertEqual(_clean_rpe(raw), (False, None), raw)

    def test_absent_is_its_own_answer(self):
        self.assertEqual(_clean_rpe(RPE_UNSET), (True, RPE_UNSET))


class RpeApiTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("rpe", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.ex = BodieZExercise.objects.filter(created_by__isnull=True).first()

    def session(self, days_ago, sets, finished=True):
        t = timezone.now() - timedelta(days=days_ago)
        s = BodieZSession.objects.create(user=self.u)
        BodieZSession.objects.filter(id=s.id).update(started_at=t, ended_at=t + timedelta(hours=1) if finished else None)
        for i, (reps, w, rpe, kind) in enumerate(sets, 1):
            BodieZSet.objects.create(session=s, exercise=self.ex, set_number=i, reps=reps, weight_kg=w, rpe=rpe, kind=kind)
        s.refresh_from_db()
        return s

    def test_the_scale_and_the_rule_are_served(self):
        r = self.c.get("/api/economy/bodiez/exercises/").json()
        self.assertEqual(r["rpe_steps"][0], 1.0); self.assertEqual(r["rpe_steps"][-1], 10.0)
        self.assertEqual(len(r["rpe_steps"]), 19)
        self.assertIn("changes no record, rating, badge or plan check", r["rpe_note"])

    def test_a_live_set_keeps_its_rpe_and_junk_is_refused(self):
        s = self.session(0, [], finished=False)
        url = f"/api/economy/bodiez/sessions/{s.id}/sets/"
        r = self.c.post(url, {"exercise_id": self.ex.id, "reps": 8, "weight_kg": 60, "rpe": 8.5}, format="json")
        self.assertEqual(r.status_code, 201); self.assertEqual(r.json()["rpe"], 8.5)
        self.assertIsNone(self.c.post(url, {"exercise_id": self.ex.id, "reps": 8}, format="json").json()["rpe"])
        before = s.sets.count()
        for bad in (11, 7.3, "hard", True):
            r = self.c.post(url, {"exercise_id": self.ex.id, "reps": 8, "rpe": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(s.sets.count(), before)

    def test_it_can_be_added_changed_and_cleared_after_the_fact_without_touching_the_set(self):
        s = self.session(0, [(10, 20, None, "")], finished=False)
        x = s.sets.first()
        url = f"/api/economy/bodiez/sessions/{s.id}/sets/{x.id}/"
        self.assertEqual(self.c.patch(url, {"rpe": 9}, format="json").json()["rpe"], 9.0)
        x.refresh_from_db(); self.assertEqual((x.reps, float(x.weight_kg), x.kind), (10, 20.0, ""))
        self.assertEqual(self.c.patch(url, {"kind": "drop"}, format="json").json()["rpe"], 9.0)   # a label alone leaves it
        self.assertIsNone(self.c.patch(url, {"rpe": None}, format="json").json()["rpe"])
        self.assertEqual(self.c.patch(url, {"rpe": 12}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(url, {}, format="json").status_code, 400)

    def test_a_past_workout_takes_it(self):
        day = (timezone.localdate() - timedelta(days=3)).isoformat()
        r = self.c.post("/api/economy/bodiez/sessions/past/",
                        {"date": day, "sets": [{"exercise_id": self.ex.id, "reps": 5, "weight_kg": 100, "rpe": 9}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(BodieZSet.objects.get(session_id=r.json()["id"]).rpe), 9.0)
        bad = self.c.post("/api/economy/bodiez/sessions/past/",
                          {"date": day, "sets": [{"exercise_id": self.ex.id, "reps": 5, "rpe": 7.3}]}, format="json")
        self.assertEqual(bad.status_code, 400); self.assertIn("Set 1: RPE", bad.json()["detail"])

    def test_an_edit_keeps_rpe_when_the_client_never_mentioned_it_and_changes_it_when_it_did(self):
        s = self.session(1, [(10, 20, 7, ""), (5, 80, 9.5, "")])
        rows = [{"id": x.id, "exercise_id": self.ex.id, "reps": x.reps, "weight_kg": float(x.weight_kg)}
                for x in s.sets.order_by("set_number")]
        r = self.c.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": rows}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([float(v) for v in s.sets.order_by("set_number").values_list("rpe", flat=True)], [7.0, 9.5])
        rows[0]["rpe"] = None; rows[1]["rpe"] = 10
        self.assertEqual(self.c.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": rows}, format="json").status_code, 200)
        got = list(s.sets.order_by("set_number").values_list("rpe", flat=True))
        self.assertIsNone(got[0]); self.assertEqual(float(got[1]), 10.0)
        rows[1]["rpe"] = 3.3
        self.assertEqual(self.c.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": rows}, format="json").status_code, 400)

    def test_lift_progress_averages_what_was_declared_and_says_how_many(self):
        self.session(2, [(10, 50, 7, ""), (10, 50, 8, ""), (10, 50, None, "")])
        self.session(1, [(10, 50, None, "")])
        self.session(0, [(10, 50, 10, "warmup"), (10, 60, 9, "")])
        out = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/").json()
        a, b, c = out["sessions"]
        self.assertEqual((a["rpe_avg"], a["rpe_sets"]), (7.5, 2))      # two of three sets declared one
        self.assertEqual((b["rpe_avg"], b["rpe_sets"]), (None, 0))     # none declared: None, never 0
        self.assertEqual((c["rpe_avg"], c["rpe_sets"]), (9.0, 1))      # a warm-up's number is left out with the warm-up
        self.assertNotIn("_rpe", a)


class RpeMeasuresNothingTests(TestCase):
    """The substance rule: a number a member can type is not a measurement, so nothing that measures may read it."""

    def test_brolic_records_and_summary_do_not_move_with_it(self):
        u = User.objects.create_user("flat", password="x")
        ex = BodieZExercise.objects.filter(created_by__isnull=True).first()

        def run(rpe):
            BodieZSession.objects.filter(user=u).delete()
            for d in (3, 1):
                t = timezone.now() - timedelta(days=d)
                s = BodieZSession.objects.create(user=u)
                BodieZSession.objects.filter(id=s.id).update(started_at=t, ended_at=t + timedelta(hours=1))
                for i in (1, 2, 3):
                    BodieZSet.objects.create(session=s, exercise=ex, set_number=i, reps=8, weight_kg=60 + d, rpe=rpe)
            last = BodieZSession.objects.filter(user=u).order_by("-started_at").first()
            summ = session_summary(last)
            sets = list(BodieZSet.objects.filter(session__user=u, session__ended_at__isnull=False)
                        .select_related("exercise", "session"))
            return lift_thoroughness(sets), summ["records"], summ["volume_kg"]

        self.assertEqual(run(None), run(10))
        self.assertEqual(run(1), run(10))

    def test_no_other_module_reads_the_column(self):
        here = Path(__file__).parent
        allowed = {"models.py", "bodiez.py", "bodiez_lifts.py"}
        offenders = []
        for p in here.glob("*.py"):
            if p.name.startswith("test_") or p.name in allowed:
                continue
            if re.search(r"\.rpe\b|[\"']rpe[\"']|\brpe__|\brpe=", p.read_text(errors="ignore")):
                offenders.append(p.name)
        self.assertEqual(offenders, [])

    def test_inside_bodiez_only_the_set_writers_and_the_one_dict_name_it(self):
        src = (Path(__file__).parent / "bodiez.py").read_text()
        for fn in ("def lift_thoroughness", "def thoroughness", "def _vs_last", "def _report", "def records_for",
                   "def goal_progress", "def muscle_coach_ratings"):
            if fn not in src:
                continue
            body = src.split(fn, 1)[1].split("\ndef ", 1)[0]
            self.assertNotIn("rpe", body.lower(), fn)
