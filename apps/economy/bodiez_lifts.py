"""BodieZ lift progress and tape measurements — Jefit's progress screens, read off rows the member logged.

* **A lift's progress** (`GET bodiez/exercises/<id>/progress/`): for each FINISHED session that had the lift, done the same
  way (two-sided, one arm or one leg), the top set, the volume and an ESTIMATED one-rep max. The estimate is Epley's formula,
  weight × (1 + reps ÷ 30), and only from sets of 1 to `E1RM_MAX_REPS` reps: past that the formulas disagree by more than the
  number is worth, so a session whose sets were all high-rep has no estimate rather than a wrong one. It is labelled an
  estimate everywhere and never stored, ranked or turned into a rating — the substance rule: the only measured strength is
  the weight the member actually lifted, and that is shown beside it. A bodyweight lift has no weight, so it charts reps.
* **Logged lifts** (`GET bodiez/lifts/`): every lift the member has finished a set of, with how many sessions and when last,
  in one query — the list a progress screen picks from.
* **Tape measurements** (`GET/POST bodiez/measurements/`, `DELETE bodiez/measurements/<id>/`): a part and centimetres,
  private, never rated and never turned into body fat. BodieZ's body-composition line stays where it was — this is a member
  checking a number against their own last one, which is what the body-weight check-in already is.

Progress photos are deliberately NOT here: pictures of bodies on a server, in an app a 13-year-old can use, is a privacy and
Play Data-safety decision for the owner, not a default.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db.models import Count, Max
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BodieZExercise, BodieZMeasurement, BodieZSet

E1RM_MAX_REPS = 12
MAX_SESSIONS = 200
E1RM_RULE = (f"Estimated one-rep max = weight × (1 + reps ÷ 30) (Epley), from your heaviest set of 1 to {E1RM_MAX_REPS} reps (warm-ups left out). "
             "It's an estimate from a formula, not a lift you did — the top set beside it is.")
CM_MIN, CM_MAX = Decimal("5"), Decimal("300")
MAX_MEASUREMENTS = 2000


def e1rm(weight_kg, reps):
    """Epley's estimate, or None for a bodyweight set or one outside 1..E1RM_MAX_REPS reps."""
    if weight_kg is None or not reps or reps < 1 or reps > E1RM_MAX_REPS:
        return None
    w = float(weight_kg)
    return round(w if reps == 1 else w * (1 + reps / 30), 1)


def _side(v):
    return v if v in ("arm", "leg") else ""


def lift_progress(user, exercise_id, side=""):
    rows = (BodieZSet.objects
            .filter(session__user=user, session__ended_at__isnull=False, exercise_id=exercise_id, one_sided=side)
            .exclude(kind="warmup")          # a warm-up is not progress on the lift
            .values("session_id", "session__started_at", "reps", "weight_kg", "rpe")
            .order_by("session__started_at", "session_id"))
    by = {}
    for r in rows:
        g = by.setdefault(r["session_id"], {"session_id": r["session_id"], "date": r["session__started_at"].isoformat(),
                                            "sets": 0, "reps": 0, "volume_kg": 0.0, "top": None, "e1rm_kg": None, "best_reps": 0,
                                            "_rpe": []})
        w, n = r["weight_kg"], r["reps"]
        g["sets"] += 1; g["reps"] += n; g["best_reps"] = max(g["best_reps"], n)
        if r["rpe"] is not None:
            g["_rpe"].append(float(r["rpe"]))
        if w is not None:
            g["volume_kg"] += float(w) * n
            if g["top"] is None or (float(w), n) > (g["top"]["weight_kg"], g["top"]["reps"]):
                g["top"] = {"weight_kg": float(w), "reps": n}
            est = e1rm(w, n)
            if est is not None and (g["e1rm_kg"] is None or est > g["e1rm_kg"]):
                g["e1rm_kg"] = est
    sessions = list(by.values())[-MAX_SESSIONS:]
    for g in sessions:
        g["volume_kg"] = round(g["volume_kg"], 1)
        # The member's own number, averaged over the sets they gave one. None (never 0) when they gave none, and the
        # count says how many sets it covers so "7.5" of one set is not read as the whole session.
        rpes = g.pop("_rpe")
        g["rpe_avg"] = round(sum(rpes) / len(rpes), 1) if rpes else None
        g["rpe_sets"] = len(rpes)
    weighted = any(g["top"] for g in sessions)
    best = {
        "e1rm_kg": max((g["e1rm_kg"] for g in sessions if g["e1rm_kg"] is not None), default=None),
        "top": max((g["top"] for g in sessions if g["top"]), key=lambda t: (t["weight_kg"], t["reps"]), default=None),
        "volume_kg": max((g["volume_kg"] for g in sessions), default=None) if weighted else None,
        "reps": max((g["best_reps"] for g in sessions), default=None),
    }
    return {"sessions": sessions, "best": best, "weighted": weighted}


