"""BudgetZ — a budget you can actually keep: money in, money out, a limit per category, what is left.

Free at every tier, typed by hand. What StatZ adds is the bank: link an account through Stripe
Financial Connections and the transactions arrive on their own. The tier buys the convenience, never
the budget — a member who cannot link a bank loses nothing they could do by hand.

* **Nothing is inferred and nothing is advice.** The screen adds up what was entered or imported.
  It does not score anybody's spending, recommend a product or call a habit good.
* **No credentials here.** The member signs in to their bank inside Stripe's own window; we keep
  Stripe's account id and a label (`BudgetBank`) and the lines it brings (`BudgetLine`).
* **A re-import never doubles** (`ext_id`), and a bank line the member deletes stays deleted only
  until the next sync — the screen says so rather than pretending otherwise.
* **Your Music ConnectZ money comes in free** (`EarningsImportView`): royalties, rewards and what you paid
  members are read from the platform's own ledger — real rows, once each (`ext_id` `tx:<id>`). Moving cash
  into the wallet, cashing out to a bank and transfers between accounts are NOT income or spending, so they
  are left out rather than counted twice (the bank lines already show the cash-out).
* **Bank linking has never run against Stripe** (CI has no key). It refuses without
  `STRIPE_SECRET_KEY` rather than answering "linked".
* Erasing the account erases all of it (every table cascades from the user).

WAVE 1 — fix what you typed, bring a bank's file in by hand, take it all out, and see this month against last:

* **A line can be edited** (`PATCH budgetz/line/<id>/`). A line you typed is yours to change in full. A line that
  ARRIVED (bank, CSV, Music ConnectZ) keeps the amount, date and direction it arrived with — only its category and note
  move — because a total that no longer matches the bank is not a budget. The bank sync used to file every line under
  "Other" with no way to fix it; this is the way.
* **CSV import is the free door the bank link is a convenience for.** `POST budgetz/import/` takes a bank's own export.
  It always PREVIEWS first (`dry`): the parsed dates, the amounts and which way the signs were read, so a bank that writes
  spending as positive numbers is caught before 400 lines are filed backwards. Nothing is added until the member presses
  Import. A re-import never doubles (`ext_id` is a hash of the row plus its count within the file, so two real $4 coffees
  on one day stay two). Rows it could not read are counted and named, never dropped quietly. Dates are read as US
  month/day/year when they are not ISO, and the preview shows the result so a wrong guess is visible.
* **Everything can leave** (`budgetz/export/`), as a file the screen makes, in the same columns the import reads. A cell
  that starts like a formula is made a literal, because a note is text from a bank.
* **This month against last is subtraction** (`budgetz/compare/`). No earlier month with anything in it means no comparison
  (`prev` is None), never a comparison against zero.
* **Search narrows the LINES, never the totals** (`q`, `category`, `kind` on the GET): the month's in / out / left are the
  month's, whatever is being looked for.
"""
import csv
import datetime as dt
import hashlib
import io
import json
import re

from django.conf import settings
from django.db.models import Sum
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BudgetBank, BudgetLimit, BudgetLine, TIER_DEBUG, TIER_STATZ, Transaction, membership_for

DEFAULT_CATEGORIES = ["Housing", "Food", "Transport", "Gear", "Studio time", "Software", "Bills", "Fun", "Savings", "Other"]
MAX_CENTS = 100_000_000
MAX_LINES_PER_MONTH = 2000


def can_link(user):
    return membership_for(user).tier in (TIER_STATZ, TIER_DEBUG)


def _month(raw):
    try:
        y, m = str(raw or "").split("-")
        return dt.date(int(y), int(m), 1)
    except (ValueError, TypeError):
        t = dt.date.today()
        return dt.date(t.year, t.month, 1)


def _bounds(first):
    nxt = dt.date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return first, nxt


def _cat(raw):
    return " ".join(str(raw or "").replace("<", " ").replace(">", " ").split())[:40] or "Other"


