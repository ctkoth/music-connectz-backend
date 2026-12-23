from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import calendarz_mine as M
from apps.economy.models import CalendarEvent

User = get_user_model()
EV = "/api/economy/calendarz/events/"


def member(name):
    u = User.objects.create_user(name, f"{name}@x.test", "pw-Long-enough-1")
    c = APIClient()
    c.force_authenticate(u)
    return u, c


class OwnEventTests(TestCase):
    def setUp(self):
        self.me, self.c = member("amy")
        self.day = (date.today() + timedelta(days=3)).isoformat()

    def test_make_edit_delete(self):
        r = self.c.post(EV, {"title": "  Studio   hold ", "day": self.day, "start_time": "14:30", "end_time": "16:00", "note": "bring cables"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["title"], "Studio hold")
        pk = r.json()["id"]
        r = self.c.patch(f"{EV}{pk}/", {"note": "bring pedals"}, format="json")
        self.assertEqual(r.json()["note"], "bring pedals")
        self.assertEqual(r.json()["start_time"], "14:30")            # an edit changes only what it names
        self.assertEqual(self.c.delete(f"{EV}{pk}/").status_code, 204)
        self.assertEqual(CalendarEvent.objects.count(), 0)

    def test_refusals_say_why(self):
        for body, word in [({"title": "", "day": self.day}, "title"), ({"title": "x", "day": "nope"}, "real day"),
                           ({"title": "x", "day": self.day, "start_time": "9pm"}, "14:30"),
                           ({"title": "x", "day": self.day, "end_time": "10:00"}, "start"),
                           ({"title": "x", "day": self.day, "start_time": "10:00", "end_time": "09:00"}, "after"),
                           ({"title": "x" * 121, "day": self.day}, "120")]:
            r = self.c.post(EV, body, format="json")
            self.assertEqual(r.status_code, 400, body)
            self.assertIn(word, r.json()["detail"])
        self.assertEqual(CalendarEvent.objects.count(), 0)

    def test_an_edit_cannot_make_an_end_before_the_stored_start(self):
        pk = self.c.post(EV, {"title": "x", "day": self.day, "start_time": "10:00"}, format="json").json()["id"]
        self.assertEqual(self.c.patch(f"{EV}{pk}/", {"end_time": "09:00"}, format="json").status_code, 400)

    def test_somebody_elses_event_is_a_404_to_edit_or_delete(self):
        _, other = member("bo")
        pk = self.c.post(EV, {"title": "mine", "day": self.day}, format="json").json()["id"]
        self.assertEqual(other.patch(f"{EV}{pk}/", {"title": "x"}, format="json").status_code, 404)
        self.assertEqual(other.delete(f"{EV}{pk}/").status_code, 404)
        self.assertEqual(other.get(EV).json()["events"], [])

    def test_the_ceiling_refuses_only_a_new_one_and_keeps_every_event(self):
        old = M.MAX_EVENTS_PER_MEMBER
        M.MAX_EVENTS_PER_MEMBER = 2
        try:
            for i in range(2):
                self.assertEqual(self.c.post(EV, {"title": f"e{i}", "day": self.day}, format="json").status_code, 201)
            r = self.c.post(EV, {"title": "third", "day": self.day}, format="json")
            self.assertEqual(r.status_code, 402)
            self.assertIn("stays", r.json()["detail"])
            self.assertEqual(CalendarEvent.objects.count(), 2)
        finally:
            M.MAX_EVENTS_PER_MEMBER = old

    def test_it_shows_on_the_calendar_and_only_to_its_owner(self):
        self.c.post(EV, {"title": "Load-in", "day": self.day, "start_time": "09:00"}, format="json")
        self.c.post(EV, {"title": "All day thing", "day": self.day}, format="json")
        w = {"from": self.day, "to": self.day}
        evs = self.c.get("/api/economy/calendarz/", w).json()["events"]
        self.assertEqual(sorted(e["title"] for e in evs), ["All day thing", "Load-in"])
        timed = [e for e in evs if e["title"] == "Load-in"][0]
        self.assertFalse(timed["all_day"])
        self.assertTrue(timed["mine"])
        _, other = member("bo")
        self.assertEqual(other.get("/api/economy/calendarz/", w).json()["events"], [])
        only = self.c.get("/api/economy/calendarz/", {**w, "sources": "lilith"}).json()["events"]
        self.assertEqual(only, [])                                    # the kind filter applies to it too
        self.assertIn("mine", [s["key"] for s in self.c.get("/api/economy/calendarz/", w).json()["sources"]])

    def test_deleting_the_account_deletes_them(self):
        self.c.post(EV, {"title": "x", "day": self.day}, format="json")
        self.me.delete()
        self.assertEqual(CalendarEvent.objects.count(), 0)


class ExportTests(TestCase):
    def setUp(self):
        self.me, self.c = member("amy")
        self.day = (date.today() + timedelta(days=2)).isoformat()

    def test_the_file_carries_what_the_screen_shows_and_escapes_text(self):
        self.c.post(EV, {"title": "Mix; v2, final\nline", "day": self.day, "start_time": "10:00", "end_time": "11:00", "note": "a,b\nc"}, format="json")
        self.c.post(EV, {"title": "Whole day", "day": self.day}, format="json")
        r = self.c.get("/api/economy/calendarz/export/", {"file": "ics", "from": self.day, "to": self.day}).json()
        t = r["text"]
        self.assertEqual(r["count"], 2)
        self.assertTrue(t.startswith("BEGIN:VCALENDAR\r\n") and t.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(t.count("BEGIN:VEVENT"), 2)
        self.assertIn("SUMMARY:Mix\\; v2\\, final line", t)
        self.assertIn("DTSTART;VALUE=DATE:", t)
        self.assertIn("DTSTART:", t)
        self.assertIn("DESCRIPTION:a\\,b\\nc", t)
        self.assertTrue(r["filename"].endswith(".ics"))

    def test_it_follows_the_screens_filters_and_never_shows_another_members_events(self):
        self.c.post(EV, {"title": "Keep", "day": self.day}, format="json")
        self.c.post(EV, {"title": "Drop", "day": self.day}, format="json")
        _, other = member("bo")
        other.post(EV, {"title": "Secret", "day": self.day}, format="json")
        r = self.c.get("/api/economy/calendarz/export/", {"file": "ics", "from": self.day, "to": self.day, "q": "keep"}).json()
        self.assertEqual(r["count"], 1)
        self.assertNotIn("Secret", r["text"])
        self.assertNotIn("Drop", r["text"])

    def test_junk_format_is_a_400_and_long_lines_fold(self):
        self.assertEqual(self.c.get("/api/economy/calendarz/export/", {"file": "pdf"}).status_code, 400)
        folded = M._fold("SUMMARY:" + "é" * 80)
        for part in folded.split("\r\n"):
            self.assertLessEqual(len(part.encode("utf-8")), 75)
        self.assertEqual(folded.replace("\r\n ", ""), "SUMMARY:" + "é" * 80)
