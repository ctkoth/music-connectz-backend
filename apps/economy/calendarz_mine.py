"""CalendarZ wave 1: a member's OWN events, and the calendar as a file (Google Calendar's add-an-event and export).

CalendarZ stores nothing of what other apps own. A member's own event is the one thing it holds itself: a title, a day,
optionally a start and end time, and a note. Three rules:

* **Private and solo.** An event is yours alone. It names no other member, sends nobody an invite and tells nobody
  anything, so there is no consent question and nothing to refuse across the age wall. Deleting the account deletes
  them (CASCADE).
* **Free, and a count is not a tier.** Events are volume, like checklist lines in a task, so the ceiling is the engine's
  (`MAX_EVENTS_PER_MEMBER`), not a rung. It only ever refuses a NEW event, with the number, and never removes one.
* **The file is the same list the screen shows.** `calendarz/export/?file=ics` runs the calendar's own read for the
  window and filters, so a file cannot carry something the member could not see (a hidden birthday stays hidden).
  Text from other apps is escaped, never trusted.
"""
import calendar as _cal
from datetime import date, datetime, time, timedelta, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CalendarEvent, membership_for

MAX_EVENTS_PER_MEMBER = 500
TITLE_MAX = 120
NOTE_MAX = 300
LOCATION_MAX = 120
NOTE = ("Your own events are private to you: nobody is told and nobody is invited. Free. "
        f"You can keep up to {MAX_EVENTS_PER_MEMBER}; past that only a new one is held and every one you have stays.")

# Wave 2: repeating events. One row and a rule; each occurrence is worked out when the calendar is read.
REPEATS = (("daily", "Every day"), ("weekly", "Every week"), ("monthly", "Every month"), ("yearly", "Every year"))
REPEAT_KEYS = tuple(k for k, _ in REPEATS)
MAX_SKIPS = 366          # the engine's bound on days taken out of one series, not a plan's number
MAX_OCCURRENCES = 400    # one event never fills more than this many days of one read
REPEAT_NOTE = ("A repeating event is kept once and shown on each day it falls. 'Every month' on the 31st lands on the last day of a "
               "shorter month, and 'every year' on 29 February lands on the 28th in other years. Taking one day out leaves the "
               "rest, and deleting the event ends the whole series. Free; nobody is told or invited.")


def _anchored(anchor, y, m):
    """The day in year y / month m that follows `anchor`'s day-of-month, clamped to the month's end (never drifting)."""
    return date(y, m, min(anchor.day, _cal.monthrange(y, m)[1]))


def is_occurrence(e, d):
    """Whether `d` is one of the days the series falls on (before skips and the end date)."""
    if d < e.day:
        return False
    r = e.repeat
    if not r:
        return d == e.day
    if r == "daily":
        return True
    if r == "weekly":
        return (d - e.day).days % 7 == 0
    if r == "monthly":
        return d == _anchored(e.day, d.year, d.month)
    if r == "yearly":
        return d.month == e.day.month and d == _anchored(e.day, d.year, d.month)
    return False


