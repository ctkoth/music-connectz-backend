"""Premium to StatZ for the price difference, and 15% off that for 90 minutes, once (Corey, Dec 26, 2026).

* **The difference** is the StatZ price for the plan picked, less what this member last paid for Premium. It is the first payment
  only; the screen says what comes after it. Lifetime is the one payment, so there is nothing after. Premium stops as StatZ starts, and because its price is already taken off, its unused days
  are not credited a second time (`planz.supersede`).
* **A founding seat is used while one is left**, or somebody going up would renew at more than the page beside it offers.
* **The 90 minutes are one stored time**, started the first time the offer is on their screen and never again. The checkout is sent the
  price that was on the button and refuses it when it no longer holds: never a quiet higher charge.
* **"No thanks" gets one last chance: 30% off for 30 seconds, once** (`decline`). It runs beside the 90 minutes rather than ending them,
  because they were told 90 minutes. After it the offer stops being shown in the offers panel. A press is given `GRACE` seconds to
  arrive, so somebody who pressed in time isn't refused for a slow phone.
* A yearly Premium has paid more than a month of StatZ costs, so only the year and lifetime are offered to it here. What it traded away: somebody
  late in a Premium year gets a full StatZ year for the difference.
"""
import logging
from datetime import datetime, timedelta

import stripe
from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import stripe_cancel
from .catalog import FOUNDING_PLANS, PREMIUM_PLANS, STATZ_PLANS

log = logging.getLogger(__name__)

PERCENT_OFF = 15
MINUTES = 90
LAST_PERCENT = 30
LAST_SECONDS = 30
GRACE = 5
LEAST_CENTS = 100        # a difference under a dollar is not an upgrade price worth a card charge
CHANGED = "That price has ended, so nothing was charged. The price now is on the button."


def _paid(m):
    """Cents they last paid for the Premium they are on, or 0 when it wasn't bought by card."""
    from .models import StripeSubscription
    ref = m.last_payment_ref or ""
    if m.tier != "premium" or not ref.startswith("sub_") or m.tier_until:
        return 0
    row = StripeSubscription.objects.filter(stripe_subscription_id=ref).values_list("amount_cents", flat=True).first()
    return row or PREMIUM_PLANS.get((m.last_payment_kind or "").replace("premium_", ""), {}).get("cents", 0)


def quote(user, grace=0):
    """What going up costs this member now, or None: {percent_off, ends_at, founding, plans: {month|year|lifetime: {...cents}}}."""
    from .models import founding_status, membership_for
    if not settings.STRIPE_SECRET_KEY:
        return None
    m = membership_for(user)
    paid = _paid(m)
    if not paid:
        return None
    founding = founding_status()["remaining"] > 0
    now = timezone.now()
    last = bool(m.upgrade_last_ends and m.upgrade_last_ends + timedelta(seconds=grace) > now)
    sale = bool(m.upgrade_sale_ends and m.upgrade_sale_ends > now)
    off = LAST_PERCENT if last else PERCENT_OFF if sale else 0
    ends = m.upgrade_last_ends if last else m.upgrade_sale_ends if sale else None
    plans = {}
    for k, p in (FOUNDING_PLANS if founding else STATZ_PLANS).items():
        diff = p["cents"] - paid
        if diff >= LEAST_CENTS:
            plans[k] = {"cents": round(diff * (100 - off) / 100), "difference_cents": diff,
                        "then_cents": p["cents"] if p["interval"] else 0, "full_cents": STATZ_PLANS[k]["cents"]}
    if not plans:
        return None
    return {"paid_cents": paid, "founding": founding, "percent_off": off, "last_chance": last,
            "can_decline": bool(m.upgrade_sale_ends) and not m.upgrade_last_ends,
            "ends_at": ends.isoformat() if ends else None, "now": now.isoformat(), "plans": plans, "why": reasons()}


def reasons():
    """Why go up, the biggest reason first (Corey, Dec 26, 2026). Every number is read from what gates it."""
    from .catalog import MASTERING, TIER_LIMITS
    from .models import DEV_TAX, PROMPT_ALLOWANCE
    from .releasez import EXTRA_CENTS, PER_MONTH
    p, s = "premium", "statz"
    gb = lambda t: round(TIER_LIMITS[t]["storage_mb"] / 1024)
    keep = lambda t: 100 - round(DEV_TAX[t] * 100)
    return [
        f"Release every song you make, no extra fee. Premium pays ${EXTRA_CENTS[p] / 100:.0f} for each one past {PER_MONTH[p]} a month",
        f"{PROMPT_ALLOWANCE[s]} free AI prompts a day instead of {PROMPT_ALLOWANCE[p]}, for coaching and writing",
        "Autotune, automation and one-press vocal mixing in every DAW",
        f"Keep {keep(s)}% of what you sell instead of {keep(p)}%",
        f"Cover everybody you work with: files up to {TIER_LIMITS[s]['upload_mb'] // 1024} GB each in a collab instead of {TIER_LIMITS[p]['upload_mb'] // 1024} GB",
        "See who viewed your posts",
        f"{gb(s)} GB of storage instead of {gb(p)} GB, and {MASTERING[s]['wav_bits']}-bit masters",
    ]


