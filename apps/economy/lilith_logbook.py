"""Lilith wave 15: the Logbook (against Things) — what you finished, newest first, and a tick you can take back.

**The board reads open and finished tasks apart.** It used to read one list of 500 ordered by `done_at`, and Postgres
sorts an empty `done_at` LAST, so in production a member with 500 finished tasks had every OPEN one cut off the end:
Today came back empty with work still in it. SQLite sorts it first, which is why no test saw it. Open tasks are now read
whole (their number is the plan's), and the Logbook is a page at a time. Every order here says where empty dates go.

**Reopen.** A mis-tap was permanent. Reopening puts a finished task back to do, in Today (or Upcoming if its When date is
still ahead), and it is free. What it does not do:

  * **It takes nothing back and pays nothing again.** What the first tick paid stays paid, and `reopened` marks the task so
    ticking it again pays no 🍥 and no XP, counts toward no combo or clean sweep and keeps no linked routine. Otherwise
    one task ticked and reopened all afternoon would be a wage.
  * **A repeating task stops repeating when it is reopened**, because the tick already made the next one. The copy
    carries the repeat on; two would double it every time.
  * **A task Lilith ticked from the records cannot be reopened.** The thing really happened, and she would tick it again
    on the next look.
  * It needs room under the plan's open tasks, like any task coming back.

**A finished task can go to the Trash** (its bin used to answer with an error every time) and restoring it puts it back
in the Logbook, never back on the to-do list: only Reopen does that.
"""
from django.db.models import F, Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithCheckItem, LilithTask

PAGE = 50
NOTE = ("Newest first. Reopening a task is free and puts it back to do. You keep what it paid, and ticking it again "
        "pays nothing more.")
CANT_VERIFIED = ("Lilith ticked this one from what you really did, so there is nothing to take back. Add a new task to do it again.")
REPEAT_OFF = "The next one is already on your list and keeps repeating, so this one no longer repeats."

# The order open tasks are shown in: soonest due first, no due date last, then newest. Said out loud because the two
# databases disagree about where an empty date goes.
OPEN_ORDER = (F("due").asc(nulls_last=True), "-created_at", "id")


def open_rows(user):
    return LilithTask.objects.filter(user=user, done_at__isnull=True).exclude(bucket="trash")


def done_rows(user):
    return LilithTask.objects.filter(user=user, done_at__isnull=False).exclude(bucket="trash").order_by("-done_at", "-id")


def full(qs):
    return qs.prefetch_related("checks").select_related("project__area", "heading", "area")


def heal(user):
    """An unfinished task filed in the Logbook (adding one with that tab open used to do it) goes to the Inbox."""
    return LilithTask.objects.filter(user=user, bucket="logbook", done_at__isnull=True).update(bucket="inbox")


def search(user, qs, q):
    """Every word somewhere in the title, the note or a checklist line."""
    for w in str(q or "").split()[:8]:
        qs = qs.filter(Q(title__icontains=w) | Q(note__icontains=w) | Q(
            pk__in=LilithCheckItem.objects.filter(user=user, text__icontains=w).values("task_id")))
    return qs


def page(user, offset=0, q=""):
    """(rows, info): one page of the Logbook. One row more than a page is read only to learn whether there is another."""
    qs = done_rows(user)
    found = search(user, qs, q) if q else qs
    rows = list(full(found)[offset:offset + PAGE + 1])
    more = len(rows) > PAGE
    return rows[:PAGE], {"total": qs.count(), "more": more, "next_offset": offset + PAGE if more else None,
                         "page_size": PAGE, "note": NOTE}


def why_not(t):
    """Why this finished task can't be reopened, or None."""
    return CANT_VERIFIED if t.action else None


class LilithLogbookView(APIView):
    """GET /api/economy/lilith/logbook/?offset=&q= — older finished tasks, or the ones that match."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .lilith_taskz import _task_dict
        raw = str(request.query_params.get("offset") or "0")
        if not raw.isascii() or not raw.isdigit() or len(raw) > 9:
            return Response({"detail": "Where to start is a whole number."}, status=400)
        rows, info = page(request.user, int(raw), str(request.query_params.get("q") or "").strip()[:100])
        return Response({"tasks": [_task_dict(t) for t in rows], **info})


class LilithReopenView(APIView):
    """POST /api/economy/lilith/tasks/<id>/reopen/ — take a tick back."""
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        from . import lilith_when as W
        from .lilith_taskz import _task_dict, tier_limits
        from .models import membership_for
        t = full(LilithTask.objects.filter(pk=task_id, user=request.user)).first()
        if not t:
            return Response({"detail": "No such task."}, status=404)
        if t.bucket == "trash":
            return Response({"detail": "It's in the Trash. Move it back first."}, status=400)
        if not t.done_at:
            return Response({"detail": "It's still to do.", "task": _task_dict(t)}, status=400)
        why = why_not(t)
        if why:
            return Response({"detail": why}, status=409)
        cap = tier_limits(membership_for(request.user).tier)["active_tasks"]
        if open_rows(request.user).count() >= cap:
            return Response({"detail": f"{cap} open tasks is this tier's ceiling. Finish or delete one first.", "at_limit": True},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        was_repeating = bool(t.repeat)
        new = {"done_at": None, "reopened": True, "bucket": "upcoming" if t.start and t.start > W.today() else "today",
               "repeat": "", "repeat_after": False, "repeat_until": None, "repeat_times": None}
        if not LilithTask.objects.filter(pk=t.pk, done_at__isnull=False).update(**new):
            return Response({"detail": "It's still to do."}, status=400)
        for k, v in new.items():
            setattr(t, k, v)
        return Response({"task": _task_dict(t), "said": NOTE, **({"repeat_off": REPEAT_OFF} if was_repeating else {})})
