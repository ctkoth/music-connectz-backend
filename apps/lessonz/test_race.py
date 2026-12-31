"""Two people, one hour. Only a real database can lose this race, so it runs on Postgres and is skipped on SQLite."""
import threading
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from .models import LessonBooking, LessonOffer, LessonPart, LessonPost, LessonPostPurchase
from .test_live import as_, cents, person


def together(*jobs):
    out, gate = [], threading.Barrier(len(jobs))

    def run(job):
        try:
            gate.wait()
            out.append(job().status_code)
        finally:
            connections.close_all()
    ts = [threading.Thread(target=run, args=(j,)) for j in jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return sorted(out)


@skipUnless(connection.vendor == "postgresql", "needs row locks")
class RaceTests(TransactionTestCase):
    def test_one_hour_goes_to_one_student(self):
        t, a, b = person("teach"), person("a", 9000), person("b", 9000)
        o = LessonOffer.objects.create(teacher=t, skill="guitarz", title="x", price=Decimal("40"), in_person_ok=False)
        body = {"offer": o.pk, "method": "remote", "starts_at": (timezone.now() + timedelta(days=2)).isoformat()}
        self.assertEqual(together(*[lambda u=u: as_(u).post("/api/lessonz/bookings/", body, format="json") for u in (a, b)]), [201, 409])
        self.assertEqual(cents(a) + cents(b), 14000)

    def test_pressed_twice_pays_once(self):
        t, s = person("teach"), person("s", 5000)
        p = LessonPost.objects.create(teacher=t, skill="guitarz", title="x", price=Decimal("12"))
        LessonPart.objects.create(post=p, user=t, kind="video", mime="video/mp4", file="x.mp4")
        go = lambda: as_(s).post(f"/api/lessonz/posts/{p.pk}/unlock/", {"price_cents": 1200}, format="json")  # noqa: E731
        self.assertEqual(together(go, go), [200, 201])
        self.assertEqual((cents(s), LessonPostPurchase.objects.count()), (3800, 1))

    def test_two_decisions_at_once_move_the_money_once(self):
        t, s, boss = person("teach"), person("s", 9000), person("boss", is_superuser=True)
        o = LessonOffer.objects.create(teacher=t, skill="guitarz", title="x", price=Decimal("40"))
        b = LessonBooking.objects.create(offer=o, student=s, pricing_mode="per_hour", status="accepted", money="held", held_cents=4000,
                                         problem="Nobody came.", starts_at=timezone.now() - timedelta(hours=3))
        got = together(*[lambda w=w, a=a: as_(w).post(f"/api/lessonz/bookings/{b.pk}/{a}/", {}, format="json")
                         for w, a in ((t, "refund"), (boss, "paid"))])
        self.assertEqual(got[0], 200)
        self.assertEqual(cents(s) - 9000 + cents(t), 4000)
