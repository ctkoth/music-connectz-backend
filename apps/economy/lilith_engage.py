"""Standing engagement rewards: every member earns 🍥 for doing the things the platform is for, with nobody setting anything up.

Corey: most members never open Lilith or set a task, so a reward that waits on a task they wrote reaches almost nobody. And 🍥
now buys a membership (spinaz_membership.py), so using the platform more should earn them toward upgrading. These are DAILY
quests that exist for every member automatically. Nothing is enrolled, nothing is typed, and the hourly `sweep_lilith`
pays each one the hour the platform's own record shows it was done, whether or not Lilith was open.

- **Only a record proves it.** Each quest names one of `lilith_actions`' verified actions (a scored take, a post, ratings given, a
  journal entry, a logged workout): rows this platform wrote when the thing happened. A member cannot tick one by pressing.
  Comments and messages were left out first as cheap to fake; Corey asked for them, at 5 🍥 each (not 50): once a day each, inside the daily ceiling, so a second account saying hello to itself earns at most 10 🍥 a day.
- **Once per quest per local day** (`LilithPayout`, kind `daily_engage`, ref `eng:<key>:<date>`), claimed under a row lock so two
  sweeps pay once.
- **One daily ceiling across everything Lilith pays for verified work** (`ENGAGE_DAILY_MAX`, 200 🍥 = $2): these quests AND
  the verified tasks (`lilith_taskz.PLATFORM_TASK_SPINAZ`) draw on it. A member who does all of it every day earns ~6,000 🍥 a month,
  about 8 days of full use buys a StatZ month (1,500), so a plan is earnable in a week or two. A recommendation,
  Corey's to move (`ENGAGE_DAILY_MAX`, `QUESTS`).
- **Every tier earns the same** (nothing here reads the plan): a Free member earns toward Premium and StatZ with the use they already
  make, and `toward` on the state says where their 🍥 stand against a month of each, before and after the sweep.
- **It says what it will pay BEFORE it is earned** (`state()`, on the Lilith board) and says why AFTER (the notification and
  popup name what the member did). Free to the member; it spends nothing of theirs.
- Automation does not tick anything here: no row of the member's is written, so no task or routine is faked. XP is not paid:
  XP already moves from the actions themselves.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

KIND = "daily_engage"
ENGAGE_DAILY_MAX = 200
# (key, a verified action from lilith_actions, how many today, 🍥). Five quests at 5 = 25 on offer; the ceiling is 20, so the
# member picks what suits them and the list never reads as a chore that has to be cleared.
QUESTS = [
    {"key": "take", "action": "take_scored", "goal": 1, "spinaz": 50},
    {"key": "post", "action": "post_made", "goal": 1, "spinaz": 50},
    {"key": "rate3", "action": "rating_given", "goal": 3, "spinaz": 50},
    {"key": "journal", "action": "journal_entry", "goal": 1, "spinaz": 50},
    {"key": "workout", "action": "workout_logged", "goal": 1, "spinaz": 50},
    {"key": "comment", "action": "comment_made", "goal": 1, "spinaz": 5},
    {"key": "message", "action": "message_sent", "goal": 1, "spinaz": 5},
]


def _specs():
    from . import lilith_actions as A
    return A.specs()


def day_start(now=None):
    """Midnight of the server's local day, aware."""
    now = timezone.localtime(now or timezone.now())
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def engaged_today(user):
    """🍥 already paid today for verified work: quests and verified tasks together."""
    from django.db.models import Sum
    from .models import LilithPayout
    since = day_start()
    return LilithPayout.objects.filter(user=user, kind__in=(KIND, LilithPayout.KIND_VERIFIED), created_at__gte=since) \
        .aggregate(n=Sum("spinaz"))["n"] or 0


def left_today(user):
    return max(0, ENGAGE_DAILY_MAX - engaged_today(user))


def _count(user, action):
    from . import lilith_actions as A
    return len(A.events(user, action, day_start()))


def state(user):
    """What the member can earn today and where they stand: the gain, stated before any of it is earned."""
    from .models import LilithPayout
    today = timezone.localdate().isoformat()
    specs = _specs()
    paid = set(LilithPayout.objects.filter(user=user, kind=KIND, ref__endswith=f":{today}").values_list("ref", flat=True))
    rows = []
    for q in QUESTS:
        spec = specs.get(q["action"])
        if not spec:
            continue
        n = _count(user, q["action"])
        rows.append({"key": q["key"], "label": spec["label"] + (f" ×{q['goal']}" if q["goal"] > 1 else ""), "unit": spec["unit"],
                     "goal": q["goal"], "done": min(n, q["goal"]), "earned": f"eng:{q['key']}:{today}" in paid,
                     "spinaz": q["spinaz"], "open_in": {"tab": spec["app_key"], "target": spec["target"]}})
    from . import catalog
    from .models import membership_for, wallet_for
    tier = membership_for(user).tier
    toward = {"balance": wallet_for(user).spinaz or 0, "tier": tier,
              "premium": catalog.spinaz_for_cents(catalog.PREMIUM_MONTH_CENTS), "statz": catalog.spinaz_for_cents(catalog.STATZ_MONTH_CENTS)}
    return {"toward": toward, "quests": rows, "max": ENGAGE_DAILY_MAX, "left": left_today(user), "paid_today": engaged_today(user),
            "note": (f"Automatic and free: do any of these and Lilith pays the 🍥 within the hour, whether or not you open her. "
                     f"Up to {ENGAGE_DAILY_MAX} 🍥 a day across everything Lilith verifies. 🍥 count toward a membership."),}


def sweep(user):
    """Pay every quest the records prove and not yet paid today, up to the day's ceiling. Returns [{label, spinaz}] earned now."""
    from .lilith_taskz import _pay
    from .models import LilithPayout
    specs = _specs()
    today = timezone.localdate().isoformat()
    earned = []
    for q in QUESTS:
        spec = specs.get(q["action"])
        if not spec or _count(user, q["action"]) < q["goal"]:
            continue
        ref = f"eng:{q['key']}:{today}"
        with transaction.atomic():
            type(user).objects.select_for_update().filter(pk=user.pk).first()      # one sweep at a time per member
            if LilithPayout.objects.filter(user=user, kind=KIND, ref=ref).exists():
                continue
            if left_today(user) < q["spinaz"]:
                continue
            _pay(user, KIND, spinaz=q["spinaz"], ref=ref)
        earned.append({"label": spec["label"], "spinaz": q["spinaz"]})
    return earned


def sweep_for_everyone(now=None):
    """Hourly: every member active in the last two days. Returns how many were paid and told."""
    from django.contrib.auth import get_user_model
    from .models import Notification
    since = (now or timezone.now()) - timedelta(days=2)
    told = 0
    for u in get_user_model().objects.filter(membership__last_seen__gte=since).iterator():
        try:
            got = sweep(u)
            if got:
                total = sum(g["spinaz"] for g in got)
                what = ", ".join(g["label"].lower() for g in got)
                Notification.objects.create(user=u, kind="lilith_done", item_id="lilith:engage",
                                            text=f"Lilith paid you +{total} \U0001F365 for what you did today: {what}. Nothing to set up. She keeps these for you.")
                told += 1
        except Exception:                                      # pragma: no cover
            import logging
            logging.getLogger(__name__).exception("engagement sweep failed for %s", u.pk)
    return told
