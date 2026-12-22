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
from datetime import date, datetime, time, timedelta, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CalendarEvent

MAX_EVENTS_PER_MEMBER = 500
TITLE_MAX = 120
NOTE_MAX = 300
NOTE = ("Your own events are private to you: nobody is told and nobody is invited. Free. "
        f"You can keep up to {MAX_EVENTS_PER_MEMBER}; past that only a new one is held and every one you have stays.")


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
    st = out.get("start_time", existing.start_time if existing else None)
    en = out.get("end_time", existing.end_time if existing else None)
    if en and not st:
        return None, "An end time needs a start time."
    if st and en and en <= st:
        return None, "The end has to be after the start."
    return out, ""


def event_dict(e):
    return {"id": e.id, "title": e.title, "day": e.day.isoformat(),
            "start_time": e.start_time.strftime("%H:%M") if e.start_time else "",
            "end_time": e.end_time.strftime("%H:%M") if e.end_time else "", "note": e.note}


def mine_events(me, start, end, make):
    """The member's own events in the window, as calendar events (`make` is calendarz._ev)."""
    out = []
    for e in CalendarEvent.objects.filter(user=me, day__gte=start, day__lte=end):
        if e.start_time:
            s = timezone.make_aware(datetime.combine(e.day, e.start_time))
            en = timezone.make_aware(datetime.combine(e.day, e.end_time)) if e.end_time else None
            ev = make("mine", e.id, e.title, s, end=en, all_day=False, open_in={"tab": "calendarz", "target": "calendarz"})
        else:
            ev = make("mine", e.id, e.title, e.day, open_in={"tab": "calendarz", "target": "calendarz"})
        ev["note"] = e.note
        ev["mine"] = True
        ev["event_id"] = e.id
        out.append(ev)
    return out


class CalendarEventsView(APIView):
    """GET calendarz/events/ (all of mine) · POST calendarz/events/ {title, day, start_time?, end_time?, note?}"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = CalendarEvent.objects.filter(user=request.user)
        return Response({"events": [event_dict(e) for e in rows], "limit": MAX_EVENTS_PER_MEMBER, "note": NOTE})

    def post(self, request):
        fields, err = clean(request.data)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            if CalendarEvent.objects.filter(user=request.user).count() >= MAX_EVENTS_PER_MEMBER:
                return Response({"detail": f"You already keep {MAX_EVENTS_PER_MEMBER} events, which is as many as one calendar holds. "
                                           "Every one of them stays; delete one to add another."}, status=status.HTTP_402_PAYMENT_REQUIRED)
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
        for k, v in fields.items():
            setattr(e, k, v)
        e.save()
        return Response(event_dict(e))

    def delete(self, request, pk):
        e = self._own(request, pk)
        if not e:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        e.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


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