class BodieZLiftProgressView(APIView):
    """GET /api/economy/bodiez/exercises/<id>/progress/?one_sided=arm|leg — this member's own sessions of this lift."""
    permission_classes = [IsAuthenticated]

    def get(self, request, exercise_id):
        ex = BodieZExercise.objects.filter(id=exercise_id).first()
        if not ex or (ex.created_by_id and ex.created_by_id != request.user.id):
            return Response({"detail": "No such exercise."}, status=status.HTTP_404_NOT_FOUND)
        side = _side(request.query_params.get("one_sided"))
        out = lift_progress(request.user, ex.id, side)
        return Response({"exercise": {"id": ex.id, "name": ex.name, "equipment": ex.equipment, "muscle_group": ex.muscle_group},
                         "one_sided": side, "rule": E1RM_RULE, "max_reps_for_estimate": E1RM_MAX_REPS, **out})


class BodieZLiftsView(APIView):
    """GET /api/economy/bodiez/lifts/ — every lift with a finished set, most recent first, in one query."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = (BodieZSet.objects.filter(session__user=request.user, session__ended_at__isnull=False)
                .values("exercise_id", "exercise__name", "exercise__muscle_group", "exercise__equipment")
                .annotate(sessions=Count("session_id", distinct=True), last=Max("session__started_at"))
                .order_by("-last"))
        return Response({"lifts": [{"id": r["exercise_id"], "name": r["exercise__name"], "muscle_group": r["exercise__muscle_group"],
                                    "equipment": r["exercise__equipment"], "sessions": r["sessions"],
                                    "last": r["last"].isoformat() if r["last"] else None} for r in rows]})


def _m(row):
    return {"id": row.id, "kind": row.kind, "cm": float(row.cm), "at": row.logged_at.isoformat()}


class BodieZMeasurementsView(APIView):
    """GET → every part with its history (newest first) and the change since the first; POST {kind, cm} logs one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        hist = defaultdict(list)
        for row in BodieZMeasurement.objects.filter(user=request.user)[:MAX_MEASUREMENTS]:
            hist[row.kind].append(_m(row))
        parts = []
        for k, label in BodieZMeasurement.KINDS:
            h = hist.get(k, [])
            parts.append({"kind": k, "label": label, "history": h, "latest": h[0] if h else None,
                          "change_cm": round(h[0]["cm"] - h[-1]["cm"], 1) if len(h) > 1 else None})
        return Response({"parts": parts, "range_cm": [float(CM_MIN), float(CM_MAX)],
                         "note": "Private to you. Never rated, never compared with anyone, never turned into a body-fat figure. "
                                 "Measure the same spot, at the same time of day, for a change that means something."})

    def post(self, request):
        d = request.data or {}
        kind = d.get("kind")
        if kind not in dict(BodieZMeasurement.KINDS):
            return Response({"detail": "Pick which part you measured."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            cm = Decimal(str(d.get("cm"))).quantize(Decimal("0.1"))
        except (InvalidOperation, TypeError, ValueError):
            cm = None
        if cm is None or not (CM_MIN <= cm <= CM_MAX):
            return Response({"detail": f"A measurement is {CM_MIN:.0f} to {CM_MAX:.0f} cm."}, status=status.HTTP_400_BAD_REQUEST)
        if BodieZMeasurement.objects.filter(user=request.user).count() >= MAX_MEASUREMENTS:
            return Response({"detail": f"You have {MAX_MEASUREMENTS} measurements: delete some old ones to add more."},
                            status=status.HTTP_400_BAD_REQUEST)
        row = BodieZMeasurement.objects.create(user=request.user, kind=kind, cm=cm)
        return Response(_m(row), status=status.HTTP_201_CREATED)


class BodieZMeasurementDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        n, _ = BodieZMeasurement.objects.filter(user=request.user, id=pk).delete()
        if not n:
            return Response({"detail": "No such measurement."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)
