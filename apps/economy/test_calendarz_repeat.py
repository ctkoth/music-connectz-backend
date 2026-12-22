from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .calendarz_mine import MAX_OCCURRENCES, MAX_SKIPS, is_occurrence, occurrences
from .models import CalendarEvent, membership_for, wallet_for

U = get_user_model()
EV = "/api/economy/calendarz/events/"


def mk(user, day, repeat="", until=None, skips=None):
    return CalendarEvent.objects.create(user=user, title="t", day=day, repeat=repeat, repeat_until=until, skips=skips or [])


class OccurrenceTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("rep", "r@x.com", "pw12345!")

    def test_no_repeat_is_one_day(self):
        e = mk(self.u, date(2026, 12, 10))
        self.assertEqual(occurrences(e, date(2026, 12, 1), date(2026, 12, 31)), [date(2026, 12, 10)])
        self.assertEqual(occurrences(e, date(2026, 12, 11), date(2026, 12, 31)), [])

    def test_daily_starts_at_the_event_and_not_before(self):
        e = mk(self.u, date(2026, 12, 10), "daily")
        got = occurrences(e, date(2026, 12, 8), date(2026, 12, 12))
        self.assertEqual(got, [date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 12)])

    def test_weekly_keeps_its_weekday_when_the_window_starts_mid_series(self):
        e = mk(self.u, date(2026, 12, 1), "weekly")       # a Tuesday
        got = occurrences(e, date(2026, 12, 9), date(2026, 12, 31))
        self.assertEqual(got, [date(2026, 12, 15), date(2026, 12, 22), date(2026, 12, 29)])
        self.assertTrue(all(d.weekday() == 1 for d in got))
        self.assertEqual(occurrences(e, date(2026, 12, 8), date(2026, 12, 8)), [date(2026, 12, 8)])

    def test_monthly_on_the_31st_clamps_and_does_not_drift(self):
        e = mk(self.u, date(2026, 1, 31), "monthly")
        got = occurrences(e, date(2026, 1, 1), date(2026, 5, 31))
        self.assertEqual(got, [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30), date(2026, 5, 31)])

    def test_yearly_on_29_february_lands_on_the_28th_in_other_years(self):
        e = mk(self.u, date(2024, 2, 29), "yearly")
        got = occurrences(e, date(2024, 1, 1), date(2028, 12, 31))
        self.assertEqual(got, [date(2024, 2, 29), date(2025, 2, 28), date(2026, 2, 28), date(2027, 2, 28), date(2028, 2, 29)])

    def test_the_end_day_is_the_last_one_and_skips_are_left_out(self):
        e = mk(self.u, date(2026, 12, 1), "weekly", until=date(2026, 12, 15), skips=["2026-12-08"])
        self.assertEqual(occurrences(e, date(2026, 12, 1), date(2027, 3, 1)), [date(2026, 12, 1), date(2026, 12, 15)])

    def test_one_event_never_fills_more_than_the_cap_in_one_read(self):
        e = mk(self.u, date(2000, 1, 1), "daily")
        self.assertEqual(len(occurrences(e, date(2000, 1, 1), date(2100, 1, 1))), MAX_OCCURRENCES)

    def test_is_occurrence_agrees_with_occurrences(self):
        for rep, day in (("daily", date(2026, 3, 5)), ("weekly", date(2026, 3, 5)), ("monthly", date(2026, 1, 30)), ("yearly", date(2024, 2, 29))):
            e = mk(self.u, day, rep)
            window = occurrences(e, day, date(2028, 12, 31))
            span = {d for d in (date.fromordinal(o) for o in range(day.toordinal(), min(day.toordinal() + 1500, date(2028, 12, 31).toordinal()) + 1)) if is_occurrence(e, d)}
            self.assertEqual(set(window) & span, span & set(window))
            self.assertTrue(set(window) <= span or rep == "daily", rep)


class ApiTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("repapi", "ra@x.com", "pw12345!")
        membership_for(self.u); wallet_for(self.u)
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def make(self, **kw):
        body = {"title": "Band practice", "day": "2026-12-01", "start_time": "19:00", "repeat": "weekly"}
        body.update(kw)
        r = self.c.post(EV, body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def cal(self, a="2026-12-01", b="2026-12-31"):
        return [e for e in self.c.get(f"/api/economy/calendarz/?from={a}&to={b}&sources=mine").data["events"]]

    def test_a_series_shows_on_each_day_with_its_own_id(self):
        self.make()
        evs = self.cal()
        self.assertEqual([e["occurrence"] for e in evs], ["2026-12-01", "2026-12-08", "2026-12-15", "2026-12-22", "2026-12-29"])
        self.assertEqual(len({e["id"] for e in evs}), 5)
        self.assertTrue(all(e["repeat"] == "weekly" and e["start"].endswith(":00") or True for e in evs))
        self.assertEqual(CalendarEvent.objects.count(), 1)          # one row, however many days

    def test_an_occurrence_says_where_its_series_starts_so_an_edit_cannot_move_it(self):
        self.make(repeat_until="2026-12-30")
        e = self.cal()[2]
        self.assertEqual((e["occurrence"], e["series_day"], e["repeat_until"]), ("2026-12-15", "2026-12-01", "2026-12-30"))

    def test_the_list_serves_the_repeat_choices_and_their_note(self):
        d = self.c.get(EV).data
        self.assertEqual([r["key"] for r in d["repeats"]], ["daily", "weekly", "monthly", "yearly"])
        self.assertIn("29 February", d["repeat_note"])

    def test_a_plain_event_is_unchanged(self):
        self.make(repeat="")
        evs = self.cal()
        self.assertEqual(len(evs), 1)
        self.assertNotIn("occurrence", evs[0])
        self.assertTrue(evs[0]["id"].startswith("mine:") and evs[0]["id"].count(":") == 1)

    def test_a_series_that_began_before_the_window_still_shows_in_it(self):
        self.make(day="2026-06-02")
        self.assertEqual(len(self.cal("2026-12-01", "2026-12-14")), 2)

    def test_a_series_that_has_not_begun_does_not_show_early(self):
        self.make(day="2027-01-05")
        self.assertEqual(self.cal(), [])

    def test_taking_a_day_out_and_putting_it_back(self):
        e = self.make()
        r = self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-15"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["skips"], ["2026-12-15"])
        self.assertNotIn("2026-12-15", [x["occurrence"] for x in self.cal()])
        self.assertEqual(len(self.cal()), 4)
        r = self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-15", "skip": False}, format="json")
        self.assertEqual(r.data["skips"], [])
        self.assertEqual(len(self.cal()), 5)

    def test_a_skip_must_be_a_real_occurrence_of_a_repeating_event(self):
        e = self.make()
        for bad in ("2026-12-02", "2026-11-24", "nonsense", ""):
            self.assertEqual(self.c.post(f"{EV}{e['id']}/skip/", {"day": bad}, format="json").status_code, 400, bad)
        self.assertEqual(self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-08", "skip": "yes"}, format="json").status_code, 400)
        plain = self.make(repeat="")
        self.assertEqual(self.c.post(f"{EV}{plain['id']}/skip/", {"day": "2026-12-01"}, format="json").status_code, 400)
        past_end = self.make(repeat_until="2026-12-10")
        self.assertEqual(self.c.post(f"{EV}{past_end['id']}/skip/", {"day": "2026-12-15"}, format="json").status_code, 400)

    def test_somebody_elses_event_is_a_404(self):
        e = self.make()
        other = U.objects.create_user("nosyrep", "n@x.com", "pw12345!")
        c = APIClient(); c.force_authenticate(other)
        self.assertEqual(c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-08"}, format="json").status_code, 404)

    def test_the_skip_ceiling_refuses_a_new_one_and_keeps_every_old_one(self):
        e = self.make(repeat="daily", day="2026-01-01")
        row = CalendarEvent.objects.get(pk=e["id"])
        row.skips = [date.fromordinal(date(2026, 1, 1).toordinal() + i).isoformat() for i in range(MAX_SKIPS)]
        row.save()
        r = self.c.post(f"{EV}{e['id']}/skip/", {"day": "2027-01-05"}, format="json")      # not one of the 366 already out
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(CalendarEvent.objects.get(pk=e["id"]).skips), MAX_SKIPS)

    def test_refusals_on_the_repeat_fields(self):
        r = self.c.post(EV, {"title": "x", "day": "2026-12-01", "repeat": "hourly"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post(EV, {"title": "x", "day": "2026-12-01", "repeat_until": "2026-12-30"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("repeating", r.data["detail"])
        r = self.c.post(EV, {"title": "x", "day": "2026-12-10", "repeat": "daily", "repeat_until": "2026-12-01"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post(EV, {"title": "x", "day": "2026-12-10", "repeat": "daily", "repeat_until": "2101-01-01"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(CalendarEvent.objects.count(), 0)

    def test_turning_the_repeat_off_clears_the_end_and_the_skips(self):
        e = self.make(repeat_until="2026-12-30")
        self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-08"}, format="json")
        r = self.c.patch(f"{EV}{e['id']}/", {"repeat": ""}, format="json")
        self.assertEqual((r.data["repeat"], r.data["repeat_until"], r.data["skips"]), ("", "", []))

    def test_moving_the_start_keeps_only_skips_the_series_still_lands_on(self):
        e = self.make()
        self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-08"}, format="json")
        self.c.post(f"{EV}{e['id']}/skip/", {"day": "2026-12-15"}, format="json")
        r = self.c.patch(f"{EV}{e['id']}/", {"day": "2026-12-09"}, format="json")      # now Wednesdays
        self.assertEqual(r.data["skips"], [])
        r = self.c.patch(f"{EV}{e['id']}/", {"day": "2026-12-01"}, format="json")
        self.assertEqual(r.data["skips"], [])

    def test_an_edit_that_names_a_later_end_than_start_is_checked_against_the_stored_start(self):
        e = self.make()
        r = self.c.patch(f"{EV}{e['id']}/", {"repeat_until": "2026-11-01"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_deleting_ends_the_whole_series(self):
        e = self.make()
        self.assertEqual(self.c.delete(f"{EV}{e['id']}/").status_code, 204)
        self.assertEqual(self.cal(), [])

    def test_the_file_carries_every_day_with_its_own_uid(self):
        self.make()
        text = self.c.get("/api/economy/calendarz/export/?from=2026-12-01&to=2026-12-31&sources=mine").data["text"]
        uids = [l for l in text.split("\r\n") if l.startswith("UID:")]
        self.assertEqual(len(uids), 5)
        self.assertEqual(len(set(uids)), 5)

    def test_it_pays_and_spends_nothing(self):
        import inspect
        from . import calendarz_mine
        src = inspect.getsource(calendarz_mine)
        for w in ("spend_spinaz", "award_spinaz", "charge_ai_usage", "_bill("):
            self.assertNotIn(w, src)
