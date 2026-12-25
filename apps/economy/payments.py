"""Wallet funding via Stripe Checkout and PayPal Orders.

Each provider is optional: the endpoints report "unavailable" (503) when its
keys aren't configured, so the client can hide the button and the rest of the
app is unaffected. Crediting always runs through `credit_funds` (developer tax
enforced server-side) and is made idempotent by the unique PaymentIntent
provider_ref — a replayed Stripe webhook or a double PayPal capture can never
credit a wallet twice.
"""
import json
import re

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    recheck_badges as _recheck_badges,
    AutoTopUp, PaymentIntent, Transaction, award_energy, credit_funds, energy_for_topup,
    grant_lifetime, founding_status, membership_for,
    refund_window, REFUND_WINDOW_DAYS,
)
from . import stripe_cancel
from .serializers import WalletSerializer
from .models import wallet_for
from .catalog import FOUNDING_DISCOUNT, FOUNDING_PLANS, FOUNDING_TIER, PREMIUM_PLANS, STATZ_PLANS

MIN_CENTS = 100          # $1 minimum
MAX_CENTS = 1_000_000    # $10,000 cap per funding


def _amount_or_error(request):
    try:
        amount_cents = int(request.data.get("amount_cents"))
    except (TypeError, ValueError):
        return None, Response({"detail": "amount_cents (integer) required"}, status=status.HTTP_400_BAD_REQUEST)
    if not (MIN_CENTS <= amount_cents <= MAX_CENTS):
        return None, Response({"detail": f"amount must be between {MIN_CENTS} and {MAX_CENTS} cents"}, status=status.HTTP_400_BAD_REQUEST)
    return amount_cents, None


def _back(request):
    """The screen on OUR site the member was on, so paying for a beat lands them back at the beat. Only a plain tab name:
    anything else goes home, or this would send people wherever a link said to."""
    back = str(request.data.get("back") or "")
    return back if re.fullmatch(r"[a-z0-9-]{1,40}", back) else ""


def _downgrade_by_customer(cust):
    """Drop a founding subscriber back to Free when their sub ends/fails
    (never touches lifetime members)."""
    if not cust:
        return
    from .models import Membership
    m = Membership.objects.filter(stripe_customer_id=cust, lifetime=False).first()
    if m and m.tier != "free":
        m.tier = "free"
        m.save(update_fields=["tier", "updated_at"])


def _complete_intent(intent):
    """Credit the wallet for a confirmed payment, exactly once."""
    with transaction.atomic():
        pi = PaymentIntent.objects.select_for_update().get(pk=intent.pk)
        if pi.status == PaymentIntent.STATUS_COMPLETED:
            return pi  # already credited — idempotent no-op
        dev, net = credit_funds(pi.user, pi.amount_cents, note=f"Wallet funding ({pi.provider})")
        pi.dev_tax_cents = dev
        pi.net_cents = net
        pi.status = PaymentIntent.STATUS_COMPLETED
        pi.completed_at = timezone.now()
        pi.save(update_fields=["dev_tax_cents", "net_cents", "status", "completed_at"])
        # The Energy every plan is sold with a top-up. Only the automatic top-up used to grant it, so a member who added money
        # by hand paid the same and got none.
        energy = energy_for_topup(pi.user, pi.amount_cents)
        if energy:
            award_energy(pi.user, energy, f"Energy with your ${pi.amount_cents / 100:,.2f} top-up")
    return pi


def _invoice_subscription_id(invoice):
    """The subscription an invoice belongs to, whichever API version sent it.

    Stripe moved this off the Invoice root in API version 2025-03-31.basil, and
    our webhook destination is pinned past it — so the old read came back None
    and every recurring top-up was charged and never credited. Both locations
    are checked, because a replayed or long-queued event can still carry the
    old shape.

    `subscription` is an ExpandableField: an id string normally, the whole
    object when expanded. Take the id either way.
    """
    def _id(value):
        if isinstance(value, dict):
            return value.get("id") or ""
        return value or ""

    parent = invoice.get("parent") or {}
    details = parent.get("subscription_details") or {}
    return _id(details.get("subscription")) or _id(invoice.get("subscription"))


