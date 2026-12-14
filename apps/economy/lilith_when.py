"""Lilith: a "When" date, and tasks that repeat — Things' next two ideas.

**When.** A task with a start day waits in Upcoming and the board read moves it to
Today on the day. It is not a deadline (`due` is that) and it pays nothing: it
only decides WHEN a thing is brought to the member's attention.

  * **Only a task parked in Upcoming is moved.** A member who moves a task
    somewhere else keeps it there; nothing drags it back every read. Moving a
    task INTO Upcoming on or after its start day clears the start and says so,
    because otherwise the next board read would undo the member's own move.
  * **No date is a state, not a default.** A task with no start is never given one.
  * The day is the server's UTC day, as `due`'s lateness is. Said on screen.

**Repeat.** Ticking a repeating task makes the next one: daily, on weekdays,
weekly or monthly. The next one is placed on the schedule (the task's own start,
else its due day, else today), so doing a task late never makes a copy in the
past and never makes more than one.

  * **A repeat copy pays no 🍥.** The first task was typed by the member and pays
    as it always did; a copy nobody typed is automation, and automation may not
    mint (the blueprint's own boundary, `SOURCES`). XP still counts, as for any
    task: it is effort, not currency.
  * **Only a task the member wrote repeats.** One that points at a verified
    action is a routine's job: a routine counts the periods it was kept, which a
    chain of identical tasks could not.
  * **How many repeat at once is the tier's** (Free 3, Premium 6, StatZ 12, the
    same rung as routines). It refuses only turning on a NEW repeat; a member
    over the number keeps every one and can turn them off. Turning one off is
    always free.
  * **Two refinements (wave 4).** `repeat_after` counts the next one from the day the task was TICKED instead of from
    its schedule ("water the plants 3 days after I last did"); a late tick pushes the next one later, which is the
    point. `repeat_until` is the last day a copy may land on: when the next one would fall after it, ticking makes
    none and says that was the last. Both only shape WHEN the next copy lands; neither makes a second copy, and a copy
    still pays no 🍥. The end must be a real day that has not passed.
  * **A count (wave 6).** `repeat_times` is how many times it comes up in all, this one included ("10 times"); each copy
    carries one less and the one that reaches 1 makes none. It only ends a repeat, never makes a second copy, and
    it combines with an end date (whichever comes first). `MAX_TIMES` (365) is the engine's bound, not a tier's.
  * **A monthly repeat drifts onto the shorter month's last day** (the 31st
    becomes the 28th and stays there). Said on screen rather than hidden.
"""
import calendar
from datetime import date, datetime, time, timedelta, timezone as dt_tz

from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import LilithCheckItem, LilithTag, LilithTask

REPEATS = (("daily", "Every day"), ("weekdays", "Every weekday"),
           ("weekly", "Every week"), ("monthly", "Every month"))
REPEAT_KEYS = {k for k, _ in REPEATS}
LIMITS = {"free": 3, "premium": 6, "statz": 12}

WHEN_NOTE = ("A When date parks a task in Upcoming and moves it to Today on the day (the server's UTC day). "
             "It is not a deadline and it pays nothing.")
REPEAT_NOTE = ("Ticking a repeating task makes the next one, on its schedule (or counted from the day you tick it, if you choose that): never in the past and never more "
               "than one. You are paid for the task you typed; the copies it makes pay XP and no 🍥, because "
               "a copy nobody typed is automation. A monthly repeat on the 31st lands on the last day of "
               "shorter months and stays there.")
ONLY_OWN = ("Only a task you wrote yourself repeats. One that points at an action is kept by a routine, which "
            "counts the days or weeks you really did it.")


def limit_for(tier):
    """How many tasks may repeat at once. None (unlimited) for the owner's tier, like routines."""
    return LIMITS.get((tier or "free").lower())


def today():
    return timezone.now().astimezone(dt_tz.utc).date()


