from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .bodiez_notes import NOTE_MAX
from .models import BodieZExercise, BodieZLiftNote, BodieZSession, BodieZSet


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("noter", password="x")
        self.o = User.objects.create_user("other", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        self.ex = BodieZExercise.objects.filter(created_by__isnull=True).first()

    def note(self, ex, text, client=None):
        return (client or self.c).put(reverse("economy-bodiez-lift-note", args=[ex.pk]), {"text": text}, format="json")


class LiftNoteTests(Base):
    def test_set_read_change_and_clear(self):
        self.assertEqual(self.note(self.ex, "  seat at 4 ").data["text"], "seat at 4")
        self.assertEqual(self.c.get(reverse("economy-bodiez-lift-notes")).data["notes"], {str(self.ex.pk): "seat at 4"})
        self.note(self.ex, "seat at 5")
        self.assertEqual(BodieZLiftNote.objects.filter(user=self.u).count(), 1)
        self.note(self.ex, "")
        self.assertEqual(self.c.get(reverse("economy-bodiez-lift-notes")).data["notes"], {})

    def test_too_long_is_refused_with_the_number_and_keeps_the_old_note(self):
        self.note(self.ex, "keep")
        r = self.note(self.ex, "x" * (NOTE_MAX + 1))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["max"], NOTE_MAX)
        self.assertEqual(BodieZLiftNote.objects.get(user=self.u).text, "keep")

    def test_notes_are_private_and_another_members_custom_lift_is_not_noteable(self):
        self.note(self.ex, "mine")
        o = APIClient(); o.force_authenticate(self.o)
        self.assertEqual(o.get(reverse("economy-bodiez-lift-notes")).data["notes"], {})
        theirs = BodieZExercise.objects.create(name="Odd lift", created_by=self.o)
        self.assertEqual(self.note(theirs, "hi").status_code, 404)

    def test_the_whole_list_is_one_query_however_many_notes(self):
        for ex in BodieZExercise.objects.filter(created_by__isnull=True)[:6]:
            self.note(ex, "n")
        with self.assertNumQueries(1):
            self.c.get(reverse("economy-bodiez-lift-notes"))


class CalendarTests(Base):
    def session(self, days_ago, sets=2, finished=True, user=None):
        t = timezone.now().replace(hour=12, minute=0) - timedelta(days=days_ago)
        s = BodieZSession.objects.create(user=user or self.u)
        BodieZSession.objects.filter(id=s.id).update(started_at=t, ended_at=t + timedelta(minutes=30) if finished else None)
        for i in range(sets):
            BodieZSet.objects.create(session=s, exercise=self.ex, set_number=i + 1, reps=5, weight_kg=50)
        BodieZSet.objects.create(session=s, exercise=self.ex, set_number=99, reps=5, weight_kg=20, kind="warmup")
        return t

    def get(self, **q):
        return self.c.get(reverse("economy-bodiez-calendar"), q)

    def test_finished_days_have_sessions_and_working_sets_and_nothing_else_does(self):
        t = self.session(0, sets=3)
        self.session(0, sets=1)
        self.session(0, finished=False)
        self.session(0, user=self.o)
        r = self.get(month=t.strftime("%Y-%m"))
        row = next(d for d in r.data["days"] if d["day"] == t.date().isoformat())
        self.assertEqual((row["sessions"], row["sets"]), (2, 4), "a warm-up and a live session are not counted")
        self.assertEqual(r.data["days_trained"], 1)

    def test_prev_and_next_jump_to_the_nearest_month_with_a_session(self):
        a = self.session(0); b = self.session(100)
        r = self.get(month=a.strftime("%Y-%m"))
        self.assertEqual(r.data["prev"], b.strftime("%Y-%m"))
        self.assertIsNone(r.data["next"])
        self.assertEqual(self.get(month=b.strftime("%Y-%m")).data["next"], a.strftime("%Y-%m"))

    def test_junk_month_is_a_400_and_an_empty_month_is_empty_not_missing(self):
        self.assertEqual(self.get(month="2026-13").status_code, 400)
        self.assertEqual(self.get(month="nope").status_code, 400)
        r = self.get(month="2020-01")
        self.assertEqual((r.data["days"], r.data["days_in_month"]), ([], 31))

    def test_first_weekday_is_the_weekday_of_the_first_for_a_monday_first_grid(self):
        self.assertEqual(self.get(month="2026-12").data["first_weekday"], 1)  # 1 Dec 2026 is a Tuesday
