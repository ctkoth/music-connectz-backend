"""Shared routines: a member puts one of their routines up for others to copy (Jefit's community routines).

Opt-in per routine (`BodieZRoutine.published_at`), and what is shared is said before the switch: the title, the description, the
lifts with their sets and reps, and the author's handle. **Never the weights**: a weight is a fact about the author's body, and
copying 100 kg is not a plan for anybody else. A copy is an ordinary routine of the copier's own (`source="shared"`, a label
like every source), editable through the same designer, and it opens with the copier's own last weights in the logger.

Four lines hold it:

- **Same age group only, and blocks hide both ways.** A shared routine names its author, so the list follows `may_contact`'s
  wall (a known minor sees minors' routines, everybody else sees adults'), and a member either side of a block never appears.
- **A lift the copier cannot see is left out and NAMED.** An author's custom exercise is theirs; it is not copied and the copy
  says which lifts did not come across. A superset whose partner did not come across loses its label (`valid_groups`).
- **The count is derived, never stored.** "Copied by N" is distinct OTHER members whose routine points here. It pays nothing and
  ranks a list, which is all it does: a number a second account can move must buy nothing, and this buys nothing.
- **It is text a stranger reads**, so every row carries `report` (`routine:<id>`) for the existing moderation queue.

Free; nothing is spent or earned.
"""
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BodieZAccess, BodieZExercise, BodieZRoutine, blocked_user_ids, is_minor, minor_user_ids
from .superset import valid_groups

SHARE_NOTE = ("Publishing shows members in your age group your handle, this routine's title and note, and its lifts with sets "
              "and reps — never your weights. A lift you made yourself isn't included. Take it down any time; copies already "
              "made stay theirs.")
COPY_NOTE = ("A copy is your own routine: edit it like any other. Weights aren't copied — the logger starts on yours. "
             "Copying is free.")
PAGE = 20
SCAN = 500          # newest shared routines read per request before the age wall and filters; enough for a long while
SORTS = ("popular", "new")


def _lib(user, routines):
    """{exercise id: exercise} for the lifts this member can see, across every routine asked about (one query)."""
    ids = {e.get("exercise_id") for r in routines for e in (r.exercises or []) if isinstance(e, dict)}
    return {e.id: e for e in BodieZExercise.objects.visible(user).filter(id__in=[i for i in ids if isinstance(i, int)])}


def _row(r, lib, access, copies):
    from .bodiez import accessible
    lifts, left_out = [], 0
    for e in r.exercises or []:
        ex = lib.get(e.get("exercise_id")) if isinstance(e, dict) else None
        if ex is None or ex.created_by_id:          # an author's own exercise is theirs, never shared
            left_out += 1
            continue
        lifts.append({"exercise_id": ex.id, "name": ex.name, "muscle_group": ex.muscle_group,
                      "sets": e.get("sets"), "reps": e.get("reps"), "group": e.get("group") or "",
                      "accessible": accessible(ex, access)})
    return {"id": r.id, "title": r.title, "description": r.description, "goal": r.goal,
            "author": r.user.username, "published_at": r.published_at.isoformat(), "copies": copies,
            "lifts": lifts, "left_out": left_out, "report": f"routine:{r.id}",
            "cant_do": sum(1 for x in lifts if not x["accessible"])}


