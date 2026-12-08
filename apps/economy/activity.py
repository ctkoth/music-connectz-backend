"""When a member was last here, shown as a coarse bucket and only if they let it be seen.

A timestamp on a profile is a surveillance feature: it says when somebody sleeps, travels and is home alone. So the
card carries a BUCKET ("Active today", "this week", "this month", "a while ago"), never a time, and the field is a
VisibilitieZ setting like every other (members by default, private takes it off every card but the member's own).

It is written by one throttled UPDATE when the app loads (`touch`), at most once per `THROTTLE_MINUTES`, so it costs
one cheap query a few times an hour rather than one per request. A member with no Profile row yet is skipped; the row
is made lazily and a touch must not be the reason one exists.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

THROTTLE_MINUTES = 10


def touch(user):
    """Stamp the member as active now, at most once per throttle window. Never raises."""
    try:
        if not getattr(user, "is_authenticated", False):
            return
        from .models import Profile
        now = timezone.now()
        Profile.objects.filter(user=user).filter(
            Q(last_active_at__isnull=True) | Q(last_active_at__lt=now - timedelta(minutes=THROTTLE_MINUTES))
        ).update(last_active_at=now)
    except Exception:  # a presence stamp must never break a page load
        pass


def bucket(when, now=None):
    """The coarse label for a timestamp, or "" when there is none."""
    if not when:
        return ""
    days = ((now or timezone.now()) - when).days
    if days < 1:
        return "Active today"
    if days < 7:
        return "Active this week"
    if days < 30:
        return "Active this month"
    return "Active a while ago"
