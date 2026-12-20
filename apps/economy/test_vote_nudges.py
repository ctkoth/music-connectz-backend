from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from . import vote_nudges as vn
from .models import Battle, BattleEntry, ItemRating, Membership, Notification, membership_for, wallet_for

U = get_user_model()


def mk(name):
    u = U.objects.create_user(name, f"{name}@x.com", "pw12345!")
    membership_for(u); wallet_for(u)
    Membership.objects.filter(user=u).update(last_seen=timezone.now())
    return u


class VoteNudgeTests(TestCase):
    def setUp(self):
        self.h, self.o, self.v = mk("host"), mk("opp"), mk("viewer")
        self.b = Battle.objects.create(host=self.h, opponent=self.o, title="Duel", status=Battle.STATUS_OPEN)
        self.e1 = BattleEntry.objects.create(battle=self.b, user=self.h)

    def texts(self, u):
        return list(Notification.objects.filter(user=u, text__startswith="🗳").values_list("item_id", flat=True))

    def test_needs_two_entries(self):
        self.assertEqual(vn.run_due(), 0)

    def test_reminds_a_watcher_once_and_not_the_players(self):
        BattleEntry.objects.create(battle=self.b, user=self.o)
        self.assertEqual(vn.run_due(), 1)
        self.assertEqual(self.texts(self.v), [f"battle:{self.b.pk}"])
        self.assertEqual(self.texts(self.h), [])
        self.assertEqual(vn.run_due(), 0)

    def test_not_if_already_rated_or_gone_quiet(self):
        e2 = BattleEntry.objects.create(battle=self.b, user=self.o)
        ItemRating.objects.create(user=self.v, item_id=e2.item_key, score=7)
        self.assertEqual(vn.run_due(), 0)
        ItemRating.objects.all().delete()
        Membership.objects.filter(user=self.v).update(last_seen=timezone.now() - timedelta(days=10))
        self.assertEqual(vn.run_due(), 0)