def occurrences(e, start, end):
    """Every day the event falls on inside [start, end], skips and the end date applied, at most MAX_OCCURRENCES."""
    last = min(end, e.repeat_until) if e.repeat_until else end
    first = max(start, e.day)
    if first > last:
        return []
    skips = set(e.skips or [])
    out = []
    if not e.repeat:
        return [e.day] if first <= e.day <= last and e.day.isoformat() not in skips else []
    d = first
    if e.repeat == "daily":
        while d <= last and len(out) < MAX_OCCURRENCES:
            if d.isoformat() not in skips:
                out.append(d)
            d += timedelta(days=1)
    elif e.repeat == "weekly":
        d = e.day + timedelta(days=7 * max(0, -(-(first - e.day).days // 7)))
        while d <= last and len(out) < MAX_OCCURRENCES:
            if d.isoformat() not in skips:
                out.append(d)
            d += timedelta(days=7)
    elif e.repeat == "monthly":
        y, m = first.year, first.month
        while date(y, m, 1) <= last and len(out) < MAX_OCCURRENCES:
            d = _anchored(e.day, y, m)
            if first <= d <= last and d.isoformat() not in skips:
                out.append(d)
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    else:                                   # yearly
        for y in range(first.year, last.year + 1):
            d = _anchored(e.day, y, e.day.month)
            if first <= d <= last and d.isoformat() not in skips:
                out.append(d)
            if len(out) >= MAX_OCCURRENCES:
                break
    return out


def clean(data, existing=None):
    """-> (fields, error). Only the keys present are read, so an edit can change one thing."""
    out = {}
    if "title" in data or existing is None:
        t = " ".join(str(data.get("title", "")).split())
        if not t:
            return None, "Give the event a title."
        if len(t) > TITLE_MAX:
            return None, f"A title is at most {TITLE_MAX} characters."
        out["title"] = t
    if "day" in data or existing is None:
        try:
            d = date.fromisoformat(str(data.get("day", ""))[:10])
        except ValueError:
            return None, "Pick a real day."
        if not 2000 <= d.year <= 2100:
            return None, "Pick a day between 2000 and 2100."
        out["day"] = d
    for key in ("start_time", "end_time"):
        if key in data:
            v = str(data.get(key) or "").strip()
            if not v:
                out[key] = None
            else:
                try:
                    out[key] = time.fromisoformat(v[:5])
                except ValueError:
                    return None, "Times look like 14:30."
    if "note" in data:
        n = str(data.get("note") or "").strip()
        if len(n) > NOTE_MAX:
            return None, f"A note is at most {NOTE_MAX} characters."
        out["note"] = n
    if "location" in data:
        loc = " ".join(str(data.get("location") or "").replace("<", " ").replace(">", " ").split())
        if len(loc) > LOCATION_MAX:
            return None, f"A place is at most {LOCATION_MAX} characters."
        out["location"] = loc
    if "repeat" in data:
        r = str(data.get("repeat") or "").strip().lower()
        if r and r not in REPEAT_KEYS:
            return None, "Repeat is every day, week, month or year, or not at all."
        out["repeat"] = r
    if "repeat_until" in data:
        v = str(data.get("repeat_until") or "").strip()
        if not v:
            out["repeat_until"] = None
        else:
            try:
                u = date.fromisoformat(v[:10])
            except ValueError:
                return None, "Pick a real end day for the repeat."
            if not 2000 <= u.year <= 2100:
                return None, "Pick an end day between 2000 and 2100."
            out["repeat_until"] = u
    if "remind" in data:
        try:
            from .calendarz_remind import clean_remind
            out["remind"] = clean_remind(data.get("remind"))
        except ValueError as e:
            return None, str(e)
    if out.get("repeat") == "":
        out["repeat_until"] = None       # no repeat, so no end to it and nothing taken out of it
        out["skips"] = []
    rep = out.get("repeat", existing.repeat if existing else "")
    until = out.get("repeat_until", existing.repeat_until if existing else None)
    first_day = out.get("day", existing.day if existing else None)
    if until and not rep:
        return None, "An end day belongs to a repeating event. Choose how it repeats first."
    if until and first_day and until < first_day:
        return None, "The repeat cannot end before the event starts."
    st = out.get("start_time", existing.start_time if existing else None)
    en = out.get("end_time", existing.end_time if existing else None)
    if en and not st:
        return None, "An end time needs a start time."
    if st and en and en <= st:
        return None, "The end has to be after the start."
    from .calendarz_remind import combo_problem
    why = combo_problem(out.get("remind", existing.remind if existing else ""), st)
    if why:
        return None, why
    return out, ""


def event_dict(e):
    return {"id": e.id, "title": e.title, "day": e.day.isoformat(),
            "start_time": e.start_time.strftime("%H:%M") if e.start_time else "",
            "end_time": e.end_time.strftime("%H:%M") if e.end_time else "", "note": e.note, "location": e.location,
            "repeat": e.repeat, "repeat_until": e.repeat_until.isoformat() if e.repeat_until else "",
            "skips": sorted(e.skips or []), "remind": e.remind}


def mine_events(me, start, end, make):
    """The member's own events in the window, as calendar events (`make` is calendarz._ev). A repeating one is
    worked out here, one calendar event per day it falls on, each carrying `occurrence` so a single day can be taken out."""
    from django.db.models import Q
    out = []
    rows = CalendarEvent.objects.filter(user=me, day__lte=end).filter(Q(day__gte=start) | ~Q(repeat=""))
    for e in rows:
        for d in occurrences(e, start, end):
            ident = f"{e.id}:{d.isoformat()}" if e.repeat else e.id
            if e.start_time:
                s = timezone.make_aware(datetime.combine(d, e.start_time))
                en = timezone.make_aware(datetime.combine(d, e.end_time)) if e.end_time else None
                ev = make("mine", ident, e.title, s, end=en, all_day=False, open_in={"tab": "calendarz", "target": "calendarz"})
            else:
                ev = make("mine", ident, e.title, d, open_in={"tab": "calendarz", "target": "calendarz"})
            ev["note"] = e.note
            ev["location"] = e.location
            ev["mine"] = True
            ev["event_id"] = e.id
            if e.remind:
                from .calendarz_remind import alarm_seconds
                ev["remind"] = e.remind
                ev["alarm_seconds"] = alarm_seconds(e, d)
            if e.repeat:
                ev["repeat"] = e.repeat
                ev["occurrence"] = d.isoformat()
                ev["series_day"] = e.day.isoformat()          # where the series starts, so an edit never moves it to this day
                ev["repeat_until"] = e.repeat_until.isoformat() if e.repeat_until else ""
            out.append(ev)
    return out


class CalendarEventsView(APIView):
    """GET calendarz/events/ (all of mine) · POST calendarz/events/ {title, day, start_time?, end_time?, note?}"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from . import calendarz_remind as R
        rows = CalendarEvent.objects.filter(user=request.user)
        tier = membership_for(request.user).tier
        return Response({"events": [event_dict(e) for e in rows], "limit": MAX_EVENTS_PER_MEMBER, "note": NOTE,
                         "repeats": [{"key": k, "label": l} for k, l in REPEATS], "repeat_note": REPEAT_NOTE,
                         "reminds": [{"key": k, "label": l} for k, l in R.REMINDS], "remind_note": R.REMIND_NOTE,
                         "reminding": R.reminding_count(request.user), "remind_limit": R.limit_for(tier)})

    def post(self, request):
        fields, err = clean(request.data)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            if CalendarEvent.objects.filter(user=request.user).count() >= MAX_EVENTS_PER_MEMBER:
                return Response({"detail": f"You already keep {MAX_EVENTS_PER_MEMBER} events, which is as many as one calendar holds. "
                                           "Every one of them stays; delete one to add another."}, status=status.HTTP_402_PAYMENT_REQUIRED)
            if fields.get("remind"):
                from .calendarz_remind import may_remind
                full = may_remind(request.user, membership_for(request.user).tier)
                if full:
                    return Response({"detail": full, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
            e = CalendarEvent.objects.create(user=request.user, **fields)
        return Response(event_dict(e), status=status.HTTP_201_CREATED)


class CalendarEventView(APIView):
    """PATCH / DELETE calendarz/events/<id>/ — somebody else's id is a 404, so ids cannot be probed."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return CalendarEvent.objects.filter(user=request.user, pk=pk).first()

    def patch(self, request, pk):
        e = self._own(request, pk)
        if not e:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        fields, err = clean(request.data, existing=e)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        if fields.get("remind") and not e.remind:        # only a NEW reminder meets the ceiling
            from .calendarz_remind import may_remind
            full = may_remind(request.user, membership_for(request.user).tier)
            if full:
                return Response({"detail": full, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        if any(k in fields and fields[k] != getattr(e, k) for k in ("remind", "day", "start_time", "repeat")):
            e.reminded_for = None                         # an explicit change to when it fires may fire again; a retitle never does
        for k, v in fields.items():
            setattr(e, k, v)
        if e.repeat and ("repeat" in fields or "day" in fields):
            e.skips = [x for x in (e.skips or []) if _valid_skip(e, x)]   # a day the new rule no longer lands on is not a skip
        e.save()
        return Response(event_dict(e))

    def delete(self, request, pk):
        e = self._own(request, pk)
        if not e:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        e.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _valid_skip(e, iso):
    try:
        return is_occurrence(e, date.fromisoformat(str(iso)[:10]))
    except ValueError:
        return False


class CalendarEventSkipView(APIView):
    """POST calendarz/events/<id>/skip/ {day, skip?: true|false} — take one day out of a repeating event, or put it back.
    The day must be one the series really falls on, so a request cannot invent a skip. Somebody else's id is a 404."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        e = CalendarEvent.objects.filter(user=request.user, pk=pk).first()
        if not e:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        if not e.repeat:
            return Response({"detail": "Only a repeating event has days to take out. Delete this one instead."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            d = date.fromisoformat(str(request.data.get("day", ""))[:10])
        except ValueError:
            return Response({"detail": "Pick a real day."}, status=status.HTTP_400_BAD_REQUEST)
        if not is_occurrence(e, d) or (e.repeat_until and d > e.repeat_until):
            return Response({"detail": "The event does not fall on that day."}, status=status.HTTP_400_BAD_REQUEST)
        want = request.data.get("skip", True)
        if not isinstance(want, bool):
            return Response({"detail": "Say whether to take the day out (true) or put it back (false)."},
                            status=status.HTTP_400_BAD_REQUEST)
        skips = [x for x in (e.skips or []) if x != d.isoformat()]
        if want:
            if len(skips) >= MAX_SKIPS:
                return Response({"detail": f"A series holds at most {MAX_SKIPS} days taken out. Every one of them stays; "
                                           "end the repeat and start a new event instead."}, status=status.HTTP_400_BAD_REQUEST)
            skips.append(d.isoformat())
        e.skips = sorted(skips)
        e.save(update_fields=["skips"])
        return Response(event_dict(e))


def _esc(s):
    s = str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _fold(line):
    """RFC 5545: lines over 75 octets continue on the next line after one space."""
    if len(line.encode("utf-8")) <= 75:
        return line
    parts, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur)
            cur = b""
        cur += b
    parts.append(cur)
    return "\r\n ".join(p.decode("utf-8") for p in parts)


def _duration(sec):
    """An RFC 5545 duration for an offset from the event's start (negative = before)."""
    sign, sec = ("-", -sec) if sec < 0 else ("", sec)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    out = f"{sign}P" + (f"{d}D" if d else "")
    if h or m or not d:
        out += "T" + (f"{h}H" if h else "") + (f"{m}M" if m else "") + ("0S" if not h and not m else "")
    return out


def to_ics(events, stamp=None):
    stamp = (stamp or timezone.now()).astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Music ConnectZ//CalendarZ//EN", "CALSCALE:GREGORIAN"]
    for e in events:
        lines += ["BEGIN:VEVENT", f"UID:{_esc(e['id'])}@musicconnectz.net", f"DTSTAMP:{stamp}"]
        if e.get("all_day"):
            d = date.fromisoformat(str(e["start"])[:10])
            lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        else:
            s = datetime.fromisoformat(e["start"]).astimezone(dt_timezone.utc)
            lines.append(f"DTSTART:{s:%Y%m%dT%H%M%SZ}")
            if e.get("end"):
                lines.append(f"DTEND:{datetime.fromisoformat(e['end']).astimezone(dt_timezone.utc):%Y%m%dT%H%M%SZ}")
        lines.append(f"SUMMARY:{_esc(e['title'])}")
        desc = " · ".join(x for x in [e.get("note", ""), ", ".join(f"@{w}" for w in e.get("who", []))] if x)
        if desc:
            lines.append(f"DESCRIPTION:{_esc(desc)}")
        if e.get("location"):
            lines.append(f"LOCATION:{_esc(e['location'])}")
        if e.get("alarm_seconds") is not None:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(e['title'])}",
                      f"TRIGGER;RELATED=START:{_duration(e['alarm_seconds'])}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


class CalendarExportView(APIView):
    """GET calendarz/export/?file=ics&from=&to=&sources=&q=&member=&group= -> {filename, content_type, text, count}.
    The parameter is `file`, never `format` (DRF answers 404 to a renderer it lacks)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.query_params.get("file", "ics") != "ics":
            return Response({"detail": "Only .ics is offered."}, status=status.HTTP_400_BAD_REQUEST)
        from .calendarz import CalendarView
        data = CalendarView().get(request).data
        events = data["events"]
        return Response({"filename": f"calendarz-{data['from']}-to-{data['to']}.ics", "content_type": "text/calendar",
                         "text": to_ics(events), "count": len(events), "cut": data["cut"]})
