"""BudgetZ wave 2 — bills and pay that repeat, said before they land.

A member's month is mostly the same few lines: rent on the 1st, a retainer every Friday, a subscription. This lets them
declare those once and see, before the month happens, what is still due.

* **A rule is a declaration, and makes nothing by itself.** `BudgetRule` is "rent, $900, monthly on the 1st". A line exists
  only when the member posts an occurrence (one press, free) or, on StatZ, switches on auto-posting. Nothing is predicted
  from what they spent before: no rule is ever suggested, no amount guessed. A bill nobody declared is not in here.
* **What is still due is arithmetic, said plainly.** `totals` adds the declared amounts of the occurrences this month that
  are not yet posted or skipped, and `left_if_posted` is the month's left with each of them posted at its declared amount.
  The note says it is "if each one is posted at its amount" — a bill that comes in different from the rule is the member's to
  edit once it is a line. It is not advice and not a score.
* **Free to declare and to post; the tier buys not having to press.** Declaring, editing, posting one, posting all that are
  due, and skipping are free at every tier. Auto-posting (`BudgetPrefs.auto_post`) is StatZ's, like the bank link, because it
  acts for the member (Corey's rule: anything that acts FOR a member is StatZ). It is gated on the REAL tier, not the sample,
  and a lapse leaves the rules and the setting alone — the posting simply rests until StatZ is back, and the screen says so.
* **Handled is remembered** (`BudgetRulePost`). Delete a posted line and it stays deleted, because the occurrence is already
  handled; skip an occurrence and it is never posted. Without that ledger an auto-posting rule would bring back every line a
  member removed on the next open, which is what a bank sync does and the screen has to warn about. One occurrence, one row,
  unique by (rule, date): two presses at once post it once.
* **Only what is due is posted.** An occurrence dated after today is "later" and is not postable: a bill that has not come
  due is not money spent, and posting it early would make left read lower than it is.
* **A day that a month does not have is the month's last day** (the 31st in April is the 30th). The note says so.
* **A posted line is the member's own to correct** (source `rule`, not an "arrived" line): the real electric bill is never the
  rule's number, so the amount, date and direction stay editable. The rule's own amount is not changed by editing a line.
* **Rules never touch a measurement**, spend nothing and write nothing but rules, the ledger and lines (a test fails if the
  module names a spend primitive). At most `MAX_RULES` (50) rules a member — the engine's bound, not a tier number.
* Dates are the server's UTC calendar day, said on screen.
"""
import calendar
import datetime as dt

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .budgetz import MAX_CENTS, MAX_LINES_PER_MONTH, _bounds, _cat, _cents, _month, can_link, summary
from .models import BudgetLine, BudgetPrefs, BudgetRule, BudgetRulePost

MAX_RULES = 50
CADENCES = ("monthly", "weekly")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
RULE_NOTE = ("A rule is a bill or pay you declare once. It makes no line by itself: you post each one when it is due, free, "
             "or on StatZ let due ones post themselves. A day a month doesn't have (the 31st) is that month's last day. "
             "Dates are the server's, in UTC.")
LEFT_NOTE = ("Left if each one still due is posted at its declared amount. A bill that comes in different is yours to edit once "
             "it is a line.")
AUTO_NOTE = ("StatZ can post due lines for you each time you open BudgetZ. Posting one yourself is free, and a line you delete "
             "stays deleted.")
RESTING = "Auto-posting is on but rests until you have StatZ again. Nothing is lost; press Post to add due lines yourself."


def occurrences(rule, first):
    """The dates in the month starting `first` on which `rule` falls, inside its own start and end."""
    last_day = calendar.monthrange(first.year, first.month)[1]
    if rule.cadence == "weekly":
        days = [first.replace(day=d) for d in range(1, last_day + 1) if first.replace(day=d).weekday() == rule.day]
    else:
        days = [first.replace(day=min(rule.day, last_day))]
    return [d for d in days if d >= rule.starts and (rule.ends is None or d <= rule.ends)]


def _today():
    return dt.date.today()


def _state(rule_id_handled, d, today):
    h = rule_id_handled.get(d)
    if h is not None:
        return "skipped" if h else "posted"
    return "pending" if d <= today else "later"


