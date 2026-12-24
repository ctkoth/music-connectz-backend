"""CalendarZ event reminders: they only tell, once per occurrence, in the member's own time, never after it began, on the rung."""
from datetime import date, datetime, time, timedelta, timezone as dt_tz

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import calendarz_remind as R
from . import push
from .calendarz_mine import to_ics
from .models import CalendarEvent, LilithPayout, Membership, Notification, Transaction, UserPreferences, wallet_for

U = get_user_model()
EV = "/api/economy/calendarz/events/"


def member(name, tier=None, tz="America/New_York"):
    u = U.objects.create_user(name, f"{name}@mcz.test", "pw12345!")
    if tier:
        m, _ = Membership.objects.get_or_create(user=u)
        m.tier = tier
        m.save()
    p, _ = UserPreferences.objects.get_or_create(user=u)
    p.push_tz = tz
    p.save()
    return u


def api(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=dt_tz.utc)


def ev(u, day=date(2026, 12, 20), start=time(19, 0), remind="hour", **kw):
    return CalendarEvent.objects.create(user=u, title="Piano lesson", day=day, start_time=start, remind=remind, **kw)


# 2026-12-20 19:00 New York is 2026-12-21 00:00 UTC (EST is UTC-5).
def ny(h, mi=0, d=20):
    return utc(2026, 12, d, h, mi) + timedelta(hours=5)


class RulesTests(TestCase):
    def test_clean_remind(self):
        self.assertEqual(R.clean_remind("Hour"), "hour")
        self.assertEqual(R.clean_remind(None), "")
        self.assertEqual(R.clean_remind("never"), "")
        with self.assertRaises(ValueError):
            R.clean_remind("10min")

    def test_an_hour_before_needs_a_start_time(self):
        self.assertEqual(R.combo_problem("hour", None), R.NEEDS_START)
        self.assertEqual(R.combo_problem("hours3", None), R.NEEDS_START)
        self.assertIsNone(R.combo_problem("day", None))
        self.assertIsNone(R.combo_problem("morning", None))

    def test_the_morning_of_cannot_come_after_the_event_began(self):
        self.assertEqual(R.combo_problem("morning", time(8, 0)), R.TOO_EARLY)
        self.assertEqual(R.combo_problem("morning", time(9, 0)), R.TOO_EARLY)
        self.assertIsNone(R.combo_problem("morning", time(9, 1)))

    def test_the_notification_kind_fits_its_column(self):
        self.assertLessEqual(len("event_reminder"), Notification._meta.get_field("kind").max_length)
        self.assertLessEqual(max(len(k) for k, _ in R.REMINDS), CalendarEvent._meta.get_field("remind").max_length)