def clean_start(raw):
    """A date for a year-month-day, None for blank. ValueError for anything else."""
    if raw is None or raw == "":
        return None
    s = str(raw).strip()
    if not s:
        return None
    d = parse_date(s) if len(s) <= 10 else None
    if not d or not (2000 <= d.year <= 2100):
        raise ValueError("That is not a date. Use year-month-day, like 2026-12-31.")
    return d


def clean_repeat(raw):
    s = str(raw or "").strip().lower()
    if s in ("", "never", "none"):
        return ""
    if s not in REPEAT_KEYS:
        raise ValueError("Repeat is daily, weekdays, weekly or monthly.")
    return s


def clean_until(raw):
    """The last day a repeat may land on: None for blank, ValueError for junk or a day already gone."""
    d = clean_start(raw)
    if d and d < today():
        raise ValueError("That end date has already passed.")
    return d


MAX_TIMES = 365


def clean_times(raw):
    """A whole number of times (1..MAX_TIMES), or None for no count. Junk is refused, never rounded."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise ValueError("How many times is a whole number.")
    try:
        f = float(raw)
    except (TypeError, ValueError):
        raise ValueError("How many times is a whole number.")
    if f != int(f):
        raise ValueError("How many times is a whole number.")
    n = int(f)
    if n < 1 or n > MAX_TIMES:
        raise ValueError(f"How many times is between 1 and {MAX_TIMES}.")
    return n


def clean_after(raw):
    if raw in (True, False):
        return bool(raw)
    s = str(raw if raw is not None else "").strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("", "0", "false", "no", "off"):
        return False
    raise ValueError("Count from the day it is ticked is on or off.")


def step(d, repeat):
    """The next day after `d` on the schedule."""
    if repeat == "daily":
        return d + timedelta(days=1)
    if repeat == "weekly":
        return d + timedelta(days=7)
    if repeat == "weekdays":
        n = d + timedelta(days=1)
        while n.weekday() >= 5:
            n += timedelta(days=1)
        return n
    if repeat == "monthly":
        y, m = (d.year, d.month + 1) if d.month < 12 else (d.year + 1, 1)
        return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))
    raise ValueError("no such repeat")


def next_after(anchor, repeat, now):
    """The first scheduled day after both the anchor and today, walking the schedule from the anchor so a
    weekly task done late still lands on its own weekday."""
    n = step(anchor, repeat)
    for _ in range(4000):
        if n > now:
            break
        n = step(n, repeat)
    return n


def _due_day(t):
    return t.due.astimezone(dt_tz.utc).date() if t.due else None


def anchor_of(t, now=None):
    return t.start or _due_day(t) or (now or today())


def waiting(t, now=None):
    """Parked until its start day: open, not trashed, start still ahead."""
    return bool(t.start and not t.done_at and t.bucket != "trash" and t.start > (now or today()))


def placement(t, now=None):
    """Which list a task with a start day belongs in right now, or None to leave it where it is."""
    if not t.start or t.done_at or t.bucket in ("trash", "logbook"):
        return None
    now = now or today()
    if t.start > now:
        return "upcoming"
    if t.bucket in ("inbox", "upcoming", "anytime", "someday"):
        return "today"
    return None


def release_due(user, now=None):
    """The day has come: whatever was parked in Upcoming for today (or earlier) moves to Today.
    One conditional update, idempotent, and it touches only Upcoming."""
    return LilithTask.objects.filter(user=user, bucket="upcoming", done_at__isnull=True,
                                     start__isnull=False, start__lte=now or today()).update(bucket="today")


def clear_start_if_bounces(t, to, now=None):
    """Moving INTO Upcoming on or after the start day would be undone by the next read; clear the start instead.
    Returns True when it did, so the screen can say so."""
    if to == "upcoming" and t.start and t.start <= (now or today()):
        t.start = None
        return True
    return False


def repeating_count(user):
    return (LilithTask.objects.filter(user=user, done_at__isnull=True)
            .exclude(repeat="").exclude(bucket="trash").count())


def may_repeat(t, user, tier):
    """None when turning a repeat ON is fine, else the sentence. Refuses only a NEW repeat."""
    if t.source != "self" or t.action:
        return ONLY_OWN
    cap = limit_for(tier)
    if cap is not None and repeating_count(user) >= cap:
        return (f"{cap} repeating tasks is the most your plan keeps at once. Every one you have keeps repeating; "
                "turn one off to make room.")
    return None


def spawn_next(task):
    """The copy a ticked repeating task leaves behind, or None. Placed on the schedule, in Upcoming."""
    if not task.repeat:
        return None
    now = today()
    anchor = anchor_of(task, now)
    # After completion: counted from the day it was ticked. On schedule: from its own days, never in the past.
    nxt = step(now, task.repeat) if task.repeat_after else next_after(anchor, task.repeat, now)
    if task.repeat_until and nxt > task.repeat_until:
        return None
    if task.repeat_times is not None and task.repeat_times <= 1:
        return None
    due = None
    d0 = _due_day(task)
    if d0:
        due = datetime.combine(nxt + (d0 - anchor), time(12, 0), tzinfo=dt_tz.utc)
    copy = LilithTask.objects.create(
        user=task.user, title=task.title, note=task.note, kind=task.kind, bucket="upcoming",
        source="self", app_key=task.app_key, target=task.target, template=task.template,
        due=due, start=nxt, repeat=task.repeat, from_repeat=True,
        repeat_after=task.repeat_after, repeat_until=task.repeat_until, project=task.project, heading=task.heading,
        repeat_times=None if task.repeat_times is None else task.repeat_times - 1,
        remind=task.remind, remind_hour=task.remind_hour)
    LilithCheckItem.objects.bulk_create([
        LilithCheckItem(user=task.user, task=copy, text=c.text, position=c.position)
        for c in task.checks.all()])
    LilithTag.objects.bulk_create([
        LilithTag(user=task.user, task=copy, to_app_key=g.to_app_key, to_target=g.to_target)
        for g in task.tags.all()])
    return copy


def ended(task):
    """True when ticking this repeating task makes no next one because the end date is reached."""
    if not task.repeat:
        return False
    if task.repeat_times is not None and task.repeat_times <= 1:
        return True
    if not task.repeat_until:
        return False
    now = today()
    nxt = step(now, task.repeat) if task.repeat_after else next_after(anchor_of(task, now), task.repeat, now)
    return nxt > task.repeat_until


def end_sentence(task):
    """Why ticking made no next one, in the member's words (the count comes first: it is the nearer limit)."""
    if task.repeat_times is not None and task.repeat_times <= 1:
        return "That was the last one: it was set to repeat a set number of times."
    if task.repeat_until:
        return f"That was the last one: it repeats until {task.repeat_until.isoformat()}."
    return "That was the last one."


def apply_refine(t, d):
    """Read `repeat_after` / `repeat_until` off a request body onto the task. None when fine, else the sentence.

    They belong to a repeat: asking for either without one is refused with the reason, and turning the repeat off
    puts both back to their defaults (an end date left behind would surprise whoever repeats it next).
    """
    if not t.repeat:
        t.repeat_after, t.repeat_until, t.repeat_times = False, None, None
        if d.get("repeat_after") or d.get("repeat_until") or d.get("repeat_times"):
            return "Choose how often it repeats first; the end date and counting from the tick belong to a repeat."
        return None
    try:
        if "repeat_after" in d:
            t.repeat_after = clean_after(d["repeat_after"])
        if "repeat_until" in d:
            t.repeat_until = clean_until(d["repeat_until"])
        if "repeat_times" in d:
            t.repeat_times = clean_times(d["repeat_times"])
    except ValueError as e:
        return str(e)
    return None