class BodieZRoutinePublishView(APIView):
    """POST /bodiez/routines/<id>/publish/ lists one of your routines for others; DELETE takes it down. GET says what it shows.

    Not the share CODE (`bodiez.BodieZRoutineShareView`), which hands one routine to one person who pastes it; this is the
    browse list everybody in your age group sees."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return BodieZRoutine.objects.filter(id=pk, user=request.user).first()

    def get(self, request, pk):
        r = self._own(request, pk)
        if r is None:
            return Response({"detail": "Routine not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"published": r.published_at is not None, "note": SHARE_NOTE,
                         "copies": r.copies.exclude(user=request.user).values("user").distinct().count()})

    def post(self, request, pk):
        r = self._own(request, pk)
        if r is None:
            return Response({"detail": "Routine not found."}, status=status.HTTP_404_NOT_FOUND)
        library = BodieZExercise.objects.filter(
            created_by__isnull=True, id__in=[e.get("exercise_id") for e in (r.exercises or []) if isinstance(e, dict)])
        if not library.exists():
            return Response({"detail": "Add a lift from the library first — a routine of only your own exercises has nothing to share."},
                            status=status.HTTP_400_BAD_REQUEST)
        if r.published_at is None:
            BodieZRoutine.objects.filter(id=r.id).update(published_at=timezone.now())   # .update: sharing is not an edit
        return Response({"published": True, "note": SHARE_NOTE})

    def delete(self, request, pk):
        r = self._own(request, pk)
        if r is None:
            return Response({"detail": "Routine not found."}, status=status.HTTP_404_NOT_FOUND)
        BodieZRoutine.objects.filter(id=r.id).update(published_at=None)
        return Response({"published": False, "note": SHARE_NOTE})


def _visible_shared(user):
    """Shared routines this member may see, newest first: not their own, nobody either side of a block, same age group."""
    blocked = blocked_user_ids(user)
    qs = (BodieZRoutine.objects.filter(published_at__isnull=False).exclude(user=user).exclude(user_id__in=blocked)
          .select_related("user").order_by("-published_at")[:SCAN])
    rows = list(qs)
    minors = minor_user_ids({r.user_id for r in rows})
    me_minor = is_minor(user)
    return [r for r in rows if (r.user_id in minors) == me_minor]


class BodieZSharedRoutinesView(APIView):
    """GET /bodiez/routines/shared/?q=&muscle=&goal=&sort=popular|new&offset= — routines other members shared."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = _visible_shared(request.user)
        # "Copied by N": distinct OTHER members whose routine points here (one query). The author copying their own is not one.
        copiers = {}
        for src_id, uid in (BodieZRoutine.objects.filter(copied_from_id__in=[r.id for r in rows])
                            .values_list("copied_from_id", "user_id").distinct()):
            copiers.setdefault(src_id, set()).add(uid)
        lib = _lib(request.user, rows)
        access = BodieZAccess.objects.filter(user=request.user).first()
        out = [_row(r, lib, access, len(copiers.get(r.id, set()) - {r.user_id})) for r in rows]
        out = [x for x in out if x["lifts"]]
        q = str(request.query_params.get("q") or "").strip().lower()[:80]
        if q:
            out = [x for x in out if q in x["title"].lower() or q in x["description"].lower() or q in x["author"].lower()
                   or any(q in lift["name"].lower() for lift in x["lifts"])]
        muscle = str(request.query_params.get("muscle") or "").strip()
        if muscle:
            out = [x for x in out if any(lift["muscle_group"] == muscle for lift in x["lifts"])]
        goal = str(request.query_params.get("goal") or "").strip()
        if goal:
            out = [x for x in out if x["goal"] == goal]
        sort = request.query_params.get("sort") if request.query_params.get("sort") in SORTS else "popular"
        if sort == "popular":
            out.sort(key=lambda x: -x["copies"])   # stable sort: newest first within a count
        try:
            offset = max(0, int(request.query_params.get("offset") or 0))
        except ValueError:
            offset = 0
        return Response({"routines": out[offset:offset + PAGE], "total": len(out), "offset": offset, "page": PAGE,
                         "sort": sort, "copy_note": COPY_NOTE, "share_note": SHARE_NOTE})


class BodieZSharedCopyView(APIView):
    """POST /bodiez/routines/shared/<id>/copy/ — copy a shared routine into your own. Weights are not copied."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from .bodiez import _routine_dict
        src = next((r for r in _visible_shared(request.user) if r.id == pk), None)
        if src is None:
            mine = BodieZRoutine.objects.filter(id=pk, user=request.user).exists()
            return Response({"detail": "That routine is already yours." if mine else "That routine isn't shared any more."},
                            status=status.HTTP_400_BAD_REQUEST if mine else status.HTTP_404_NOT_FOUND)
        lib = _lib(request.user, [src])
        rows, left = [], []
        for e in src.exercises or []:
            if not isinstance(e, dict):
                continue
            ex = lib.get(e.get("exercise_id"))
            if ex is None or ex.created_by_id:
                left.append("one of their own exercises")
                continue
            row = {k: e[k] for k in ("exercise_id", "sets", "reps", "group") if k in e and e[k] not in (None, "")}
            rows.append(row)
        if not rows:
            return Response({"detail": "Nothing in that routine can be copied — every lift is one the author made."},
                            status=status.HTTP_400_BAD_REQUEST)
        rows = [dict(r, order=i) for i, r in enumerate(valid_groups(rows))]
        copy = BodieZRoutine.objects.create(user=request.user, title=src.title[:80], description=src.description[:200],
                                            exercises=rows, goal=src.goal, source="shared", copied_from=src)
        d = _routine_dict(copy)
        d["copied_from"] = {"id": src.id, "author": src.user.username}
        d["left_out"] = len(left)
        d["note"] = COPY_NOTE
        return Response(d, status=status.HTTP_201_CREATED)
