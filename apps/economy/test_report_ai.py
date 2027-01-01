"""An AI answer can be reported from any screen, and the owner reads what it said."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Report

URL, QUEUE = "/api/economy/report/", "/api/economy/owner/moderate/"
REF = "ai:bookz:atomic-habits-5"


class ReportAITests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.boss = U.objects.create_user("boss", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        self.who = U.objects.create_user("who", password="pw-long-enough-1")
        self.o, self.c = APIClient(), APIClient()
        self.o.force_authenticate(self.boss)
        self.c.force_authenticate(self.who)

    def send(self, **kw):
        return self.c.post(URL, {"item": REF, "reason": "hate", "note": "slur", "excerpt": "the bad words", **kw}, format="json")

    def test_the_owner_reads_what_the_ai_said_and_can_only_close_it(self):
        self.assertEqual(self.send().status_code, 200)
        row = self.o.get(QUEUE).data["queue"][0]
        self.assertEqual((row["ref"], row["item"]["text"], row["actionable"]), (REF, "the bad words", False))
        self.assertEqual(self.o.post(QUEUE, {"ref": REF, "action": "delete", "reason": "gone"}, format="json").status_code, 400)
        self.assertEqual(self.o.post(QUEUE, {"ref": REF, "action": "dismiss"}, format="json").data["dismissed"], 1)
        self.assertEqual(self.o.get(QUEUE).data["queue"], [])

    def test_reporting_it_again_reopens_one_row(self):
        self.send()
        Report.objects.update(resolved=True)
        self.send(excerpt="worse words")
        r = Report.objects.get()
        self.assertEqual((r.resolved, r.excerpt), (False, "worse words"))

    def test_the_words_are_capped_and_a_nul_is_not_a_500(self):
        self.assertEqual(self.send(excerpt="a\x00" + "b" * 9000).status_code, 200)
        self.assertEqual(len(Report.objects.get().excerpt), 4000)

    def test_only_an_ai_report_carries_words(self):
        self.send(item="comment:1")
        self.assertEqual(Report.objects.get().excerpt, "")

    def test_a_report_with_no_words_still_arrives(self):
        self.send(excerpt=None)
        self.assertIsNone(self.o.get(QUEUE).data["queue"][0]["item"])

    def test_signed_out_is_refused_and_a_member_cannot_read_the_queue(self):
        self.assertIn(APIClient().post(URL, {"item": REF}, format="json").status_code, (401, 403))
        self.assertEqual(self.c.get(QUEUE).status_code, 403)
