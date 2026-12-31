"""BudgetZ wave 6 — category rules: "a note that contains this goes in that category" (Monarch's and YNAB's rules).

Bank sync files every line under "Other" and a CSV with no category column does the same, so the member sorts hundreds
of lines by hand. A rule is the member's own declaration of how: a piece of text, a category, and optionally "money
out only" or "money in only". Nothing here is learned from spending and nothing is suggested.

- **First match wins, in the member's own order** (move up / down), and a rule only moves a line that is STILL in "Other".
  A category a file supplied, a bank category or a member's own choice is never overridden by a rule.
- **It changes the category and nothing else**: not the amount, the date, the kind, or the month's In / Out / Left.
- **Where it runs, said before it runs**: a CSV import (shown in the preview), a bank sync (StatZ already) and "Apply to
  the lines I already have", which is preview-first (`dry` defaults true) and says how many lines of what it would move.
- Free at every tier. HOW MANY rules is the rung (`budget_cat_rules`, a LadderZ row); only a NEW rule is refused, every
  rule a member holds stays editable, movable and deletable.
- Matching is a plain case-insensitive piece of text, never a pattern: nobody should need to know what a regex is, and a
  rule that can match everything by accident is worse than one that cannot.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .budgetz import _cat
from .catalog import TIER_LIMITS, higher_tiers_keep
from .models import BudgetCatRule, BudgetLine, membership_for

MIN_CONTAINS, MAX_CONTAINS = 3, 40
APPLY_CAP = 2000          # the engine's bound on one press, not a plan's number
KINDS = {"": "money in or out", "expense": "money out only", "income": "money in only"}
UNFILED = "Other"

NOTE = ("A rule files a line by what its note says: when the note contains your text, the line moves to your category. "
        "The first rule that matches wins, in the order below. A rule only moves lines still in Other, so a category you "
        "or your file already chose is never changed. It changes the category and nothing else. Free.")
APPLY_NOTE = ("This moves lines that are in Other and match a rule. Only the category changes, never an amount or a date, "
              "so In, Out and Left stay as they are. See the list first; nothing moves until you press Apply.")


def _text(raw):
    return " ".join(str(raw or "").lower().split())[:MAX_CONTAINS]


def rules_for(user):
    return list(BudgetCatRule.objects.filter(user=user))


def file_under(rules, note, kind, current=UNFILED):
    """(category, rule_id|None) a line should wear. Only a line still in Other can move; the first matching rule wins."""
    if (current or UNFILED) != UNFILED:
        return current, None
    n = " ".join(str(note or "").lower().split())
    for r in rules:
        if r.contains in n and (not r.kind or r.kind == kind):
            return r.category, r.id
    return current or UNFILED, None


def _rung(user):
    tier = membership_for(user).tier
    cap = TIER_LIMITS.get(tier, TIER_LIMITS["free"]).get("budget_cat_rules")
    more = higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("budget_cat_rules"), tier, "keeps", " rules")
    return cap, more


def _unfiled(user):
    return list(BudgetLine.objects.filter(user=user, category=UNFILED).order_by("-on", "-id")[:APPLY_CAP])


def _serve(user):
    cap, more = _rung(user)
    rules = rules_for(user)
    lines = _unfiled(user)
    taken = {}
    for ln in lines:
        _cat_, rid = file_under(rules, ln.note, ln.kind)
        if rid:
            taken[rid] = taken.get(rid, 0) + 1
    return {"rules": [{"id": r.id, "contains": r.contains, "category": r.category, "kind": r.kind, "kind_label": KINDS[r.kind],
                       "would_file": taken.get(r.id, 0)} for r in rules],
            "kinds": [{"key": k, "label": v} for k, v in KINDS.items()],
            "limit": cap, "used": len(rules), "next_tiers": more, "min_contains": MIN_CONTAINS,
            "unfiled": len(lines), "note": NOTE, "apply_note": APPLY_NOTE}


def _clean(d, user, existing=None):
    """(fields, None) or (None, the sentence). Only the keys present are read when editing."""
    out = {}
    if existing is None or "contains" in d:
        t = _text(d.get("contains"))
        if len(t) < MIN_CONTAINS:
            return None, f"Type at least {MIN_CONTAINS} characters to look for, so a rule cannot match everything by accident."
        clash = BudgetCatRule.objects.filter(user=user, contains=t)
        if existing is not None:
            clash = clash.exclude(pk=existing.pk)
        if clash.exists():
            return None, "You already have a rule for that text. Change its category instead."
        out["contains"] = t
    if existing is None or "category" in d:
        c = _cat(d.get("category"))
        if c == UNFILED:
            return None, "Pick a category to file into: a rule that files into Other would do nothing."
        out["category"] = c
    if "kind" in d or existing is None:
        k = str(d.get("kind") or "").strip().lower()
        if k not in KINDS:
            return None, "Kind must be blank, expense or income."
        out["kind"] = k
    return out, None


class BudgetCatRulesView(APIView):
    """GET the rules (each with how many Other lines it would take now); POST {contains, category, kind?} makes one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_serve(request.user))

    def post(self, request):
        s = _serve(request.user)
        if s["limit"] is not None and s["used"] >= s["limit"]:
            return Response({"detail": f"Your plan keeps {s['limit']} rules" + (f". {s['next_tiers']}." if s["next_tiers"] else ".")
                             + " Every rule you have stays; this only stops a new one.", "limit": s["limit"], "used": s["used"]},
                            status=status.HTTP_400_BAD_REQUEST)
        fields, problem = _clean(request.data or {}, request.user)
        if problem:
            return Response({"detail": problem}, status=status.HTTP_400_BAD_REQUEST)
        last = BudgetCatRule.objects.filter(user=request.user).order_by("-position").values_list("position", flat=True).first()
        BudgetCatRule.objects.create(user=request.user, position=(last or 0) + 1, **fields)
        return Response(_serve(request.user), status=status.HTTP_201_CREATED)