def _cents(raw):
    try:
        v = int(round(float(raw) * 100))
    except (TypeError, ValueError):
        return None
    return v if 0 < v <= MAX_CENTS else None


def summary(user, first):
    lo, hi = _bounds(first)
    lines = list(BudgetLine.objects.filter(user=user, on__gte=lo, on__lt=hi)[:MAX_LINES_PER_MONTH])
    income = sum(l.amount_cents for l in lines if l.kind == "income")
    spent_by = {}
    for l in lines:
        if l.kind == "expense":
            spent_by[l.category] = spent_by.get(l.category, 0) + l.amount_cents
    limits = dict(BudgetLimit.objects.filter(user=user).values_list("category", "monthly_cents"))
    names = list(dict.fromkeys(list(limits) + list(spent_by) + DEFAULT_CATEGORIES))
    cats = [{"category": n, "limit_cents": limits.get(n), "spent_cents": spent_by.get(n, 0),
             "over": limits.get(n) is not None and spent_by.get(n, 0) > limits[n]} for n in names]
    spent = sum(spent_by.values())
    return {"month": first.strftime("%Y-%m"), "income_cents": income, "spent_cents": spent,
            "left_cents": income - spent, "categories": cats,
            "lines": [{"id": l.id, "kind": l.kind, "category": l.category, "amount_cents": l.amount_cents,
                       "on": l.on.isoformat(), "note": l.note, "source": l.source} for l in lines],
            "banks": [{"id": b.id, "label": b.label} for b in BudgetBank.objects.filter(user=user)],
            "can_link": can_link(user),
            "link_note": ("Link a bank and its transactions arrive on their own. You sign in inside Stripe's window; "
                          "we never see your bank password." if can_link(user) else
                          "Linking a bank is StatZ. Typing lines in yourself is free, and does everything else.")}


def _filtered(d, params):
    """Narrow the month's LINES by words, category and direction. The totals and category rows are the month's own and
    are left alone, so a search never changes what is left."""
    q = " ".join(str(params.get("q") or "").split())[:60].lower()
    cat = str(params.get("category") or "").strip()[:40]
    kind = params.get("kind") if params.get("kind") in ("income", "expense") else ""
    if not (q or cat or kind):
        return d
    keep = [l for l in d["lines"]
            if (not q or q in l["note"].lower() or q in l["category"].lower())
            and (not cat or l["category"] == cat) and (not kind or l["kind"] == kind)]
    return {**d, "lines": keep, "lines_in_month": len(d["lines"]), "matched": len(keep),
            "filter": {"q": q, "category": cat, "kind": kind}}


def compare(user, first):
    """This month against the one before it: money in, out, left, and each category's spending. None for `prev` when the
    earlier month has nothing in it — a comparison against an empty month is not a comparison."""
    prev_first = (first - dt.timedelta(days=1)).replace(day=1)
    now, before = summary(user, first), summary(user, prev_first)
    has_prev = bool(before["lines"])
    out = {"month": now["month"], "prev_month": before["month"], "prev": None,
           "now": {k: now[k] for k in ("income_cents", "spent_cents", "left_cents")},
           "note": ("Plain subtraction of what was entered or imported. A higher number is not good or bad — "
                    "a gig month and a quiet month are different months.")}
    if not has_prev:
        out["why_none"] = "Last month has nothing in it yet, so there is nothing to compare this month with."
        return out
    out["prev"] = {k: before[k] for k in ("income_cents", "spent_cents", "left_cents")}
    out["change"] = {k: now[k] - before[k] for k in ("income_cents", "spent_cents", "left_cents")}
    prev_by = {c["category"]: c["spent_cents"] for c in before["categories"]}
    rows = []
    for c in now["categories"]:
        a, b = c["spent_cents"], prev_by.get(c["category"], 0)
        if a or b:
            rows.append({"category": c["category"], "spent_cents": a, "prev_spent_cents": b, "change_cents": a - b})
    rows.sort(key=lambda r: -abs(r["change_cents"]))
    out["categories"] = rows
    return out


class BudgetCompareView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compare(request.user, _month(request.query_params.get("month"))))