def rules_view(user, first):
    today = _today()
    rules = list(BudgetRule.objects.filter(user=user))
    handled = {}
    if rules:
        lo, hi = _bounds(first)
        for rid, on, skipped in BudgetRulePost.objects.filter(rule__in=rules, on__gte=lo, on__lt=hi).values_list("rule_id", "on", "skipped"):
            handled.setdefault(rid, {})[on] = skipped
    rows, pend_out, pend_in, posted_n = [], 0, 0, 0
    for r in rules:
        occ = [{"on": d.isoformat(), "state": _state(handled.get(r.id, {}), d, today)} for d in occurrences(r, first)]
        for o in occ:
            if o["state"] in ("pending", "later"):
                # Still to come this month: due now or later, neither posted nor skipped.
                if r.active:
                    if r.kind == "expense":
                        pend_out += r.amount_cents
                    else:
                        pend_in += r.amount_cents
            elif o["state"] == "posted":
                posted_n += 1
        rows.append({"id": r.id, "kind": r.kind, "category": r.category, "amount_cents": r.amount_cents, "note": r.note,
                     "cadence": r.cadence, "day": r.day, "starts": r.starts.isoformat(),
                     "ends": r.ends.isoformat() if r.ends else None, "active": r.active, "occurrences": occ,
                     "when": _when(r)})
    base = summary(user, first)
    pref = BudgetPrefs.objects.filter(user=user).first()
    auto_on = bool(pref and pref.auto_post)
    can_auto = can_link(user)
    return {"month": first.strftime("%Y-%m"), "today": today.isoformat(), "rules": rows, "limit": MAX_RULES,
            "totals": {"still_due_out_cents": pend_out, "still_due_in_cents": pend_in, "posted_n": posted_n,
                       "left_cents": base["left_cents"],
                       "left_if_posted_cents": base["left_cents"] + pend_in - pend_out},
            "categories": [c["category"] for c in base["categories"]],
            "can_auto": can_auto, "auto_on": auto_on, "auto_running": auto_on and can_auto,
            "auto_note": AUTO_NOTE if not (auto_on and not can_auto) else RESTING,
            "note": RULE_NOTE, "left_note": LEFT_NOTE}


def _when(r):
    if r.cadence == "weekly":
        return f"every {WEEKDAYS[r.day % 7]}"
    n = r.day
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"monthly on the {n}{suffix}"


def _post(rule, d, user):
    """Post one occurrence. Returns True when a line was made; False when it was already handled or its month is full."""
    lo, hi = _bounds(d.replace(day=1))
    try:
        with transaction.atomic():
            BudgetRulePost.objects.create(rule=rule, on=d, skipped=False)
            if BudgetLine.objects.filter(user=user, on__gte=lo, on__lt=hi).count() >= MAX_LINES_PER_MONTH:
                raise IntegrityError("full")
            BudgetLine.objects.create(user=user, kind=rule.kind, category=rule.category, amount_cents=rule.amount_cents,
                                      on=d, note=rule.note, source="rule", ext_id=f"rule:{rule.id}:{d.isoformat()}")
        return True
    except IntegrityError:
        return False


def post_due(user, first):
    """Post every active rule's occurrence this month that is due (on or before today) and not yet handled."""
    today, n = _today(), 0
    rules = list(BudgetRule.objects.filter(user=user, active=True))
    lo, hi = _bounds(first)
    done = set(BudgetRulePost.objects.filter(rule__in=rules, on__gte=lo, on__lt=hi).values_list("rule_id", "on"))
    for r in rules:
        for d in occurrences(r, first):
            if d <= today and (r.id, d) not in done and _post(r, d, user):
                n += 1
    return n


def auto_post(user, first):
    """StatZ: post due lines for the month on open. Real tier only; a lapse rests. Swallowed — a read must not 500."""
    try:
        pref = BudgetPrefs.objects.filter(user=user, auto_post=True).first()
        if pref and can_link(user) and first <= _today().replace(day=1):
            return post_due(user, first)
    except Exception:
        pass
    return 0


def _clean(d, current=None):
    """-> (fields, problem). Validates a create or a patch the same way."""
    out = {}
    cur = current
    if "kind" in d or cur is None:
        if d.get("kind", "expense") not in ("income", "expense"):
            return None, "Pick money in or money out."
        out["kind"] = d.get("kind", "expense")
    if "amount" in d or cur is None:
        cents = _cents(d.get("amount"))
        if cents is None or cents > MAX_CENTS:
            return None, "Enter an amount above zero."
        out["amount_cents"] = cents
    if "category" in d:
        out["category"] = _cat(d.get("category"))
    elif cur is None:
        out["category"] = "Bills"
    if "note" in d:
        out["note"] = str(d.get("note") or "")[:120]
    cadence = d.get("cadence", cur.cadence if cur else "monthly")
    if cadence not in CADENCES:
        return None, "Pick monthly or weekly."
    out["cadence"] = cadence
    try:
        day = int(d.get("day", cur.day if cur else 1))
    except (TypeError, ValueError):
        return None, "Pick a day."
    if cadence == "weekly" and not 0 <= day <= 6:
        return None, "Pick a weekday."
    if cadence == "monthly" and not 1 <= day <= 31:
        return None, "Pick a day of the month, 1 to 31."
    out["day"] = day
    try:
        starts = dt.date.fromisoformat(str(d["starts"])) if d.get("starts") else (cur.starts if cur else _today())
        ends_raw = d.get("ends", cur.ends.isoformat() if cur and cur.ends else None)
        ends = dt.date.fromisoformat(str(ends_raw)) if ends_raw else None
    except ValueError:
        return None, "That date isn't valid."
    if ends and ends < starts:
        return None, "It can't end before it starts."
    out["starts"], out["ends"] = starts, ends
    if "active" in d:
        out["active"] = bool(d["active"])
    return out, ""


class BudgetRulesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        first = _month(request.query_params.get("month"))
        auto_post(request.user, first)
        return Response(rules_view(request.user, first))

    def post(self, request):
        if BudgetRule.objects.filter(user=request.user).count() >= MAX_RULES:
            return Response({"detail": f"That's {MAX_RULES} rules, the most BudgetZ keeps. Delete one you don't need."},
                            status=status.HTTP_400_BAD_REQUEST)
        fields, problem = _clean(request.data or {})
        if problem:
            return Response({"detail": problem}, status=status.HTTP_400_BAD_REQUEST)
        BudgetRule.objects.create(user=request.user, **fields)
        return Response(rules_view(request.user, _month(request.query_params.get("month"))), status=status.HTTP_201_CREATED)


class BudgetRuleView(APIView):
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return BudgetRule.objects.filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        r = self._own(request, pk)
        if not r:
            return Response(status=status.HTTP_404_NOT_FOUND)
        fields, problem = _clean(request.data or {}, current=r)
        if problem:
            return Response({"detail": problem}, status=status.HTTP_400_BAD_REQUEST)
        for k, v in fields.items():
            setattr(r, k, v)
        r.save()
        return Response(rules_view(request.user, _month(request.query_params.get("month"))))

    def delete(self, request, pk):
        r = self._own(request, pk)
        if not r:
            return Response(status=status.HTTP_404_NOT_FOUND)
        r.delete()          # the lines it made stay: they are the member's record now
        return Response(status=status.HTTP_204_NO_CONTENT)


class BudgetRuleActView(APIView):
    """POST budgetz/rules/<id>/post|skip/ {on}. Posting needs the date to be an occurrence that is due; skipping may be any."""
    permission_classes = [IsAuthenticated]
    act = "post"

    def post(self, request, pk):
        r = BudgetRule.objects.filter(pk=pk, user=request.user).first()
        if not r:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            d = dt.date.fromisoformat(str((request.data or {}).get("on") or ""))
        except ValueError:
            return Response({"detail": "That date isn't valid."}, status=status.HTTP_400_BAD_REQUEST)
        if d not in occurrences(r, d.replace(day=1)):
            return Response({"detail": "That isn't a day this rule falls on."}, status=status.HTTP_400_BAD_REQUEST)
        if self.act == "post":
            if d > _today():
                return Response({"detail": "That one isn't due yet. Post it on or after its day."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not _post(r, d, request.user):
                return Response({"detail": "That one is already handled, or the month is full."},
                                status=status.HTTP_409_CONFLICT)
        else:
            try:
                BudgetRulePost.objects.create(rule=r, on=d, skipped=True)
            except IntegrityError:
                return Response({"detail": "That one is already handled."}, status=status.HTTP_409_CONFLICT)
        return Response(rules_view(request.user, d.replace(day=1)))


class BudgetRuleSkipView(BudgetRuleActView):
    act = "skip"


class BudgetPostDueView(APIView):
    """POST {month} — post every due, unhandled occurrence this month. Free at every tier."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        first = _month((request.data or {}).get("month"))
        n = post_due(request.user, first)
        return Response({**rules_view(request.user, first), "posted": n})


class BudgetAutoView(APIView):
    """PUT {on} — StatZ's switch. Off is always allowed; on needs the real tier."""
    permission_classes = [IsAuthenticated]

    def put(self, request):
        on = bool((request.data or {}).get("on"))
        if on and not can_link(request.user):
            return Response({"detail": "Auto-posting is StatZ. Posting due lines yourself is free."},
                            status=status.HTTP_403_FORBIDDEN)
        BudgetPrefs.objects.update_or_create(user=request.user, defaults={"auto_post": on})
        return Response(rules_view(request.user, _month(request.query_params.get("month"))))
