"""Paying members for welcoming a new member — only for a real exchange.

Two things count, both read from rows that exist:
  * the new member REPLIES to a message the welcomer sent them (a sent message
    alone proves nothing: it costs nothing to type), or
  * the welcomer RATES one of the new member's posts (the ordinary rating path,
    which already needs a listen).
Once per welcomer per new member, only inside the new member's first
WINDOW_DAYS, never in the first MIN_AGE_HOURS (a second account cannot greet
itself in a minute), never between accounts dupez ties strongly, never across a
block or the age wall, and at most WEEKLY_MAX paid welcomes a week. 🍥 are a
cent each; REWARD is Corey's to move. Everything here is swallowed by callers:
a message or a rating must succeed whether or not it pays.
"""
from datetime import timedelta
from django.utils import timezone

REWARD = 10
WINDOW_DAYS = 7
MIN_AGE_HOURS = 1
WEEKLY_MAX = 5
APP_KEY = "welcome"


def _eligible(welcomer, new):
    from .models import Transaction, may_contact
    if welcomer.pk == new.pk:
        return False
    age = timezone.now() - new.date_joined
    if age < timedelta(hours=MIN_AGE_HOURS) or age > timedelta(days=WINDOW_DAYS):
        return False
    if not may_contact(welcomer, new):
        return False
    tx = Transaction.objects.filter(user=welcomer, app_key=APP_KEY)
    if tx.filter(target=f"welcome:{new.pk}").exists():
        return False
    if tx.filter(created_at__gte=timezone.now() - timedelta(days=7)).count() >= WEEKLY_MAX:
        return False
    from . import dupez
    if dupez.has_strong(dupez.signals_between(welcomer, new)):
        return False
    return True


def _pay(welcomer, new, why):
    from .models import award_spinaz
    if not _eligible(welcomer, new):
        return 0
    award_spinaz(welcomer, REWARD, f"Welcoming @{new.username}: {why}", app_key=APP_KEY, target=f"welcome:{new.pk}")
    return REWARD


def on_reply(sender, recipient):
    """`sender` just messaged `recipient`. If sender is new and recipient wrote to them first, recipient is paid."""
    try:
        from .models import Message
        if not Message.objects.filter(sender=recipient, recipient=sender).exists():
            return 0
        return _pay(recipient, sender, "they replied")
    except Exception:
        return 0


def on_rating(rater, item_id):
    """`rater` rated `item_id`; if it is a new member's post, the rater is paid."""
    try:
        if not str(item_id).startswith("post:"):
            return 0
        from .models import Post
        # The default manager, not `everything`: an anonymous post has no author this can
        # pay, and reading one here would be a second reach into anonymous posts. Rating
        # it earns the welcomer nothing; the DoesNotExist is the quiet refusal.
        post = Post.objects.select_related("author").get(pk=int(str(item_id).split(":")[1]))
        return _pay(rater, post.author, "you rated their post")
    except Exception:
        return 0