def pitch(q, started):
    """The offer in words, off the same quote the button charges."""
    k = "month" if "month" in q["plans"] else "year"
    p = q["plans"][k]
    line = f"${p['cents'] / 100:.2f} for the first {k}, then ${p['then_cents'] / 100:.2f} a {k}."
    if not started:
        line += f" Open it and you get {PERCENT_OFF}% off that for {MINUTES} minutes, once."
    return line


def start(user):
    """Start the 90 minutes the first time the offer is on the screen. Conditional, so two requests start one clock."""
    from .models import Membership
    if quote(user):
        Membership.objects.filter(user=user, upgrade_sale_ends__isnull=True).update(upgrade_sale_ends=timezone.now() + timedelta(minutes=MINUTES))
    return quote(user)


def decline(user):
    """No thanks. The first one starts the last chance; any other changes nothing."""
    from .models import Membership
    if quote(user):
        Membership.objects.filter(user=user, upgrade_last_ends__isnull=True).update(upgrade_last_ends=timezone.now() + timedelta(seconds=LAST_SECONDS))
    return quote(user)


class UpgradeView(APIView):
    """GET membership/upgrade/ — my price, or null. POST {seen: true} starts the 90 minutes; POST {decline: true} starts the
    30 seconds; POST {plan, cents} opens the card page."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"offer": quote(request.user)})

    def post(self, request):
        if request.data.get("seen") is True:
            return Response({"offer": start(request.user)})
        if request.data.get("decline") is True:
            return Response({"offer": decline(request.user)})
        q, name = quote(request.user), request.data.get("plan")
        plan = (q or {}).get("plans", {}).get(name)
        if not plan:
            return Response({"detail": "There's no upgrade price for you here, so nothing was charged. The usual prices are on this page.",
                             "offer": q}, status=status.HTTP_409_CONFLICT)
        if request.data.get("cents") != plan["cents"]:
            just = quote(request.user, GRACE)["plans"][name]      # pressed as the last chance ran out
            if request.data.get("cents") != just["cents"]:
                return Response({"detail": CHANGED, "offer": q}, status=status.HTTP_409_CONFLICT)
            plan = just
        cfg = (FOUNDING_PLANS if q["founding"] else STATZ_PLANS)[name]
        client = stripe_cancel._client(settings.STRIPE_SECRET_KEY)
        back = f"{settings.FRONTEND_URL}/?checkout=%s&provider=stripe&kind=statz&plan={name}"
        params = {
            "mode": cfg["mode"],
            "line_items": [{"quantity": 1, "price_data": {"currency": "usd", "unit_amount": cfg["cents"],
                                                          **({"recurring": {"interval": cfg["interval"]}} if cfg["interval"] else {}),
                                                          "product_data": {"name": f"Music ConnectZ — {'Founding ' if q['founding'] else ''}StatZ ({name})"}}}],
            "success_url": back % "success", "cancel_url": back % "cancel", "client_reference_id": str(request.user.id),
            "metadata": {"kind": cfg["kind"], "user_id": str(request.user.id), "plan": name, "upgrade": "1"},
        }
        if q["ends_at"]:
            # Stripe's shortest checkout is 30 minutes, so one opened near the end can be finished shortly after it.
            params["expires_at"] = int(max(datetime.fromisoformat(q["ends_at"]), timezone.now() + timedelta(minutes=31)).timestamp())
        try:
            coupon = client.v1.coupons.create({"amount_off": cfg["cents"] - plan["cents"], "currency": "usd", "duration": "once", "max_redemptions": 1,
                                               "name": "Going up from Premium"})
            s = client.v1.checkout.sessions.create({**params, "discounts": [{"coupon": coupon.id}]})
        except stripe.StripeError:
            log.exception("upgrade checkout for user %s", request.user.pk)
            return Response({"detail": "The card page didn't open, so nothing was charged. Try again in a minute."}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"url": s.url})