class BudgetCatRuleView(APIView):
    """PATCH {contains?, category?, kind?, move?: up|down}; DELETE removes it. Nothing a rule already filed is undone."""
    permission_classes = [IsAuthenticated]

    def _mine(self, request, pk):
        return BudgetCatRule.objects.filter(user=request.user, pk=pk).first()

    def patch(self, request, pk):
        r = self._mine(request, pk)
        if r is None:
            return Response({"detail": "No such rule."}, status=status.HTTP_404_NOT_FOUND)
        d = request.data or {}
        if "move" in d:
            way = d.get("move")
            if way not in ("up", "down"):
                return Response({"detail": "Move a rule up or down."}, status=status.HTTP_400_BAD_REQUEST)
            rows = list(BudgetCatRule.objects.filter(user=request.user))
            i = next(k for k, x in enumerate(rows) if x.pk == r.pk)
            j = i - 1 if way == "up" else i + 1
            if 0 <= j < len(rows):
                rows[i], rows[j] = rows[j], rows[i]
            for pos, x in enumerate(rows, 1):          # renumber so rows that never moved are settled by the first move
                if x.position != pos:
                    BudgetCatRule.objects.filter(pk=x.pk).update(position=pos)
            return Response(_serve(request.user))
        fields, problem = _clean(d, request.user, existing=r)
        if problem:
            return Response({"detail": problem}, status=status.HTTP_400_BAD_REQUEST)
        for k, v in fields.items():
            setattr(r, k, v)
        r.save()
        return Response(_serve(request.user))

    def delete(self, request, pk):
        r = self._mine(request, pk)
        if r is None:
            return Response({"detail": "No such rule."}, status=status.HTTP_404_NOT_FOUND)
        r.delete()
        return Response(_serve(request.user))


class BudgetCatRulesApplyView(APIView):
    """POST {dry} — move the lines already in Other that a rule matches. `dry` (the default) only counts and lists; only
    dry=false moves them. The category is the only thing that changes."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        dry = (request.data or {}).get("dry") is not False
        rules = rules_for(request.user)
        lines = _unfiled(request.user)
        by_cat, moves = {}, []
        for ln in lines:
            cat, rid = file_under(rules, ln.note, ln.kind)
            if rid:
                moves.append((ln, cat, rid))
                by_cat[cat] = by_cat.get(cat, 0) + 1
        out = {"dry": dry, "looked_at": len(lines), "would_move": len(moves),
               "by_category": [{"category": c, "n": n} for c, n in sorted(by_cat.items(), key=lambda x: -x[1])],
               "sample": [{"id": ln.id, "on": ln.on.isoformat(), "note": ln.note, "kind": ln.kind, "amount_cents": ln.amount_cents,
                           "to": cat} for ln, cat, _ in moves[:8]],
               "capped": len(lines) >= APPLY_CAP, "note": APPLY_NOTE}
        if dry:
            return Response(out)
        moved = 0
        grouped = {}
        for ln, cat, _ in moves:
            grouped.setdefault(cat, []).append(ln.id)
        for cat, ids in grouped.items():               # a line only moves if it is STILL in Other at this moment
            moved += BudgetLine.objects.filter(user=request.user, id__in=ids, category=UNFILED).update(category=cat)
        out.update({"moved": moved, "unfiled": BudgetLine.objects.filter(user=request.user, category=UNFILED).count()})
        return Response(out)
