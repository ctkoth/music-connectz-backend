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
  * **Headings (wave 7)** are named sections inside one project, in the order they were made, which the member may change one step up or down. A heading is a label and
    nothing else: it pays nothing, ticks nothing and a task under it keeps its own list. At most `MAX_HEADINGS` (12) a
    project, the engine's bound like checklist lines (volume inside one project, not a count of things on the rung).
    Deleting a heading keeps its tasks (they fall back under the project); a task that leaves a project, or moves to
    another, leaves its heading too, and a heading of another project (or another member) is one sentence, "No such heading."
  * **Areas (wave 8)** are named areas of life above projects ("Work", "Health"). A label and nothing else: pays nothing,
    ticks nothing, moves no task. How many is the rung (Free 3, Premium 6, StatZ 12, owner unlimited); only a NEW area is
    refused. A project is in at most one of the member's own areas ("No such area." otherwise); deleting an area keeps
    every project and task in it.
"""
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithArea, LilithHeading, LilithProject, LilithTask, membership_for

LIMITS = {"free": 3, "premium": 6, "statz": 12}
NAME_MAX = 60
NOTE = ("A project is a name for a group of tasks. It pays nothing and moves nothing, and finishing its tasks does "
        "not finish it: that is yours to press. Deleting one keeps every task in it.")
NOT_YOURS = "No such project."
NOT_HEADING = "No such heading."
MAX_HEADINGS = 12
NOT_AREA = "No such area."
AREA_NOTE = ("An area is a part of your life that projects belong to, like Work or Health. It pays nothing and moves "
             "nothing; deleting one keeps every project and task in it.")
HEADING_NOTE = ("A heading is a section inside a project. It pays nothing and moves nothing; deleting one keeps its tasks.")


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def area_count(user):
    return LilithArea.objects.filter(user=user).count()


def area_full(user, tier):
    cap = limit_for(tier)
    if cap is not None and area_count(user) >= cap:
        return (f"{cap} areas is the most your plan keeps. Every one you have stays; delete one to make room.")
    return None


def area_for(user, raw):
    if raw in (None, "", 0, "0"):
        return None
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        raise ValueError(NOT_AREA)
    a = LilithArea.objects.filter(pk=pk, user=user).first()
    if not a:
        raise ValueError(NOT_AREA)
    return a


IN_PROJECT = "A task in a project sits in the project's area. Move the project to another area, or take the task out of it."


def apply_area(task, d, user):
    """Wave 11: a task directly in an area. Returns a sentence when refused, else None; adds nothing
    to `fields` itself (callers always save area with project)."""
    if task.project_id:
        task.area = None            # the project decides; a stale direct area is never kept
        if d.get("area") not in (None, "", 0, "0") and "area" in d:
            return IN_PROJECT
        return None
    if "area" in d:
        try:
            task.area = area_for(user, d["area"])
        except ValueError as e:
            return str(e)
    return None


def effective_area(task):
    """(area id, area name, direct?) for a task row."""
    if task.project_id and task.project.area_id:
        return task.project.area_id, task.project.area.name, False
    if task.area_id:
        return task.area_id, task.area.name, True
    return None, "", False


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


def heading_for(user, project, raw):
    """The heading (of THIS project, the member's) for a request value, None for blank, or ValueError(NOT_HEADING)."""
    if raw in (None, "", 0, "0"):
        return None
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        raise ValueError(NOT_HEADING)
    if not project:
        raise ValueError("Put the task in a project before choosing a heading.")
    h = LilithHeading.objects.filter(pk=pk, user=user, project=project).first()
    if not h:
        raise ValueError(NOT_HEADING)
    return h


def settle_heading(task):
    """A task keeps its heading only while it is in that heading's project."""
    if task.heading_id and (not task.project_id or task.heading.project_id != task.project_id):
        task.heading = None


def _counts(user):
    """{project_id: (done, total)} for tasks not in the Trash, in one query."""
    out = {}
    rows = (LilithTask.objects.filter(user=user, project__isnull=False).exclude(bucket="trash")
            .values_list("project_id", "done_at"))
    for pid, done in rows:
        d, t = out.get(pid, (0, 0))
        out[pid] = (d + (1 if done else 0), t + 1)
    return out


def _heading_counts(user):
    out = {}
    for hid, done in (LilithTask.objects.filter(user=user, heading__isnull=False).exclude(bucket="trash")
                      .values_list("heading_id", "done_at")):
        d, t = out.get(hid, (0, 0))
        out[hid] = (d + (1 if done else 0), t + 1)
    return out


def heading_dict(h, hc=None):
    done, total = (hc or {}).get(h.pk, (0, 0))
    return {"id": h.pk, "project": h.project_id, "name": h.name, "tasks_done": done, "tasks_total": total}


def project_dict(p, counts=None, headings=None, hc=None):
    done, total = (counts or {}).get(p.pk, (0, 0))
    return {"headings": [heading_dict(h, hc) for h in (headings or {}).get(p.pk, [])],
            "headings_note": HEADING_NOTE, "headings_max": MAX_HEADINGS,
            "id": p.pk, "area": p.area_id, "name": p.name, "note": p.note, "done": bool(p.done_at),
            "done_at": p.done_at.isoformat() if p.done_at else None,
            "tasks_done": done, "tasks_total": total}


def serve(user, tier):
    counts = _counts(user)
    hc = _heading_counts(user)
    heads = {}
    for h in LilithHeading.objects.filter(user=user):
        heads.setdefault(h.project_id, []).append(h)
    return {"projects": [project_dict(p, counts, heads, hc) for p in LilithProject.objects.filter(user=user)],
            "areas": [{"id": a.pk, "name": a.name} for a in LilithArea.objects.filter(user=user)],
            "areas_note": AREA_NOTE, "areas_limit": limit_for(tier),
            "limit": limit_for(tier), "open": open_count(user), "note": NOTE}


def _clean(d, p=None, user=None):
    out = {}
    if "area" in d and user is not None:
        out["area"] = area_for(user, d.get("area"))
    if "name" in d or p is None:
        name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
        if not name:
            raise ValueError("A project needs a name.")
        out["name"] = name
    if "note" in d:
        out["note"] = str(d.get("note") or "").strip()[:500]
    return out


def _one(user, p):
    heads = {p.pk: list(p.headings.all())}
    return project_dict(p, _counts(user), heads, _heading_counts(user))


def _heading_name(d):
    name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
    if not name:
        raise ValueError("A heading needs a name.")
    return name


class LilithHeadingListView(APIView):
    """POST /api/economy/lilith/projects/<id>/headings/ — add a heading to one of the member's projects."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        p = LilithProject.objects.filter(pk=pk, user=request.user).first()
        if not p:
            return Response({"detail": NOT_YOURS}, status=404)
        try:
            name = _heading_name(request.data)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        n = p.headings.count()
        if n >= MAX_HEADINGS:
            return Response({"detail": f"{MAX_HEADINGS} headings is the most one project holds. Every one stays; "
                                       "delete one to add another.", "at_limit": True},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        h = LilithHeading.objects.create(user=request.user, project=p, name=name, position=n)
        return Response(heading_dict(h), status=status.HTTP_201_CREATED)


class LilithHeadingDetailView(APIView):
    """PATCH / DELETE /api/economy/lilith/headings/<id>/ — rename; delete keeps the tasks."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return LilithHeading.objects.filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        h = self._own(request, pk)
        if not h:
            return Response({"detail": NOT_HEADING}, status=404)
        if "move" in request.data:
            return self._move(request, h)
        try:
            h.name = _heading_name(request.data)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        h.save(update_fields=["name"])
        return Response(heading_dict(h, _heading_counts(request.user)))

    def _move(self, request, h):
        """Move one step up or down among the project's headings, renumbering 0..n-1 so ties never linger."""
        way = request.data.get("move")
        if way not in ("up", "down"):
            return Response({"detail": "Move a heading up or down."}, status=400)
        rows = list(LilithHeading.objects.filter(project=h.project_id).order_by("position", "id"))
        i = next(k for k, r in enumerate(rows) if r.pk == h.pk)
        j = i - 1 if way == "up" else i + 1
        if 0 <= j < len(rows):
            rows[i], rows[j] = rows[j], rows[i]
        for k, r in enumerate(rows):
            if r.position != k:
                LilithHeading.objects.filter(pk=r.pk).update(position=k)
        hc = _heading_counts(request.user)
        return Response({"headings": [heading_dict(r, hc) for r in LilithHeading.objects.filter(project=h.project_id)]})

    def delete(self, request, pk):
        h = self._own(request, pk)
        if not h:
            return Response({"detail": NOT_HEADING}, status=404)
        h.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LilithProjectListView(APIView):
    """GET / POST /api/economy/lilith/projects/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(serve(request.user, membership_for(request.user).tier))

    def post(self, request):
        tier = membership_for(request.user).tier
        try:
            data = _clean(request.data, None, request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        why = full(request.user, tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        p = LilithProject.objects.create(user=request.user, **data)
        return Response(_one(request.user, p), status=status.HTTP_201_CREATED)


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
        if "move" in d:
            if d["move"] not in ("up", "down"):
                return Response({"detail": "Move a project up or down."}, status=400)
            if p.done_at:
                return Response({"detail": "A finished project stays where it is; reopen it to move it."}, status=400)
            move_among(LilithProject.objects.filter(user=request.user, done_at__isnull=True), p, d["move"], LilithProject)
            return Response(serve(request.user, membership_for(request.user).tier))
        try:
            data = _clean(d, p, request.user)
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
        return Response(_one(request.user, p))

    def delete(self, request, pk):
        p = self._own(request, pk)
        if not p:
            return Response({"detail": NOT_YOURS}, status=404)
        p.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def move_among(rows, obj, way, model):
    """Swap `obj` with its neighbour in `rows` (already in display order) and renumber 0..n-1, so ties never linger."""
    rows = list(rows)
    i = next(k for k, r in enumerate(rows) if r.pk == obj.pk)
    j = i - 1 if way == "up" else i + 1
    if 0 <= j < len(rows):
        rows[i], rows[j] = rows[j], rows[i]
    for k, r in enumerate(rows):
        if r.position != k:
            model.objects.filter(pk=r.pk).update(position=k)


def _area_name(d):
    name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
    if not name:
        raise ValueError("An area needs a name.")
    return name


class LilithAreaListView(APIView):
    """POST /api/economy/lilith/areas/ — make an area. The plan's count refuses only a NEW one."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            name = _area_name(request.data)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        why = area_full(request.user, membership_for(request.user).tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        a = LilithArea.objects.create(user=request.user, name=name)
        return Response({"id": a.pk, "name": a.name}, status=status.HTTP_201_CREATED)


class LilithAreaDetailView(APIView):
    """PATCH / DELETE /api/economy/lilith/areas/<id>/ — rename; delete keeps the projects."""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        a = LilithArea.objects.filter(pk=pk, user=request.user).first()
        if not a:
            return Response({"detail": NOT_AREA}, status=404)
        if "move" in request.data:
            if request.data["move"] not in ("up", "down"):
                return Response({"detail": "Move an area up or down."}, status=400)
            move_among(LilithArea.objects.filter(user=request.user), a, request.data["move"], LilithArea)
            return Response(serve(request.user, membership_for(request.user).tier))
        try:
            a.name = _area_name(request.data)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        a.save(update_fields=["name"])
        return Response({"id": a.pk, "name": a.name})

    def delete(self, request, pk):
        a = LilithArea.objects.filter(pk=pk, user=request.user).first()
        if not a:
            return Response({"detail": NOT_AREA}, status=404)
        a.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
