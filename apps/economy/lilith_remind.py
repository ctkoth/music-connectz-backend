"""Lilith: a reminder on a task — the one thing Things does that this board could not, because nothing here ever sent
anything on a schedule. The hourly cron and the notification path now exist (habit reminders use them), so this is the
same machinery pointed at a task.

A task may carry ONE reminder: `start` (on its When day), `due` (on its due day) or `before` (the day before it is due),
at an hour of the member's own local day (`remind_hour`, default 9). It arrives as an in-app notification that
`push.py` turns into a push for anybody who allowed one.

  * **It only ever TELLS.** It pays nothing, moves nothing between lists and ticks nothing. A reminder that did any of
    those would be an automation acting for the member, which is StatZ's; telling somebody about their own task is not.
  * **Once per day it names, and never late.** `reminded_for` is the target day already told, claimed with one
    conditional update BEFORE the notification is made, so two cron runs at once send one. A reminder fires from its
    hour onward on the target day, so a missed hourly run is caught up within the day, and it is never sent on a later
    day: "due today" read tomorrow is a lie. The cost of claiming first is that a failed send is lost, not repeated.
  * **It needs the date it is about.** A start reminder needs a When date and the others need a due date; setting one
    without is refused with the reason, rather than saved and silently never firing. If the date is cleared later the
    reminder rests and the row says it is waiting for a date (`remind_day` is None).
  * **Local time, from the member's own clock** (`push.tz_of`, falling back to US Eastern like habit reminders). The
    dates are calendar days the member typed, so they are compared with the member's local day, not the server's UTC day
    that lateness and the When release use. Said on the control.
  * **How many tasks carry a reminder at once is the rung** (Free 3, Premium 6, StatZ 12, the owner unlimited), like
    every count of things a member makes. Only a NEW reminder is refused over it; every one already set keeps firing.
    Finished and trashed tasks do not count.
"""
from datetime import timedelta, timezone as dt_tz

from django.utils import timezone

from .models import LilithTask

REMINDS = (("start", "On the day it starts"), ("due", "On the day it is due"), ("before", "The day before it is due"))
REMIND_KEYS = {k for k, _ in REMINDS}
LIMITS = {"free": 3, "premium": 6, "statz": 12}
DEFAULT_HOUR = 9

REMIND_NOTE = ("A reminder only tells you: an in-app notice, and a push if you allowed them, at the hour you pick in "
               "your own time. It pays nothing and moves nothing. It goes from that hour on the day it names, never on "
               "a later day. If the hour has already passed today it goes at the next hourly check.")
NEEDS_START = "A start reminder needs a When date first."
NEEDS_DUE = "A reminder tied to the due date needs a due date first."


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def clean_remind(raw):
    s = str(raw or "").strip().lower()
    if s in ("", "never", "none"):
        return ""
    if s not in REMIND_KEYS:
        raise ValueError("A reminder is on its start day, on its due day, or the day before it is due.")
    return s


def clean_hour(raw):
    try:
        h = int(raw)
    except (TypeError, ValueError):
        raise ValueError("The hour is a number from 0 to 23.")
    if not (0 <= h <= 23) or str(raw).strip() != str(h):
        raise ValueError("The hour is a number from 0 to 23.")
    return h


def target_day(t):
    """The calendar day a reminder is about, or None while the date it needs is missing."""
    if t.remind == "start":
        return t.start
    due = t.due.astimezone(dt_tz.utc).date() if t.due else None
    if t.remind == "due":
        return due
    if t.remind == "before":
        return due - timedelta(days=1) if due else None
    return None


def missing_date(t):
    """The sentence when the reminder cannot be set because its date is missing, else None."""
    if t.remind == "start" and not t.start:
        return NEEDS_START
    if t.remind in ("due", "before") and not t.due:
        return NEEDS_DUE
    return None


def reminding_count(user):
    return (LilithTask.objects.filter(user=user, done_at__isnull=True)
            .exclude(remind="").exclude(bucket="trash").count())


def may_remind(user, tier):
    """None when turning a NEW reminder on is fine, else the sentence."""
    cap = limit_for(tier)
    if cap is not None and reminding_count(user) >= cap:
        return (f"{cap} reminders is the most your plan keeps at once. Every one you have keeps firing; "
                "turn one off to make room.")
    return None


def apply(t, d, user, tier):
    """Read `remind` / `remind_hour` off a request body onto the task, validating all of it.

    Returns None when fine, else (sentence, at_limit). Changing the mode or the hour clears `reminded_for`, so
    "tell me in an hour instead" works; only an explicit change does, so a save that leaves them alone never re-fires.
    Only a NEW reminder meets the ceiling.
    """
    if "remind" not in d and "remind_hour" not in d:
        return None
    try:
        new = clean_remind(d["remind"]) if "remind" in d else t.remind
        hour = clean_hour(d["remind_hour"]) if "remind_hour" in d else (
            t.remind_hour if t.remind_hour is not None else DEFAULT_HOUR)
    except ValueError as e:
        return str(e), False
    was = t.remind
    t.remind = new
    if new:
        why = missing_date(t)
        if why:
            t.remind = was
            return why, False
        if not was:
            full = may_remind(user, tier)
            if full:
                t.remind = was
                return full, True
    if new != was or hour != t.remind_hour:
        t.reminded_for = None
    t.remind_hour = hour
    return None


def text_for(t, day):
    when = {"start": "starts today", "due": "is due today", "before": "is due tomorrow"}[t.remind]
    return f"{t.title[:200]} {when}."[:280]


def due_now(t, local_now):
    """Whether this task should be told right now, given the member's local time."""
    day = target_day(t)
    if not day or t.reminded_for == day:
        return False
    if local_now.date() != day:
        return False
    return local_now.hour >= (t.remind_hour if t.remind_hour is not None else DEFAULT_HOUR)


def sweep(now=None):
    """Tell everybody whose reminder is due. Returns how many notifications were made. Idempotent per day."""
    from .models import Notification, UserPreferences
    from .push import tz_of
    now = now or timezone.now()
    tasks = list(LilithTask.objects.filter(done_at__isnull=True).exclude(remind="").exclude(bucket="trash")
                 .select_related("user"))
    prefs = {p.user_id: p for p in UserPreferences.objects.filter(user_id__in={t.user_id for t in tasks})}
    sent = 0
    for t in tasks:
        p = prefs.get(t.user_id)
        # A member with no preferences row is on the default clock (tz_of reads an empty zone as US Eastern).
        local = now.astimezone(tz_of(p) if p else tz_of(UserPreferences()))
        if not due_now(t, local):
            continue
        day = target_day(t)
        # Claim the day first: a second run, or a second worker, finds it taken and sends nothing.
        won = (LilithTask.objects.filter(pk=t.pk, done_at__isnull=True)
               .exclude(reminded_for=day).update(reminded_for=day))
        if not won:
            continue
        Notification.objects.create(user=t.user, kind="task_reminder", text=text_for(t, day), item_id=f"lilith:{t.pk}")
        sent += 1
    return sent
