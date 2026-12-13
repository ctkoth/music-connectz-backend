from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.economy.links import LinkClickView
from apps.economy.models import (LINK_CLICK_REWARD_ENERGY, LinkClick, LinkCounter, Transaction, wallet_for)

User = get_user_model()


class LinkRewardTests(TestCase):
    def test_a_genuine_visit_pays_through_the_ledger(self):
        owner = User.objects.create_user("o", "o@e.com", "hunter2hunter2")
        me = User.objects.create_user("m", "m@e.com", "hunter2hunter2")
        counter = LinkCounter.objects.create(owner=owner, url="https://example.com/a", safe=True)
        click = LinkClick.objects.create(counter=counter, clicker=me, active_seconds=60, day=timezone.localdate())
        before = wallet_for(me).energy
        self.assertTrue(LinkClickView()._maybe_reward(counter, click, owner, me))
        self.assertEqual(wallet_for(me).energy, before + LINK_CLICK_REWARD_ENERGY)
        self.assertTrue(Transaction.objects.filter(user=me, amount=LINK_CLICK_REWARD_ENERGY, note="Link visit reward").exists())