EXPORT_CAP = 20000
EXPORT_COLS = ["date", "kind", "category", "amount", "note", "source"]


class BudgetExportView(APIView):
    """GET ?month=YYYY-MM|all&file=csv|json — {filename, content_type, text, count}. The screen makes the file."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .takescorez import _csv_safe
        # `file`, not `format`: DRF reads ?format= itself and answers 404 to a renderer it lacks (csv).
        fmt = (request.query_params.get("file") or "csv").lower()
        if fmt not in ("csv", "json"):
            return Response({"detail": "Pick csv or json."}, status=status.HTTP_400_BAD_REQUEST)
        raw = request.query_params.get("month")
        qs = BudgetLine.objects.filter(user=request.user)
        if str(raw or "").lower() == "all":
            span = "all"
        else:
            first = _month(raw)
            lo, hi = _bounds(first)
            qs = qs.filter(on__gte=lo, on__lt=hi)
            span = first.strftime("%Y-%m")
        rows = [{"date": l.on.isoformat(), "kind": l.kind, "category": l.category,
                 "amount": f"{l.amount_cents / 100:.2f}", "note": l.note, "source": l.source}
                for l in qs.order_by("on", "id")[:EXPORT_CAP]]
        name = f"budgetz-{span}"
        if fmt == "json":
            return Response({"filename": f"{name}.json", "content_type": "application/json", "count": len(rows),
                             "text": json.dumps(rows, indent=2)})
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=EXPORT_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _csv_safe(v) for k, v in r.items()})
        return Response({"filename": f"{name}.csv", "content_type": "text/csv", "count": len(rows), "text": out.getvalue()})


IMPORT_MAX_CHARS = 500_000
IMPORT_MAX_ROWS = 2000
IMPORT_NOTE = ("Paste or pick the CSV your bank lets you download. You see how it was read before anything is added; nothing "
               "is added until you press Import. Dates that aren't YYYY-MM-DD are read as month/day/year. Importing the same "
               "file again adds nothing twice, and a line you delete comes back if you import it again.")
_NAMES = {
    "date": ("date", "posted", "posted date", "transaction date", "post date", "trans date"),
    "amount": ("amount", "amt", "value"),
    "debit": ("debit", "withdrawal", "withdrawals", "money out", "paid out"),
    "credit": ("credit", "deposit", "deposits", "money in", "paid in"),
    "note": ("note", "description", "memo", "payee", "name", "details", "merchant"),
    "category": ("category", "type of spending"),
    "kind": ("kind", "type", "direction"),
}


def _col(header, key):
    names = _NAMES[key]
    for i, h in enumerate(header):
        if h.strip().lower() in names:
            return i
    return None


def _parse_amount(raw):
    """Signed cents from '$1,234.56', '-12.30' or '(12.30)'. None if it is not a number."""
    s = str(raw or "").strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-") or s.endswith("-")
    s = re.sub(r"[()\s$,+\-]", "", s)
    try:
        v = int(round(float(s) * 100))
    except ValueError:
        return None
    return -v if neg else v


def _parse_date(raw):
    s = str(raw or "").strip()
    d = None
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            d = dt.date.fromisoformat(s[:10])
        except ValueError:
            return None
    else:
        m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2}|\d{4})$", s)
        if not m:
            return None
        mo, da, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        try:
            d = dt.date(y, mo, da)
        except ValueError:
            return None
    return d if 1990 <= d.year <= dt.date.today().year + 1 else None


def parse_csv(text, negative_is_expense=True):
    """-> (rows, rejected, problem). Each row is {on, kind, cents, note, category}; nothing is guessed silently."""
    text = str(text or "").lstrip("﻿")
    if not text.strip():
        return [], [], "Paste or pick a CSV first."
    if len(text) > IMPORT_MAX_CHARS:
        return [], [], f"That file is bigger than {IMPORT_MAX_CHARS // 1000} KB. Split it into months and import each."
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    grid = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if len(grid) < 2:
        return [], [], "I need a header row and at least one line."
    header = grid[0]
    ci = {k: _col(header, k) for k in _NAMES}
    if ci["date"] is None or (ci["amount"] is None and ci["debit"] is None and ci["credit"] is None):
        return [], [], "I couldn't find a date column and an amount (or debit and credit) column in the first row."
    rows, rejected = [], []
    for n, r in enumerate(grid[1:IMPORT_MAX_ROWS + 1], start=2):
        def cell(k):
            i = ci[k]
            return r[i] if i is not None and i < len(r) else ""
        on = _parse_date(cell("date"))
        if on is None:
            rejected.append({"row": n, "why": "date not understood"})
            continue
        if ci["amount"] is not None and cell("amount").strip():
            signed = _parse_amount(cell("amount"))
            if signed is not None and not negative_is_expense:
                signed = -signed
        else:
            d_, c_ = _parse_amount(cell("debit")), _parse_amount(cell("credit"))
            signed = (abs(c_) if c_ else 0) - (abs(d_) if d_ else 0) if (d_ or c_) else None
            if signed is not None and not negative_is_expense:
                signed = -signed
        if not signed:
            rejected.append({"row": n, "why": "amount missing or zero" if signed == 0 else "amount not understood"})
            continue
        kind = cell("kind").strip().lower()
        if kind in ("income", "expense") and ci["amount"] is not None:
            signed = abs(signed) if kind == "income" else -abs(signed)
        if abs(signed) > MAX_CENTS:
            rejected.append({"row": n, "why": "amount too large"})
            continue
        rows.append({"on": on, "kind": "income" if signed > 0 else "expense", "cents": abs(signed),
                     "note": " ".join(cell("note").split())[:120], "category": _cat(cell("category")),
                     "signed": signed})
    if len(grid) - 1 > IMPORT_MAX_ROWS:
        rejected.append({"row": IMPORT_MAX_ROWS + 2, "why": f"only the first {IMPORT_MAX_ROWS} lines are read per import"})
    return rows, rejected, ""


def _ext_ids(rows):
    """One id per row: a hash of what is on it plus how many of the same came before it in THIS file, so a
    re-import is skipped while two genuine identical purchases are both kept."""
    seen, out = {}, []
    for r in rows:
        key = f"{r['on'].isoformat()}|{r['signed']}|{r['note'].lower()}"
        seen[key] = seen.get(key, 0) + 1
        out.append("csv:" + hashlib.sha1(key.encode()).hexdigest()[:20] + f"-{seen[key]}")
    return out


class BudgetImportView(APIView):
    """POST {csv, dry, negative_is_expense}. `dry` (the default) parses and reports; only dry=false adds. Free."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        d = request.data or {}
        neg = d.get("negative_is_expense") is not False
        rows, rejected, problem = parse_csv(d.get("csv"), negative_is_expense=neg)
        if problem:
            return Response({"detail": problem}, status=status.HTTP_400_BAD_REQUEST)
        dry = d.get("dry") is not False
        ids = _ext_ids(rows)
        have = set(BudgetLine.objects.filter(user=request.user, ext_id__in=ids).values_list("ext_id", flat=True))
        new = [(r, e) for r, e in zip(rows, ids) if e not in have]
        income = sum(r["cents"] for r, _ in new if r["kind"] == "income")
        spent = sum(r["cents"] for r, _ in new if r["kind"] == "expense")
        out = {"dry": dry, "read": len(rows), "new": len(new), "already_in": len(rows) - len(new),
               "income_cents": income, "spent_cents": spent, "negative_is_expense": neg,
               "rejected": rejected[:20], "rejected_n": len(rejected), "note": IMPORT_NOTE,
               "sample": [{"on": r["on"].isoformat(), "kind": r["kind"], "amount_cents": r["cents"], "note": r["note"],
                           "category": r["category"]} for r, _ in new[:8]],
               "sign_note": ("Negative amounts are read as money out." if neg else
                             "Positive amounts are read as money out (flipped).")}
        if dry:
            return Response(out)
        per_month, added, refused = {}, 0, 0
        for r, e in new:
            key = (r["on"].year, r["on"].month)
            if key not in per_month:
                lo, hi = _bounds(dt.date(*key, 1))
                per_month[key] = BudgetLine.objects.filter(user=request.user, on__gte=lo, on__lt=hi).count()
            if per_month[key] >= MAX_LINES_PER_MONTH:
                refused += 1
                continue
            BudgetLine.objects.create(user=request.user, kind=r["kind"], category=r["category"], amount_cents=r["cents"],
                                      on=r["on"], note=r["note"], source="csv", ext_id=e)
            per_month[key] += 1
            added += 1
        month = max((r["on"] for r, _ in new), default=None)
        out.update({"added": added, "refused_full_month": refused,
                    **summary(request.user, dt.date(month.year, month.month, 1) if month else _month(None))})
        return Response(out)


class BudgetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        first = _month(request.query_params.get("month"))
        from .budgetz_rules import auto_post      # StatZ only, and swallowed: opening the month must never fail on it
        auto_post(request.user, first)
        d = summary(request.user, first)
        return Response(_filtered(d, request.query_params))

    def post(self, request):
        d = request.data or {}
        kind = d.get("kind") if d.get("kind") in ("income", "expense") else "expense"
        cents = _cents(d.get("amount"))
        if cents is None:
            return Response({"detail": "Enter an amount above zero."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            on = dt.date.fromisoformat(str(d.get("on") or dt.date.today().isoformat()))
        except ValueError:
            return Response({"detail": "That date isn't valid."}, status=status.HTTP_400_BAD_REQUEST)
        lo, hi = _bounds(dt.date(on.year, on.month, 1))
        if BudgetLine.objects.filter(user=request.user, on__gte=lo, on__lt=hi).count() >= MAX_LINES_PER_MONTH:
            return Response({"detail": f"That month holds {MAX_LINES_PER_MONTH} lines already."},
                            status=status.HTTP_400_BAD_REQUEST)
        BudgetLine.objects.create(user=request.user, kind=kind, category=_cat(d.get("category")),
                                  amount_cents=cents, on=on, note=str(d.get("note", ""))[:120])
        return Response(summary(request.user, dt.date(on.year, on.month, 1)), status=status.HTTP_201_CREATED)


ARRIVED_NOTE = ("A line that came from your bank, a CSV or Music ConnectZ keeps the amount, date and direction it arrived "
                "with — change its category or note, or delete it and add your own.")


class BudgetLineView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        line = BudgetLine.objects.filter(pk=pk, user=request.user).first()
        if not line:
            return Response(status=status.HTTP_404_NOT_FOUND)
        d = request.data or {}
        arrived = line.source not in ("manual", "rule")  # a rule's line is the member's own to correct
        if "category" in d:
            line.category = _cat(d.get("category"))
        if "note" in d:
            line.note = str(d.get("note") or "")[:120]
        if "kind" in d:
            if d.get("kind") not in ("income", "expense"):
                return Response({"detail": "Pick money in or money out."}, status=status.HTTP_400_BAD_REQUEST)
            if arrived and d["kind"] != line.kind:
                return Response({"detail": ARRIVED_NOTE}, status=status.HTTP_400_BAD_REQUEST)
            line.kind = d["kind"]
        if "amount" in d:
            cents = _cents(d.get("amount"))
            if cents is None:
                return Response({"detail": "Enter an amount above zero."}, status=status.HTTP_400_BAD_REQUEST)
            if arrived and cents != line.amount_cents:
                return Response({"detail": ARRIVED_NOTE}, status=status.HTTP_400_BAD_REQUEST)
            line.amount_cents = cents
        if "on" in d:
            try:
                on = dt.date.fromisoformat(str(d.get("on") or ""))
            except ValueError:
                return Response({"detail": "That date isn't valid."}, status=status.HTTP_400_BAD_REQUEST)
            if arrived and on != line.on:
                return Response({"detail": ARRIVED_NOTE}, status=status.HTTP_400_BAD_REQUEST)
            if (on.year, on.month) != (line.on.year, line.on.month):
                lo, hi = _bounds(dt.date(on.year, on.month, 1))
                if BudgetLine.objects.filter(user=request.user, on__gte=lo, on__lt=hi).count() >= MAX_LINES_PER_MONTH:
                    return Response({"detail": f"That month holds {MAX_LINES_PER_MONTH} lines already."},
                                    status=status.HTTP_400_BAD_REQUEST)
            line.on = on
        line.save()
        return Response(summary(request.user, dt.date(line.on.year, line.on.month, 1)))

    def delete(self, request, pk):
        n, _ = BudgetLine.objects.filter(pk=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT if n else status.HTTP_404_NOT_FOUND)


class BudgetLimitView(APIView):
    """PUT {category, amount} — set a monthly limit; amount 0 or blank clears it."""
    permission_classes = [IsAuthenticated]

    def put(self, request):
        cat = _cat((request.data or {}).get("category"))
        raw = (request.data or {}).get("amount")
        if raw in (None, "", 0, "0"):
            BudgetLimit.objects.filter(user=request.user, category=cat).delete()
        else:
            cents = _cents(raw)
            if cents is None:
                return Response({"detail": "Enter an amount above zero, or leave it blank to clear."},
                                status=status.HTTP_400_BAD_REQUEST)
            BudgetLimit.objects.update_or_create(user=request.user, category=cat, defaults={"monthly_cents": cents})
        return Response(summary(request.user, _month(request.query_params.get("month"))))


def _stripe():
    key = getattr(settings, "STRIPE_SECRET_KEY", "")
    if not key:
        return None
    import stripe
    stripe.api_key = key
    return stripe


class BudgetBankSessionView(APIView):
    """POST budgetz/bank/session/ — StatZ: open a Stripe Financial Connections session. The client
    finishes it in Stripe's window and then POSTs the linked account ids to budgetz/bank/link/."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not can_link(request.user):
            return Response({"detail": "Linking a bank is StatZ. Typing lines in yourself is free."},
                            status=status.HTTP_403_FORBIDDEN)
        stripe = _stripe()
        if not stripe:
            return Response({"detail": "Bank linking isn't switched on yet."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            cust = stripe.Customer.create(metadata={"user_id": str(request.user.id), "purpose": "budgetz"})
            s = stripe.financial_connections.Session.create(
                account_holder={"type": "customer", "customer": cust["id"]},
                permissions=["transactions"], filters={"countries": ["US"]})
        except Exception:
            return Response({"detail": "Couldn't reach Stripe. Nothing was linked — try again."},
                            status=status.HTTP_502_BAD_GATEWAY)
        return Response({"client_secret": s["client_secret"], "publishable_key": getattr(settings, "STRIPE_PUBLISHABLE_KEY", "")})


class BudgetBankLinkView(APIView):
    """POST budgetz/bank/link/ {accounts: [{id, label}]} then POST budgetz/bank/sync/ — StatZ."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not can_link(request.user):
            return Response({"detail": "Linking a bank is StatZ."}, status=status.HTTP_403_FORBIDDEN)
        for a in ((request.data or {}).get("accounts") or [])[:10]:
            if isinstance(a, dict) and str(a.get("id", "")).startswith("fca_"):
                BudgetBank.objects.get_or_create(user=request.user, stripe_account=str(a["id"])[:80],
                                                 defaults={"label": _cat(a.get("label"))[:80]})
        return Response(summary(request.user, _month(None)))


class BudgetBankSyncView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not can_link(request.user):
            return Response({"detail": "Linking a bank is StatZ."}, status=status.HTTP_403_FORBIDDEN)
        stripe = _stripe()
        if not stripe:
            return Response({"detail": "Bank linking isn't switched on yet."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        added = 0
        try:
            for b in BudgetBank.objects.filter(user=request.user):
                for t in stripe.financial_connections.Transaction.list(account=b.stripe_account, limit=100).auto_paging_iter():
                    cents = abs(int(t["amount"]))
                    if not cents or BudgetLine.objects.filter(user=request.user, ext_id=t["id"]).exists():
                        continue
                    day = dt.datetime.fromtimestamp(t["transacted_at"], dt.timezone.utc).date()
                    BudgetLine.objects.create(user=request.user, kind="expense" if t["amount"] < 0 else "income",
                                              category="Other", amount_cents=cents, on=day,
                                              note=str(t.get("description", ""))[:120], source="bank", ext_id=t["id"])
                    added += 1
        except Exception:
            return Response({"detail": "Couldn't read the bank through Stripe. Nothing was lost — try again.",
                             "added": added}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({**summary(request.user, _month(None)), "added": added})


class BudgetBankUnlinkView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        n, _ = BudgetBank.objects.filter(pk=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT if n else status.HTTP_404_NOT_FOUND)


def afford(user, cost_cents, category="", first=None, month_data=None):
    """BudgetZ's go-ahead for one purchase: {affordable, reason, left_cents, category_left_cents}.

    Affordable means the month's money in, minus what is already out, covers it AND, if the member set
    a limit for that category, it fits under the limit. It never guesses: a month with nothing in it is
    "no go-ahead", because a budget that approves things with no income entered is decoration. Nothing
    is spent or reserved by asking."""
    d = month_data or summary(user, first or _month(None))
    cost = int(cost_cents or 0)
    left = d["left_cents"]
    cat = next((c for c in d["categories"] if c["category"] == category), None) if category else None
    cat_left = (cat["limit_cents"] - cat["spent_cents"]) if cat and cat["limit_cents"] is not None else None
    out = {"cost_cents": cost, "left_cents": left, "category_left_cents": cat_left,
           "category": category, "month": d["month"]}
    if cost <= 0:
        return {**out, "affordable": True, "reason": "It costs nothing."}
    if d["income_cents"] <= 0:
        return {**out, "affordable": False,
                "reason": "BudgetZ has no money in for this month, so there is nothing to say yes with."}
    if cost > left:
        return {**out, "affordable": False, "reason": f"It costs ${cost / 100:.2f} and ${max(left, 0) / 100:.2f} is left this month."}
    if cat_left is not None and cost > cat_left:
        return {**out, "affordable": False,
                "reason": f"It fits the month but not your {category} limit (${max(cat_left, 0) / 100:.2f} left of it)."}
    return {**out, "affordable": True,
            "reason": f"${cost / 100:.2f} of ${left / 100:.2f} left this month" + (f", inside your {category} limit." if cat_left is not None else ".")}


# Ledger kinds that are real money in / out. Add-funds, payout and transfer only MOVE cash, so they are not here.
_EARN_KINDS = (Transaction.KIND_ROYALTY, Transaction.KIND_REWARD, Transaction.KIND_INTELLIGENCE)
_SPEND_KINDS = (Transaction.KIND_PURCHASE, Transaction.KIND_SPEND)


class EarningsImportView(APIView):
    """Free at every tier. Imports the caller's own money-ledger rows as income / expense, once each."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        rows = Transaction.objects.filter(user=request.user, resource=Transaction.RES_MONEY,
                                          kind__in=_EARN_KINDS + _SPEND_KINDS).exclude(amount_cents=0)
        seen = set(BudgetLine.objects.filter(user=request.user, source="mcz").values_list("ext_id", flat=True))
        added = 0
        for t in rows.order_by("-created_at")[:MAX_LINES_PER_MONTH]:
            ext = f"tx:{t.id}"
            if ext in seen:
                continue
            income = t.amount_cents > 0
            if (income and t.kind not in _EARN_KINDS) or (not income and t.kind not in _SPEND_KINDS):
                continue
            BudgetLine.objects.create(user=request.user, kind="income" if income else "expense",
                                      category="Music ConnectZ", amount_cents=abs(t.amount_cents),
                                      on=t.created_at.date(), note=(t.note or t.get_kind_display())[:120],
                                      source="mcz", ext_id=ext)
            added += 1
        return Response({**summary(request.user, _month(request.query_params.get("month"))), "added": added})
