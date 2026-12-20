"""BudgetZ wave 4 — savings goals: a name, a target, and what the member says they have put aside.

Both numbers are DECLARED. Nothing here reads a bank or a spending line to decide a goal is met, and "saved" is
what the member typed in (add, or take out), so progress is two numbers and a share, never a score.
A goal is not a budget line: putting money aside here does not change In, Out or Left. Free at every tier;
HOW MANY is the rung (`budget_goals` 3 / 6 / 12, a LadderZ row), and only a NEW goal is refused: every goal
a member holds stays editable and deletable.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .budgetz import _cents
from .catalog import TIER_LIMITS, higher_tiers_keep
from .models import BudgetGoal, membership_for

NOTE = ("Goals are yours to declare: the target and what you have put aside are numbers you type. "
        "Nothing here reads your bank, and it does not change In, Out or Left. Free.")


def _row(g):
    pct = round(100 * g.saved_cents / g.target_cents) if g.target_cents else None
    return {"id": g.id, "name": g.name, "target_cents": g.target_cents, "saved_cents": g.saved_cents,
            "left_cents": max(0, g.target_cents - g.saved_cents), "pct": pct,
            "reached": g.saved_cents >= g.target_cents}


def _serve(user):
    tier = membership_for(user).tier
    cap = TIER_LIMITS.get(tier, TIER_LIMITS["free"]).get("budget_goals")
    goals = list(BudgetGoal.objects.filter(user=user))
    more = higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("budget_goals"), tier, "keeps", " goals")
    return {"goals": [_row(g) for g in goals], "limit": cap, "used": len(goals), "next_tiers": more, "note": NOTE}


def _name(raw):
    return " ".join(str(raw or "").split())[:40]


class BudgetGoalsView(APIView):
    """GET the goals; POST {name, target} makes one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_serve(request.user))

    def post(self, request):
        d = request.data or {}
        name, target = _name(d.get("name")), _cents(d.get("target"))
        if not name or target is None:
            return Response({"detail": "A goal needs a name and a target above zero."}, status=status.HTTP_400_BAD_REQUEST)
        s = _serve(request.user)
        if s["limit"] is not None and s["used"] >= s["limit"]:
            return Response({"detail": f"Your plan keeps {s['limit']} goals" + (f". {s['next_tiers']}." if s["next_tiers"] else ".")
                             + " Every goal you have stays; this only stops a new one.", **{k: s[k] for k in ("limit", "used")}},
                            status=status.HTTP_400_BAD_REQUEST)
        BudgetGoal.objects.create(user=request.user, name=name, target_cents=target)
        return Response(_serve(request.user), status=status.HTTP_201_CREATED)


class BudgetGoalDetailView(APIView):
    """PATCH {name?, target?, add?, take?} (add / take are amounts put aside or taken back, never below 0), DELETE removes it."""
    permission_classes = [IsAuthenticated]

    def _mine(self, request, pk):
        return BudgetGoal.objects.filter(user=request.user, pk=pk).first()

    def patch(self, request, pk):
        g = self._mine(request, pk)
        if g is None:
            return Response({"detail": "No such goal."}, status=status.HTTP_404_NOT_FOUND)
        d = request.data or {}
        if "name" in d:
            n = _name(d.get("name"))
            if not n:
                return Response({"detail": "A goal needs a name."}, status=status.HTTP_400_BAD_REQUEST)
            g.name = n
        if "target" in d:
            t = _cents(d.get("target"))
            if t is None:
                return Response({"detail": "The target must be above zero."}, status=status.HTTP_400_BAD_REQUEST)
            g.target_cents = t
        for key, sign in (("add", 1), ("take", -1)):
            if key in d:
                c = _cents(d.get(key))
                if c is None:
                    return Response({"detail": "Amounts must be above zero."}, status=status.HTTP_400_BAD_REQUEST)
                g.saved_cents = max(0, g.saved_cents + sign * c)
        g.save()
        return Response(_serve(request.user))

    def delete(self, request, pk):
        g = self._mine(request, pk)
        if g is None:
            return Response({"detail": "No such goal."}, status=status.HTTP_404_NOT_FOUND)
        g.delete()
        return Response(_serve(request.user))
