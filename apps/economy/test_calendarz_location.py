"""CalendarZ wave 5: where an event is, as its own field — written, edited, exported, imported, and searched with the note."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import calendarz_import
from apps.economy.models import CalendarEvent

User = get_user_model()
EV = "/api/economy/calendarz/events/"
CAL = "/api/economy/calendarz/"


def member(name):
    u = User.objects.create_user(name, f"{name}@x.test", "pw-Long-enough-1")
    c = APIClient(); c.force_authenticate(u)
    return u, c


class LocationTests(TestCase):
    def setUp(self):
        self.me, self.c = member("loca")
        self.day = (date.today() + timedelta(days=3)).isoformat()

    def make(self, **kw):
        body = {"title": "Gig", "day": self.day, **kw}
        r = self.c.post(EV, body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_the_place_is_cleaned_served_changed_and_cleared(self):
        e = self.make(location="  The   Loft <b>room</b> 2 ")
        self.assertEqual(e["location"], "The Loft b room /b 2")           # one line, no angle brackets
        r = self.c.patch(f"{EV}{e['id']}/", {"location": "Club 9"}, format="json").json()
        self.assertEqual((r["location"], r["title"]), ("Club 9", "Gig"))
        r = self.c.patch(f"{EV}{e['id']}/", {"title": "Gig 2"}, format="json").json()
        self.assertEqual(r["location"], "Club 9")                           # an edit that never names it keeps it
        r = self.c.patch(f"{EV}{e['id']}/", {"location": ""}, format="json").json()
        self.assertEqual(r["location"], "")
        self.assertEqual(self.make()["location"], "")

    def test_too_long_is_a_sentence_and_nothing_is_written(self):
        r = self.c.post(EV, {"title": "Gig", "day": self.day, "location": "x" * 121}, format="json")
        self.assertEqual(r.status_code, 400); self.assertIn("120", r.json()["detail"])
        self.assertEqual(CalendarEvent.objects.count(), 0)

    def test_the_calendar_carries_it_on_the_event(self):
        self.make(location="Club 9", start_time="20:00")
        evs = self.c.get(CAL, {"from": self.day, "to": self.day}).json()["events"]
        self.assertEqual([e["location"] for e in evs if e.get("mine")], ["Club 9"])

    def test_search_reads_the_note_and_the_place_and_still_needs_every_word(self):
        self.make(title="Rehearsal", location="Club Nine", note="bring cables")
        self.make(title="Dentist", location="Main St", note="floss")
        def hits(q):
            return [e["title"] for e in self.c.get(CAL, {"from": self.day, "to": self.day, "q": q}).json()["events"] if e.get("mine")]
        self.assertEqual(hits("nine"), ["Rehearsal"])
        self.assertEqual(hits("cables"), ["Rehearsal"])
        self.assertEqual(hits("club cables"), ["Rehearsal"])
        self.assertEqual(hits("club floss"), [])
        self.assertEqual(sorted(hits("")), ["Dentist", "Rehearsal"])

    def test_the_file_carries_the_place_and_importing_it_back_keeps_it_as_the_place(self):
        self.make(title="Gig", location="Club; Nine, 2nd floor", note="load in 6")
        f = self.c.get("/api/economy/calendarz/export/", {"from": self.day, "to": self.day}).json()["text"]
        self.assertIn("LOCATION:Club\\; Nine\\, 2nd floor", f)
        other, oc = member("recv")
        d = oc.post("/api/economy/calendarz/import/", {"text": f.replace("@musicconnectz.net", "@elsewhere.example"), "dry": False}, format="json").json()
        self.assertEqual(d["added"], 1, d)
        e = CalendarEvent.objects.get(user=other)
        self.assertEqual((e.location, e.note), ("Club; Nine, 2nd floor", "load in 6"))

    def test_a_long_place_in_a_file_is_cut_and_counted_not_refused(self):
        other, oc = member("long")
        text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:l@x\r\nSUMMARY:T\r\nDTSTART;VALUE=DATE:20270105\r\n"
                "LOCATION:" + "p" * 300 + "\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        d = oc.post("/api/economy/calendarz/import/", {"text": text, "dry": False}, format="json").json()
        self.assertEqual((d["added"], d["shortened"]), (1, 1))
        self.assertEqual(len(CalendarEvent.objects.get(user=other).location), calendarz_import.LOCATION_MAX)

    def test_somebody_elses_event_is_still_not_yours_to_set_a_place_on(self):
        o, oc = member("other")
        e = oc.post(EV, {"title": "Mine", "day": self.day}, format="json").json()
        self.assertEqual(self.c.patch(f"{EV}{e['id']}/", {"location": "Stolen"}, format="json").status_code, 404)
