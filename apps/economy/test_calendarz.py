from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import calendarz
from apps.economy.models import (BodieZRoutine, CollabDeal, CollabParticipant, Follow, Group, GroupMember, LilithTask,
                                 Profile)

User = get_user_model()
URL = "/api/economy/calendarz/"


def member(name):
    u = User.objects.create_user(name, f"{name}@x.test", "pw-Long-enough-1")
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def ask(c, **kw):
    kw.setdefault("from", date.today().isoformat())
    kw.setdefault("to", (date.today() + timedelta(days=60)).isoformat())
    return c.get(URL, kw).json()


class CalendarZTests(TestCase):
    def test_my_task_with_a_due_date_appears_and_a_done_or_someone_elses_does_not(self):
        a, ca = member("ann")
        b, _ = member("bob")
        soon = timezone.now() + timedelta(days=3)
        LilithTask.objects.create(user=a, title="Master the EP", due=soon)
        LilithTask.objects.create(user=a, title="Already done", due=soon, done_at=timezone.now())
        LilithTask.objects.create(user=b, title="Bob's secret", due=soon)
        titles = [e["title"] for e in ask(ca)["events"]]
        self.assertEqual(titles, ["Master the EP"])

    def test_a_birthday_follows_its_owners_visibility_and_never_serves_the_year(self):
        a, ca = member("ann")
        b, _ = member("bob")
        Follow.objects.create(follower=a, following=b)
        soon = date.today() + timedelta(days=5)
        p, _ = Profile.objects.get_or_create(user=b)
        p.birthday = date(1990, soon.month, soon.day).isoformat()
        p.save()
        self.assertEqual([e for e in ask(ca)["events"] if e["source"] == "birthday"], [])   # private by default
        p.visibility = {"birthday": ["member"]}
        p.save()
        ev = [e for e in ask(ca)["events"] if e["source"] == "birthday"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["start"], soon.isoformat())
        self.assertNotIn("1990", str(ev[0]))

    def test_member_and_group_filters_keep_only_events_with_those_people(self):
        a, ca = member("ann")
        b, _ = member("bob")
        c_, _ = member("cat")
        for other, title in ((b, "With Bob"), (c_, "With Cat")):
            d = CollabDeal.objects.create(initiator=a, title=title, status="active")
            CollabParticipant.objects.create(deal=d, user=a)
            CollabParticipant.objects.create(deal=d, user=other)
        d_ = [e for e in ask(ca, sources="collab")["events"]]
        self.assertEqual(len(d_), 2)
        self.assertEqual({e["title"] for e in ask(ca, sources="collab", member="@bob")["events"]}, {"With Bob — started"})
        g = Group.objects.create(owner=a, kind="custom", title="Cat's crew")
        GroupMember.objects.create(group=g, member=c_)
        self.assertEqual({e["title"] for e in ask(ca, sources="collab", group=f"g{g.id}")["events"]}, {"With Cat — started"})

    def test_search_needs_every_word_and_matches_the_kind(self):
        a, ca = member("ann")
        BodieZRoutine.objects.create(user=a, title="Push day", scheduled_for=date.today() + timedelta(days=2))
        LilithTask.objects.create(user=a, title="Push the single", due=timezone.now() + timedelta(days=2))
        self.assertEqual(len(ask(ca, q="push")["events"]), 2)
        self.assertEqual([e["source"] for e in ask(ca, q="push training")["events"]], ["bodiez"])
        self.assertEqual(ask(ca, q="push nothing")["events"], [])

    def test_a_window_is_capped_and_a_filter_by_kind_narrows(self):
        a, ca = member("ann")
        r = ca.get(URL, {"from": "2026-01-01", "to": "2030-01-01"}).json()
        self.assertLessEqual((date.fromisoformat(r["to"]) - date.fromisoformat(r["from"])).days, calendarz.MAX_DAYS)
        LilithTask.objects.create(user=a, title="T", due=timezone.now() + timedelta(days=1))
        self.assertEqual(ask(ca, sources="bodiez")["events"], [])
