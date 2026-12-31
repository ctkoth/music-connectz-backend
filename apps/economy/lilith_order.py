"""Lilith wave 10: put the tasks of a project in the member's own order.

A label and nothing else: it pays nothing, ticks nothing and never moves a task to another list,
project or heading. A move swaps a task with its neighbour in its GROUP (same list, project and
heading, open, not in the Trash) and renumbers the group 0..n-1, so rows that never had an order
(all 0) settle on the first move. An edge move is a no-op that still answers 200.
"""
from rest_framework.response import Response

from .lilith_logbook import OPEN_ORDER
from .models import LilithTask

WAYS = ("up", "down")
NOT_A_MOVE = "Move a task up or down."


def group(user, t):
    # Ties (never-moved rows, all 0) fall back to the board's own order, so the first move acts on
    # the rows exactly as the member sees them and nothing jumps.
    return list(LilithTask.objects.filter(
        user=user, bucket=t.bucket, project_id=t.project_id, heading_id=t.heading_id,
        done_at__isnull=True).order_by("position", *OPEN_ORDER))


def move(user, t, way):
    if way not in WAYS:
        return Response({"detail": NOT_A_MOVE}, status=400)
    if t.done_at or t.bucket == "trash":
        return Response({"detail": "Only an open task can be moved."}, status=400)
    rows = group(user, t)
    i = next((k for k, r in enumerate(rows) if r.pk == t.pk), None)
    j = None if i is None else (i - 1 if way == "up" else i + 1)
    if i is not None and j is not None and 0 <= j < len(rows):
        rows[i], rows[j] = rows[j], rows[i]
    for k, r in enumerate(rows):
        if r.position != k:
            LilithTask.objects.filter(pk=r.pk).update(position=k)
    return Response({"order": [r.pk for r in rows]})
