from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import opusincluded
from .catalog import limits_for
from .models import DawProUse, Membership, TakeScore, membership_for

U = get_user_model()
URL = "/api/economy/planmonth/"


def member(tier="premium"):
    u = U.objects.create_user(f"pm_{U.objects.count()}", password="pw12345!x")
    membership_for(u); Membership.objects.filter(user=u).update(tier=tier)
    c = APIClient(); c.force_authenticate(u)
    return c, u


def take(u, app="singz", days_ago=0):
    t = TakeScore.objects.create(user=u, app_key=app, scores={"pitch": 7}, overall=7)
    TakeScore.objects.filter(pk=t.pk).update(created_at=timezone.now() - timedelta(days=days_ago))


class PlanMonthTests(TestCase):
    def test_it_counts_only_what_the_member_did_in_thirty_days(self):
        c, u = member()
        for _ in range(3): take(u, "singz")
        take(u, "rapz"); take(u, "singz", days_ago=40)
        DawProUse.objects.create(user=u, kind="freeze"); DawProUse.objects.create(user=u, kind="pitch")
        opusincluded.record(u)
        d = c.get(URL).data
        self.assertEqual(d["takes"]["count"], 4)
        self.assertEqual(d["takes"]["by_coach"], {"singz": 3, "rapz": 1})
        self.assertEqual(d["takes"]["recap_ready"], ["singz"])         # three takes make a month; one does not
        self.assertEqual((d["pro_tools"]["edits"], d["pro_tools"]["pitch"]), (1, 1))
        self.assertEqual((d["opus"]["used"], d["opus"]["limit"]), (1, 5))
        self.assertEqual(d["storage"]["limit_mb"], limits_for("premium")["storage_mb"])

    def test_it_is_the_members_own_and_needs_a_login(self):
        c, u = member(); take(u)
        other, _ = member()
        self.assertEqual(other.get(URL).data["takes"]["count"], 0)
        self.assertEqual(APIClient().get(URL).status_code, 401)
