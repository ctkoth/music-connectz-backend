"""A BodieZ session's Today plan (drag order, set targets, auto-trim marks) is kept on the session, so another device opens
it as it was left."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.bodiez import _session_dict, clean_plan_state
from apps.economy.models import BodieZSession

User = get_user_model()


class PlanStateTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="lifter", password="x-test-only-1")
        self.other = User.objects.create_user(username="other", password="x-test-only-2")
        self.sess = BodieZSession.objects.create(user=self.me, started_at=timezone.now())
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def url(self):
        return f"/api/economy/bodiez/sessions/{self.sess.id}/"

    def test_the_plan_is_saved_on_the_session_and_the_payload_carries_it(self):
        plan = {"order": ["a", "b"], "sets": {"a": 3}, "trimmed": ["b"]}
        r = self.c.patch(self.url(), {"plan_state": plan}, format="json")
        self.assertEqual(r.status_code, 200)
        self.sess.refresh_from_db()
        # The cleaner always carries `added` (lifts the Coach put on the end of this session), empty here.
        self.assertEqual(self.sess.plan_state, {**plan, "added": []})
        # Any device that opens this session gets the same payload.
        self.assertEqual(_session_dict(self.sess)["plan_state"], {**plan, "added": []})

    def test_a_save_that_does_not_mention_the_plan_leaves_it_alone(self):
        self.c.patch(self.url(), {"plan_state": {"order": ["a"], "sets": {}, "trimmed": []}}, format="json")
        self.c.patch(self.url(), {"notes": "felt strong"}, format="json")
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.plan_state["order"], ["a"])
        self.assertEqual(self.sess.notes, "felt strong")

    def test_junk_is_dropped_rather_than_refused(self):
        self.assertEqual(clean_plan_state("nope"), {})
        cleaned = clean_plan_state({"order": "not a list", "sets": {"a": 99, "b": "x", "c": 4, "d": True},
                                    "trimmed": ["t" * 80]})
        self.assertEqual(cleaned, {"order": [], "sets": {"c": 4, "d": 1}, "trimmed": ["t" * 40], "added": []})
        self.assertEqual(len(clean_plan_state({"order": list(range(500))})["order"]), 100)
        r = self.c.patch(self.url(), {"plan_state": {"sets": {"a": 99}, "order": 7}}, format="json")
        self.assertEqual(r.status_code, 200)
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.plan_state, {"order": [], "sets": {}, "trimmed": [], "added": []})

    def test_another_member_cannot_change_the_plan(self):
        oc = APIClient()
        oc.force_authenticate(self.other)
        self.assertEqual(oc.patch(self.url(), {"plan_state": {"order": ["x"]}}, format="json").status_code, 404)
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.plan_state, {})
