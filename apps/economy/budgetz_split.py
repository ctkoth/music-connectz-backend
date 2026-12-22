"""BudgetZ wave 5: split one line across several categories (YNAB's and Monarch's split transaction).

A $120 receipt that is $80 of gear and $40 of food is one payment and two categories. The member says how it divides;
nothing else about the month moves.

* **The parts must add to the line exactly** (cents), so In, Out and Left for the month are the same after as before
  (a test pins that). The last part may leave its amount blank and takes what is left, which must be above zero.
* **The first part IS the original row** (same id, same date, same bank id), so a bank sync or a re-imported CSV still
  recognises the payment and never brings the whole amount back beside its parts. The others are new rows.
* **After a split the parts are the member's own lines** (source `split`), edited in full like a typed line. That is the one
  place an arrived line's amount can change, and it can only change by being divided: the sum is checked once, here, and the
  note says so. Editing a part afterwards is the member's call and the month shows what they chose.
* Two to eight parts (`MAX_PARTS`, the screen's bound, not a plan's number). Parts count toward the month's line ceiling and a
  split that would pass it is refused whole. Free at every tier, spends and earns nothing, and a line is only ever split by
  its owner.
"""
import datetime as dt

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .budgetz import MAX_LINES_PER_MONTH, _bounds, _cat, _cents, summary
from .models import BudgetLine

MAX_PARTS = 8
SPLIT_NOTE = ("Split one line across categories. The parts must add up to the line exactly, so what came in, what went out and "
              "what is left for the month do not change. The parts are your own lines afterwards and can be edited like any "
              "you typed. Free.")


def plan(line, parts):
    """Return ([(category, cents, note)], None) or (None, sentence). The sum is the whole rule."""
    if not isinstance(parts, list) or len(parts) < 2:
        return None, "A split needs at least two parts."
    if len(parts) > MAX_PARTS:
        return None, f"A line splits into at most {MAX_PARTS} parts."
    out, used = [], 0
    for i, p in enumerate(parts):
        if not isinstance(p, dict):
            return None, "Each part needs a category and an amount."
        cat, note = _cat(p.get("category")), str(p.get("note") or "")[:120]
        raw = p.get("amount")
        if (raw is None or str(raw).strip() == "") and i == len(parts) - 1:
            c = line.amount_cents - used
            if c <= 0:
                return None, "The other parts already use the whole amount, so nothing is left for the last one."
        else:
            c = _cents(raw)
            if c is None:
                return None, "Every part needs an amount above zero."
        used += c
        out.append((cat, c, note))
    if used != line.amount_cents:
        diff = line.amount_cents - used
        word = "short" if diff > 0 else "over"
        return None, f"The parts add to ${used / 100:,.2f}, which is ${abs(diff) / 100:,.2f} {word} of the line's ${line.amount_cents / 100:,.2f}."
    return out, None


class BudgetSplitView(APIView):
    """GET the rule; POST {parts: [{category, amount?, note?}]} to divide the line."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        line = BudgetLine.objects.filter(pk=pk, user=request.user).first()
        if not line:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response({"amount_cents": line.amount_cents, "category": line.category, "note": SPLIT_NOTE, "max_parts": MAX_PARTS})

    def post(self, request, pk):
        with transaction.atomic():
            line = BudgetLine.objects.select_for_update().filter(pk=pk, user=request.user).first()
            if not line:
                return Response(status=status.HTTP_404_NOT_FOUND)
            parts, why = plan(line, (request.data or {}).get("parts"))
            if why:
                return Response({"detail": why}, status=status.HTTP_400_BAD_REQUEST)
            lo, hi = _bounds(dt.date(line.on.year, line.on.month, 1))
            have = BudgetLine.objects.filter(user=request.user, on__gte=lo, on__lt=hi).count()
            if have + len(parts) - 1 > MAX_LINES_PER_MONTH:
                return Response({"detail": f"That month would pass {MAX_LINES_PER_MONTH} lines. Nothing was split."},
                                status=status.HTTP_400_BAD_REQUEST)
            first = parts[0]
            line.category, line.amount_cents, line.source = first[0], first[1], "split"
            if first[2]:
                line.note = first[2]
            line.save()
            for cat, cents, note in parts[1:]:
                BudgetLine.objects.create(user=request.user, kind=line.kind, category=cat, amount_cents=cents,
                                          on=line.on, note=note or line.note, source="split")
        return Response(summary(request.user, dt.date(line.on.year, line.on.month, 1)), status=status.HTTP_201_CREATED)
