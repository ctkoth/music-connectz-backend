"""Supersets are remembered: a routine's next session opens with the pairs last made, and the routine keeps them."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import BodieZExercise, BodieZRoutine

User = get_user_model()


class SupersetMemoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("lifter", "l@x.test", "pw-Long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.user)
        self.a = BodieZExercise.objects.get(name="Bench Press", created_by__isnull=True).id
        self.b = BodieZExercise.objects.get(name="Barbell Row", created_by__isnull=True).id
        self.routine = BodieZRoutine.objects.create(user=self.user, title="Push", exercises=[
            {"exercise_id": self.a, "sets": 3, "reps": 10, "order": 0},
            {"exercise_id": self.b, "sets": 3, "reps": 10, "order": 1}])

    def _run(self, pairs):
        s = self.c.post("/api/economy/bodiez/sessions/", {"routine_id": self.routine.id}, format="json").json()
        for ex in (self.a, self.b):
            self.c.post(f"/api/economy/bodiez/sessions/{s['id']}/sets/", {"exercise_id": ex, "reps": 5, "weight_kg": 20}, format="json")
        if pairs:
            self.c.patch(f"/api/economy/bodiez/sessions/{s['id']}/", {"superset_pairs": pairs}, format="json")
        return s, self.c.patch(f"/api/economy/bodiez/sessions/{s['id']}/", {"finish": True}, format="json")

    def test_the_next_session_opens_with_the_pairs_and_the_routine_keeps_them(self):
        _, done = self._run([[self.a, self.b]])
        self.assertEqual(done.status_code, 200, done.content)
        self.routine.refresh_from_db()
        self.assertEqual(self.routine.exercises[0].get("group"), self.routine.exercises[1].get("group"))
        again = self.c.post("/api/economy/bodiez/sessions/", {"routine_id": self.routine.id}, format="json").json()
        self.assertEqual(again["superset_pairs"], [[self.a, self.b]])

    def test_no_pairs_means_nothing_is_invented(self):
        self._run([])
        self.routine.refresh_from_db()
        self.assertFalse(any(r.get("group") for r in self.routine.exercises))
        again = self.c.post("/api/economy/bodiez/sessions/", {"routine_id": self.routine.id}, format="json").json()
        self.assertEqual(again["superset_pairs"], [])


class CoachAddedMemoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("lifter2", "l2@x.test", "pw-Long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.user)
        self.a = BodieZExercise.objects.get(name="Bench Press", created_by__isnull=True).id
        self.f = BodieZExercise.objects.get(name="Dumbbell Fly", created_by__isnull=True).id
        self.g = BodieZExercise.objects.get(name="Barbell Row", created_by__isnull=True).id
        self.routine = BodieZRoutine.objects.create(user=self.user, title="Push", exercises=[
            {"exercise_id": self.a, "sets": 3, "reps": 10, "order": 0}])

    def test_a_coach_added_lift_that_was_done_stays_in_the_routine_and_one_that_was_not_does_not(self):
        s = self.c.post("/api/economy/bodiez/sessions/", {"routine_id": self.routine.id}, format="json").json()
        sid = s["id"]
        self.c.patch(f"/api/economy/bodiez/sessions/{sid}/", {"plan_state": {"added": [
            {"exercise_id": self.f, "sets": 4, "reps": 12}, {"exercise_id": self.g, "sets": 3, "reps": 8}]}}, format="json")
        self.c.post(f"/api/economy/bodiez/sessions/{sid}/sets/", {"exercise_id": self.f, "reps": 12, "weight_kg": 10}, format="json")
        r = self.c.patch(f"/api/economy/bodiez/sessions/{sid}/", {"finish": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.routine.refresh_from_db()
        ids = [e["exercise_id"] for e in self.routine.exercises]
        self.assertIn(self.f, ids)
        self.assertNotIn(self.g, ids)
        fly = next(e for e in self.routine.exercises if e["exercise_id"] == self.f)
        self.assertEqual((fly["sets"], fly["reps"]), (4, 12))
