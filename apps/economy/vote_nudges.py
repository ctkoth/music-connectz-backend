"""Hourly: remind members to vote on an open battle that is still taking ratings.

A member is reminded about a battle only when it is TRUE for them right now: it is open, has at least two entries
(something to compare), they are not in it, they have not rated either side, and they were here in the last
`SEEN_DAYS`. At most one reminder a member a day (`GAP_HOURS`), once per battle, and the one carrying the soonest
end first. It reaches only members who may be told about the host (blocks and the age wall, `newpost_notify.recipients`).
The text states the gain before the press (+1 ⚡ a rating), and the bell turns `battle:<id>` into the button. Kind
`newpost` (push off by default; a member can mute it). Pays and costs nothing itself.
"""
from datetime import timedelta

from django.utils import timezone

SEEN_DAYS = 3
GAP_HOURS = 24
MAX_BATTLES = 60


def run_due(now=None):
    from .models import Battle, ItemRating, Membership, Notification, notify
    from .newpost_notify import recipients
    now = now or timezone.now()
    seen = set(Membership.objects.filter(last_seen__gte=now - timedelta(days=SEEN_DAYS)).values_list("user_id", flat=True))
    if not seen:
        return 0
    sent = 0
    battles = (Battle.objects.filter(status=Battle.STATUS_OPEN).prefetch_related("entries")
               .order_by("ends_at", "-id")[:MAX_BATTLES])
    recent = set(Notification.objects.filter(kind="newpost", text__startswith="🗳", created_at__gte=now - timedelta(hours=GAP_HOURS))
                 .values_list("user_id", flat=True))
    for b in battles:
        entries = list(b.entries.all())
        if len(entries) < 2:
            continue
        in_it = {e.user_id for e in entries} | {b.host_id, b.opponent_id}
        item = f"battle:{b.pk}"
        keys = [e.item_key for e in entries]
        rated = set(ItemRating.objects.filter(item_id__in=keys).values_list("user_id", flat=True))
        told = set(Notification.objects.filter(item_id=item, text__startswith="🗳").values_list("user_id", flat=True))
        for uid in sorted((recipients(b.host) & seen) - in_it - rated - told - recent):
            from django.contrib.auth import get_user_model
            u = get_user_model().objects.filter(pk=uid).first()
            if not u:
                continue
            notify(u, "newpost", f"🗳 Vote on \"{(b.title or 'a battle')[:50]}\": rate both sides — +1 ⚡ a rating, free.", item_id=item)
            recent.add(uid)
            sent += 1
    return sent
