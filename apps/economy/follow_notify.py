"""What a follower is notified about, per person they follow.

A follow is the switch: following someone turns on the kinds in
`Follow.notify_kinds` for that person, and each kind can be turned off
individually. The default is new posts only.

Every kind is listed in FOLLOW_NOTIFY_KINDS with `live`. A kind with
`live: False` is offered so members can choose it, but nothing fans it out
yet, so its switch does nothing until that action is wired to `fan_out`.
Blocks are respected in both directions, and the author never notifies
themselves.
"""
from .models import Follow, Notification, blocked_user_ids

FOLLOW_NOTIFY_KINDS = {
    "newpost": {"label": "New posts", "live": True},
    "comment": {"label": "Comments they make", "live": False},
    "like": {"label": "Likes they give", "live": False},
    "rate": {"label": "Ratings they give", "live": False},
    "partnerz": {"label": "Collabs and battles they finish", "live": False},
}
DEFAULT_NOTIFY_KINDS = ["newpost"]


def default_notify_kinds():
    return list(DEFAULT_NOTIFY_KINDS)


ALL = "all"


def clean_kinds(value):
    """Keep only known kinds, in catalogue order, with no repeats. "all" means every kind."""
    picked = {str(k) for k in (value or [])}
    if ALL in picked:
        return list(FOLLOW_NOTIFY_KINDS)
    return [k for k in FOLLOW_NOTIFY_KINDS if k in picked]


def options():
    """Every switch, then "all" last, so a member can take everything in one tap."""
    out = [{"key": k, "label": v["label"], "live": v["live"]} for k, v in FOLLOW_NOTIFY_KINDS.items()]
    out.append({"key": ALL, "label": "Everything they do", "live": any(v["live"] for v in FOLLOW_NOTIFY_KINDS.values())})
    return out


def fan_out(actor, kind, text, item_id=""):
    """Tell everyone who follows `actor` and has `kind` switched on. Returns how many were told.

    Never raises into the caller: a notification failure must not fail the action that caused it.
    """
    if not actor or kind not in FOLLOW_NOTIFY_KINDS:
        return 0
    try:
        blocked = blocked_user_ids(actor)
        follows = (Follow.objects.filter(following=actor)
                   .exclude(follower=actor).exclude(follower_id__in=blocked)
                   .select_related("follower"))
        rows = [Notification(user=f.follower, actor=actor, kind=kind, text=text[:280], item_id=item_id or "")
                for f in follows if kind in (f.notify_kinds or [])]
        Notification.objects.bulk_create(rows)
        return len(rows)
    except Exception:  # noqa: BLE001 — see docstring
        import logging
        logging.getLogger(__name__).exception("follow fan-out failed for %s", actor.pk)
        return 0
