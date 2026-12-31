"""A rest time that belongs to a lift: set, cleared, private, refused when junk, and compared fairly at the end."""
import re
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.bodiez import session_summary
from apps.economy.models import BodieZExercise, BodieZLiftRest, BodieZRoutine, BodieZSession, BodieZSet


class Base(TestCase):
    def setUp(self):
        U = get_user_model()
        self.u, self.o = U.objects.create_user("rester", password="x"), U.objects.create_user("other", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.a, self.b = BodieZExercise.objects.filter(created_by__isnull=True)[:2]

    def put(self, ex, seconds, client=None):
        return (client or self.c).put(reverse("economy-bodiez-lift-rest", args=[ex.pk]), {"seconds": seconds}, format="json")

    def rests(self, client=None):
        return (client or self.c).get(reverse("economy-bodiez-lift-rests")).data["rests"]


class SettingTests(Base):
    def test_set_change_and_give_back(self):
        self.assertEqual(self.put(self.a, 180).data["seconds"], 180)
        self.put(self.a, "120")
        self.assertEqual(self.rests(), {str(self.a.pk): 120})
        self.assertIsNone(self.put(self.a, None).data["seconds"])
        self.assertEqual(self.rests(), {})
        self.assertEqual(self.put(self.a, "").status_code, 200, "clearing what is not set is not an error")

    def test_junk_is_refused_and_the_old_rest_stays(self):
        self.put(self.a, 90)
        for bad in (0, 4, 901, -30, 90.5, True, "abc", "1:30", "²", [90], "9" * 30):
            self.assertEqual(self.put(self.a, bad).status_code, 400, bad)
        self.assertEqual(self.c.put(reverse("economy-bodiez-lift-rest", args=[self.a.pk]), {}, format="json").status_code, 400)
        self.assertEqual(self.rests(), {str(self.a.pk): 90})

    def test_it_is_private_and_another_members_custom_lift_cannot_be_set(self):
        self.put(self.a, 90)
        o = APIClient(); o.force_authenticate(self.o)
        self.assertEqual(self.rests(o), {})
        theirs = BodieZExercise.objects.create(name="Odd lift", created_by=self.o)
        self.assertEqual(self.put(theirs, 60).status_code, 404)
        self.assertIn(APIClient().get(reverse("economy-bodiez-lift-rests")).status_code, (401, 403))

    def test_the_list_is_one_query_however_many(self):
        for ex in BodieZExercise.objects.filter(created_by__isnull=True)[:12]:
            BodieZLiftRest.objects.create(user=self.u, exercise=ex, seconds=60)
        with self.assertNumQueries(1):
            self.assertEqual(len(self.rests()), 12)


class ReportTests(Base):
    def session(self, plan, goal=""):
        """plan: [(lift, rest measured on that set)]."""
        r = BodieZRoutine.objects.create(user=self.u, title="Day", goal=goal, exercises=[{"exercise_id": self.a.pk, "sets": 3, "reps": 8}])
        t = timezone.now() - timedelta(hours=1)
        s = BodieZSession.objects.create(user=self.u, routine=r, ended_at=timezone.now())
        for i, (ex, rest) in enumerate(plan):
            row = BodieZSet.objects.create(session=s, exercise=ex, set_number=i + 1, reps=8, weight_kg=50, rest_seconds=rest)
            BodieZSet.objects.filter(pk=row.pk).update(created_at=t + timedelta(minutes=3 * i))
        return s

    def report(self, s):
        return session_summary(BodieZSession.objects.get(pk=s.pk))["report"]

    def test_each_rest_answers_to_the_lift_before_it(self):
        s = self.session([(self.a, None), (self.a, 170), (self.b, 190), (self.b, 60)], goal="strength_training")
        self.assertIsNone(self.report(s)["rest_own_target_seconds"], "no rest of their own: the goal's figure is the target")
        self.put(self.a, 180); self.put(self.b, 60)
        self.assertEqual(self.report(s)["rest_own_target_seconds"], 140)      # 180, 180, 60

    def test_a_lift_without_its_own_rest_uses_the_goal_or_makes_no_claim(self):
        plan = [(self.a, None), (self.b, 180), (self.b, 60)]
        self.put(self.a, 180)
        with_goal, without = self.session(plan, goal="strength_training"), self.session(plan)
        goal = self.report(with_goal)["rest_target_seconds"]
        self.assertEqual(self.report(with_goal)["rest_own_target_seconds"], round((180 + goal) / 2))
        self.assertIsNone(self.report(without)["rest_own_target_seconds"])

    def test_a_typed_in_workout_measured_no_rest(self):
        self.put(self.a, 180)
        self.assertIsNone(self.report(self.session([(self.a, None), (self.a, None)]))["rest_own_target_seconds"])


class MeasuresNothingTests(TestCase):
    def test_no_rating_or_record_reads_it_and_it_never_leaves_the_member(self):
        root = Path(__file__).parent
        readers = {p.name for p in root.glob("*.py") if not p.name.startswith("test_")
                   and re.search(r"BodieZLiftRest\b|bodiez_rest\b", p.read_text())}
        self.assertEqual(readers, {"models.py", "urls.py", "bodiez.py", "bodiez_rest.py"})
        self.assertEqual((root / "bodiez.py").read_text().count("own_target("), 1)
        self.assertNotRegex((root / "bodiez_rest.py").read_text(), r"spend_|award_|_bill|charge_")
