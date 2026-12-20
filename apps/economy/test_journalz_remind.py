from datetime import datetime, timezone as tz
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from . import journalz_remind as jr
from .models import JournalEntry, JournalReminder, Notification, membership_for, wallet_for

U = get_user_model()


class ReminderTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("wr", "wr@x.com", "pw12345!")
        membership_for(self.u); wallet_for(self.u)
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_off_by_default_and_junk_refused(self):
        self.assertFalse(self.c.get("/api/economy/journalz/reminder/").data["on"])
        self.assertEqual(self.c.put("/api/economy/journalz/reminder/", {"hour": 30}, format="json").status_code, 400)
        self.assertEqual(self.c.put("/api/economy/journalz/reminder/", {"on": "yes"}, format="json").status_code, 400)

    def test_tells_once_a_day_only_when_not_written_and_not_early(self):
        self.c.put("/api/economy/journalz/reminder/", {"on": True, "hour": 20}, format="json")
        # Default zone is US Eastern: 2027-01-05 01:30 UTC is 20:30 on the 4th there.
        t = datetime(2027, 1, 5, 1, 30, tzinfo=tz.utc)
        early = datetime(2027, 1, 4, 20, 0, tzinfo=tz.utc)       # 15:00 Eastern
        self.assertEqual(jr.sweep(early), 0)
        self.assertEqual(jr.sweep(t), 1)
        self.assertEqual(jr.sweep(t), 0)
        self.assertEqual(Notification.objects.filter(user=self.u, item_id="journalz:write").count(), 1)

    def test_a_day_already_written_is_skipped(self):
        from datetime import date
        self.c.put("/api/economy/journalz/reminder/", {"on": True, "hour": 20}, format="json")
        JournalEntry.objects.create(author=self.u, day=date(2027, 1, 4), title="t", body="b")
        self.assertEqual(jr.sweep(datetime(2027, 1, 5, 1, 30, tzinfo=tz.utc)), 0)
