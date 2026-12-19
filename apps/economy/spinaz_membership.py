"""Paying for a membership with SpinaZ (Corey, Dec 2026): 100 🍥 = $1, for anything membership.

`GET membership/spinaz/` states every price BEFORE it is pressed, in 🍥 and in what it buys; `POST` is the press.

What a 🍥 purchase IS, because it is not a subscription:

* **A fixed period, never a recurring charge.** A month is 30 days and a year is 365 (`SPINAZ_PERIOD_DAYS`);
  lifetime is forever, as it is on a card. The period is `Membership.tier_until`, and `membership_for` puts the
  member back on Free the moment it passes (the hourly `expire_spinaz_memberships` sweeps the rest). Nothing here
  can bill anybody again, which is why it needs no cancel and no Stripe object.
* **One rate.** `catalog.spinaz_for_cents`: 1¢ a 🍥, the valuation the rest of the economy is already read in.
  No premium for paying in 🍥 and no discount for it either; the ONLY discount is the Founding 50's.
* **The Founding 50 is a discount that 🍥 can pay.** While a seat is left, the founding lifetime / year / month
  plans are sold here at the founding price (30% off StatZ) and the purchase claims the seat, race-safely, the way
  `grant_lifetime` does. A member who already holds a seat pays the founding price on every StatZ plan, which is
  what a founding rate is. Premium has no founding price.
* **Never over a plan billed some other way.** A card subscription or a lifetime seat is not a 🍥 period, so a
  second payment on top would be money for nothing. It is refused with the reason, never silently stacked.
* **Not refundable, and it says so first.** The 10-day refund window is a Stripe refund; a spent 🍥 has no charge
  to return, so a 🍥 purchase never opens it (`last_payment_*` stays untouched).
* **A downgrade is refused, an upgrade says what it replaces.** Holding StatZ for 40 more days and paying for
  Premium would take 🍥 for less than you have. Going UP starts the better plan now and the days left on the
  lower one are not credited; the card states how many before the press.

A purchase is one transaction: the conditional `spend_spinaz`, the seat count and the grant either all happen or
none do, so a failed grant can never leave 🍥 taken for nothing.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog
from .models import (Membership, TIER_DEBUG, TIER_FREE, TIER_PREMIUM, TIER_STATZ, founding_status, lapse_spinaz_period,
                     membership_for, notify, recheck_badges, spend_spinaz, wallet_for)

RANK = {TIER_FREE: 0, TIER_PREMIUM: 1, TIER_STATZ: 2, TIER_DEBUG: 2}
LABEL = {TIER_PREMIUM: "Premium", TIER_STATZ: "StatZ"}
# Three years ahead is the most one member may hold: a stack of paid time is not a reason to buy ten years.
MAX_AHEAD_DAYS = 1095

NOTE = ("Pay with 🍥 at 100 🍥 = $1. It buys a fixed period (30 days for a month, 365 for a year) and is never "
        "billed again; when it ends you are back on Free unless you renew. It is not refunded, because a spent 🍥 "
        "has no charge to return. A plan you pay for by card is separate and is never touched.")
EARN_NOTE = "Rating, referring, AdZ, OfferZ and everyday use (Lilith pays it automatically) earn 🍥; nothing here needs a card."


def _items(m, seats_left):
    """Every plan a member could buy, as (key, tier, plan, cents, claims_seat). Prices are catalog cents; the 🍥
    price is derived from them, never typed here."""
    f = catalog
    held = bool(m.founding)
    out = [
        ("premium_month", TIER_PREMIUM, "month", f.PREMIUM_MONTH_CENTS, False),
        ("premium_year", TIER_PREMIUM, "year", f.PREMIUM_YEAR_CENTS, False),
        ("statz_month", TIER_STATZ, "month", f.FOUNDING_MONTH_CENTS if held else f.STATZ_MONTH_CENTS, False),
        ("statz_year", TIER_STATZ, "year", f.FOUNDING_YEAR_CENTS if held else f.STATZ_YEAR_CENTS, False),
        ("lifetime", TIER_STATZ, "lifetime", f.FOUNDING_PRICE_CENTS if held else f.LIFETIME_PRICE_CENTS, False),
    ]
    if not held and seats_left > 0:
        out += [
            ("founding_month", TIER_STATZ, "month", f.FOUNDING_MONTH_CENTS, True),
            ("founding_year", TIER_STATZ, "year", f.FOUNDING_YEAR_CENTS, True),
            ("founding_lifetime", TIER_STATZ, "lifetime", f.FOUNDING_PRICE_CENTS, True),
        ]
    return out


def _active_period(m, now):
    return bool(m.tier_until and m.tier_until > now and not m.lifetime)


def _judge(m, tier, plan, claims_seat, seats_left, now):
    """(why_not, starts_at, ends_at, replaces_days) for one plan against this member's state. why_not is the
    member-facing sentence, or '' when it can be bought."""
    if m.lifetime:
        return "You already have StatZ for good.", None, None, 0
    cur = RANK.get(m.tier, 0)
    period = _active_period(m, now)
    if m.tier != TIER_FREE and not period:
        return ("Your plan is billed another way (card or set by hand), so paying again here would be money for "
                "nothing. End that plan first and come back."), None, None, 0
    if claims_seat and seats_left <= 0:
        return "The Founding 50 are all taken.", None, None, 0
    if period and RANK[tier] < cur:
        return f"You hold {LABEL.get(m.tier, m.tier)} until {m.tier_until:%b %-d, %Y}; this would give you less.", None, None, 0
    if plan == "lifetime":
        return "", now, None, (m.tier_until - now).days if period else 0
    days = catalog.SPINAZ_PERIOD_DAYS[plan]
    extend = period and RANK[tier] == cur
    start = m.tier_until if extend else now
    end = start + timedelta(days=days)
    if (end - now).days > MAX_AHEAD_DAYS:
        return f"That would put you more than {MAX_AHEAD_DAYS // 365} years ahead; renew nearer the end.", None, None, 0
    replaces = (m.tier_until - now).days if (period and not extend) else 0
    return "", start, end, max(0, replaces)


def state_for(user):
    now = timezone.now()
    m = membership_for(user)
    bal = wallet_for(user).spinaz or 0
    seats = founding_status()
    items = []
    for key, tier, plan, cents, claims in _items(m, seats["remaining"]):
        price = catalog.spinaz_for_cents(cents)
        why, start, end, replaces = _judge(m, tier, plan, claims, seats["remaining"], now)
        ok = not why
        short = max(0, price - bal)
        items.append({
            "key": key, "tier": tier, "label": LABEL[tier] + ("" if plan == "lifetime" else f" · {plan}")
                                                          + (" · lifetime" if plan == "lifetime" else ""),
            "plan": plan, "days": None if plan == "lifetime" else catalog.SPINAZ_PERIOD_DAYS[plan],
            "cents": cents, "spinaz": price, "founding": claims,
            "discount_pct": round(catalog.FOUNDING_DISCOUNT * 100) if (claims or (m.founding and tier == TIER_STATZ)) else 0,
            "cost": {"resource": "spinaz", "amount": price},
            "gain": {"tier": tier, "until": end.isoformat() if end else None, "forever": plan == "lifetime"},
            "replaces_days": replaces,
            "can_buy": ok and short == 0, "why_not": why, "short": short if ok else 0,
        })
    cur_period = _active_period(m, now)
    return {
        "rate": {"per_dollar": catalog.SPINAZ_PER_DOLLAR}, "balance": bal, "note": NOTE, "earn_note": EARN_NOTE,
        "current": {"tier": m.tier, "until": m.tier_until.isoformat() if cur_period else None,
                    "lifetime": bool(m.lifetime), "founding": bool(m.founding),
                    "billed_elsewhere": bool(m.tier != TIER_FREE and not cur_period and not m.lifetime)},
        "seats": {"remaining": seats["remaining"], "limit": seats["limit"]},
        "items": items,
    }


class SpinazMembershipView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(state_for(request.user))

    def post(self, request):
        key = str(request.data.get("item", "")).strip()
        now = timezone.now()
        claimed_seat = False
        with transaction.atomic():
            m = Membership.objects.select_for_update().get_or_create(user=request.user)[0]
            if m.tier_until and not m.lifetime and m.tier_until <= now:
                lapse_spinaz_period(m)
                m.refresh_from_db()
            seats_left = max(0, catalog.FOUNDING_LIMIT - Membership.objects.select_for_update().filter(founding=True).count())
            chosen = next((i for i in _items(m, seats_left) if i[0] == key), None)
            if not chosen:
                return Response({"detail": "That plan is not on offer to you right now.", **state_for(request.user)},
                                status=status.HTTP_400_BAD_REQUEST)
            _k, tier, plan, cents, claims = chosen
            why, start, end, replaces = _judge(m, tier, plan, claims, seats_left, now)
            if why:
                return Response({"detail": why, **state_for(request.user)}, status=status.HTTP_409_CONFLICT)
            price = catalog.spinaz_for_cents(cents)
            have = wallet_for(request.user).spinaz or 0
            if have < price:
                return Response({"detail": f"That is {price:,} 🍥 and you have {have:,}. Nothing was taken.",
                                 "short": price - have, **state_for(request.user)},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            label = LABEL[tier] + (" for life" if plan == "lifetime" else f" ({plan})") + (" — Founding 50" if claims else "")
            if spend_spinaz(request.user, price, f"Membership: {label}", app_key="membershipz", target="plans") is None:
                return Response({"detail": f"You do not have {price:,} 🍥. Nothing was taken.", **state_for(request.user)},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            m.tier = tier
            fields = ["tier", "tier_until", "updated_at"]
            if plan == "lifetime":
                m.lifetime, m.tier_until = True, None
                fields.append("lifetime")
            else:
                m.tier_until = end
            if claims:
                m.founding = True
                fields.append("founding")
                claimed_seat = True
            m.save(update_fields=fields)
        if claimed_seat or plan == "lifetime":
            recheck_badges(request.user)
        notify(request.user, "membership",
               f"{label} is yours" + ("" if plan == "lifetime" else f" until {end:%b %-d, %Y}") +
               f". −{price:,} 🍥.")
        return Response({"bought": True, "spent": price, **state_for(request.user)})
