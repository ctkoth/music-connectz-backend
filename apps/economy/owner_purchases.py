"""Who bought what, for the platform owner and nobody else (`is_owner`, checked here).

Read straight off the rows each purchase already leaves, newest first, grouped by member. There is no total on purpose:
wallet funds and what those funds were later spent on are both here, so adding the amounts up would count money twice.
A plan bought before Dec 2026 has no amount on file and says so (`cents: None`), never $0. Stripe is the record for
renewals, which leave no row here.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .memberpath import tier_of
from .models import BeatPurchase, Membership, MerchPurchase, PaymentIntent, StripeSubscription, Transaction, Wallet, notify, wallet_for

PLANS = {"premium_sub": "Premium plan", "statz_sub": "StatZ plan", "founding_sub": "StatZ founding plan"}
MAX_ROWS = 2000          # per kind, newest first; `cut` says when it bit
WINDOWS = (30, 90, 0)    # 0 is all time
NOTE = ("Only you see this. Plans, wallet funds, PromptZ, merch and beats, one line per purchase. Colour is the plan a member is "
        "on now. Wallet funds and what they were spent on are separate lines, so the amounts are not added up. Plan renewals "
        "are in Stripe. Your own are here too, in purple.")


def collect(since):
    """Every purchase since then (or ever), by buyer id, and whether a kind had more than MAX_ROWS."""
    items, cut = {}, False

    def rows(qs, when):
        nonlocal cut
        if since:
            qs = qs.filter(**{f"{when}__gte": since})
        found = list(qs.order_by(f"-{when}")[:MAX_ROWS + 1])
        cut = cut or len(found) > MAX_ROWS
        return found[:MAX_ROWS]

    def add(uid, kind, what, cents, at, refunded=False, spinaz=0):
        items.setdefault(uid, []).append({"kind": kind, "what": what, "cents": cents, "at": at, "refunded": refunded,
                                          "spinaz": spinaz})

    for s in rows(StripeSubscription.objects.filter(kind__in=PLANS), "created_at"):
        add(s.user_id, "plan", PLANS[s.kind] + (f", by the {s.plan}" if s.plan in ("month", "year") else ""), s.amount_cents, s.created_at)
    for m in rows(Membership.objects.filter(last_payment_kind="lifetime", last_paid_at__isnull=False), "last_paid_at"):
        add(m.user_id, "plan", "StatZ for life", None, m.last_paid_at)
    # A plan bought with 🍥 never touches Stripe; its ledger line is the only record of it.
    for t in rows(Transaction.objects.filter(kind=Transaction.KIND_SPEND, resource=Transaction.RES_SPINAZ,
                                             app_key="membershipz", target="plans"), "created_at"):
        add(t.user_id, "plan", t.note, None, t.created_at, spinaz=abs(t.amount))
    for p in rows(PaymentIntent.objects.filter(status=PaymentIntent.STATUS_COMPLETED, completed_at__isnull=False), "completed_at"):
        add(p.user_id, "funds", f"Wallet funds ({p.get_provider_display()})", p.amount_cents, p.completed_at)
    for t in rows(Transaction.objects.filter(kind=Transaction.KIND_PURCHASE), "created_at"):
        add(t.user_id, "credits", t.note or "PromptZ", abs(t.amount_cents) or None, t.created_at)
    for m in rows(MerchPurchase.objects.select_related("item"), "created_at"):
        add(m.buyer_id, "merch", f"Merch: {m.item.title}", m.price_cents, m.created_at, m.refunded)
    for b in rows(BeatPurchase.objects.select_related("beat"), "purchased_at"):
        add(b.buyer_id, "beat", f"Beat: {b.beat.title if b.beat else b.beat_title} ({b.get_license_type_display()})", b.price_cents, b.purchased_at)
    return items, cut


def unpaid_funds(user_ids=None):
    """[{username, cents, removable}]: wallets credited with more than their owner's completed payments, biggest first.

    `wallet/add/` credited any amount for nothing, to anybody signed in, until December 2026. A payment writes both an "Add
    funds" line and a completed PaymentIntent for the same net amount, so what the lines hold beyond that was never paid.
    Worked out from the two tables, never from the line's note, which the caller could type. `removable` is how much of it
    could be taken back: never more than the wallet holds now, so nobody goes below zero.
    """
    lines, paid_rows = Transaction.objects.filter(kind=Transaction.KIND_ADD), PaymentIntent.objects.filter(status=PaymentIntent.STATUS_COMPLETED)
    if user_ids is not None:
        lines, paid_rows = lines.filter(user_id__in=user_ids), paid_rows.filter(user_id__in=user_ids)
    added = dict(lines.order_by().values_list("user_id").annotate(n=Sum("amount_cents")))
    paid = dict(paid_rows.order_by().values_list("user_id").annotate(n=Sum("net_cents")))
    over = {u: n - (paid.get(u) or 0) for u, n in added.items() if (n or 0) > (paid.get(u) or 0)}
    names = dict(get_user_model().objects.filter(pk__in=over).values_list("pk", "username"))
    held = dict(Wallet.objects.filter(user_id__in=over).values_list("user_id", "money_cents"))
    return sorted(({"username": names[u], "cents": c, "removable": max(0, min(c, held.get(u) or 0))}
                   for u, c in over.items() if u in names), key=lambda r: -r["cents"])


def take_back(owner, username, cents):
    """Take unpaid money out of one wallet. (cents taken, "") or (0, why).

    `cents` is the figure the owner was looking at: if the wallet has moved since, nothing happens and the screen says so,
    because this is somebody's balance. The line it writes is a minus on the same kind the credit was, so the list above
    shrinks by exactly what was taken and LogZ says why the balance dropped.
    """
    who = get_user_model().objects.filter(username__iexact=str(username or "").strip()).first()
    if not who:
        return 0, "No member has that username."
    with transaction.atomic():
        wallet_for(who)
        Wallet.objects.select_for_update().get(user=who)
        row = next(iter(unpaid_funds([who.pk])), None)
        if not row or not row["removable"]:
            return 0, "There is nothing left in that wallet to take back."
        if row["removable"] != cents:
            return 0, "That wallet changed while you were looking. Check the new amount and press again. Nothing was taken."
        Wallet.objects.filter(user=who).update(money_cents=F("money_cents") - cents)
        Transaction.objects.create(user=who, kind=Transaction.KIND_ADD, amount_cents=-cents, dev_tax_cents=0,
                                   note="Taken back: wallet money that was never paid in", app_key="ownerfunds", target="takeback",
                                   visibility="restricted")
    if who.pk != owner.pk:
        notify(who, "system", f"${cents / 100:,.2f} was taken out of your wallet. It had been added without a payment. "
                              "If you did pay for it, message the platform owner with the receipt.", actor=owner, item_id="takeback")
    return cents, ""


class OwnerPurchasesView(APIView):
    """GET owner/purchases/?days=30|90|0 · POST {take_back: username, cents} takes unpaid wallet money out of one wallet."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner sees this."}, status=status.HTTP_403_FORBIDDEN)
        try:
            days = int(request.query_params.get("days", 0))
        except (TypeError, ValueError):
            days = 0
        days = days if days in WINDOWS else 0
        since = timezone.now() - timedelta(days=days) if days else None
        items, cut = collect(since)
        members = []
        for u in get_user_model().objects.filter(pk__in=items).select_related("membership"):
            mine = sorted(items[u.pk], key=lambda i: i["at"], reverse=True)
            members.append({"username": u.username, "tier": tier_of(u), "count": len(mine),
                            "items": [{**i, "at": i["at"].isoformat()} for i in mine]})
        members.sort(key=lambda m: (-m["count"], m["username"].lower()))
        return Response({"days": days, "members": members, "cut": cut, "note": NOTE, "unpaid": unpaid_funds()})

    def post(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner does this."}, status=status.HTTP_403_FORBIDDEN)
        cents = request.data.get("cents")
        if not isinstance(cents, int) or isinstance(cents, bool) or cents <= 0:
            return Response({"detail": "Say how many cents."}, status=status.HTTP_400_BAD_REQUEST)
        taken, why = take_back(request.user, request.data.get("take_back"), cents)
        if why:
            return Response({"detail": why, "unpaid": unpaid_funds()}, status=status.HTTP_409_CONFLICT)
        return Response({"taken": taken, "unpaid": unpaid_funds()})
