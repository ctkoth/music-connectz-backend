"""Live lessons: a time, money that is really held, and who ends up with it."""
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import models as E

from . import times
from .models import LessonBooking, LessonOffer, TeacherSkillRating, get_skill_rating
from .skills import key_of, standing
from .sweep import remind, tidy

User = get_user_model()


def person(name, cents=0, verified=True, age=None, **kw):
    u = User.objects.create_user(name, f"{name}@x.test", "hunter2hunter2", **kw)
    p = E.profile_for(u)
    p.verified_18plus = verified
    if age:
        p.birthday = f"{timezone.now().year - age}-01-01"
    p.save()
    w = E.wallet_for(u)
    w.money_cents = cents
    w.save()
    return u


def as_(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def cents(u):
    return E.Wallet.objects.get(user=u).money_cents


class Base(TestCase):
    def setUp(self):
        self.t, self.s = person("teach"), person("stu", 10000)
        self.o = LessonOffer.objects.create(teacher=self.t, skill="guitarz", title="Barre chords", price=Decimal("40.00"),
                                            pricing_mode="per_hour", minutes=60, remote_ok=True, in_person_ok=False)
        self.at = (timezone.now() + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)

    def book(self, who=None, at=None, **kw):
        return as_(who or self.s).post("/api/lessonz/bookings/", {"offer": self.o.pk, "method": "remote", "price_cents": 4000,
                                       "starts_at": (at or self.at).isoformat(), **kw}, format="json")

    def act(self, who, pk, action, **body):
        return as_(who).post(f"/api/lessonz/bookings/{pk}/{action}/", body, format="json")

    def accepted(self):
        pk = self.book().data["id"]
        self.assertEqual(self.act(self.t, pk, "accept", where="https://meet.example/x").status_code, 200)
        return LessonBooking.objects.get(pk=pk)

    def after(self, b, hours=1):
        LessonBooking.objects.filter(pk=b.pk).update(starts_at=timezone.now() - timedelta(hours=1 + hours))


class MoneyTests(Base):
    def test_the_money_leaves_when_it_is_asked_for_and_nobody_has_it_yet(self):
        r = self.book()
        self.assertEqual((r.status_code, r.data["money"], r.data["held_cents"]), (201, "held", 4000))
        self.assertEqual((cents(self.s), cents(self.t)), (6000, 0))

    def test_short_of_it_nothing_is_taken_or_booked(self):
        E.Wallet.objects.filter(user=self.s).update(money_cents=3999)
        r = self.book()
        self.assertEqual((r.status_code, r.data["short_cents"], cents(self.s), LessonBooking.objects.count()), (402, 1, 3999, 0))

    def test_the_price_is_the_listings_whatever_the_request_says(self):
        self.o.minutes = 120
        self.o.save()
        r = self.book(price_cents=8000, pricing_mode="per_lesson", hours="0.01")
        self.assertEqual((r.status_code, r.data["held_cents"], r.data["agreed_total"]), (201, 8000, "80.00"))

    def test_a_price_that_moved_is_refused(self):
        r = self.book(price_cents=2500)
        self.assertEqual((r.status_code, r.data["price_cents"], cents(self.s)), (409, 4000, 10000))

    def test_no_and_no_answer_give_all_of_it_back(self):
        self.act(self.t, self.book().data["id"], "decline")
        self.assertEqual(cents(self.s), 10000)
        self.book()
        LessonBooking.objects.filter(money="held").update(created_at=timezone.now() - timedelta(hours=73))
        self.assertEqual(tidy(LessonBooking.objects.all()), (1, 0))
        self.assertEqual((cents(self.s), cents(self.t)), (10000, 0))

    def test_it_went_well_pays_the_teacher_once(self):
        b = self.accepted()
        self.assertEqual(self.act(self.s, b.pk, "paid").status_code, 400)          # it hasn't happened
        self.after(b)
        self.assertEqual(self.act(self.s, b.pk, "paid").data["money"], "paid")
        b.refresh_from_db()
        self.assertEqual(cents(self.t), 4000 - b.fee_cents)
        self.assertGreater(b.fee_cents, 0)
        self.assertEqual(self.act(self.s, b.pk, "paid").status_code, 400)
        self.assertEqual(tidy(LessonBooking.objects.all(), timezone.now() + timedelta(days=9)), (0, 0))
        self.assertEqual(cents(self.t), 4000 - b.fee_cents)

    def test_said_nothing_and_it_is_paid_two_days_after(self):
        b = self.accepted()
        self.after(b, 47)
        self.assertEqual(tidy(LessonBooking.objects.all()), (0, 0))
        self.after(b, 49)
        self.assertEqual(tidy(LessonBooking.objects.all()), (0, 1))

    def test_the_student_cancelling_early_and_late(self):
        b = self.accepted()
        self.assertFalse(as_(self.s).get("/api/lessonz/bookings/").data["as_student"][0]["cancel_pays_teacher"])
        self.act(self.s, b.pk, "cancel")
        self.assertEqual((cents(self.s), cents(self.t)), (10000, 0))
        b = self.accepted()
        LessonBooking.objects.filter(pk=b.pk).update(starts_at=timezone.now() + timedelta(hours=5))
        self.assertTrue(as_(self.s).get("/api/lessonz/bookings/").data["as_student"][0]["cancel_pays_teacher"])
        self.assertEqual(self.act(self.s, b.pk, "cancel").data["status"], "cancelled")
        b.refresh_from_db()
        self.assertEqual((cents(self.s), cents(self.t)), (6000, 4000 - b.fee_cents))

    def test_the_teacher_cancelling_late_still_gives_it_all_back(self):
        b = self.accepted()
        LessonBooking.objects.filter(pk=b.pk).update(starts_at=timezone.now() + timedelta(hours=1))
        self.act(self.t, b.pk, "cancel")
        self.assertEqual((cents(self.s), cents(self.t)), (10000, 0))

    def test_a_problem_stops_the_clock_and_the_owner_decides(self):
        boss = person("boss", is_superuser=True)
        b = self.accepted()
        self.after(b)
        self.assertEqual(self.act(self.s, b.pk, "problem", problem="no").status_code, 400)
        self.assertEqual(self.act(self.s, b.pk, "problem", problem="They never showed up.").status_code, 200)
        self.assertEqual(tidy(LessonBooking.objects.all(), timezone.now() + timedelta(days=30)), (0, 0))
        self.assertEqual(as_(self.s).get("/api/lessonz/problems/").status_code, 403)
        self.assertEqual(len(as_(boss).get("/api/lessonz/problems/").data["problems"]), 1)
        self.assertEqual(self.act(boss, b.pk, "refund").data["money"], "refunded")
        self.assertEqual((cents(self.s), cents(self.t)), (10000, 0))

    def test_the_owner_touches_nothing_without_a_problem(self):
        b = self.accepted()
        self.after(b)
        self.assertEqual(self.act(person("boss", is_superuser=True), b.pk, "paid").status_code, 403)

    def test_every_cent_is_in_the_ledger(self):
        b = self.accepted()
        self.after(b)
        self.act(self.s, b.pk, "paid")
        for u, start in ((self.s, 10000), (self.t, 0)):
            self.assertEqual(start + sum(E.Transaction.objects.filter(user=u).values_list("amount_cents", flat=True)), cents(u))

    def test_a_teacher_closing_their_account_gives_it_back(self):
        self.accepted()
        self.t.delete()
        self.assertEqual(cents(self.s), 10000)
        self.assertTrue(E.Notification.objects.filter(user=self.s, text__contains="closed their account").exists())

    def test_a_student_closing_theirs_after_the_lesson_pays_the_teacher(self):
        b = self.accepted()
        self.after(b)
        fee = b.fee_cents
        self.s.delete()
        self.assertEqual(cents(self.t), 4000 - fee)

    def test_a_student_leaving_before_a_far_off_lesson_pays_nobody(self):
        self.accepted()
        self.s.delete()
        self.assertEqual(cents(self.t), 0)


class TimeTests(Base):
    def test_a_time_is_needed_and_not_a_past_one(self):
        self.assertEqual(as_(self.s).post("/api/lessonz/bookings/", {"offer": self.o.pk, "method": "remote"}, format="json").status_code, 400)
        self.assertEqual(self.book(at=timezone.now()).status_code, 409)
        self.assertEqual(self.book(at=timezone.now() + timedelta(days=91)).status_code, 409)
        self.assertEqual(cents(self.s), 10000)

    def test_two_people_cannot_have_one_hour(self):
        self.book()
        other = person("other", 10000)
        self.assertEqual(self.book(other).status_code, 409)
        self.assertEqual(self.book(other, self.at + timedelta(minutes=59)).status_code, 409)
        self.assertEqual(self.book(other, self.at + timedelta(minutes=60)).status_code, 201)

    def test_the_open_times_are_the_hours_less_what_is_taken(self):
        tz = ZoneInfo("America/New_York")
        day = (timezone.now().astimezone(tz) + timedelta(days=3)).date()
        r = as_(self.t).patch(f"/api/lessonz/offers/{self.o.pk}/", {"tz": "America/New_York", "minutes": 60,
                              "weekly": [{"d": day.weekday(), "from": "16:00", "to": "18:00"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        def on_day():
            got = as_(self.s).get(f"/api/lessonz/offers/{self.o.pk}/").data["times"]
            local = [datetime.fromisoformat(t).astimezone(tz) for t in got]
            return [f"{t:%H:%M}" for t in local if t.date() == day]
        self.assertEqual(on_day(), ["16:00", "16:30", "17:00"])
        at = datetime(day.year, day.month, day.day, 16, 0, tzinfo=tz)
        self.assertEqual(self.book(at=at.replace(hour=12)).status_code, 409)       # they don't teach then
        self.assertEqual(self.book(at=at).status_code, 201)
        self.assertEqual(on_day(), ["17:00"])

    def test_four_oclock_stays_four_oclock_when_the_clocks_change(self):
        self.o.tz, self.o.weekly = "America/New_York", [{"d": 6, "from": "16:00", "to": "17:00"}]
        got = times.open_times(self.o, now=datetime(2027, 3, 6, tzinfo=utc.utc))          # clocks go forward on Mar 14 2027
        self.assertEqual([t.hour for t in got[:3]], [21, 20, 20])

    def test_hours_that_make_no_sense(self):
        for bad in ([{"d": 7, "from": "1:00", "to": "2:00"}], [{"d": 1, "from": "18:00", "to": "16:00"}], ["x"], [{"d": True, "from": "1:00", "to": "2:00"}]):
            r = as_(self.t).patch(f"/api/lessonz/offers/{self.o.pk}/", {"weekly": bad, "tz": "UTC"}, format="json")
            self.assertEqual(r.status_code, 400, bad)

    def test_moving_it_asks_the_teacher_again_and_keeps_the_money_held(self):
        b = self.accepted()
        r = self.act(self.s, b.pk, "move", starts_at=(self.at + timedelta(days=1)).isoformat())
        self.assertEqual((r.data["status"], r.data["money"], r.data["where"]), ("requested", "held", ""))
        self.assertEqual(cents(self.s), 6000)

    def test_reminders_once_a_stage(self):
        b = self.accepted()
        E.Notification.objects.all().delete()
        self.assertEqual(remind(self.at - timedelta(hours=30)), 0)
        self.assertEqual(remind(self.at - timedelta(hours=20)), 2)
        self.assertEqual(remind(self.at - timedelta(hours=19)), 0)
        self.assertEqual(remind(self.at - timedelta(hours=1)), 2)
        self.assertEqual(remind(self.at - timedelta(minutes=10)), 0)
        self.assertEqual(remind(self.at + timedelta(minutes=1)), 0)
        self.assertTrue(E.Notification.objects.filter(item_id=f"lesson:{b.pk}", kind="lesson").exists())


class WhoTests(Base):
    def test_anyone_looks_but_a_known_minor_and_only_a_checked_adult_books(self):
        new, kid = person("new", 9000, verified=False), person("kid", 9000, verified=False, age=15)
        self.assertEqual(len(as_(new).get("/api/lessonz/offers/").data), 1)
        self.assertEqual(self.book(new).status_code, 403)
        self.assertEqual(as_(kid).get("/api/lessonz/offers/").status_code, 403)
        self.assertEqual(as_(kid).get(f"/api/lessonz/offers/{self.o.pk}/").status_code, 403)

    def test_a_block_hides_the_listing(self):
        with mock.patch("apps.economy.models.blocked_user_ids", return_value={self.t.pk}):
            self.assertEqual(as_(self.s).get("/api/lessonz/offers/").data, [])
            self.assertEqual(self.book().status_code, 404)

    def test_a_place_is_only_ever_kept_roughly(self):
        TeacherSkillRating.objects.create(user=self.t, skill="singz", rating=8)
        r = as_(self.t).post("/api/lessonz/offers/", {"skill": "vocals", "title": "Voice", "price": "20", "latitude": 53.80123, "longitude": -1.55987},
                             format="json")
        self.assertEqual((r.status_code, r.data["skill"], r.data["latitude"], r.data["longitude"]), (201, "singz", 53.8, -1.56))
        as_(self.t).patch(f"/api/lessonz/offers/{r.data['id']}/", {"latitude": 53.81999}, format="json")
        self.assertEqual(LessonOffer.objects.get(pk=r.data["id"]).latitude, 53.82)

    def test_where_it_is_is_for_the_two_of_them_after_a_yes(self):
        pk = self.book().data["id"]
        self.act(self.t, pk, "accept", where="12 Hill St")
        self.assertEqual(as_(self.s).get("/api/lessonz/bookings/").data["as_student"][0]["where"], "12 Hill St")
        self.assertEqual(self.act(person("nosy"), pk, "where", where="x").status_code, 403)

    def test_the_list_costs_the_same_however_long_it_is(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        def n():
            with CaptureQueriesContext(connection, ) as q:
                as_(self.s).get("/api/lessonz/offers/")
            return len(q)
        n()
        one = n()
        for i in range(6):
            LessonOffer.objects.create(teacher=person(f"t{i}"), skill="rapz", title="x", price=5)
        self.assertEqual(n(), one)

    def test_a_lesson_over_callz_is_not_paid_for_twice(self):
        from .models import lesson_now
        b = self.accepted()
        self.assertFalse(lesson_now(self.s, self.t))
        LessonBooking.objects.filter(pk=b.pk).update(starts_at=timezone.now(), method="callz")
        self.assertTrue(lesson_now(self.s, self.t) and lesson_now(self.t, self.s))
        with mock.patch("apps.economy.callz.rate_per_min_cents", return_value=500):
            self.assertEqual(as_(self.s).get("/api/economy/callz/rate/teach/").data["rate_cents_per_min"], 0)

    def test_it_is_on_both_calendars(self):
        self.accepted()
        day = self.at.date().isoformat()
        for u in (self.s, self.t):
            ev = as_(u).get(f"/api/economy/calendarz/?from={day}&to={day}&sources=lesson").data["events"]
            self.assertEqual([e["title"] for e in ev], ["Barre chords"])


class ReviewTests(Base):
    def test_only_after_a_lesson_that_was_paid_for(self):
        ref = f"offer:{self.o.pk}"
        def post(u, **kw):
            return as_(u).post("/api/lessonz/reviews/", {"ref": ref, "score": 9, "text": "Clear and patient.", **kw}, format="json")
        b = self.accepted()
        self.assertEqual(post(self.s).status_code, 403)
        self.after(b)
        self.act(self.s, b.pk, "paid")
        self.assertEqual(post(self.t).status_code, 403)
        for bad in (0, 11, "9", True):
            self.assertEqual(post(self.s, score=bad).status_code, 400)
        self.assertEqual(post(self.s).status_code, 201)
        self.assertEqual(post(self.s, score=7).data["summary"], {"score": 7.0, "n": 1})
        self.assertEqual(as_(self.s).get("/api/lessonz/offers/").data[0]["reviews"], {"score": 7.0, "n": 1})


class TeachingRatingTests(TestCase):
    def test_one_skill_however_it_is_written(self):
        for raw, key in (("guitar", "guitarz"), ("Acoustic Guitar", "guitarz"), ("bass_guitar", "bassz"), ("piano", "keyz"), ("vocals", "singz"),
                         ("Beatmatching", "dj"), ("saxophone", "saxz"), ("knitting", "knitting"), ("", "")):
            self.assertEqual(key_of(raw), key, raw)

    def test_turning_up_does_not_make_a_teacher(self):
        from apps.skillz.models import TrainingProfile
        u = person("xp")
        TrainingProfile.objects.create(user=u, app_key="guitarz", xp=9000)
        self.assertEqual(get_skill_rating(u, "guitar"), 0)
        self.assertIn("3 more takes", standing(u, "guitar")["next"])

    def test_the_coach_or_other_members_do(self):
        u = person("good")
        for x in (9, 8, 4):
            E.TakeScore.objects.create(user=u, app_key="guitarz", overall=x)
        self.assertEqual(get_skill_rating(u, "guitar"), 8)
        for i, x in enumerate((9, 9, 10)):
            E.SkillRating.objects.create(subject=u, rater=person(f"r{i}"), item_id=f"post:{i}", skill="turntablism", score=x)
        self.assertEqual(get_skill_rating(u, "dj"), 9)

    def test_the_coaches_that_watch_count_too(self):
        u = person("mover")
        for x in (7, 8, 9):
            E.TakeScore.objects.create(user=u, app_key="dancez", overall=x)
            E.TakeScore.objects.create(user=u, app_key="actz", overall=x)
            E.DesignScore.objects.create(user=u, overall=x)
        for skill in ("dance", "choreography", "acting", "graphic design"):
            self.assertEqual(get_skill_rating(u, skill), 8, skill)
        self.assertIn("3 designs", standing(u, "design")["why"])
        self.assertEqual(get_skill_rating(u, "mime"), 0)
