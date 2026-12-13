from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.economy.activity import THROTTLE_MINUTES, bucket, touch
from apps.economy.models import profile_for

User = get_user_model()


class BucketTests(TestCase):
    def test_buckets_are_coarse_and_never_a_time(self):
        now = timezone.now()
        self.assertEqual(bucket(None), "")
        self.assertEqual(bucket(now - timedelta(hours=3), now), "Active today")
        self.assertEqual(bucket(now - timedelta(days=3), now), "Active this week")
        self.assertEqual(bucket(now - timedelta(days=20), now), "Active this month")
        self.assertEqual(bucket(now - timedelta(days=90), now), "Active a while ago")


class TouchTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("t", "t@e.com", "hunter2hunter2")
        self.p = profile_for(self.u)

    def test_touch_stamps_once_per_window(self):
        touch(self.u)
        self.p.refresh_from_db()
        first = self.p.last_active_at
        self.assertIsNotNone(first)
        touch(self.u)
        self.p.refresh_from_db()
        self.assertEqual(self.p.last_active_at, first)

    def test_touch_after_the_window_moves_it(self):
        old = timezone.now() - timedelta(minutes=THROTTLE_MINUTES + 1)
        type(self.p).objects.filter(pk=self.p.pk).update(last_active_at=old)
        touch(self.u)
        self.p.refresh_from_db()
        self.assertGreater(self.p.last_active_at, old)


class VisibilityTests(TestCase):
    def test_it_is_a_visibility_field_so_the_member_can_hide_it(self):
        from apps.economy.visibility import DEFAULTS, MEMBER
        self.assertEqual(DEFAULTS["last_active"], MEMBER)
