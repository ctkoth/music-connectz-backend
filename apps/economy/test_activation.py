from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.models import TakeScore


class ActivationTests(TestCase):
    def test_first_take_within_a_day_counts(self):
        U = get_user_model()
        owner = U.objects.create_user("owner", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        quick = U.objects.create_user("quick", password="pw-long-enough-1")
        slow = U.objects.create_user("slow", password="pw-long-enough-1")
        TakeScore.objects.create(user=quick, app_key="rapz", scores={})
        t = TakeScore.objects.create(user=slow, app_key="rapz", scores={})
        TakeScore.objects.filter(pk=t.pk).update(created_at=timezone.now() + timedelta(days=3))
        c = APIClient(); c.force_authenticate(owner)
        me = APIClient(); me.force_authenticate(quick)
        self.assertEqual(me.get("/api/auth/onboard/complete/").data["first_take"]["app_key"], "rapz")
        from unittest import mock
        with mock.patch("apps.economy.views.is_owner", return_value=True):
            r = c.get("/api/auth/funnel/summary/")
        self.assertEqual(r.status_code, 200, r.data)
        a = r.data["activation"]
        self.assertEqual(a["from"], 3); self.assertEqual(a["to"], 1)


class AfterAccountTests(TestCase):
    """The figures past "account created". Each is read off rows that already exist."""

    def setUp(self):
        from unittest import mock
        self.U = get_user_model()
        self.owner = self.U.objects.create_user("own", password="pw-long-enough-1", is_staff=True, is_superuser=True)
        self.c = APIClient(); self.c.force_authenticate(self.owner)
        p = mock.patch("apps.economy.views.is_owner", return_value=True); p.start(); self.addCleanup(p.stop)

    def made(self, name, age_days):
        u = self.U.objects.create_user(name, password="pw-long-enough-1")
        self.U.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(days=age_days))
        u.refresh_from_db()
        return u

    def after(self):
        r = self.c.get("/api/auth/funnel/summary/?days=30")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["after_account"]

    def test_time_to_value_is_the_median_and_the_waiting_are_counted_apart(self):
        from apps.economy.models import Membership
        a, b, c = self.made("a", 10), self.made("b", 10), self.made("c", 10)
        for u, mins in ((a, 10), (b, 30)):
            t = TakeScore.objects.create(user=u, app_key="rapz", scores={})
            TakeScore.objects.filter(pk=t.pk).update(created_at=u.date_joined + timedelta(minutes=mins))
        t = self.after()["time_to_value"]
        self.assertEqual(t["median_minutes"], 20.0)
        self.assertEqual(t["scored"], 2)
        # c never had one, and so does the owner: waiting is a count, not a slow average.
        self.assertEqual(t["waiting"], 2)

    def test_nobody_scored_is_none_not_zero(self):
        self.assertIsNone(self.after()["time_to_value"]["median_minutes"])

    def test_came_back_only_counts_accounts_that_have_had_the_week(self):
        from apps.economy.models import Membership
        old_back, old_gone, newbie = self.made("ob", 20), self.made("og", 20), self.made("nw", 2)
        for u in (old_back, old_gone, newbie):
            Membership.objects.get_or_create(user=u)
        Membership.objects.filter(user=old_back).update(last_seen=old_back.date_joined + timedelta(days=9))
        Membership.objects.filter(user=old_gone).update(last_seen=old_gone.date_joined + timedelta(days=1))
        Membership.objects.filter(user=newbie).update(last_seen=timezone.now())
        cb = self.after()["came_back"]
        # The owner is 0 days old and the newcomer 2: neither has had the week, so neither is in the base.
        self.assertEqual((cb["from"], cb["to"]), (2, 1))
        self.assertEqual(cb["pct"], 50.0)

    def test_an_empty_base_is_none_not_a_failing_zero(self):
        cb = self.after()["came_back"]
        self.assertEqual(cb["from"], 0)
        self.assertIsNone(cb["pct"])

    def test_invited_and_paid_are_shares_of_the_window(self):
        from apps.economy.models import Membership, Referral, TIER_PREMIUM
        referrer, joined_by_invite, paying, plain = (self.made("r", 5), self.made("ji", 5),
                                                     self.made("pay", 5), self.made("pl", 5))
        Referral.objects.create(referrer=referrer, joinee=joined_by_invite)
        Membership.objects.update_or_create(user=paying, defaults={"tier": TIER_PREMIUM})
        a = self.after()
        # owner + 4 members = 5 accounts in the window
        self.assertEqual((a["invited"]["from"], a["invited"]["to"]), (5, 1))
        self.assertEqual(a["paid"]["to"], 1)
        self.assertIn("not a viral coefficient", a["invited"]["note"])

    def test_accounts_outside_the_window_are_not_counted(self):
        self.made("ancient", 400)
        self.assertEqual(self.after()["invited"]["from"], 1)  # only the owner
