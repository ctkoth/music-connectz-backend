"""Tell members when somebody posts — in the app for everyone, on the phone only for those who ask.

Corey: notify every member when a member posts. Constant notifications are what bring people back, and they are also what gets an app
muted and uninstalled, and this platform has members under 18, so the rule is "everyone is told, and nobody is flooded or exposed":

- **Everyone gets the in-app notification** (the bell). **Push is OFF by default** (`push.KINDS["newpost"]`): a phone buzzing for every
  post is what makes people mute the whole app, so it is something a member switches on.
- **Every public thing a member makes announces itself** (`announce_item`): a post, an open battle, a venue night, a public playlist; a
  collab deal tells only the members named on it, because a deal holds money and is not for the whole platform.
- **Public posts only**, and never an anonymous one (it names nobody, so there is nobody to announce), a members-only or private one.
- **Never across the age wall or a block** (a minor's post is not announced to adults, nor the reverse; either-direction blocks skip).
- **Not a flood from one person**: a member who already holds an UNREAD announcement from the same author within `COLLAPSE_HOURS`
  gets none for the next one, so a posting spree is one bell entry and not twenty.
- **Bounded**: with more than `BROADCAST_MAX` members it goes to the author's followers only, so one post can never write a row per
  member of a large platform.
- **Every notification carries its target** (`item_id` = `post:<id>`), which the bell turns into an "Open the post" button; the author gets
  "Your post is live" with the same button.
- It pays nothing, costs nothing, and swallows everything: a post must succeed whether or not anyone was told.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

KIND = "newpost"
COLLAPSE_HOURS = 6
BROADCAST_MAX = 500


def recipients(author, to=None):
    """Who may be told about something `author` made: everybody (or only `to`), minus blocks either way and the other age group."""
    from .models import Block, Follow, minor_user_ids, profile_is_minor, profile_for
    User = get_user_model()
    if to is not None:
        ids = {u.pk for u in to} - {author.pk}
    else:
        everyone = User.objects.filter(is_active=True).exclude(pk=author.pk)
        if everyone.count() > BROADCAST_MAX:
            ids = set(Follow.objects.filter(following=author).values_list("follower_id", flat=True))
        else:
            ids = set(everyone.values_list("pk", flat=True))
    gone = set(Block.objects.filter(blocker=author).values_list("blocked_id", flat=True))
    gone |= set(Block.objects.filter(blocked=author).values_list("blocker_id", flat=True))
    ids -= gone
    minors = minor_user_ids(ids)
    author_minor = profile_is_minor(profile_for(author))
    return {i for i in ids if (i in minors) == author_minor}


def announce_item(author, text, item_id, own_text="", to=None, now=None):
    """Tell members that `author` made something (a battle, a venue night, a playlist, a collab…). `item_id` is the target the bell turns
    into a button (`<what>:<id>`). `to` limits it to named members (a collab's participants); None is everybody. `own_text` tells the
    author too, with the same link. Returns how many OTHER members were told. Never raises."""
    try:
        from .models import Notification
        now = now or timezone.now()
        if own_text:
            Notification.objects.create(user=author, kind=KIND, text=own_text[:280], item_id=item_id)
        ids = recipients(author, to)
        busy = set(Notification.objects.filter(user_id__in=ids, kind=KIND, actor=author, read=False, item_id__startswith=item_id.split(":")[0] + ":",
                                               created_at__gte=now - timedelta(hours=COLLAPSE_HOURS)).values_list("user_id", flat=True))
        rows = [Notification(user_id=i, actor=author, kind=KIND, text=text[:280], item_id=item_id) for i in ids - busy]
        Notification.objects.bulk_create(rows, batch_size=200)
        return len(rows)
    except Exception:
        return 0


def announce(post, now=None):
    """A new post: in-app for every member (public, non-anonymous), and the author is told it is live."""
    title = (post.title or "").strip()[:60]
    item = f"post:{post.pk}"
    own = "Your post is live" + (f": {title}" if title else "")
    if post.anonymous or getattr(post, "visibility", "public") != "public":
        return announce_item(post.author, "", item, own_text=own, to=[], now=now)     # the author only
    return announce_item(post.author, f"@{post.author.username} posted" + (f": {title}" if title else ""), item, own_text=own, now=now)
