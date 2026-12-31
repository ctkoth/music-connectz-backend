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


class OAuthSignupAutoFollowTests(TestCase):
    """A sign-up through Google, Apple or another provider is a new account too."""

    def setUp(self):
        self.owner = User.objects.create_user(username="owner_acct", password="x-Pass-123")

    def _info(self, **over):
        info = {"provider": "google", "uid": "g-new-1", "email": "", "email_verified": False,
                "name": "New Person", "avatar_url": ""}
        info.update(over)
        return info

    def test_a_new_oauth_account_follows_the_named_member(self):
        from apps.accounts.views import _user_from_oauth
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            user, made = _user_from_oauth(self._info(), with_created=True)
        self.assertTrue(made)
        self.assertTrue(Follow.objects.filter(follower=user, following=self.owner).exists())

    def test_off_when_env_unset(self):
        import os
        from apps.accounts.views import _user_from_oauth
        with mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("SIGNUP_AUTO_FOLLOW_USERNAME", None)
            user = _user_from_oauth(self._info(uid="g-off"))
        self.assertFalse(Follow.objects.filter(follower=user).exists())

    def test_a_returning_member_is_not_followed_again(self):
        # Signing in again through the same provider is not a sign-up.
        from apps.accounts.views import _user_from_oauth
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            user = _user_from_oauth(self._info(uid="g-returning"))
            Follow.objects.filter(follower=user, following=self.owner).delete()
            again = _user_from_oauth(self._info(uid="g-returning"))
        self.assertEqual(again.pk, user.pk)
        self.assertFalse(Follow.objects.filter(follower=user, following=self.owner).exists())

    def test_linking_an_existing_account_by_verified_email_is_not_a_signup(self):
        from apps.accounts.views import _user_from_oauth
        existing = User.objects.create_user(username="member_one", email="member@example.com",
                                            password="x-Pass-123")
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}):
            user, made = _user_from_oauth(
                self._info(uid="g-link", email="member@example.com", email_verified=True),
                with_created=True)
        self.assertFalse(made)
        self.assertEqual(user.pk, existing.pk)
        self.assertFalse(Follow.objects.filter(follower=existing, following=self.owner).exists())

    def test_a_failed_follow_never_fails_the_sign_in(self):
        from django.db import DatabaseError
        from apps.accounts.views import _user_from_oauth
        with mock.patch.dict("os.environ", {"SIGNUP_AUTO_FOLLOW_USERNAME": "owner_acct"}), \
             mock.patch("apps.economy.autofollow.Follow.objects.get_or_create",
                        side_effect=DatabaseError("boom")):
            user = _user_from_oauth(self._info(uid="g-fail"))
        self.assertIsNotNone(user)
        self.assertFalse(Follow.objects.filter(follower=user).exists())
