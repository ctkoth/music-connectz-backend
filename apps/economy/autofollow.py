"""Signup auto-follow: every new account starts following one named member.

Only ever runs once, at registration, so an unfollow is permanent: nothing
re-adds the follow later. It is free (no ⚡, no daily allowance spent) and it
does not notify the target, so a busy signup day does not flood their feed.

The member is named by the SIGNUP_AUTO_FOLLOW_USERNAME environment variable.
Unset or empty means the feature is off. Nothing is hard-coded here.
"""
import logging
import os

from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction

from .models import Follow

logger = logging.getLogger(__name__)
ENV_NAME = "SIGNUP_AUTO_FOLLOW_USERNAME"


def auto_follow_on_signup(user):
    """Create the follow for a brand-new account. Returns the followed user, or None.

    Never raises: a failed auto-follow must not fail a registration.
    """
    name = os.environ.get(ENV_NAME, "").strip()
    if not name or user.username == name:
        return None
    try:
        target = get_user_model().objects.filter(username=name).first()
        if target is None:
            return None
        with transaction.atomic():
            Follow.objects.get_or_create(follower=user, following=target)
        return target
    except DatabaseError:
        logger.exception("signup auto-follow failed for %s", user.pk)
        return None
