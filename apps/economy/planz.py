"""The paid plan after it is bought: what it is, when it renews, cancel, keep, refund, change the card.

The terms promise two things and this is where they are kept: cancel any time and keep the plan to the end of the period already
paid for, and a full refund within `REFUND_WINDOW_DAYS`, no reason asked. Until Dec 26, 2026 neither had a button, the refund could
not work (it read a Stripe object as a dict, failed, and took the plan away anyway), and moving from Premium to StatZ left both
billing.

* **Money moves first, access second.** A refund that Stripe refuses changes nothing here and says so. The refund carries an
  idempotency key, so a second press can never refund twice.
* **Cancel within the ten days and the money comes back; after them, cancelling only stops the renewal (Corey's rule).** Nothing here
  refunds outside the window, an upgrade included.
* **One paid plan at a time** (`supersede`). When a new plan is paid for, every other plan subscription of this member is stopped, and
  what was left on it is credit against the next payments of the new one. It raises on failure, so Stripe sends the event again: a 200
  would be two plans billing. A one-time plan has no next payment, so nothing is credited there and the screen says so first.
* **A subscription ending only ends the plan it was for** (`ended`), by its id. It used to match on the customer alone, so stopping
  the old Premium would have taken away the new StatZ.
* **Automatic top-ups are not a plan** and nothing here touches them.
* **Stripe is asked, not remembered**: the renewal date and whether it is cancelled come from the subscription itself. If it can't be
  reached the plan still shows, without a date, and says why.
"""
import logging
from datetime import datetime, timezone as tz

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import stripe_cancel
from .deadline import Deadline
from .models import REFUND_WINDOW_DAYS, TIER_FREE, StripeSubscription, membership_for, refund_window

log = logging.getLogger(__name__)

PLAN_KINDS = ("founding_sub", "statz_sub", "premium_sub")
LABEL = {"premium": "Premium", "statz": "StatZ", "debug": "StatZ", "free": "Free"}
RANK = {"free": 0, "premium": 1, "statz": 2, "debug": 2}
UNREACHED = "We couldn't reach the card company just now, so the renewal date isn't shown. Your plan is fine. Try again in a minute."
FAILED = "The card company didn't answer, so nothing changed. Try again in a minute, or email support@musicconnectz.net."


def _dict(obj):
    return obj.to_dict() if hasattr(obj, "to_dict") else dict(obj or {})


def _client():
    return stripe_cancel._client(settings.STRIPE_SECRET_KEY)


def _when(ts):
    return datetime.fromtimestamp(ts, tz.utc) if ts else None


def _period(sub):
    """(start, end). Stripe moved these onto the item in 2025; both places are read."""
    item = ((sub.get("items") or {}).get("data") or [{}])[0]
    return (item.get("current_period_start") or sub.get("current_period_start"), item.get("current_period_end") or sub.get("current_period_end"))


def _plan_ids(user, m=None):
    """Every plan subscription this member ever started, newest first."""
    m = m or membership_for(user)
    ids = [m.last_payment_ref] if (m.last_payment_ref or "").startswith("sub_") else []
    ids += list(StripeSubscription.objects.filter(user=user, kind__in=PLAN_KINDS).order_by("-created_at").values_list("stripe_subscription_id", flat=True))
    return list(dict.fromkeys(ids))


def _get(client, sid):
    """The subscription as Stripe has it now, or None when it is gone."""
    try:
        return _dict(client.v1.subscriptions.retrieve(sid))
    except Exception as exc:  # noqa: BLE001
        if stripe_cancel._gone(exc):
            return None
        raise


def _live(client, user, m=None):
    """The plan subscriptions that can still bill, newest first."""
    budget, out = Deadline(stripe_cancel.BUDGET_SECONDS), []
    for sid in _plan_ids(user, m):
        budget.check()
        sub = _get(client, sid)
        if sub and sub.get("status") not in stripe_cancel.DONE:
            out.append(sub)
    return out


