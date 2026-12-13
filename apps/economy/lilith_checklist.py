"""Lilith: a checklist inside a task, and a due date that has to be a date.

Things' two oldest ideas, and the two this board lacked. Both are about SHOWING
how far along a thing is, and neither is allowed to be worth anything:

  * **A checklist line pays nothing.** The task's own tick pays what it always
    did. A checklist that paid per line would turn "split the chore into twelve"
    into a wage, which is the faucet `test_lilith_taskz` exists to keep shut.
    Finishing every line does not tick the task either: ticking is the member's
    decision, and for a verified task it is Lilith's, from the platform's rows.
  * **How many lines is a per-task VOLUME number**, not a count of things a
    member makes, so it sits off the 3 / 6 / 12 rung on purpose (like the files
    inside one OCC project): Free 12, Premium 24, StatZ 48. A tier says how
    many, never whether, and every tier has a working checklist. Nobody loses a
    line when a number moves: the ceiling only refuses a NEW one.
  * **A due date is parsed, never stored raw.** `due` used to be written as
    whatever string arrived, so "soon" was a 500 on the next read. A date-only
    value is kept at noon UTC so no time zone can move it to the day before.
"""
from datetime import date, datetime, time, timezone as dt_tz

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithCheckItem, LilithTask

MAX_LINES = {"free": 12, "premium": 24, "statz": 48}
TEXT_MAX = 140
DUE_NOTE = ("A due date is the day it needs to be done by. It never pays anything and "
            "never moves a task between lists; it only shows what is late.")
CHECKLIST_NOTE = ("A checklist shows how far along a task is. Its lines pay nothing, and "
                  "finishing them does not tick the task: that is yours to press.")


def max_lines(tier):
    # The owner's tier has no entry: it falls through to StatZ's number.
    return MAX_LINES.get((tier or "free").lower(), MAX_LINES["statz"])


def clean_due(raw):
    """A timezone-aware datetime for a date or an ISO time, None for blank.
    Raises ValueError for anything else, so a screen can say so."""
    if raw is None or raw == "":
        return None
    s = str(raw).strip()
    if not s:
        return None
    d = parse_date(s) if len(s) <= 10 else None
    if d:
        return datetime.combine(d, time(12, 0), tzinfo=dt_tz.utc)
    try:
        dt = parse_datetime(s)
    except ValueError:
        dt = None
    if not dt:
        raise ValueError("That is not a date. Use year-month-day, like 2026-12-31.")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, dt_tz.utc)
    if not (2000 <= dt.year <= 2100):
        raise ValueError("That date is out of range.")
    return dt


def due_day(task):
    """YYYY-MM-DD of the due date as the server holds it (UTC), or None."""
    return task.due.astimezone(dt_tz.utc).date().isoformat() if task.due else None


def overdue(task, today=None):
    """Late means the day has passed and the task is still open. Never for a
    finished or trashed one, and never a made-up lateness for no date."""
    if not task.due or task.done_at or task.bucket == "trash":
        return False
    today = today or timezone.now().astimezone(dt_tz.utc).date()
    return task.due.astimezone(dt_tz.utc).date() < today


def lines_of(task):
    return [{"id": c.pk, "text": c.text, "done": c.done} for c in task.checks.all()]


def summary(task):
    items = list(task.checks.all())
    return {"checklist": [{"id": c.pk, "text": c.text, "done": c.done} for c in items],
            "check_done": sum(1 for c in items if c.done),
            "check_total": len(items)}


def clean_text(raw):
    return " ".join(str(raw or "").split())[:TEXT_MAX]


class LilithCheckListView(APIView):
    """POST /api/economy/lilith/tasks/<id>/checklist/ {text} — add a line."""
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        from .models import membership_for
        t = LilithTask.objects.filter(pk=task_id, user=request.user).first()
        if not t:
            return Response({"detail": "No such task."}, status=404)
        text = clean_text(request.data.get("text"))
        if not text:
            return Response({"detail": "A checklist line needs some words."}, status=400)
        tier = membership_for(request.user).tier
        cap, held = max_lines(tier), t.checks.count()
        if held >= cap:
            return Response({"detail": f"{cap} lines is the most a task's checklist holds on your plan. "
                                       "Everything already on it stays.",
                             "limit": cap, "held": held}, status=status.HTTP_402_PAYMENT_REQUIRED)
        c = LilithCheckItem.objects.create(user=request.user, task=t, text=text, position=held)
        return Response({**summary(t), "added": c.pk}, status=status.HTTP_201_CREATED)


class LilithCheckItemView(APIView):
    """PATCH / DELETE /api/economy/lilith/tasks/<id>/checklist/<item>/"""
    permission_classes = [IsAuthenticated]

    def _own(self, request, task_id, item_id):
        return LilithCheckItem.objects.filter(pk=item_id, task_id=task_id,
                                              user=request.user).select_related("task").first()

    def patch(self, request, task_id, item_id):
        c = self._own(request, task_id, item_id)
        if not c:
            return Response({"detail": "No such line."}, status=404)
        d = request.data
        fields = []
        if "text" in d:
            text = clean_text(d["text"])
            if not text:
                return Response({"detail": "A checklist line needs some words."}, status=400)
            c.text = text
            fields.append("text")
        if "done" in d:
            if not isinstance(d["done"], bool):
                return Response({"detail": "done is true or false."}, status=400)
            c.done = d["done"]
            fields.append("done")
        if fields:
            c.save(update_fields=fields)
        return Response(summary(c.task))

    def delete(self, request, task_id, item_id):
        c = self._own(request, task_id, item_id)
        if not c:
            return Response({"detail": "No such line."}, status=404)
        t = c.task
        c.delete()
        return Response(summary(t))
