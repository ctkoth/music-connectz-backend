"""BodieZ wave: a note that stays with a lift, and a calendar of the days you trained (Jefit / Strong).

* **A lift note** (`BodieZLiftNote`, one per member per lift): the thing you want to see the next time the lift comes up —
  "seat at 4", "left knee, go lighter", "grip wider". `GET bodiez/lift-notes/` serves them all as `{exercise_id: text}` so
  the logger reads once for every card; `PUT bodiez/exercises/<id>/note/ {text}` sets one and a blank clears it. Plain text,
  `NOTE_MAX` characters, private (own rows only), free at every tier. It is volume inside one lift, not a count of things
  a member makes, so it has no rung — like checklist lines in a Lilith task. It scores nothing and is read by nothing else.
  A member may only note a lift they can see (the library or their own custom ones).
* **The calendar** (`GET bodiez/calendar/?month=YYYY-MM`): for each day of the month that has a FINISHED session, how many
  sessions and sets, and the nearest other months that have any (so history can be walked). Counts of what was logged,
  never a verdict: a day with no mark is a day nothing was logged, not a day missed. Days are the server's UTC date, said
  on the screen, and a junk month is a 400 rather than "this month".
"""
import calendar as _cal
from datetime import date

from django.db.models import Count
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BodieZExercise, BodieZLiftNote, BodieZSession, BodieZSet

NOTE_MAX = 500
NOTE_NOTE = ("A note stays with this lift and shows the next time it comes up. Only you can see it, and it never "
             "changes a score. Free.")
CALENDAR_NOTE = ("Each mark is a day you finished a workout, with how many sessions and sets. A day with no mark is a "
                 "day nothing was logged — not a day missed. Days are by the server's clock (UTC).")


class BodieZLiftNotesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = BodieZLiftNote.objects.filter(user=request.user).values_list("exercise_id", "text")
        return Response({"notes": {str(i): t for i, t in rows}, "max": NOTE_MAX, "note": NOTE_NOTE})


class BodieZLiftNoteView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, exercise_id):
        ex = BodieZExercise.objects.visible(request.user).filter(pk=exercise_id).first()
        if not ex:
            return Response({"detail": "No such lift."}, status=404)
        text = str(request.data.get("text") or "").strip()
        if len(text) > NOTE_MAX:
            return Response({"detail": f"A lift note holds up to {NOTE_MAX} characters; this one is {len(text)}.",
                             "max": NOTE_MAX}, status=400)
        if not text:
            BodieZLiftNote.objects.filter(user=request.user, exercise=ex).delete()
            return Response({"exercise_id": ex.pk, "text": ""})
        BodieZLiftNote.objects.update_or_create(user=request.user, exercise=ex, defaults={"text": text})
        return Response({"exercise_id": ex.pk, "text": text})


def _month(raw):
    if not raw:
        n = timezone.now()
        return n.year, n.month
    try:
        y, m = str(raw).split("-")
        y, m = int(y), int(m)
        date(y, m, 1)
        if not 2000 <= y <= 2100:
            raise ValueError
        return y, m
    except (ValueError, TypeError):
        raise ValueError("Month is YYYY-MM.")


class BodieZCalendarView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            y, m = _month(request.query_params.get("month"))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        first, last = date(y, m, 1), date(y, m, _cal.monthrange(y, m)[1])
        done = BodieZSession.objects.filter(user=request.user, ended_at__isnull=False)
        in_month = done.filter(started_at__date__gte=first, started_at__date__lte=last)
        days = {}
        for sid, d in in_month.values_list("id", "started_at"):
            days.setdefault(d.date().isoformat(), {"day": d.date().isoformat(), "sessions": 0, "sets": 0})["sessions"] += 1
        per = (BodieZSet.objects.filter(session__in=in_month).exclude(kind="warmup")
               .values("session_id", "session__started_at").annotate(n=Count("id")))
        for r in per:
            k = r["session__started_at"].date().isoformat()
            if k in days:
                days[k]["sets"] += r["n"]
        before = done.filter(started_at__date__lt=first).order_by("-started_at").values_list("started_at", flat=True).first()
        after = done.filter(started_at__date__gt=last).order_by("started_at").values_list("started_at", flat=True).first()
        fmt = lambda d: d.strftime("%Y-%m") if d else None
        return Response({
            "month": f"{y:04d}-{m:02d}", "first_weekday": first.weekday(), "days_in_month": last.day,
            "days": sorted(days.values(), key=lambda x: x["day"]),
            "sessions": sum(x["sessions"] for x in days.values()), "days_trained": len(days),
            "prev": fmt(before), "next": fmt(after), "note": CALENDAR_NOTE,
        })