class FiringTests(TestCase):
    def setUp(self):
        self.u = member("a")

    def test_an_hour_before_goes_in_the_members_time_and_only_before_it_begins(self):
        e = ev(self.u)                                   # 19:00 New York
        self.assertEqual(R.sweep(ny(17, 59)), 0)
        self.assertEqual(R.sweep(ny(18, 5)), 1)
        n = Notification.objects.get(user=self.u, kind="event_reminder")
        self.assertEqual(n.item_id, f"calendarz:{e.pk}:2026-12-20")
        self.assertEqual(n.text, "Piano lesson starts today at 7:00 PM.")

    def test_never_once_the_event_has_begun(self):
        ev(self.u)
        self.assertEqual(R.sweep(ny(19, 0)), 0)
        self.assertEqual(R.sweep(ny(20, 30)), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_once_per_occurrence_even_if_the_cron_runs_twice(self):
        ev(self.u)
        self.assertEqual(R.sweep(ny(18, 5)), 1)
        self.assertEqual(R.sweep(ny(18, 6)), 0)
        self.assertEqual(R.sweep(ny(18, 40)), 0)
        self.assertEqual(Notification.objects.filter(kind="event_reminder").count(), 1)

    def test_a_missed_hour_is_caught_up_inside_the_window(self):
        ev(self.u)
        self.assertEqual(R.sweep(ny(18, 55)), 1)

    def test_three_hours_and_a_day(self):
        a = ev(self.u, remind="hours3")
        self.assertEqual(R.sweep(ny(15, 59)), 0)
        self.assertEqual(R.sweep(ny(16, 1)), 1)
        a.delete()
        Notification.objects.all().delete()
        ev(self.u, remind="day")
        self.assertEqual(R.sweep(ny(18, 59, d=19)), 0)
        self.assertEqual(R.sweep(ny(19, 5, d=19)), 1)
        self.assertIn("tomorrow at 7:00 PM", Notification.objects.get().text)

    def test_the_morning_of_goes_at_nine_and_stops_when_it_begins(self):
        ev(self.u, start=time(14, 0), remind="morning")
        self.assertEqual(R.sweep(ny(8, 59)), 0)
        self.assertEqual(R.sweep(ny(9, 1)), 1)

    def test_an_all_day_event_reminds_in_the_morning_or_the_day_before_and_ends_with_the_day(self):
        ev(self.u, start=None, remind="morning")
        self.assertEqual(R.sweep(ny(8, 30)), 0)
        self.assertEqual(R.sweep(ny(10, 0)), 1)
        self.assertEqual(Notification.objects.get().text, "Piano lesson is today.")
        Notification.objects.all().delete()
        CalendarEvent.objects.all().delete()
        ev(self.u, start=None, remind="day")
        self.assertEqual(R.sweep(ny(8, 59, d=19)), 0)
        self.assertEqual(R.sweep(ny(9, 5, d=19)), 1)
        self.assertEqual(Notification.objects.get().text, "Piano lesson is tomorrow.")

    def test_a_reminder_follows_the_members_own_clock(self):
        la = member("la", tz="America/Los_Angeles")
        ev(la)                                           # 19:00 Los Angeles = 03:00 UTC next day
        self.assertEqual(R.sweep(utc(2026, 12, 21, 1, 30)), 0)    # 17:30 there
        self.assertEqual(R.sweep(utc(2026, 12, 21, 2, 5)), 1)     # 18:05 there

    def test_a_weekly_event_is_told_for_each_day_it_falls_on(self):
        ev(self.u, repeat="weekly")
        self.assertEqual(R.sweep(ny(18, 5)), 1)
        self.assertEqual(R.sweep(ny(18, 5, d=27)), 1)
        self.assertEqual(R.sweep(ny(18, 5, d=23)), 0)    # not a Sunday
        self.assertEqual(Notification.objects.filter(kind="event_reminder").count(), 2)

    def test_a_skipped_day_is_not_told(self):
        ev(self.u, repeat="weekly", skips=["2026-12-20"])
        self.assertEqual(R.sweep(ny(18, 5)), 0)

    def test_a_series_that_ended_is_not_told(self):
        ev(self.u, repeat="daily", repeat_until=date(2026, 12, 19))
        self.assertEqual(R.sweep(ny(18, 5)), 0)

    def test_a_member_who_was_away_is_told_once_for_the_latest_not_for_every_day(self):
        ev(self.u, day=date(2026, 12, 1), repeat="daily")
        self.assertEqual(R.sweep(ny(18, 5)), 1)
        self.assertEqual(Notification.objects.get().item_id.endswith("2026-12-20"), True)

    def test_an_event_without_a_reminder_never_sends(self):
        ev(self.u, remind="")
        self.assertEqual(R.sweep(ny(18, 5)), 0)

    def test_it_pays_and_moves_nothing(self):
        w = wallet_for(self.u)
        before = (w.spinaz, w.energy, w.promptz)
        ev(self.u)
        R.sweep(ny(18, 5))
        w.refresh_from_db()
        self.assertEqual((w.spinaz, w.energy, w.promptz), before)
        self.assertEqual(Transaction.objects.filter(user=self.u).count(), 0)
        self.assertEqual(LilithPayout.objects.count(), 0)


class ApiTests(TestCase):
    def setUp(self):
        self.u = member("b")
        self.c = api(self.u)

    def post(self, **kw):
        body = {"title": "Gig", "day": "2026-12-30", "start_time": "19:00", **kw}
        return self.c.post(EV, body, format="json")

    def test_made_with_a_reminder_and_served(self):
        r = self.post(remind="hour")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["remind"], "hour")
        g = self.c.get(EV).data
        self.assertEqual([x["key"] for x in g["reminds"]], ["morning", "hour", "hours3", "day"])
        self.assertEqual(g["remind_limit"], 3)
        self.assertEqual(g["reminding"], 1)
        self.assertIn("within the hour", g["remind_note"])

    def test_junk_is_refused_with_the_reason(self):
        r = self.post(remind="10min")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(CalendarEvent.objects.count(), 0)

    def test_an_all_day_event_cannot_count_back_from_a_start_it_has_not_got(self):
        r = self.post(start_time="", remind="hour")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], R.NEEDS_START)

    def test_an_edit_that_would_leave_a_reminder_that_can_never_fire_is_refused(self):
        e = self.post(remind="hour").data
        r = self.c.patch(f"{EV}{e['id']}/", {"start_time": ""}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(CalendarEvent.objects.get(pk=e["id"]).start_time, time(19, 0))
        r = self.c.patch(f"{EV}{e['id']}/", {"remind": "morning", "start_time": "08:00"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], R.TOO_EARLY)
        # clearing the reminder first makes the same edit fine
        r = self.c.patch(f"{EV}{e['id']}/", {"remind": "", "start_time": ""}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_free_keeps_three_and_only_a_new_reminder_is_refused(self):
        ids = [self.post(remind="hour").data["id"] for _ in range(3)]
        r = self.post(remind="hour")
        self.assertEqual(r.status_code, 402)
        self.assertTrue(r.data["at_limit"])
        self.assertIn("Every one you have keeps firing", r.data["detail"])
        # an event with no reminder is still fine, and a fourth cannot gain one by edit
        extra = self.post().data["id"]
        self.assertEqual(self.c.patch(f"{EV}{extra}/", {"remind": "day"}, format="json").status_code, 402)
        # but the three can change their reminder, and one turned off frees a place
        self.assertEqual(self.c.patch(f"{EV}{ids[0]}/", {"remind": "hours3"}, format="json").status_code, 200)
        self.assertEqual(self.c.patch(f"{EV}{ids[1]}/", {"remind": ""}, format="json").status_code, 200)
        self.assertEqual(self.c.patch(f"{EV}{extra}/", {"remind": "day"}, format="json").status_code, 200)

    def test_over_the_number_keeps_everything_and_stays_editable(self):
        for _ in range(5):
            ev(self.u, day=date(2030, 1, 1))
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post(remind="hour").status_code, 402)
        mine = CalendarEvent.objects.filter(user=self.u).exclude(remind="").first()
        self.assertEqual(self.c.patch(f"{EV}{mine.pk}/", {"title": "Renamed"}, format="json").status_code, 200)
        self.assertEqual(CalendarEvent.objects.exclude(remind="").count(), 5)

    def test_past_one_offs_and_ended_series_do_not_use_up_a_place(self):
        ev(self.u, day=date(2020, 1, 1))
        ev(self.u, day=date(2020, 1, 1), repeat="daily", repeat_until=date(2020, 2, 1))
        self.assertEqual(R.reminding_count(self.u, date(2026, 12, 20)), 0)
        self.assertEqual(R.reminding_count(self.u, date(2019, 1, 1)), 2)

    def test_the_rung_follows_the_plan(self):
        p = member("p", tier="premium")
        pc = api(p)
        for i in range(6):
            self.assertEqual(pc.post(EV, {"title": f"e{i}", "day": "2030-01-01", "start_time": "10:00", "remind": "hour"}, format="json").status_code, 201)
        self.assertEqual(pc.post(EV, {"title": "x", "day": "2030-01-01", "start_time": "10:00", "remind": "hour"}, format="json").status_code, 402)
        self.assertEqual(pc.get(EV).data["remind_limit"], 6)

    def test_someone_elses_event_is_a_404(self):
        e = ev(member("other"))
        self.assertEqual(self.c.patch(f"{EV}{e.pk}/", {"remind": "day"}, format="json").status_code, 404)

    def test_a_change_to_when_it_fires_can_fire_again_but_a_retitle_never_does(self):
        e = ev(self.u)
        R.sweep(ny(18, 5))
        e.refresh_from_db()
        self.assertEqual(e.reminded_for, date(2026, 12, 20))
        self.c.patch(f"{EV}{e.pk}/", {"title": "Renamed"}, format="json")
        e.refresh_from_db()
        self.assertEqual(e.reminded_for, date(2026, 12, 20))
        self.c.patch(f"{EV}{e.pk}/", {"remind": "hours3"}, format="json")
        e.refresh_from_db()
        self.assertIsNone(e.reminded_for)

    def test_the_calendar_row_carries_the_reminder(self):
        self.post(remind="day")
        rows = self.c.get("/api/economy/calendarz/?from=2026-12-01&to=2027-01-31&sources=mine").data["events"]
        mine = [x for x in rows if x.get("mine")]
        self.assertEqual(mine[0]["remind"], "day")
        self.assertEqual(mine[0]["alarm_seconds"], -86400)


class IcsAndPushTests(TestCase):
    def test_the_file_carries_the_alarm_relative_to_the_start(self):
        u = member("i")
        for remind, start, want in [("hour", time(19, 0), "-PT1H"), ("hours3", time(19, 0), "-PT3H"),
                                    ("day", time(19, 0), "-P1D"), ("morning", None, "PT9H"), ("day", None, "-PT15H")]:
            e = ev(u, start=start, remind=remind)
            self.assertEqual(R.alarm_seconds(e, e.day) is not None, True)
            row = {"id": "mine:1", "title": "t", "all_day": start is None, "alarm_seconds": R.alarm_seconds(e, e.day),
                   "start": "2026-12-20" if start is None else "2026-12-20T19:00:00+00:00"}
            self.assertIn(f"TRIGGER;RELATED=START:{want}", to_ics([row]), (remind, start))

    def test_no_reminder_no_alarm(self):
        row = {"id": "mine:1", "title": "t", "all_day": True, "start": "2026-12-20"}
        self.assertNotIn("VALARM", to_ics([row]))

    def test_push_knows_the_kind_and_gives_it_its_own_daily_allowance(self):
        self.assertIn("event_reminder", push.KINDS)
        u = member("pp")
        # 1pm in New York, outside the default 22:00-08:00 quiet hours: the test must not depend on the clock
        afternoon = datetime(2026, 12, 24, 18, 0, tzinfo=dt_tz.utc)
        for _ in range(push.EVENT_DAILY_CAP):
            push.PushLog.objects.create(user=u, kind="event_reminder")
        self.assertEqual(push.should_send(u, "event_reminder", now=afternoon), "daily cap")
        # and a full day of event reminders never uses up the general allowance
        self.assertIsNone(push.should_send(u, "message", now=afternoon))

    def test_the_hourly_command_runs_and_is_on_the_cron(self):
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("send_calendar_reminders", stdout=out)
        self.assertIn("Calendar reminders sent: 0", out.getvalue())
        from pathlib import Path
        self.assertIn("send_calendar_reminders", (Path(__file__).resolve().parents[2] / "render.yaml").read_text())


class SpendsNothingTests(TestCase):
    def test_the_module_names_no_spend_primitive(self):
        import inspect
        src = inspect.getsource(R)
        for bad in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bump_wallet"):
            self.assertNotIn(bad, src)
