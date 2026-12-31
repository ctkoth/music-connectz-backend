"""CalendarZ wave 4: importing an .ics file. What these hold:

* Preview first (the default), and a preview writes nothing.
* The same file twice adds nothing; a file this calendar made is not copied back.
* What the calendar cannot hold is counted, never dropped silently, and what it CAN hold comes through exactly (repeat, end day,
  days taken out, times moved to the member's own zone).
* Bounded by the file size, the events read and the calendar's own 500; only a new event is ever refused.
"""
import inspect

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import calendarz_import
from apps.economy.models import CalendarEvent, UserPreferences, membership_for, wallet_for

User = get_user_model()
URL = "/api/economy/calendarz/import/"


def ics(*events, extra=""):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n" + extra + "".join(
        "BEGIN:VEVENT\r\n" + "\r\n".join(e) + "\r\nEND:VEVENT\r\n" for e in events) + "END:VCALENDAR\r\n"


def ev(uid, summary, dtstart, *more):
    return [f"UID:{uid}", f"SUMMARY:{summary}", dtstart, *more]


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="importer", password="hunter2hunter2")
        self.other = User.objects.create_user(username="other", password="hunter2hunter2")
        for u in (self.me, self.other):
            membership_for(u)
            wallet_for(u)
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def preview(self, text):
        r = self.c.post(URL, {"text": text}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def apply(self, text):
        r = self.c.post(URL, {"text": text, "dry": False}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data


class PreviewFirst(Base):
    def test_the_default_is_a_preview_and_writes_nothing(self):
        d = self.preview(ics(ev("a@x", "Rehearsal", "DTSTART;VALUE=DATE:20270105")))
        self.assertTrue(d["dry"])
        self.assertEqual((d["read"], d["new"], d["will_add"]), (1, 1, 1))
        self.assertEqual(CalendarEvent.objects.count(), 0)
        self.assertEqual(d["sample"][0]["title"], "Rehearsal")

    def test_only_dry_false_adds(self):
        for body in ({"text": ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105"))},
                     {"text": ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105")), "dry": "false"},
                     {"text": ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105")), "dry": 0}):
            self.c.post(URL, body, format="json")
        self.assertEqual(CalendarEvent.objects.count(), 0)
        d = self.apply(ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105")))
        self.assertEqual((d["added"], CalendarEvent.objects.count()), (1, 1))

    def test_junk_is_refused_with_a_sentence(self):
        self.assertEqual(self.c.post(URL, {"text": ""}, format="json").status_code, 400)
        self.assertEqual(self.c.post(URL, {}, format="json").status_code, 400)
        r = self.c.post(URL, {"text": "hello"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("calendar file", r.data["detail"])
        big = "BEGIN:VCALENDAR\n" + "X" * (calendarz_import.MAX_BYTES + 10)
        self.assertEqual(self.c.post(URL, {"text": big}, format="json").status_code, 400)

    def test_login_needed(self):
        self.assertIn(APIClient().post(URL, {"text": "BEGIN:VCALENDAR"}, format="json").status_code, (401, 403))


class NeverDoubles(Base):
    def test_the_same_file_twice_adds_nothing(self):
        f = ics(ev("a@x", "One", "DTSTART;VALUE=DATE:20270105"), ev("b@x", "Two", "DTSTART:20270106T100000"))
        self.assertEqual(self.apply(f)["added"], 2)
        d = self.apply(f)
        self.assertEqual((d["added"], d["already_here"]), (0, 2))
        self.assertEqual(CalendarEvent.objects.count(), 2)

    def test_an_edited_event_with_the_same_uid_is_not_added_again(self):
        self.apply(ics(ev("a@x", "One", "DTSTART:20270105T100000")))
        d = self.apply(ics(ev("a@x", "One, renamed", "DTSTART:20270105T150000")))
        self.assertEqual((d["added"], d["already_here"]), (0, 1))

    def test_a_repeated_uid_inside_one_file_counts_once(self):
        d = self.apply(ics(ev("a@x", "One", "DTSTART;VALUE=DATE:20270105"), ev("a@x", "One", "DTSTART;VALUE=DATE:20270105")))
        self.assertEqual((d["added"], d["already_here"]), (1, 1))

    def test_a_file_this_calendar_made_is_not_copied_back(self):
        d = self.preview(ics(ev("mine:12@musicconnectz.net", "Mine", "DTSTART;VALUE=DATE:20270105"),
                             ev("c@x", "Theirs", "DTSTART;VALUE=DATE:20270105")))
        self.assertEqual((d["own_export"], d["will_add"]), (1, 1))

    def test_without_a_uid_the_title_day_and_start_decide(self):
        f = ics(["SUMMARY:No uid", "DTSTART:20270105T100000"])
        self.assertEqual(self.apply(f)["added"], 1)
        self.assertEqual(self.apply(f)["added"], 0)

    def test_another_members_events_do_not_count_as_here(self):
        f = ics(ev("a@x", "One", "DTSTART;VALUE=DATE:20270105"))
        APIClient().force_authenticate(self.other)
        o = APIClient()
        o.force_authenticate(self.other)
        o.post(URL, {"text": f, "dry": False}, format="json")
        self.assertEqual(self.apply(f)["added"], 1)


class WhatCarriesThrough(Base):
    def one(self, *lines, extra=""):
        self.apply(ics(["UID:t@x", "SUMMARY:T", *lines], extra=extra))
        return CalendarEvent.objects.get(user=self.me)

    def test_all_day_and_timed(self):
        e = self.one("DTSTART;VALUE=DATE:20270105", "DTEND;VALUE=DATE:20270106")
        self.assertEqual((str(e.day), e.start_time, e.end_time), ("2027-01-05", None, None))
        CalendarEvent.objects.all().delete()
        e = self.one("DTSTART:20270105T140000", "DTEND:20270105T153000")
        self.assertEqual((e.start_time.strftime("%H:%M"), e.end_time.strftime("%H:%M")), ("14:00", "15:30"))

    def test_utc_and_zoned_times_move_to_the_members_own_zone(self):
        UserPreferences.objects.update_or_create(user=self.me, defaults={"push_tz": "America/Los_Angeles"})
        e = self.one("DTSTART:20270105T180000Z")                       # 10:00 in Los Angeles in January
        self.assertEqual((str(e.day), e.start_time.strftime("%H:%M")), ("2027-01-05", "10:00"))
        CalendarEvent.objects.all().delete()
        e = self.one("DTSTART;TZID=America/New_York:20270105T130000")  # 13:00 in New York = 10:00 in Los Angeles
        self.assertEqual(e.start_time.strftime("%H:%M"), "10:00")

    def test_a_repeat_moved_from_another_zone_is_counted_so_the_dst_cost_can_be_said(self):
        UserPreferences.objects.update_or_create(user=self.me, defaults={"push_tz": "Europe/London"})
        d = self.preview(ics(["UID:t@x", "SUMMARY:T", "DTSTART;TZID=America/New_York:20270107T190000", "RRULE:FREQ=WEEKLY"]))
        self.assertEqual(d["zoned_repeats"], 1)
        d = self.preview(ics(["UID:t@x", "SUMMARY:T", "DTSTART:20270107T190000", "RRULE:FREQ=WEEKLY"]))   # no zone: nothing moved
        self.assertEqual(d["zoned_repeats"], 0)

    def test_a_time_with_no_zone_is_taken_as_typed(self):
        e = self.one("DTSTART:20270105T093000")
        self.assertEqual(e.start_time.strftime("%H:%M"), "09:30")

    def test_a_zone_the_server_does_not_know_is_taken_as_typed_and_counted(self):
        d = self.preview(ics(["UID:t@x", "SUMMARY:T", "DTSTART;TZID=Mars/Olympus:20270105T093000"]))
        self.assertEqual(d["unknown_zone"], 1)

    def test_the_place_is_its_own_field_and_the_note_is_the_description_cut_to_the_limit(self):
        e = self.one("DTSTART;VALUE=DATE:20270105", "LOCATION:The loft", "DESCRIPTION:Bring\\nthe amp\\, please")
        self.assertEqual((e.location, e.note), ("The loft", "Bring the amp, please"))
        CalendarEvent.objects.all().delete()
        d = self.preview(ics(["UID:t@x", "SUMMARY:" + "x" * 200, "DTSTART;VALUE=DATE:20270105", "DESCRIPTION:" + "y" * 400]))
        self.assertEqual(d["shortened"], 1)
        self.assertEqual(len(d["sample"][0]["title"]), calendarz_import.TITLE_MAX)

    def test_folded_lines_are_joined(self):
        text = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:t@x\r\nSUMMARY:A very\r\n  long title\r\nDTSTART;VALUE=DATE:20270105\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        self.apply(text)
        self.assertEqual(CalendarEvent.objects.get().title, "A very long title")

    def test_a_multi_day_event_keeps_its_first_day_and_is_counted(self):
        d = self.apply(ics(ev("t@x", "Tour", "DTSTART;VALUE=DATE:20270105", "DTEND;VALUE=DATE:20270109")))
        self.assertEqual((d["added"], d["trimmed"]), (1, 1))
        self.assertEqual(str(CalendarEvent.objects.get().day), "2027-01-05")

    def test_a_timed_event_that_crosses_midnight_keeps_its_start(self):
        d = self.apply(ics(ev("t@x", "Late", "DTSTART:20270105T230000", "DTEND:20270106T010000")))
        e = CalendarEvent.objects.get()
        self.assertEqual((d["trimmed"], e.start_time.strftime("%H:%M"), e.end_time), (1, "23:00", None))

    def test_reminders_are_not_carried_and_are_counted(self):
        d = self.apply(ics(ev("t@x", "R", "DTSTART:20270105T100000", "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "DESCRIPTION:alarm", "END:VALARM")))
        e = CalendarEvent.objects.get()
        self.assertEqual((d["alarms_not_carried"], e.remind), (1, ""))
        self.assertEqual(e.title, "R")        # the alarm's own DESCRIPTION is not the event's note
        self.assertEqual(e.note, "")

    def test_cancelled_changed_and_unreadable_are_counted_and_left_out(self):
        d = self.preview(ics(
            ev("a@x", "Gone", "DTSTART;VALUE=DATE:20270105", "STATUS:CANCELLED"),
            ev("b@x", "Edited day", "DTSTART;VALUE=DATE:20270105", "RECURRENCE-ID;VALUE=DATE:20270105"),
            ev("c@x", "Broken", "DTSTART:not-a-date"),
            ev("d@x", "Ancient", "DTSTART;VALUE=DATE:19990105"),
            ev("e@x", "Fine", "DTSTART;VALUE=DATE:20270105")))
        self.assertEqual((d["cancelled"], d["changed_day"], d["unreadable"], d["out_of_range"], d["will_add"]), (1, 1, 1, 1, 1))

    def test_no_title_gets_a_placeholder(self):
        self.apply(ics(["UID:t@x", "DTSTART;VALUE=DATE:20270105"]))
        self.assertEqual(CalendarEvent.objects.get().title, "(no title)")


class Repeats(Base):
    def one(self, *lines):
        self.apply(ics(["UID:t@x", "SUMMARY:T", "DTSTART;VALUE=DATE:20270105", *lines]))
        return CalendarEvent.objects.get(user=self.me)

    def test_the_four_plain_repeats_come_through(self):
        for rule, want in (("FREQ=DAILY", "daily"), ("FREQ=WEEKLY", "weekly"), ("FREQ=MONTHLY", "monthly"), ("FREQ=YEARLY", "yearly")):
            CalendarEvent.objects.all().delete()
            self.assertEqual(self.one("RRULE:" + rule).repeat, want)

    def test_until_becomes_the_end_day(self):
        e = self.one("RRULE:FREQ=WEEKLY;UNTIL=20270302T000000Z")
        self.assertEqual((e.repeat, str(e.repeat_until)), ("weekly", "2027-03-02"))

    def test_count_becomes_an_end_day_by_the_calendars_own_rule(self):
        e = self.one("RRULE:FREQ=WEEKLY;COUNT=4")       # 5 Jan, 12, 19, 26
        self.assertEqual(str(e.repeat_until), "2027-01-26")
        CalendarEvent.objects.all().delete()
        e = self.one("RRULE:FREQ=MONTHLY;COUNT=3")
        self.assertEqual(str(e.repeat_until), "2027-03-05")

    def test_exdates_become_days_taken_out_and_only_real_ones(self):
        e = self.one("RRULE:FREQ=WEEKLY", "EXDATE;VALUE=DATE:20270112,20270113")   # the 13th is not a Tuesday of the series
        self.assertEqual(e.skips, ["2027-01-12"])

    def test_a_weekly_repeat_on_the_events_own_weekday_is_kept(self):
        self.assertEqual(self.one("RRULE:FREQ=WEEKLY;BYDAY=TU").repeat, "weekly")     # 5 Jan 2027 is a Tuesday

    def test_what_the_calendar_cannot_hold_is_one_event_and_a_reason(self):
        cases = {"RRULE:FREQ=WEEKLY;INTERVAL=2": "every few", "RRULE:FREQ=WEEKLY;BYDAY=TU,TH": "several weekdays",
                 "RRULE:FREQ=MONTHLY;BYDAY=1TU": "several weekdays", "RRULE:FREQ=HOURLY": "does not have",
                 "RRULE:FREQ=DAILY;BYHOUR=9": "extra conditions"}
        for rule, word in cases.items():
            CalendarEvent.objects.all().delete()
            f = ics(["UID:t@x", "SUMMARY:T", "DTSTART;VALUE=DATE:20270105", rule])
            d = self.preview(f)
            self.assertEqual(d["repeats_dropped"], 1, rule)
            self.assertIn(word, d["repeats_dropped_why"][0]["why"], rule)
            self.apply(f)
            e = CalendarEvent.objects.get()
            self.assertEqual((e.repeat, e.repeat_until), ("", None), rule)

    def test_a_count_past_the_calendars_limit_is_dropped_with_a_reason(self):
        d = self.preview(ics(["UID:t@x", "SUMMARY:T", "DTSTART;VALUE=DATE:20270105", "RRULE:FREQ=DAILY;COUNT=5000"]))
        self.assertEqual(d["repeats_dropped"], 1)


class Bounds(Base):
    def test_events_past_the_ceiling_are_left_out_and_nothing_kept_is_touched(self):
        CalendarEvent.objects.bulk_create([CalendarEvent(user=self.me, title=f"e{i}", day="2027-01-01")
                                           for i in range(calendarz_import.MAX_EVENTS_PER_MEMBER - 2)])
        f = ics(*[ev(f"u{i}@x", f"n{i}", "DTSTART;VALUE=DATE:20270105") for i in range(5)])
        d = self.preview(f)
        self.assertEqual((d["will_add"], d["no_room"], d["room"]), (2, 3, 2))
        d = self.apply(f)
        self.assertEqual(d["added"], 2)
        self.assertEqual(CalendarEvent.objects.filter(user=self.me).count(), calendarz_import.MAX_EVENTS_PER_MEMBER)

    def test_a_full_calendar_refuses_with_the_number_and_a_402(self):
        CalendarEvent.objects.bulk_create([CalendarEvent(user=self.me, title=f"e{i}", day="2027-01-01")
                                           for i in range(calendarz_import.MAX_EVENTS_PER_MEMBER)])
        r = self.c.post(URL, {"text": ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105")), "dry": False}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertIn("500", r.data["detail"])
        self.assertIn("stays", r.data["detail"])

    def test_only_this_members_ceiling_counts(self):
        CalendarEvent.objects.bulk_create([CalendarEvent(user=self.other, title=f"e{i}", day="2027-01-01")
                                           for i in range(calendarz_import.MAX_EVENTS_PER_MEMBER)])
        self.assertEqual(self.apply(ics(ev("a@x", "t", "DTSTART;VALUE=DATE:20270105")))["added"], 1)

    def test_events_read_are_capped(self):
        f = ics(*[ev(f"u{i}@x", "n", "DTSTART;VALUE=DATE:20270105") for i in range(calendarz_import.MAX_READ + 5)])
        d = self.preview(f)
        self.assertEqual((d["read"], d["capped_read"]), (calendarz_import.MAX_READ, True))


class RoundTripAndRules(Base):
    def test_an_event_this_calendar_exports_does_not_come_back_as_a_copy(self):
        from apps.economy.calendarz_mine import to_ics
        text = to_ics([{"id": "mine:7", "title": "Mine", "start": "2027-01-05", "all_day": True, "note": ""}])
        d = self.preview(text)
        self.assertEqual((d["read"], d["own_export"], d["will_add"]), (1, 1, 0))

    def test_imported_events_show_on_the_calendar_as_own_events(self):
        self.apply(ics(ev("a@x", "Gig", "DTSTART:20270105T200000")))
        r = self.c.get("/api/economy/calendarz/", {"from": "2027-01-01", "to": "2027-01-31", "sources": "mine"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Gig", [e["title"] for e in r.data["events"]])

    def test_free_and_nothing_is_kept_but_the_fingerprint(self):
        src = inspect.getsource(calendarz_import)
        for name in ("spend_spinaz", "award_spinaz", "charge_ai_usage", "award_energy", "_bill("):
            self.assertNotIn(name, src)
        self.assertNotIn("FileField", src)
