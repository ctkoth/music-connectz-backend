from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .bodiez_lifts import E1RM_MAX_REPS, e1rm
from .models import BodieZExercise, BodieZMeasurement, BodieZSession, BodieZSet


def lift(name="Bench Press"):
    return BodieZExercise.objects.filter(created_by__isnull=True, name=name).first() or BodieZExercise.objects.filter(created_by__isnull=True).first()


class LiftProgressTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("lifter", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.ex = lift()

    def session(self, days_ago, sets, finished=True, user=None, side=""):
        t = timezone.now() - timedelta(days=days_ago)
        s = BodieZSession.objects.create(user=user or self.u)
        BodieZSession.objects.filter(id=s.id).update(started_at=t, ended_at=t + timedelta(hours=1) if finished else None)
        for i, (reps, w) in enumerate(sets, 1):
            BodieZSet.objects.create(session=s, exercise=self.ex, set_number=i, reps=reps, weight_kg=w, one_sided=side)
        return s

    def test_the_estimate_is_epley_and_only_from_one_to_twelve_reps(self):
        self.assertEqual(e1rm(100, 1), 100)
        self.assertEqual(e1rm(100, 10), 133.3)
        self.assertIsNone(e1rm(100, E1RM_MAX_REPS + 1))
        self.assertIsNone(e1rm(None, 5))

    def test_each_finished_session_gives_its_top_set_volume_and_estimate(self):
        self.session(10, [(8, 60), (6, 70)])
        self.session(3, [(5, 80), (15, 50)])
        self.session(0, [(5, 999)], finished=False)                 # a live session is not progress yet
        self.session(1, [(5, 200)], user=User.objects.create_user("other"))
        self.session(2, [(5, 40)], side="arm")                      # one arm is not the same lift
        d = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/").json()
        self.assertEqual(len(d["sessions"]), 2)
        a, b = d["sessions"]
        self.assertEqual(a["top"], {"weight_kg": 70.0, "reps": 6})
        self.assertEqual(a["volume_kg"], 900.0)
        self.assertEqual(a["e1rm_kg"], 84.0)                         # 70 × 1.2 beats 60 × 1.267 = 76
        self.assertEqual(b["e1rm_kg"], 93.3)                         # the 15-rep set gives no estimate
        self.assertEqual(d["best"]["top"], {"weight_kg": 80.0, "reps": 5})
        self.assertIn("estimate", d["rule"])
        arm = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/?one_sided=arm").json()
        self.assertEqual(len(arm["sessions"]), 1)

    def test_a_bodyweight_lift_charts_reps_and_claims_no_strength(self):
        self.session(1, [(12, None), (15, None)])
        d = self.c.get(f"/api/economy/bodiez/exercises/{self.ex.id}/progress/").json()
        self.assertFalse(d["weighted"])
        self.assertIsNone(d["best"]["e1rm_kg"])
        self.assertIsNone(d["best"]["volume_kg"])
        self.assertEqual(d["best"]["reps"], 15)

    def test_someone_elses_custom_exercise_is_not_found(self):
        mine = BodieZExercise.objects.create(name="Their lift", muscle_group=self.ex.muscle_group, equipment=self.ex.equipment,
                                             created_by=User.objects.create_user("them"))
        self.assertEqual(self.c.get(f"/api/economy/bodiez/exercises/{mine.id}/progress/").status_code, 404)

    def test_logged_lifts_are_one_query_and_newest_first(self):
        self.session(5, [(5, 50)]); self.session(1, [(5, 55)])
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as q:
            d = self.c.get("/api/economy/bodiez/lifts/").json()
        self.assertLessEqual(len([x for x in q.captured_queries if "bodiezset" in x["sql"].lower()]), 1)
        self.assertEqual(d["lifts"][0]["id"], self.ex.id)
        self.assertEqual(d["lifts"][0]["sessions"], 2)


class MeasurementTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("tape", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_log_read_change_and_delete_your_own(self):
        self.assertEqual(self.c.post("/api/economy/bodiez/measurements/", {"kind": "waist", "cm": 90.04}, format="json").status_code, 201)
        r = self.c.post("/api/economy/bodiez/measurements/", {"kind": "waist", "cm": "87.5"}, format="json").json()
        d = self.c.get("/api/economy/bodiez/measurements/").json()
        waist = next(p for p in d["parts"] if p["kind"] == "waist")
        self.assertEqual(waist["latest"]["cm"], 87.5)
        self.assertEqual(waist["change_cm"], -2.5)
        self.assertIn("Never rated", d["note"])
        other = APIClient(); other.force_authenticate(User.objects.create_user("x2"))
        self.assertEqual(other.delete(f"/api/economy/bodiez/measurements/{r['id']}/").status_code, 404)
        self.assertEqual(self.c.delete(f"/api/economy/bodiez/measurements/{r['id']}/").status_code, 204)

    def test_junk_is_refused_with_a_sentence(self):
        for body in ({"kind": "bodyfat", "cm": 20}, {"kind": "waist", "cm": 2}, {"kind": "waist", "cm": "lots"}):
            r = self.c.post("/api/economy/bodiez/measurements/", body, format="json")
            self.assertEqual(r.status_code, 400)
            self.assertTrue(r.json()["detail"])
        self.assertEqual(BodieZMeasurement.objects.count(), 0)

    def test_a_deleted_account_takes_them(self):
        BodieZMeasurement.objects.create(user=self.u, kind="arm", cm=35)
        self.u.delete()
        self.assertEqual(BodieZMeasurement.objects.count(), 0)
