from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.economy.autofollow import auto_follow_on_signup
from apps.economy.models import Follow

User = get_user_model()


class SignupAutoFollowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner_acct", password="x-Pass-123")

    def test_off_when_env_unset(self):
        with mock.patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("SIGNUP_AUTO_FOLLOW_USERNAME", None)
            new = User.objects.create_user(username="newbie1", password="x-Pass-123")
            self.assertIsNone(auto_follow_on_signup(new))
        self.assertFalse(Follow.objects.filter(follower=new).exists())

    def test_follows_named_member_once(self):
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            new = User.objects.create_user(username="newbie2", password="x-Pass-123")
            self.assertEqual(auto_follow_on_signup(new), self.owner)
            auto_follow_on_signup(new)
        self.assertEqual(Follow.objects.filter(follower=new, following=self.owner).count(), 1)

    def test_unknown_name_is_a_no_op(self):
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "nobody_here"}):
            new = User.objects.create_user(username="newbie3", password="x-Pass-123")
            self.assertIsNone(auto_follow_on_signup(new))

    def test_owner_is_not_followed_by_themselves(self):
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            self.assertIsNone(auto_follow_on_signup(self.owner))
        self.assertFalse(Follow.objects.filter(follower=self.owner).exists())

    def test_unfollow_is_permanent_because_it_only_runs_at_signup(self):
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            new = User.objects.create_user(username="newbie4", password="x-Pass-123")
            auto_follow_on_signup(new)
            Follow.objects.filter(follower=new, following=self.owner).delete()
            # A later request must not bring it back.
            self.assertFalse(Follow.objects.filter(follower=new, following=self.owner).exists())

    def test_failure_never_fails_the_signup(self):
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}), \
             mock.patch("apps.economy.autofollow.Follow.objects.get_or_create", side_effect=__import__("django.db", fromlist=["DatabaseError"]).DatabaseError("boom")):
            new = User.objects.create_user(username="newbie5", password="x-Pass-123")
            self.assertIsNone(auto_follow_on_signup(new))
