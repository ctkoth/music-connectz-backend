"""Telling somebody they were named with @ in a post or a comment, or answered in a comment.

Only people who may hear from the writer are told (same age group, no block either way: `boardz._may_be_told`), and
nothing says who was not, because "@sam can't be told" would say who is under 18 or has blocked you. Private and
anonymous posts tell nobody: one is nobody's business and the other would name its writer. Never raises.
"""
from django.contrib.auth import get_user_model
from django.db.models import Q

from .boardz import _MENTION, _may_be_told
from .models import notify

MAX = 5


def named_in(text):
    """The active members named in `text`, at most MAX names looked at."""
    words = list(dict.fromkeys(m.group(1).lower() for m in _MENTION.finditer(text or "")))[:MAX]
    if not words:
        return []
    q = Q()
    for w in words:
        q |= Q(username__iexact=w)
    return list(get_user_model().objects.filter(q, is_active=True))


def tell_post(p):
    try:
        if p.anonymous or p.visibility == "private":
            return 0
        people = {u.id: u for u in named_in(f"{p.title}\n{p.description}")}
        ok = _may_be_told(p.author, set(people))
        for uid in ok:
            notify(people[uid], "comment", f"@{p.author.username} mentioned you in a post: {p.title[:80]}",
                   actor=p.author, item_id=f"post:{p.id}")
        return len(ok)
    except Exception:
        return 0


def tell_comment(c, owner_id=None, answered=None, anonymous=False):
    """`owner_id` has already been told about the comment itself, so they are not told twice. `anonymous`: the writer
    is an anonymous post's author, so nobody is told by name and only the person answered hears of it."""
    try:
        why = {}
        if not anonymous:
            why = {u.id: (u, "mentioned you in a comment") for u in named_in(c.body)}
        if answered is not None:
            why[answered.user_id] = (answered.user, "replied to your comment")
        why.pop(owner_id, None)
        ok = _may_be_told(c.user, set(why))
        for uid in ok:
            u, what = why[uid]
            notify(u, "comment", f"{'The author' if anonymous else '@' + c.user.username} {what}: {c.body[:120]}",
                   actor=None if anonymous else c.user, item_id=c.item_id if c.item_id.startswith("post:") else "")
        return len(ok)
    except Exception:
        return 0