def plan_state(user):
    m = membership_for(user)
    rw = refund_window(m)
    out = {"tier": m.tier, "label": LABEL.get(m.tier, m.tier), "how": "free", "founding": m.founding, "price_cents": None, "every": "",
           "renews_at": None, "ends_at": None, "cancelled": False, "can_cancel": False, "can_keep": False, "can_card": False,
           "past_due": False, "unused_cents": 0, "note": "", "refund": {"eligible": False, "days_left": 0, "days": REFUND_WINDOW_DAYS}}
    # Only something paid by card comes back to a card.
    if rw["eligible"] and m.last_payment_ref and m.tier != TIER_FREE:
        out["refund"] = {"eligible": True, "days_left": rw["days_left"], "days": REFUND_WINDOW_DAYS}
    if m.lifetime:
        return {**out, "how": "lifetime", "note": "Yours for good. Nothing renews and nothing will be charged."}
    if m.tier_until and m.tier != TIER_FREE:
        return {**out, "how": "spinaz", "ends_at": m.tier_until.isoformat(), "note": "Paid with 🍥 for a set time. It ends by itself and nothing is charged."}
    ids = _plan_ids(user, m)
    if not ids or not settings.STRIPE_SECRET_KEY:
        return out if m.tier == TIER_FREE else {**out, "how": "given", "note": "This plan was given to you, so there is nothing to cancel."}
    try:
        client = _client()
        live = _live(client, user, m)
        # What an upgrade would carry over, so it can be said before the press.
        unused = _unused(client, live[0]) if live and m.tier == "premium" else 0
    except Exception:  # noqa: BLE001
        log.exception("plan: could not read the subscription of user %s", user.pk)
        return {**out, "how": "card", "note": UNREACHED}
    if not live:
        return out if m.tier == TIER_FREE else {**out, "how": "given", "note": "This plan was given to you, so there is nothing to cancel."}
    sub = live[0]
    end = _when(sub.get("cancel_at") or _period(sub)[1])
    price = (((sub.get("items") or {}).get("data") or [{}])[0].get("price") or {})
    going = bool(sub.get("cancel_at_period_end") or sub.get("cancel_at"))
    iso = end.isoformat() if end else None
    return {**out, "how": "card", "price_cents": price.get("unit_amount"), "every": (price.get("recurring") or {}).get("interval") or "",
            "renews_at": None if going else iso, "ends_at": iso if going else None, "cancelled": going, "can_cancel": not going, "can_keep": going,
            "can_card": True, "unused_cents": unused, "past_due": sub.get("status") in ("past_due", "unpaid"),
            "note": "Cancelled. You keep everything until then, and you won't be charged again." if going else ""}


def already_on(user, tier):
    """Why this plan can't be bought again, or "". Buying a second one would bill twice for one thing."""
    m = membership_for(user)
    if m.lifetime:
        return "You already have StatZ for good. There's nothing more to buy, and nothing was charged."
    by_card = (m.last_payment_ref or "").startswith("sub_") and not m.tier_until
    if by_card and RANK.get(m.tier, 0) >= RANK[tier]:
        return (f"You're already on {LABEL[m.tier]}, so nothing was charged. To change how you pay, cancel under Your plan first; "
                "you keep the plan to the end of what you've paid for.")
    return ""


# ---- money ---------------------------------------------------------------------

def _paid(client, sub):
    """(payment intent, cents paid) of the newest invoice, wherever this Stripe version keeps it."""
    inv = sub.get("latest_invoice")
    if isinstance(inv, str) and inv:
        inv = _dict(client.v1.invoices.retrieve(inv, {"expand": ["payments"]}))
    inv = inv or {}
    pi = inv.get("payment_intent")
    if not pi:
        for p in ((inv.get("payments") or {}).get("data") or []):
            pay = p.get("payment") or {}
            if p.get("status") == "paid" and pay.get("payment_intent"):
                pi = pay["payment_intent"]
                break
    return (pi.get("id") if isinstance(pi, dict) else pi), int(inv.get("amount_paid") or 0)


def _give_back(client, pi, key, cents=None):
    params = {"payment_intent": pi, **({"amount": cents} if cents else {})}
    try:
        client.v1.refunds.create(params, {"idempotency_key": key})
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "code", None) != "charge_already_refunded":
            raise


def _stop(client, sid):
    try:
        client.v1.subscriptions.cancel(sid)
    except Exception as exc:  # noqa: BLE001
        if not stripe_cancel._gone(exc):
            raise


def _unused(client, sub):
    """Cents of the last payment for the days not used yet."""
    start, end = _period(sub)
    if sub.get("status") != "active" or not start or not end or end <= start:
        return 0
    return int(_paid(client, sub)[1] * max(0.0, min(1.0, (end - timezone.now().timestamp()) / (end - start))))


def supersede(user, keep="", customer="", credit_days=True):
    """A new plan was just paid for: stop every other one, its unused days as credit on the new one. Raises, so Stripe tries again."""
    others = [i for i in _plan_ids(user) if i != keep]
    if not others or not settings.STRIPE_SECRET_KEY:
        return 0
    client, credit = _client(), 0
    for sid in others:
        sub = _get(client, sid)
        if not sub or sub.get("status") in stripe_cancel.DONE:
            continue
        cents = _unused(client, sub) if credit_days and keep and customer else 0
        if cents > 0:
            # The credit before the stop: a run that dies between them repeats, and the key keeps it to one credit.
            client.v1.customers.balance_transactions.create(
                customer, {"amount": -cents, "currency": "usd", "description": "Unused days on your last plan"}, {"idempotency_key": f"unused-{sid}"})
            credit += cents
        _stop(client, sid)
        log.info("plan: stopped %s for user %s, credited %s cents", sid, user.pk, cents)
    if credit:
        from .models import notify
        notify(user, "pay", f"Your old plan has stopped. ${credit / 100:,.2f} for the days you hadn't used comes off your next payment.")
    return credit


