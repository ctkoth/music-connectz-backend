"""Lilith wave 10: tasks in a project can be put in the member's own order."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import LilithProject, LilithTask

User = get_user_model()
TASK = "economy-lilith-task"


class OrderTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("o10", "o10@mcz.test", "pw12345!")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.p = LilithProject.objects.create(user=self.u, name="Album")
        self.t = [LilithTask.objects.create(user=self.u, title=f"T{i}", bucket="anytime", project=self.p)
                  for i in range(3)]

    def test_the_first_move_acts_on_the_order_the_member_sees(self):
        # Unmoved rows are shown newest first (the board's order); moving the middle one up must
        # swap it with the one shown above it, not with whichever has the lower id.
        shown = [x.pk for x in LilithTask.objects.filter(project=self.p)]
        self.assertEqual(shown, [self.t[2].pk, self.t[1].pk, self.t[0].pk])
        r = self.mv(self.t[1], "up")
        self.assertEqual(r.data["order"], [self.t[1].pk, self.t[2].pk, self.t[0].pk])

    def mv(self, t, way):
        return self.c.patch(reverse(TASK, args=[t.pk]), {"move": way}, format="json")

    def test_move_up_and_down_renumbers(self):
        t0, t1, t2 = self.t
        # shown: t2, t1, t0
        r = self.mv(t0, "up")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["order"], [t2.pk, t0.pk, t1.pk])
        r = self.mv(t2, "down")
        self.assertEqual(r.data["order"], [t0.pk, t2.pk, t1.pk])
        self.assertEqual(list(LilithTask.objects.filter(project=self.p).order_by("position").values_list("pk", flat=True)),
                         [t0.pk, t2.pk, t1.pk])

    def test_edges_change_nothing(self):
        before = self.mv(self.t[2], "up").data["order"]          # t2 is already shown first
        self.assertEqual(before, [self.t[2].pk, self.t[1].pk, self.t[0].pk])
        self.assertEqual(self.mv(self.t[0], "down").data["order"], before)

    def test_junk_and_foreign_and_closed(self):
        self.assertEqual(self.mv(self.t[0], "sideways").status_code, 400)
        other = User.objects.create_user("o10b", "o10b@mcz.test", "pw12345!")
        c2 = APIClient(); c2.force_authenticate(other)
        self.assertEqual(c2.patch(reverse(TASK, args=[self.t[0].pk]), {"move": "up"}, format="json").status_code, 404)
        LilithTask.objects.filter(pk=self.t[1].pk).update(bucket="trash")
        self.assertEqual(self.mv(self.t[1], "up").status_code, 400)

    def test_a_move_stays_in_its_group_and_serves_position(self):
        solo = LilithTask.objects.create(user=self.u, title="Solo", bucket="anytime")
        self.mv(self.t[1], "up")
        solo.refresh_from_db()
        self.assertEqual(solo.position, 0)
        self.t[1].refresh_from_db()
        self.assertEqual(self.t[1].position, 0)
