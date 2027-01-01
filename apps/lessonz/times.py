"""When a lesson can be: the teacher's weekly hours, less what is already booked."""
from datetime import datetime, time, timedelta, timezone as utc
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone

from .models import STATUS_ACCEPTED, STATUS_REQUESTED, LessonBooking

LEAD_HOURS = 2          # nobody is booked for ten minutes from now
DAYS_AHEAD = 28         # how far the open times are listed
FURTHEST_DAYS = 90      # and how far ahead anything may be booked
STEP = 30               # an open time starts on the hour or the half hour
LENGTHS = (30, 45, 60, 90, 120)
MAX_TIMES = 400
LIVE = (STATUS_REQUESTED, STATUS_ACCEPTED)


def zone(name):
    try:
        return ZoneInfo(str(name or ""))
    except Exception:       # an unknown zone, or something that isn't one
        return None


def _hm(v):
    try:
        h, m = str(v).split(":")
        t = int(h) * 60 + int(m)
    except ValueError:
        return None
    return t if 0 <= t <= 24 * 60 and 0 <= int(m) < 60 else None


def clean_weekly(raw):
    """The hours as sent, tidied. Raises ValueError with the sentence to show."""
    out = []
    for r in raw if isinstance(raw, list) else []:
        a, b = (_hm(r.get("from")), _hm(r.get("to"))) if isinstance(r, dict) else (None, None)
        d = r.get("d") if isinstance(r, dict) else None
        if a is None or b is None or not isinstance(d, int) or isinstance(d, bool) or not 0 <= d <= 6:
            raise ValueError("Each set of hours needs a day, a start and an end.")
        if b <= a:
            raise ValueError("Those hours end before they start.")
        out.append({"d": d, "from": f"{a // 60:02d}:{a % 60:02d}", "to": f"{b // 60:02d}:{b % 60:02d}"})
    if len(out) > 28:
        raise ValueError("That's more hours than a week holds. Join some of them together.")
    return sorted(out, key=lambda r: (r["d"], r["from"]))


def busy(users, start, end, skip=None):
    """[(from, to)] of every lesson these people have asked for or agreed to in that stretch."""
    rows = LessonBooking.objects.filter(Q(student__in=users) | Q(offer__teacher__in=users), status__in=LIVE,
                                        starts_at__lt=end, starts_at__gt=start - timedelta(hours=24)).exclude(pk=skip)
    return [(s, s + timedelta(minutes=m)) for s, m in rows.values_list("starts_at", "minutes") if s + timedelta(minutes=m) > start]


def open_times(offer, days=DAYS_AHEAD, now=None):
    """Every start still open, in UTC. Empty when the teacher gave no hours (then the student proposes one)."""
    tz = zone(offer.tz)
    if not offer.weekly or not tz:
        return []
    now = now or timezone.now()
    first, today = now + timedelta(hours=LEAD_HOURS), now.astimezone(tz).date()
    taken = busy([offer.teacher_id], now, now + timedelta(days=days + 1))
    out, length = set(), timedelta(minutes=offer.minutes)
    for i in range(days):
        day = today + timedelta(days=i)
        for r in offer.weekly:
            if r["d"] != day.weekday():
                continue
            t, end = _hm(r["from"]), _hm(r["to"])
            t = -(-t // STEP) * STEP
            while t + offer.minutes <= end:
                at = _at(day, t, tz)
                if at >= first and not any(at < b and at + length > a for a, b in taken):
                    out.add(at)
                t += STEP
    return sorted(out)[:MAX_TIMES]


def _at(day, minutes, tz):
    # Built on the wall clock, so "4pm" stays 4pm on both sides of a clock change.
    return datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=tz).astimezone(utc.utc)


def parse(raw):
    """A start time from a request, or None. It has to say its own offset."""
    try:
        at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.astimezone(utc.utc).replace(second=0, microsecond=0) if at.tzinfo else None


def why_not(offer, student, at, skip=None, now=None):
    """Why this time can't be booked, or None. Call it holding the teacher's lock."""
    now = now or timezone.now()
    if at is None:
        return "Pick a day and a time first."
    if at < now + timedelta(hours=LEAD_HOURS):
        return f"That's too soon. Pick a time at least {LEAD_HOURS} hours from now."
    if at > now + timedelta(days=FURTHEST_DAYS):
        return f"That's too far off. Lessons can be booked up to {FURTHEST_DAYS} days ahead."
    end = at + timedelta(minutes=offer.minutes)
    if busy([offer.teacher_id], at, end, skip):
        return "Somebody has that time already. Pick another."
    if busy([student.pk], at, end, skip):
        return "You already have a lesson then. Pick another time."
    tz = zone(offer.tz)
    if offer.weekly and tz:
        local = at.astimezone(tz)
        t = local.hour * 60 + local.minute
        if not any(r["d"] == local.weekday() and _hm(r["from"]) <= t and t + offer.minutes <= _hm(r["to"]) for r in offer.weekly):
            return "The teacher doesn't teach then. Pick one of their open times."
    return None