def _credit_autotopup_invoice(invoice):
    """Credit money + tier Energy for one paid auto-top-up invoice, exactly once.
    Idempotent per invoice id via the unique PaymentIntent.provider_ref, and both
    the money and energy grant happen inside the same status-guarded lock so a
    replayed webhook can never double-credit either."""
    sub_id = _invoice_subscription_id(invoice)
    inv_id = invoice.get("id")
    if not sub_id or not inv_id:
        return
    ato = AutoTopUp.objects.filter(stripe_subscription_id=sub_id).first()
    if not ato:
        return
    intent, _created = PaymentIntent.objects.get_or_create(
        provider_ref=inv_id,
        defaults={"user": ato.user, "provider": PaymentIntent.PROVIDER_STRIPE, "amount_cents": ato.amount_cents},
    )
    with transaction.atomic():
        pi = PaymentIntent.objects.select_for_update().get(pk=intent.pk)
        if pi.status == PaymentIntent.STATUS_COMPLETED:
            return  # already credited — idempotent
        dev, net = credit_funds(pi.user, pi.amount_cents, note="Auto top-up (Stripe)")
        pi.dev_tax_cents = dev
        pi.net_cents = net
        pi.status = PaymentIntent.STATUS_COMPLETED
        pi.completed_at = timezone.now()
        pi.save(update_fields=["dev_tax_cents", "net_cents", "status", "completed_at"])
        energy = energy_for_topup(pi.user, pi.amount_cents)
        if energy:
            w = wallet_for(pi.user)
            w.energy = (w.energy or 0) + energy
            w.save(update_fields=["energy", "updated_at"])
            Transaction.objects.create(user=pi.user, kind=Transaction.KIND_REWARD, amount_cents=0, dev_tax_cents=0, note=f"Auto top-up energy +{energy}⚡")
    if not ato.active:
        ato.active = True
        ato.save(update_fields=["active"])


# ---------------------------------------------------------------- config

class CheckoutConfigView(APIView):
    """Tells the client which providers are live + the Stripe publishable key."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        m = membership_for(request.user)
        return Response({
            "stripe_enabled": bool(settings.STRIPE_SECRET_KEY),
            "stripe_publishable_key": settings.STRIPE_PUBLISHABLE_KEY,
            "paypal_enabled": bool(settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET),
            "min_cents": MIN_CENTS,
            "max_cents": MAX_CENTS,
            # What a dollar becomes, so a screen can say it before the card is charged: the plan's fee comes off the money, and
            # the plan's Energy comes with it (`_complete_intent`).
            "fee_rate": m.dev_tax_rate, "energy_per_cent": energy_for_topup(request.user, 1),
            "balance_cents": wallet_for(request.user).money_cents or 0,
        })


# ---------------------------------------------------------------- Stripe

class StripeCheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not settings.STRIPE_SECRET_KEY:
            return Response({"detail": "Stripe is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        amount_cents, err = _amount_or_error(request)
        if err:
            return err
        import stripe  # imported lazily so the app runs without the SDK when unused
        stripe.api_key = settings.STRIPE_SECRET_KEY
        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": "Music ConnectZ wallet funds"},
                    "unit_amount": amount_cents,
                },
                "quantity": 1,
            }],
            success_url=f"{settings.FRONTEND_URL}/{_back(request)}?checkout=success&provider=stripe",
            cancel_url=f"{settings.FRONTEND_URL}/{_back(request)}?checkout=cancel&provider=stripe",
            client_reference_id=str(request.user.id),
            metadata={"user_id": str(request.user.id), "amount_cents": str(amount_cents)},
        )
        PaymentIntent.objects.create(
            user=request.user, provider=PaymentIntent.PROVIDER_STRIPE,
            provider_ref=session.id, amount_cents=amount_cents,
        )
        return Response({"url": session.url, "id": session.id})


class FoundingView(APIView):
    """Public counter for the founding lifetime StatZ offer (X / 50 claimed)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({**founding_status(), "stripe_enabled": bool(settings.STRIPE_SECRET_KEY)})


