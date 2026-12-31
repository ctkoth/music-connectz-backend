from datetime import datetime, timedelta, timezone as tz
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.economy import breathz as B, breathz_mine as M
from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import BreathReminder, BreathTest, Notification
from apps.skillz.models import TrainingEvent

URL = "/api/economy/breathz/"
OWN = {"name": "Slow", "in": 4, "hold": 2, "out": 8, "rest": 0, "rounds": 6}


class MineTests(TestCase):
    def setUp(self):
        self.u, self.o = (get_user_model().objects.create_user(n, f"{n}@e.com", "pw-Long-enough-1") for n in ("breather", "other"))
        self.c, self.x = APIClient(), APIClient()
        self.c.force_authenticate(self.u), self.x.force_authenticate(self.o)

    def send(self, path, body, c=None, how="post"):
        return getattr(c or self.c, how)(URL + path, body, format="json")

    def test_an_own_pattern_is_paced_counted_and_paid_like_the_others(self):
        d = self.send("patterns/", OWN)
        self.assertEqual(d.status_code, 201)
        p = d.json()["own"][0]
        self.assertEqual([(s["phase"], s["beats"]) for s in p["steps"]], [("in", 4), ("hold", 2), ("out", 8)])
        self.assertEqual(p["what"], "In for 4, hold 2, out for 8.")
        self.assertFalse(self.send("", {"pattern": p["key"], "seconds": 40}).json()["counted"])
        done = self.send("", {"pattern": p["key"], "seconds": 84}).json()
        self.assertEqual((done["counted"], done["xp_awarded"]), (True, M.OWN_XP))
        self.assertLessEqual(M.OWN_XP, min(q["xp"] for q in B.PATTERNS))
        self.assertEqual(self.send("", {"pattern": p["key"], "seconds": 84}, self.x).status_code, 400)
        self.assertEqual(self.c.get(URL).json()["days"][0]["n"], 1)

    def test_a_pattern_that_makes_no_sense_is_refused_with_the_reason(self):
        for bad in ({"name": " "}, {"in": 0}, {"out": 99}, {"rounds": 1}, {"in": "4"}, {"hold": True}, {"out": 40, "in": 20, "rounds": 40}):
            self.assertEqual(self.send("patterns/", {**OWN, **bad}).status_code, 400, bad)
        self.assertIn("lasts 14 seconds", self.send("patterns/", {**OWN, "rounds": 1}).json()["detail"])

    def test_the_plan_stops_a_new_one_and_takes_none_away(self):
        cap = TIER_LIMITS["free"]["breath_patterns"]
        for _ in range(cap):
            self.assertEqual(self.send("patterns/", OWN).status_code, 201)
        r = self.send("patterns/", OWN)
        self.assertEqual(r.status_code, 402)
        self.assertIn("Every one you have stays", r.json()["detail"])
        d = self.c.get(URL).json()
        self.assertEqual((len(d["own"]), d["own_limit"]), (cap, cap))
        self.assertEqual(self.send(f"patterns/{d['own'][0]['id']}/", None, self.x, "delete").status_code, 404)
        self.assertEqual(len(self.send(f"patterns/{d['own'][0]['id']}/", None, how="delete").json()["own"]), cap - 1)

    def test_a_measured_breath_is_kept_privately_and_pays_nothing(self):
        d = self.send("tests/", {"kind": "note", "seconds": 12.34, "wobble": 1.2}).json()
        self.assertEqual([(t["seconds"], t["wobble"]) for t in d["tests"]["note"]], [(12.3, 1.2)])
        self.assertEqual((d["xp"], TrainingEvent.objects.count()), (0, 0))
        self.assertEqual(self.x.get(URL).json()["tests"], {"note": [], "hiss": []})
        for bad in ({"kind": "hold"}, {"seconds": 0}, {"seconds": 999}, {"seconds": "nan"}, {"wobble": None}, {"seconds": "x"}):
            self.assertEqual(self.send("tests/", {"kind": "note", "seconds": 5, "wobble": 1, **bad}).status_code, 400, bad)
        pk = d["tests"]["note"][0]["id"]
        self.assertEqual(self.send(f"tests/{pk}/", None, self.x, "delete").status_code, 404)
        self.assertEqual(self.send(f"tests/{pk}/", None, how="delete").json()["tests"]["note"], [])

    def test_nothing_else_reads_a_breath_test(self):
        here = Path(M.__file__).parent
        said = [f.name for f in here.glob("*.py") if "BreathTest" in f.read_text() and f.name not in ("models.py", "breathz_mine.py", "urls.py") and not f.name.startswith("test_")]
        self.assertEqual(said, [])

    def test_the_nudge_goes_once_at_its_hour_and_not_on_a_day_already_breathed(self):
        self.send("reminder/", {"on": True, "hour": 18}, how="put")
        at = lambda h, d=0: datetime(2027, 1, 5, h, 5, tzinfo=tz.utc) + timedelta(days=d)      # US Eastern is five hours behind
        self.assertEqual([M.sweep(at(22)), M.sweep(at(23)), M.sweep(at(23))], [0, 1, 0])
        self.assertEqual(Notification.objects.filter(user=self.u, item_id="breathz:go").count(), 1)
        self.assertEqual(M.sweep(at(23, 1)), 1)
        self.send("", {"pattern": "box", "seconds": 96})
        TrainingEvent.objects.update(created_at=at(15, 2))
        self.assertEqual(M.sweep(at(23, 2)), 0)
        for bad in ({"hour": 24}, {"hour": "9"}, {"on": 1}):
            self.assertEqual(self.send("reminder/", bad, how="put").status_code, 400)
        self.send("reminder/", {"on": False}, how="put")
        self.assertEqual(M.sweep(at(23, 5)), 0)
        self.assertTrue(BreathReminder.objects.get(user=self.u))

    def test_the_screen_costs_the_same_however_much_is_kept(self):
        self.c.get(URL)                 # the first visit makes the member's own rows
        with CaptureQueriesContext(connection) as few:
            self.c.get(URL)
        cost = len(few)                 # now: later requests clear the log
        self.assertGreater(cost, 3)
        for i in range(5):
            BreathTest.objects.create(user=self.u, kind="note", seconds=i + 1, wobble=1)
            self.send("patterns/", OWN)
        with self.assertNumQueries(cost):
            self.c.get(URL)
