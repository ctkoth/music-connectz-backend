"""CalendarZ wave 3: a reminder on one of the member's OWN events (Google Calendar's "notify me before").

The hourly cron and the notification path already exist (Lilith's task reminders and JournalZ's daily one use them), so this
is the same machinery pointed at an event. An event may carry ONE reminder. Four choices, each one that an HOURLY check can
keep honestly:

  * `morning` — 9:00 on the day it falls (the member's own morning)
  * `hour`    — one hour before it starts
  * `hours3`  — three hours before it starts
  * `day`     — one day before, at the same time it starts (9:00 for an all-day event)

There is no "10 minutes before": the check runs once an hour, so a ten-minute promise would be kept by luck. The note says
"within the hour" instead of claiming a minute it cannot hit.

  * **It only ever TELLS.** It pays nothing, moves nothing and invites nobody; the event is private and stays so.
  * **Once per day it falls on, and never late.** A reminder goes from its moment until the event BEGINS (until the end of the
    day for an all-day one), so a missed hourly run is caught up inside that window and a reminder is never sent for something
    already underway. `reminded_for` is the occurrence day already told, claimed by one conditional update BEFORE the
    notification is made, so two cron runs at once send one. The cost of claiming first is that a failed send is lost, not
    repeated. A repeating event is told once per occurrence and, if runs were missed, only for the latest one that is due.
  * **It needs a time to count back from.** An all-day event has no start, so "1 hour before" is refused for it with the
    reason; "morning of" is refused for an event that starts at or before 9:00, because the morning would come after it
    began. Both are checked against the whole event after an edit too, so an edit that would leave a reminder that can never
    fire is refused rather than saved.
  * **Local time, from the member's own clock** (`push.tz_of`, falling back to US Eastern like every other reminder).
  * **How many events carry a reminder at once is the rung** (Free 3, Premium 6, StatZ 12, the owner unlimited), like every
    count of things a member makes. Only a NEW reminder is refused over it; every one already set keeps firing. An event that
    can no longer fire (a past one-off, or a series that ended) does not count.
"""
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import CalendarEvent

REMINDS = (("morning", "Morning of the day (9:00)"), ("hour", "1 hour before"), ("hours3", "3 hours before"),
           ("day", "1 day before"))
REMIND_KEYS = {k for k, _ in REMINDS}
LIMITS = {"free": 3, "premium": 6, "statz": 12}
MORNING = time(9, 0)
ALLDAY_ANCHOR = MORNING

REMIND_NOTE = ("A reminder only tells you: an in-app notice, and a push if you allowed them, in your own time. It is checked "
               "once an hour, so it arrives within the hour of the moment you pick, and never once the event has begun. "
               "A repeating event reminds you for each day it falls on. Free; it pays nothing and nobody else is told.")
NEEDS_START = ("An all-day event has no start time to count back from. Choose the morning of the day or the day before, "
               "or give the event a start time.")
TOO_EARLY = "This event starts at or before 9:00, so the morning of it would come after it began. Choose an hour or more before."


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def clean_remind(raw):
    s = str(raw or "").strip().lower()
    if s in ("", "never", "none"):
        return ""
    if s not in REMIND_KEYS:
        raise ValueError("A reminder is the morning of the day, an hour or three hours before, or a day before.")
    return s


def combo_problem(remind, start_time):
    """The sentence when this reminder could never fire for an event with this start time, else None."""
    if not remind:
        return None
    if remind in ("hour", "hours3") and not start_time:
        return NEEDS_START
    if remind == "morning" and start_time and start_time <= MORNING:
        return TOO_EARLY
    return None


def anchor(e, d):
    """The moment an occurrence begins (naive local wall clock): its start time, or 9:00 for an all-day event."""
    return datetime.combine(d, e.start_time or ALLDAY_ANCHOR)


def fire_at(e, d):
    """The naive local wall-clock moment the reminder becomes due for the occurrence on `d`."""
    if e.remind == "morning":
        return datetime.combine(d, MORNING)
    delta = {"hour": timedelta(hours=1), "hours3": timedelta(hours=3), "day": timedelta(days=1)}[e.remind]
    return anchor(e, d) - delta


def ends_at(e, d):
    """When the reminder stops being true: the event begins (the end of the day for an all-day event)."""
    if e.start_time:
        return datetime.combine(d, e.start_time)
    return datetime.combine(d + timedelta(days=1), time(0, 0))


def alarm_seconds(e, d):
    """Seconds from the event's own DTSTART to its reminder (negative = before), for the .ics file. All-day events count
    from midnight of the day, which is what a DATE start means."""
    if not e.remind:
        return None
    base = datetime.combine(d, e.start_time) if e.start_time else datetime.combine(d, time(0, 0))
    return int((fire_at(e, d) - base).total_seconds())


def due_day(e, local_now):
    """The occurrence day this event should be told about right now, or None. `local_now` is aware, in the member's zone.
    Only the LATEST due occurrence is chosen, so a member who was away is told once, not once per missed day."""
    from .calendarz_mine import occurrences
    if not e.remind:
        return None
    naive = local_now.replace(tzinfo=None)
    today = naive.date()
    best = None
    for d in occurrences(e, today - timedelta(days=1), today + timedelta(days=2)):
        if e.reminded_for and d <= e.reminded_for:
            continue
        if fire_at(e, d) <= naive < ends_at(e, d):
            best = d
    return best


def _when_word(d, today):
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    return f"on {d.isoformat()}"


def clock(t):
    return f"{(t.hour % 12) or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def text_for(e, d, today):
    word = _when_word(d, today)
    if e.start_time:
        return f"{e.title[:180]} starts {word} at {clock(e.start_time)}."[:280]
    return f"{e.title[:180]} is {word}."[:280]


def reminding_count(user, today=None):
    """Events of the member's that carry a reminder and could still fire."""
    today = today or timezone.now().date()
    live = Q(day__gte=today) | (~Q(repeat="") & (Q(repeat_until__isnull=True) | Q(repeat_until__gte=today)))
    return CalendarEvent.objects.filter(user=user).exclude(remind="").filter(live).count()


def may_remind(user, tier):
    """None when turning a NEW reminder on is fine, else the sentence."""
    cap = limit_for(tier)
    if cap is not None and reminding_count(user) >= cap:
        return (f"{cap} events with a reminder is the most your plan keeps at once. Every one you have keeps firing; "
                "turn one off to make room.")
    return None


def sweep(now=None):
    """Tell everybody whose event reminder is due. Returns how many notifications were made. Idempotent per occurrence."""
    from .models import Notification, UserPreferences
    from .push import tz_of
    now = now or timezone.now()
    events = list(CalendarEvent.objects.exclude(remind="").select_related("user"))
    prefs = {p.user_id: p for p in UserPreferences.objects.filter(user_id__in={e.user_id for e in events})}
    sent = 0
    for e in events:
        p = prefs.get(e.user_id)
        local = now.astimezone(tz_of(p) if p else tz_of(UserPreferences()))
        d = due_day(e, local)
        if not d:
            continue
        # Claim the occurrence first: a second run, or a second worker, finds it taken and sends nothing.
        won = (CalendarEvent.objects.filter(pk=e.pk, remind=e.remind)
               .filter(Q(reminded_for__isnull=True) | Q(reminded_for__lt=d)).update(reminded_for=d))
        if not won:
            continue
        Notification.objects.create(user=e.user, kind="event_reminder", text=text_for(e, d, local.date()),
                                    item_id=f"calendarz:{e.pk}:{d.isoformat()}")
        sent += 1
    return sent