class FoundingClaimView(APIView):
    """Founding lifetime StatZ with no payment: OWNER ONLY, for testing. It was open to any signed-in member until December
    2026. Real purchases come through the founding checkout and its webhook."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "A founding seat is bought in MembershipZ."}, status=status.HTTP_403_FORBIDDEN)
        m = grant_lifetime(request.user)
        if m is None:
            return Response({"detail": "Founding offer is sold out.", **founding_status()}, status=status.HTTP_409_CONFLICT)
        return Response({"granted": True, "tier": m.tier, "lifetime": m.lifetime, **founding_status()})


class FoundingCheckoutView(APIView):
    """Start a Stripe Checkout for founding StatZ, tied to this user.
    plan = lifetime (one-time, webhook grants lifetime) | year | month
    (subscription at the founding rate; webhook grants StatZ, cancel downgrades)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not settings.STRIPE_SECRET_KEY:
            return Response({"detail": "Stripe is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        plan = str(request.data.get("plan", "lifetime")).lower()
        cfg = FOUNDING_PLANS.get(plan)
        if not cfg:
            return Response({"detail": f"plan must be one of {sorted(FOUNDING_PLANS)}"}, status=status.HTTP_400_BAD_REQUEST)
        st = founding_status()
        if st["sold_out"]:
            return Response({"detail": "Founding offer is sold out.", **st}, status=status.HTTP_409_CONFLICT)
        import stripe
        stripe.api_key = settings.STRIPE_SECRET_KEY
        price_data = {
            "currency": "usd",
            "product_data": {"name": f"Music ConnectZ — Founding StatZ ({plan}, {round(FOUNDING_DISCOUNT * 100)}% off)"},
            "unit_amount": cfg["cents"],
        }
        if cfg["interval"]:
            price_data["recurring"] = {"interval": cfg["interval"]}
        session = stripe.checkout.Session.create(
            mode=cfg["mode"],
            line_items=[{"price_data": price_data, "quantity": 1}],
            success_url=f"{settings.FRONTEND_URL}/?checkout=success&provider=stripe&kind=founding&plan={plan}",
            cancel_url=f"{settings.FRONTEND_URL}/?checkout=cancel&provider=stripe&kind=founding&plan={plan}",
            client_reference_id=str(request.user.id),
            metadata={"kind": cfg["kind"], "user_id": str(request.user.id), "plan": plan},
        )
        return Response({"url": session.url, "id": session.id, "plan": plan})


class PremiumCheckoutView(APIView):
    """Start a Stripe subscription checkout for Premium. plan = month | year.
    The webhook (kind=premium_sub) grants the tier; cancellation downgrades it."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not settings.STRIPE_SECRET_KEY:
            return Response({"detail": "Stripe is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        plan = str(request.data.get("plan", "month")).lower()
        cfg = PREMIUM_PLANS.get(plan)
        if not cfg:
            return Response({"detail": f"plan must be one of {sorted(PREMIUM_PLANS)}"}, status=status.HTTP_400_BAD_REQUEST)
        import stripe
        stripe.api_key = settings.STRIPE_SECRET_KEY
        session = stripe.checkout.Session.create(
            mode=cfg["mode"],
            line_items=[{"price_data": {
                "currency": "usd",
                "product_data": {"name": f"Music ConnectZ — Premium ({plan})"},
                "unit_amount": cfg["cents"],
                "recurring": {"interval": cfg["interval"]},
            }, "quantity": 1}],
            success_url=f"{settings.FRONTEND_URL}/?checkout=success&provider=stripe&kind=premium&plan={plan}",
            cancel_url=f"{settings.FRONTEND_URL}/?checkout=cancel&provider=stripe&kind=premium&plan={plan}",
            client_reference_id=str(request.user.id),
            metadata={"kind": "premium_sub", "user_id": str(request.user.id), "plan": plan},
        )
        return Response({"url": session.url, "id": session.id, "plan": plan})


class StatZCheckoutView(APIView):
    """Start a Stripe checkout for StatZ at the full price. plan = month | year
    | lifetime. The webhook (kind=statz_sub / lifetime) grants the tier;
    cancellation downgrades it.

    Without this there is no way to buy StatZ once the 50 founding seats are
    gone — FoundingCheckoutView 409s on sold_out and nothing else sells the
    tier, so member 51 hits a ceiling of Premium no matter what they'd pay.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not settings.STRIPE_SECRET_KEY:
            return Response({"detail": "Stripe is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        plan = str(request.data.get("plan", "month")).lower()
        cfg = STATZ_PLANS.get(plan)
        if not cfg:
            return Response({"detail": f"plan must be one of {sorted(STATZ_PLANS)}"}, status=status.HTTP_400_BAD_REQUEST)
        # The song-report offer (songoffer.py) applies by itself while it is live. A screen that still shows it after
        # the end says so with `offer`, and is refused rather than charged the full price.
        from . import songoffer
        live = songoffer.state(request.user)
        live = live if live and plan in live["plans"] else None
        if request.data.get("offer") and not live:
            return Response({"detail": songoffer.ENDED, "offer_ended": True}, status=status.HTTP_409_CONFLICT)
        import stripe
        stripe.api_key = settings.STRIPE_SECRET_KEY
        price_data = {
            "currency": "usd",
            "product_data": {"name": f"Music ConnectZ — StatZ ({plan})"},
            "unit_amount": cfg["cents"],
        }
        if cfg["interval"]:
            price_data["recurring"] = {"interval": cfg["interval"]}
        session = stripe.checkout.Session.create(
            **(songoffer.checkout_args(stripe, live) if live else {}),
            mode=cfg["mode"],
            line_items=[{"price_data": price_data, "quantity": 1}],
            success_url=f"{settings.FRONTEND_URL}/?checkout=success&provider=stripe&kind=statz&plan={plan}",
            cancel_url=f"{settings.FRONTEND_URL}/?checkout=cancel&provider=stripe&kind=statz&plan={plan}",
            client_reference_id=str(request.user.id),
            metadata={"kind": cfg["kind"], "user_id": str(request.user.id), "plan": plan},
        )
        return Response({"url": session.url, "id": session.id, "plan": plan})


class MembershipRefundView(APIView):
    """Downgrade for a refund within the 10-day window.

    GET  → refund eligibility for the current member.
    POST → if still inside the window, refund the purchase (Stripe), cancel any
           subscription, clear founding/lifetime, and drop the tier to Free.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        m = membership_for(request.user)
        return Response({**refund_window(m), "window_days": REFUND_WINDOW_DAYS})

    def post(self, request):
        m = membership_for(request.user)
        rw = refund_window(m)
        if not rw["eligible"]:
            return Response(
                {"detail": f"Outside the {REFUND_WINDOW_DAYS}-day refund window.", **rw},
                status=status.HTTP_409_CONFLICT,
            )

        refunded = False
        note = ""
        ref, kind = m.last_payment_ref, m.last_payment_kind
        if settings.STRIPE_SECRET_KEY and ref:
            import stripe
            stripe.api_key = settings.STRIPE_SECRET_KEY
            try:
                if kind == "lifetime":
                    stripe.Refund.create(payment_intent=ref)
                    refunded = True
                else:
                    # Subscription: cancel future billing + refund the latest charge.
                    sub = stripe.Subscription.retrieve(ref)
                    stripe.Subscription.delete(ref)
                    inv_id = sub.get("latest_invoice")
                    if inv_id:
                        inv = stripe.Invoice.retrieve(inv_id)
                        pi = inv.get("payment_intent")
                        if pi:
                            stripe.Refund.create(payment_intent=pi)
                            refunded = True
                note = "Refund issued to your original payment method."
            except Exception:
                note = "We couldn't auto-process the refund — support will complete it."
        else:
            note = "Tier reverted (no live charge on record to refund)."

        # Revert membership regardless, so access matches the refund.
        m.tier = "free"
        m.lifetime = False
        m.founding = False
        m.last_paid_at = None
        m.last_payment_ref = ""
        m.last_payment_kind = ""
        m.tier_until = None
        m.save(update_fields=[
            "tier", "lifetime", "founding", "last_paid_at", "last_payment_ref",
            "last_payment_kind", "tier_until", "updated_at",
        ])
        # A report kept by paying is not kept once the payment is given back.
        from .models import TakeScore
        TakeScore.everything.filter(user=request.user, report_kept=True).update(report_kept=False)
        return Response({"downgraded": True, "refunded": refunded, "tier": m.tier, "note": note})


@method_decorator(csrf_exempt, name="dispatch")
class StripeWebhookView(APIView):
    """Stripe calls this server-to-server; no user auth, signature-verified."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        if not (settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET):
            return Response({"detail": "Stripe is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        import stripe
        sig = request.META.get("HTTP_STRIPE_SIGNATURE", "")
        try:
            stripe.Webhook.construct_event(request.body, sig, settings.STRIPE_WEBHOOK_SECRET)
        except (ValueError, stripe.error.SignatureVerificationError):
            return Response({"detail": "invalid signature"}, status=status.HTTP_400_BAD_REQUEST)
        # Signature verified — now read the body ourselves rather than using
        # what construct_event returned.
        #
        # It returns a StripeObject, which WAS a dict subclass when this was
        # written and is not one in stripe-python 15. It kept `__getitem__` and
        # lost `.get()`, so every `obj.get("metadata")` below raised
        # AttributeError and this endpoint answered 500 to every event it
        # actually handles — wallet fundings, tier grants, cancellations and
        # 18+ verifications alike. Nothing in the app could see it: the failure
        # was entirely on Stripe's side of the call, and `requirements.txt`
        # floated at `stripe>=8.0`, so it arrived on a deploy that changed no
        # code of ours.
        #
        # Plain JSON is the shape the handlers below were written against and
        # the one Stripe documents. It cannot drift with the library again.
        event = json.loads(request.body)

        from django.contrib.auth import get_user_model
        etype = event["type"]
        if etype == "checkout.session.completed":
            obj = event["data"]["object"]
            meta = obj.get("metadata") or {}
            kind = meta.get("kind")
            uid = meta.get("user_id") or obj.get("client_reference_id")
            user = get_user_model().objects.filter(pk=uid).first() if uid else None
            if uid and user is None and kind in stripe_cancel.SUBSCRIPTION_KINDS:
                # Paid for by an account that has been deleted since the Checkout
                # opened (a session stays payable for hours). There is no row to
                # attach the subscription to and nobody left to cancel it, so it
                # is cancelled here, now. A failure raises on purpose: a 5xx makes
                # Stripe retry, where a 200 is a subscription that bills forever.
                stripe_cancel.cancel_orphan(obj.get("subscription"), kind, uid)
            if kind == "autotopup" and user:
                # Saved-card recurring top-up set up — record the subscription so
                # each future invoice credits the wallet. First invoice credits
                # separately via invoice.payment_succeeded.
                sub = obj.get("subscription")
                if sub:
                    AutoTopUp.objects.update_or_create(
                        stripe_subscription_id=sub,
                        defaults={
                            "user": user,
                            "stripe_customer_id": obj.get("customer") or "",
                            "amount_cents": int(meta.get("amount_cents") or 0),
                            "interval": meta.get("interval") or "month",
                            "active": True,
                        },
                    )
            elif kind == "lifetime" and user:
                grant_lifetime(user)  # idempotent
                # Record the purchase for the 10-day refund window.
                m = membership_for(user)
                m.last_paid_at = timezone.now()
                m.last_payment_ref = obj.get("payment_intent") or ""
                m.last_payment_kind = "lifetime"
                m.save(update_fields=["last_paid_at", "last_payment_ref", "last_payment_kind", "updated_at"])
            elif kind == "founding_sub" and user:
                # Founding StatZ subscription — grant the tier and remember the
                # Stripe customer so a cancellation can downgrade the right user.
                m = membership_for(user)
                m.tier = FOUNDING_TIER
                m.founding = True
                cust = obj.get("customer")
                if cust:
                    m.stripe_customer_id = cust
                m.last_paid_at = timezone.now()
                m.last_payment_ref = obj.get("subscription") or ""
                m.last_payment_kind = meta.get("plan") or "year"
                m.tier_until = None   # a card subscription replaces any 🍥-bought period
                # Founding Fifty lands with the subscription for the same
                # reason it lands with the lifetime seat.
                _recheck_badges(user)
                m.save(update_fields=["tier", "founding", "stripe_customer_id", "last_paid_at", "last_payment_ref", "last_payment_kind", "tier_until", "updated_at"])
            elif kind == "statz_sub" and user:
                # Full-price StatZ subscription. Same shape as founding, minus
                # the founding flag — these members pay the standing rate and
                # are not grandfathered if it changes.
                m = membership_for(user)
                m.tier = "statz"
                cust = obj.get("customer")
                if cust:
                    m.stripe_customer_id = cust
                m.last_paid_at = timezone.now()
                m.last_payment_ref = obj.get("subscription") or ""
                m.last_payment_kind = "statz_" + (meta.get("plan") or "month")
                m.tier_until = None   # a card subscription replaces any 🍥-bought period
                m.save(update_fields=["tier", "stripe_customer_id", "last_paid_at", "last_payment_ref", "last_payment_kind", "tier_until", "updated_at"])
            elif kind == "premium_sub" and user:
                # Premium subscription — grant the tier and remember the Stripe
                # customer so a cancellation can downgrade the right user.
                m = membership_for(user)
                m.tier = "premium"
                cust = obj.get("customer")
                if cust:
                    m.stripe_customer_id = cust
                m.last_paid_at = timezone.now()
                m.last_payment_ref = obj.get("subscription") or ""
                m.last_payment_kind = "premium_" + (meta.get("plan") or "month")
                m.tier_until = None   # a card subscription replaces any 🍥-bought period
                m.save(update_fields=["tier", "stripe_customer_id", "last_paid_at", "last_payment_ref", "last_payment_kind", "tier_until", "updated_at"])
            else:
                intent = PaymentIntent.objects.filter(
                    provider=PaymentIntent.PROVIDER_STRIPE, provider_ref=obj.get("id")
                ).first()
                if intent:
                    _complete_intent(intent)
            if user and kind in stripe_cancel.SUBSCRIPTION_KINDS:
                # The membership row keeps only the NEWEST customer and
                # subscription, so Premium followed by StatZ would leave Premium
                # unnamed by any row. The ledger keeps every one.
                stripe_cancel.remember(user, obj.get("customer"), obj.get("subscription"), kind,
                                       amount_cents=obj.get("amount_total"), plan=meta.get("plan") or "")
        elif etype.startswith("identity.verification_session."):
            # Every ending is recorded (verified, requires_input with its reason, canceled,
            # processing); 18+ is set only on a verified pass whose DOB proves it.
            from .identity import mark_18plus_from_session
            mark_18plus_from_session(event["data"]["object"] or {})
        elif etype in ("invoice.payment_succeeded", "invoice.paid"):
            # A recurring auto-top-up invoice was paid — credit money + tier energy.
            _credit_autotopup_invoice(event["data"]["object"] or {})
        elif etype == "customer.subscription.deleted":
            sub_obj = event["data"]["object"] or {}
            ato = AutoTopUp.objects.filter(stripe_subscription_id=sub_obj.get("id")).first()
            if ato:
                # Auto-top-up cancelled/ended — stop it, never touch the tier.
                if ato.active:
                    ato.active = False
                    ato.save(update_fields=["active"])
            else:
                # A membership subscription ended — founding StatZ, full-price
                # StatZ or Premium. Downgrade to Free (unless lifetime).
                _downgrade_by_customer(sub_obj.get("customer"))
        elif etype == "invoice.payment_failed":
            # Renewal failed. If Stripe has no further retry scheduled
            # (next_payment_attempt is null), the sub is effectively dead now —
            # downgrade immediately instead of waiting for the eventual delete.
            obj = event["data"]["object"] or {}
            # An auto-top-up is not a membership. `_downgrade_by_customer`
            # matches on the Stripe customer alone, and a member's wallet
            # top-up rides the same customer as their subscription — so a
            # declined $5 top-up card would drop a paying StatZ member to Free.
            # The customer.subscription.deleted branch above already draws this
            # distinction; this one matched on customer and never asked.
            sub_id = _invoice_subscription_id(obj)
            is_topup = sub_id and AutoTopUp.objects.filter(
                stripe_subscription_id=sub_id).exists()
            if obj.get("next_payment_attempt") is None and not is_topup:
                _downgrade_by_customer(obj.get("customer"))
        return Response({"received": True})


# ---------------------------------------------------------------- PayPal

def _paypal_token():
    import requests
    r = requests.post(
        f"{settings.PAYPAL_API_BASE}/v1/oauth2/token",
        data={"grant_type": "client_credentials"},
        auth=(settings.PAYPAL_CLIENT_ID, settings.PAYPAL_SECRET),
        timeout=20,
    )
    r.raise_for_status()
    return r.json()["access_token"]


class PaypalCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not (settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET):
            return Response({"detail": "PayPal is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        amount_cents, err = _amount_or_error(request)
        if err:
            return err
        import requests
        token = _paypal_token()
        resp = requests.post(
            f"{settings.PAYPAL_API_BASE}/v2/checkout/orders",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "intent": "CAPTURE",
                "purchase_units": [{
                    "amount": {"currency_code": "USD", "value": f"{amount_cents / 100:.2f}"},
                    "description": "Music ConnectZ wallet funds",
                }],
                "application_context": {
                    "brand_name": "Music ConnectZ",
                    "user_action": "PAY_NOW",
                    "return_url": f"{settings.FRONTEND_URL}/?checkout=success&provider=paypal",
                    "cancel_url": f"{settings.FRONTEND_URL}/?checkout=cancel&provider=paypal",
                },
            },
            timeout=20,
        )
        if resp.status_code not in (200, 201):
            return Response({"detail": "PayPal order creation failed"}, status=status.HTTP_502_BAD_GATEWAY)
        order = resp.json()
        approve = next((l["href"] for l in order.get("links", []) if l.get("rel") == "approve"), None)
        PaymentIntent.objects.create(
            user=request.user, provider=PaymentIntent.PROVIDER_PAYPAL,
            provider_ref=order["id"], amount_cents=amount_cents,
        )
        return Response({"id": order["id"], "approve_url": approve})


def _capture_paypal_order(order_id):
    """Capture an approved PayPal order and credit the wallet, exactly once.
    Returns (intent, error_detail). Safe to call from the client view or the
    webhook — the PaymentIntent status guard keeps crediting idempotent."""
    intent = PaymentIntent.objects.filter(
        provider=PaymentIntent.PROVIDER_PAYPAL, provider_ref=order_id
    ).first()
    if not intent:
        return None, "unknown order"
    if intent.status == PaymentIntent.STATUS_COMPLETED:
        return intent, None
    import requests
    token = _paypal_token()
    resp = requests.post(
        f"{settings.PAYPAL_API_BASE}/v2/checkout/orders/{order_id}/capture",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=20,
    )
    data = resp.json() if resp.content else {}
    # 422 ORDER_ALREADY_CAPTURED means someone (the other path) already captured;
    # treat it as done and let _complete_intent be the idempotent crediter.
    already = any(d.get("issue") == "ORDER_ALREADY_CAPTURED" for d in (data.get("details") or []))
    if not already and (resp.status_code not in (200, 201) or data.get("status") != "COMPLETED"):
        return None, "capture not completed"
    _complete_intent(intent)
    return intent, None


class PaypalCaptureView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not (settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET):
            return Response({"detail": "PayPal is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        order_id = str(request.data.get("order_id", ""))
        # Ownership check: only the user who created the intent may capture here.
        owned = PaymentIntent.objects.filter(
            provider=PaymentIntent.PROVIDER_PAYPAL, provider_ref=order_id, user=request.user
        ).exists()
        if not owned:
            return Response({"detail": "unknown order"}, status=status.HTTP_404_NOT_FOUND)
        intent, err = _capture_paypal_order(order_id)
        if err == "unknown order":
            return Response({"detail": err}, status=status.HTTP_404_NOT_FOUND)
        if err:
            return Response({"detail": err}, status=status.HTTP_402_PAYMENT_REQUIRED)
        return Response({"wallet": WalletSerializer(wallet_for(request.user)).data})


@method_decorator(csrf_exempt, name="dispatch")
class PaypalWebhookView(APIView):
    """PayPal calls this server-to-server. Signature-verified against
    PAYPAL_WEBHOOK_ID so a stalled browser can't lose a paid order — we capture
    and credit from the webhook too. No user auth (the signature is the auth)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        if not (settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET and settings.PAYPAL_WEBHOOK_ID):
            return Response({"detail": "PayPal is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        import json
        import requests
        try:
            event = json.loads(request.body or b"{}")
        except ValueError:
            return Response({"detail": "bad body"}, status=status.HTTP_400_BAD_REQUEST)

        # Verify authenticity with PayPal before acting on anything.
        h = request.META.get
        verify = requests.post(
            f"{settings.PAYPAL_API_BASE}/v1/notifications/verify-webhook-signature",
            headers={"Authorization": f"Bearer {_paypal_token()}", "Content-Type": "application/json"},
            json={
                "auth_algo": h("HTTP_PAYPAL_AUTH_ALGO"),
                "cert_url": h("HTTP_PAYPAL_CERT_URL"),
                "transmission_id": h("HTTP_PAYPAL_TRANSMISSION_ID"),
                "transmission_sig": h("HTTP_PAYPAL_TRANSMISSION_SIG"),
                "transmission_time": h("HTTP_PAYPAL_TRANSMISSION_TIME"),
                "webhook_id": settings.PAYPAL_WEBHOOK_ID,
                "webhook_event": event,
            },
            timeout=20,
        )
        if verify.json().get("verification_status") != "SUCCESS":
            return Response({"detail": "invalid signature"}, status=status.HTTP_400_BAD_REQUEST)

        etype = event.get("event_type", "")
        resource = event.get("resource") or {}
        if etype == "CHECKOUT.ORDER.APPROVED":
            # Buyer approved — capture server-side so the credit doesn't depend
            # on the browser calling back.
            order_id = resource.get("id")
            if order_id:
                _capture_paypal_order(order_id)
        elif etype == "PAYMENT.CAPTURE.COMPLETED":
            # Capture done elsewhere — complete the matching intent idempotently.
            order_id = ((resource.get("supplementary_data") or {}).get("related_ids") or {}).get("order_id")
            if order_id:
                intent = PaymentIntent.objects.filter(
                    provider=PaymentIntent.PROVIDER_PAYPAL, provider_ref=order_id
                ).first()
                if intent and intent.status != PaymentIntent.STATUS_COMPLETED:
                    _complete_intent(intent)
        return Response({"received": True})
