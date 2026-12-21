"""Lilith wave 13: This Evening."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import LilithTask

User = get_user_model()
TASK = "economy-lilith-task"


class EveningTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("ev13", "ev13@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def make(self, bucket="today"):
        return LilithTask.objects.create(user=self.u, title="Call mum", bucket=bucket)

    def patch(self, t, **body):
        return self.c.patch(reverse(TASK, args=[t.pk]), body, format="json")

    def test_a_today_task_can_be_for_the_evening_and_back(self):
        t = self.make()
        r = self.patch(t, evening=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["evening"])
        self.assertFalse(self.patch(t, evening=False).data["evening"])

    def test_only_today_can_be_evening_and_the_refusal_says_why(self):
        t = self.make("anytime")
        r = self.patch(t, evening=True)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Today", r.data["detail"])
        t.refresh_from_db()
        self.assertFalse(t.evening)

    def test_moving_to_today_and_evening_in_one_save_works(self):
        t = self.make("inbox")
        r = self.patch(t, bucket="today", evening=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["evening"])

    def test_leaving_today_clears_it_and_it_does_not_come_back(self):
        t = self.make()
        self.patch(t, evening=True)
        self.patch(t, bucket="someday")
        t.refresh_from_db()
        self.assertFalse(t.evening)
        self.assertFalse(self.patch(t, bucket="today").data["evening"])

    def test_the_move_endpoint_clears_it_too(self):
        t = self.make()
        self.patch(t, evening=True)
        self.c.post(reverse("economy-lilith-move"), {"kind": "task", "id": t.pk, "to": "anytime"}, format="json")
        t.refresh_from_db()
        self.assertFalse(t.evening)

    def test_it_is_not_served_for_a_task_outside_today_even_if_stored(self):
        t = self.make("anytime")
        LilithTask.objects.filter(pk=t.pk).update(evening=True)
        r = self.c.get(reverse("economy-lilith"))
        rows = [x for b in r.data["buckets"].values() for x in b if x["id"] == t.pk]
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["evening"])

    def test_it_pays_and_costs_nothing(self):
        import inspect
        from . import lilith_evening
        src = inspect.getsource(lilith_evening)
        for word in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage"):
            self.assertNotIn(word + "(", src)
