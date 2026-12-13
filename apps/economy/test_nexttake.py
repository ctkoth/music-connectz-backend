from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from . import nexttake
from .models import Notification, TakeScore

U = get_user_model()


class NextTakeTests(APITestCase):
    def setUp(self):
        self.u = U.objects.create_user("nt", password="pw-12345-xyz")
        self.client.force_authenticate(self.u)

    def _take(self, days_ago):
        t = TakeScore.objects.create(user=self.u, app_key="singz", scores={"pitch": 6}, overall=6)
        TakeScore.objects.filter(pk=t.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
        return t

    def test_off_by_default_and_junk_is_refused(self):
        self.assertFalse(self.client.get("/api/economy/nexttake/").json()["on"])
        self._take(10)
        self.assertEqual(nexttake.run_due(), 0)
        self.assertEqual(self.client.post("/api/economy/nexttake/", {"on": "maybe"}, format="json").status_code, 400)

    def test_one_note_per_lapse_and_a_new_take_rearms(self):
        self.client.post("/api/economy/nexttake/", {"on": True}, format="json")
        self._take(10)
        self.assertEqual(nexttake.run_due(), 1)
        self.assertEqual(nexttake.run_due(), 0)
        self.assertEqual(Notification.objects.filter(user=self.u, kind="next_take").count(), 1)
        self._take(5)
        self.assertEqual(nexttake.run_due(), 1)

    def test_recent_take_or_no_take_sends_nothing(self):
        self.client.post("/api/economy/nexttake/", {"on": True}, format="json")
        self.assertEqual(nexttake.run_due(), 0)
        self._take(1)
        self.assertEqual(nexttake.run_due(), 0)