def ended(sub_id, customer):
    """A subscription is over. The plan ends only if this is the one paying for it."""
    from .models import Membership
    m = Membership.objects.filter(last_payment_ref=sub_id, lifetime=False).first() if sub_id else None
    if m is None and customer:
        # Rows from before the subscription was written down know only the customer.
        m = Membership.objects.filter(stripe_customer_id=customer, lifetime=False).exclude(last_payment_ref__startswith="sub_").first()
    if m and m.tier != TIER_FREE and not m.tier_until:
        m.tier = TIER_FREE
        m.save(update_fields=["tier", "updated_at"])


def _back_to_free(user):
    from .models import Membership, TakeScore
    with transaction.atomic():
        m = Membership.objects.select_for_update().get(user=user)
        m.tier, m.lifetime, m.founding, m.tier_until = TIER_FREE, False, False, None
        m.last_paid_at, m.last_payment_ref, m.last_payment_kind = None, "", ""
        m.save(update_fields=["tier", "lifetime", "founding", "tier_until", "last_paid_at", "last_payment_ref", "last_payment_kind", "updated_at"])
        # A report kept by paying is not kept once the payment is given back.
        TakeScore.everything.filter(user=user, report_kept=True).update(report_kept=False)
    return m


class PlanView(APIView):
    """GET membership/plan/ — my plan. POST {action: cancel | keep | card} — card answers {url}."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(plan_state(request.user))

    def post(self, request):
        action = request.data.get("action")
        if action not in ("cancel", "keep", "card"):
            return Response({"detail": "action is cancel, keep or card."}, status=status.HTTP_400_BAD_REQUEST)
        if not settings.STRIPE_SECRET_KEY:
            return Response({"detail": FAILED}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            client = _client()
            live = _live(client, request.user)
            if not live:
                return Response({"detail": "There's no card plan to change here."}, status=status.HTTP_409_CONFLICT)
            if action == "card":
                return Response({"url": _portal(client, live[0])})
            # Every live plan, so an old double from before `supersede` stops with the one on screen. Keeping is only the newest.
            for sub in (live if action == "cancel" else live[:1]):
                client.v1.subscriptions.update(sub["id"], {"cancel_at_period_end": action == "cancel"})
        except Exception:  # noqa: BLE001
            log.exception("plan: %s failed for user %s", action, request.user.pk)
            return Response({"detail": FAILED}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(plan_state(request.user))


def _portal(client, sub):
    """Stripe's own page for changing the card and reading invoices. Cancelling stays here, where what it means is said."""
    found = [c for c in client.v1.billing_portal.configurations.list({"active": True, "limit": 20}).data if (_dict(c).get("metadata") or {}).get("mcz") == "card"]
    conf = found[0].id if found else client.v1.billing_portal.configurations.create({
        "features": {"payment_method_update": {"enabled": True}, "invoice_history": {"enabled": True}}, "metadata": {"mcz": "card"}}).id
    cust = sub.get("customer")
    return client.v1.billing_portal.sessions.create({"customer": cust.get("id") if isinstance(cust, dict) else cust, "configuration": conf,
                                                     "return_url": f"{settings.FRONTEND_URL}/membership"}).url


class MembershipRefundView(APIView):
    """GET — is it still in the window. POST — give the payment back, stop the billing, then go back to Free, in that order."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({**refund_window(membership_for(request.user)), "window_days": REFUND_WINDOW_DAYS})

    def post(self, request):
        user = request.user
        m = membership_for(user)
        rw = refund_window(m)
        if not rw["eligible"]:
            return Response({"detail": f"That's past the {REFUND_WINDOW_DAYS} days, so nothing changed.", **rw}, status=status.HTTP_409_CONFLICT)
        ref, refunded = m.last_payment_ref, False
        if settings.STRIPE_SECRET_KEY and ref:
            try:
                client = _client()
                if ref.startswith("sub_"):
                    sub = _get(client, ref)
                    if sub:
                        pi, _ = _paid(client, sub)
                        if pi:
                            _give_back(client, pi, f"refund-{ref}-{pi}")
                            refunded = True
                        _stop(client, ref)
                else:
                    _give_back(client, ref, f"refund-{ref}")
                    refunded = True
            except Exception:  # noqa: BLE001
                log.exception("plan: refund failed for user %s", user.pk)
                return Response({"detail": FAILED + " You still have your plan."}, status=status.HTTP_502_BAD_GATEWAY)
        m = _back_to_free(user)
        return Response({"downgraded": True, "refunded": refunded, "tier": m.tier,
                         "note": "Refunded. It's on its way back to your card, usually within 5 to 10 days, and you're on Free."
                         if refunded else "You're on Free. There was no card payment on record to give back."})
