"""Lilith: projects — a name for a group of tasks (Things' projects, without the headings yet).

  * **A container, nothing more.** A project pays nothing, ticks nothing and never moves a task between lists. Finishing
    every task in it does not finish it: marking a project done is the member's press, for the reason a checklist
    finishing does not tick its task. Progress is two counts ("3 of 7 done") and never a percentage or a score: a
    percentage of a list the member chose the size of would be a number a member could make good by splitting tasks.
  * **How many open projects at once is the rung** (Free 3, Premium 6, StatZ 12, owner unlimited), like routines and
    every count of things a member makes. Only a NEW project is refused; a member over the number keeps every one, can
    rename, finish and delete them. A finished project does not count, so finishing one makes room.
  * **Deleting a project keeps its tasks** (`SET_NULL`): the grouping goes, the work stays where it was.
  * **A task belongs to at most one project, and only to one of the member's own.** A foreign or missing id is one
    sentence, so it cannot be used to learn whose projects exist. A repeat's copy stays in the project.
"""
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithProject, LilithTask, membership_for

LIMITS = {"free": 3, "premium": 6, "statz": 12}
NAME_MAX = 60
NOTE = ("A project is a name for a group of tasks. It pays nothing and moves nothing, and finishing its tasks does "
        "not finish it: that is yours to press. Deleting one keeps every task in it.")
NOT_YOURS = "No such project."


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def open_count(user):
    return LilithProject.objects.filter(user=user, done_at__isnull=True).count()


def full(user, tier):
    cap = limit_for(tier)
    if cap is not None and open_count(user) >= cap:
        return (f"{cap} open projects is the most your plan keeps at once. Every one you have stays; "
                "finish or delete one to make room.")
    return None


def project_for(user, raw):
    """The member's own project for a request value, None for blank, or ValueError(NOT_YOURS)."""
    if raw in (None, "", 0, "0"):
        return None
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        raise ValueError(NOT_YOURS)
    p = LilithProject.objects.filter(pk=pk, user=user).first()
    if not p:
        raise ValueError(NOT_YOURS)
    return p


def _counts(user):
    """{project_id: (done, total)} for tasks not in the Trash, in one query."""
    out = {}
    rows = (LilithTask.objects.filter(user=user, project__isnull=False).exclude(bucket="trash")
            .values_list("project_id", "done_at"))
    for pid, done in rows:
        d, t = out.get(pid, (0, 0))
        out[pid] = (d + (1 if done else 0), t + 1)
    return out


def project_dict(p, counts=None):
    done, total = (counts or {}).get(p.pk, (0, 0))
    return {"id": p.pk, "name": p.name, "note": p.note, "done": bool(p.done_at),
            "done_at": p.done_at.isoformat() if p.done_at else None,
            "tasks_done": done, "tasks_total": total}


def serve(user, tier):
    counts = _counts(user)
    return {"projects": [project_dict(p, counts) for p in LilithProject.objects.filter(user=user)],
            "limit": limit_for(tier), "open": open_count(user), "note": NOTE}


def _clean(d, p=None):
    out = {}
    if "name" in d or p is None:
        name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
        if not name:
            raise ValueError("A project needs a name.")
        out["name"] = name
    if "note" in d:
        out["note"] = str(d.get("note") or "").strip()[:500]
    return out


class LilithProjectListView(APIView):
    """GET / POST /api/economy/lilith/projects/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(serve(request.user, membership_for(request.user).tier))

    def post(self, request):
        tier = membership_for(request.user).tier
        try:
            data = _clean(request.data)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        why = full(request.user, tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        p = LilithProject.objects.create(user=request.user, **data)
        return Response(project_dict(p), status=status.HTTP_201_CREATED)


class LilithProjectDetailView(APIView):
    """PATCH / DELETE /api/economy/lilith/projects/<id>/ — rename, note, finish or reopen; delete keeps the tasks."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return LilithProject.objects.filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        p = self._own(request, pk)
        if not p:
            return Response({"detail": NOT_YOURS}, status=404)
        d = request.data
        try:
            data = _clean(d, p)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        for k, v in data.items():
            setattr(p, k, v)
        if "done" in d:
            want = d["done"] in (True, "true", "1", 1)
            if want and not p.done_at:
                p.done_at = timezone.now()
            elif not want and p.done_at:
                why = full(request.user, membership_for(request.user).tier)
                if why:
                    return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
                p.done_at = None
        p.save()
        return Response(project_dict(p, _counts(request.user)))

    def delete(self, request, pk):
        p = self._own(request, pk)
        if not p:
            return Response({"detail": NOT_YOURS}, status=404)
        p.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
