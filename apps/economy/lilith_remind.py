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

Wave 14 — snooze. A reminder that has gone off can be put off: "again in an hour", "in 3 hours" or "tomorrow at my hour".
  * **Only a reminder that has actually fired can be snoozed** (`reminded_for` is its target day), or one already snoozed
    (so it can be pushed again). Snoozing a reminder that has not gone off yet would be a second way to set a time, and
    the time is `remind_hour`'s.
  * **It is the member's own request, so it is allowed past the day the reminder named**: "never late" protects against
    telling somebody "due today" tomorrow, and a snooze says "snoozed", not "due today". Its text names the task and says
    it is a snoozed reminder.
  * **One outstanding snooze per task, three fixed lengths** (`SNOOZES`), never a typed clock time: a free time would need a
    time zone control and a validation for each. "Tomorrow" is the next local day at the task's own hour.
  * **It claims before it sends, like the reminder** (one conditional update on `snoozed_until`), so two cron runs send one.
  * **It is cleared by anything that makes it meaningless**: the task done or trashed (the sweep ignores it), the reminder
    turned off, or its mode or hour changed.
  * Free, pays nothing, counts against no rung (the task already holds its reminder), and shares the day's push allowance.
"""
from datetime import timedelta, timezone as dt_tz

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithTask

REMINDS = (("start", "On the day it starts"), ("due", "On the day it is due"), ("before", "The day before it is due"))
REMIND_KEYS = {k for k, _ in REMINDS}
LIMITS = {"free": 3, "premium": 6, "statz": 12}
DEFAULT_HOUR = 9

REMIND_NOTE = ("A reminder only tells you: an in-app notice, and a push if you allowed them, at the hour you pick in "
               "your own time. It pays nothing and moves nothing. It goes from that hour on the day it names, never on "
               "a later day. If the hour has already passed today it goes at the next hourly check.")
SNOOZES = (("hour", "In 1 hour"), ("hours3", "In 3 hours"), ("tomorrow", "Tomorrow, at my hour"))
SNOOZE_KEYS = {k for k, _ in SNOOZES}
SNOOZE_NOTE = ("Snooze only tells you again: the same in-app notice and push, once, at the time you pick. It pays nothing and "
               "moves nothing. You can snooze a reminder that has already gone off, and snooze it again when it comes back.")
NOT_YET = "This reminder has not gone off yet, so there is nothing to snooze. Its time is the hour you set."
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
        t.snoozed_until = None          # a snooze is of the reminder as it was; a new mode or hour starts clean
    t.remind_hour = hour
    return None


def local_now(user, now=None):
    from .models import UserPreferences
    from .push import tz_of
    now = now or timezone.now()
    p = UserPreferences.objects.filter(user=user).first()
    return now.astimezone(tz_of(p) if p else tz_of(UserPreferences()))


def can_snooze(t):
    """Whether the snooze controls should be offered: an open task whose reminder has gone off (or is snoozed)."""
    if t.done_at or t.bucket == "trash" or not t.remind:
        return False
    day = target_day(t)
    return bool(t.snoozed_until or (day and t.reminded_for == day))


def snooze_until(t, key, user, now=None):
    """The moment a snooze of kind `key` ends, in UTC."""
    now = now or timezone.now()
    if key == "hour":
        return now + timedelta(hours=1)
    if key == "hours3":
        return now + timedelta(hours=3)
    local = local_now(user, now)
    hour = t.remind_hour if t.remind_hour is not None else DEFAULT_HOUR
    nxt = (local + timedelta(days=1)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return nxt.astimezone(dt_tz.utc)


def snooze(user, t, key, now=None):
    """-> (sentence_or_None, until). `key` of "" or "off" cancels a snooze."""
    k = str(key or "").strip().lower()
    if k in ("", "off", "cancel", "none"):
        if t.snoozed_until:
            LilithTask.objects.filter(pk=t.pk).update(snoozed_until=None)
            t.snoozed_until = None
        return None, None
    if k not in SNOOZE_KEYS:
        return "Snooze for an hour, three hours, or until tomorrow.", None
    if not can_snooze(t):
        return NOT_YET, None
    until = snooze_until(t, k, user, now)
    LilithTask.objects.filter(pk=t.pk).update(snoozed_until=until)
    t.snoozed_until = until
    return None, until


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
    return sent + _sweep_snoozed(now)


def _sweep_snoozed(now):
    """Tell everybody whose snooze has run out. One conditional update claims each, so two runs send one."""
    from .models import Notification
    sent = 0
    for t in LilithTask.objects.filter(snoozed_until__lte=now, done_at__isnull=True).exclude(bucket="trash").exclude(remind="").select_related("user"):
        won = LilithTask.objects.filter(pk=t.pk, snoozed_until__lte=now).update(snoozed_until=None)
        if not won:
            continue
        Notification.objects.create(user=t.user, kind="task_reminder", text=f"Snoozed reminder: {t.title[:200]}."[:280], item_id=f"lilith:{t.pk}")
        sent += 1
    return sent


class LilithSnoozeView(APIView):
    """POST lilith/tasks/<id>/snooze/ {for: "hour" | "hours3" | "tomorrow" | "off"} -> {snoozed_until, detail?}. Own tasks only."""
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        t = LilithTask.objects.filter(pk=task_id, user=request.user).first()
        if not t:
            return Response({"detail": "No such task."}, status=status.HTTP_404_NOT_FOUND)
        why, until = snooze(request.user, t, request.data.get("for"))
        if why:
            return Response({"detail": why}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"snoozed_until": until.isoformat() if until else None, "can_snooze": can_snooze(t), "note": SNOOZE_NOTE})
