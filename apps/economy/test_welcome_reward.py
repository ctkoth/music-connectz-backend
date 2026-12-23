from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from . import welcome_reward as wr
from .models import Message, wallet_for

U = get_user_model()


class WelcomeRewardTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user("greeter", "g@x.com", "pw12345!")
        self.n = U.objects.create_user("newbie", "n@y.com", "pw12345!")
        U.objects.filter(pk=self.n.pk).update(date_joined=timezone.now() - timedelta(hours=5))
        self.n.refresh_from_db()

    def bal(self):
        return wallet_for(self.a).spinaz

    def test_no_pay_without_a_first_message(self):
        self.assertEqual(wr.on_reply(self.n, self.a), 0)

    def test_reply_pays_once(self):
        Message.objects.create(sender=self.a, recipient=self.n, body="hi")
        Message.objects.create(sender=self.n, recipient=self.a, body="hey")
        before = self.bal()
        self.assertEqual(wr.on_reply(self.n, self.a), wr.REWARD)
        self.assertEqual(self.bal(), before + wr.REWARD)
        self.assertEqual(wr.on_reply(self.n, self.a), 0)

    def test_too_new_or_too_old_pays_nothing(self):
        Message.objects.create(sender=self.a, recipient=self.n, body="hi")
        U.objects.filter(pk=self.n.pk).update(date_joined=timezone.now() - timedelta(minutes=5))
        self.n.refresh_from_db()
        self.assertEqual(wr.on_reply(self.n, self.a), 0)
        U.objects.filter(pk=self.n.pk).update(date_joined=timezone.now() - timedelta(days=30))
        self.n.refresh_from_db()
        self.assertEqual(wr.on_reply(self.n, self.a), 0)

    def test_same_email_pays_nothing(self):
        from unittest import mock
        Message.objects.create(sender=self.a, recipient=self.n, body="hi")
        with mock.patch("apps.economy.dupez.signals_between", return_value=[{"key": "x", "weight": "strong"}]):
            self.assertEqual(wr.on_reply(self.n, self.a), 0)

    def test_weekly_cap(self):
        for i in range(wr.WEEKLY_MAX + 2):
            u = U.objects.create_user(f"nb{i}", f"nb{i}@z.com", "pw12345!")
            U.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(hours=5))
            u.refresh_from_db()
            Message.objects.create(sender=self.a, recipient=u, body="hi")
            wr.on_reply(u, self.a)
        from .models import Transaction
        self.assertEqual(Transaction.objects.filter(user=self.a, app_key="welcome").count(), wr.WEEKLY_MAX)

    def test_rating_an_anonymous_post_never_names_its_author(self):
        from .models import Post, Transaction
        shown = Post.objects.create(author=self.n, title="Shown", visibility="public")
        hidden = Post.objects.create(author=self.n, title="Hidden", visibility="public", anonymous=True)
        self.assertEqual(wr.on_rating(self.a, f"post:{hidden.pk}"), 0)
        self.assertFalse(Transaction.objects.filter(user=self.a, note__contains="newbie").exists())
        self.assertEqual(wr.on_rating(self.a, f"post:{shown.pk}"), wr.REWARD)
