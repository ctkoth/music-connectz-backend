"""Buy Energy with wallet money, at 80% of the 1¢-a-⚡ list price (Corey, Dec 2026).

100 ⚡ costs 80¢ — flat, every tier, stated on the button before it is pressed.
**Only Energy is sold this way.** SpinaZ is deliberately NOT: it is earned, it pays
cash-like rewards, and a discounted way to buy it would make it a currency to arbitrage.

* **A spend, not a charge to a card**: the money comes out of the member's wallet
  (`money_cents`), in one conditional update, so two presses at once cannot both pass
  and a balance cannot go under. A refused purchase moves nothing and writes nothing.
* **Whole hundreds only**, `MIN_PACK` to `MAX_PACK` ⚡ a purchase. A fractional pack would
  be a rounding decision made for the member.
* **It does not stack with a top-up's bonus, and the quote says which is better.**
  Adding funds already grants ⚡ by plan (`ENERGY_TOPUP_MULT`: 1x / 2x / 4x per cent). That
  is the better rate on Premium and StatZ, so the quote serves both and says so rather than
  letting a member pay more than they have to.
* Both halves are in LogZ: the money leaving and the ⚡ arriving, each with the reason.
"""
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ENERGY_TOPUP_MULT, Transaction, Wallet, award_energy, log_resource, membership_for, wallet_for

CENTS_PER_100 = 80          # the price of 100 ⚡
PACK = 100                  # one step
MIN_PACK = 100
MAX_PACK = 10_000           # a purchase; a typo guard, not a plan limit
NOTE = ("100 ⚡ costs 80¢, on every plan, taken from your wallet balance. Nothing is charged if your balance "
        "cannot cover it. Adding funds instead gives you ⚡ by plan, which is the better rate on "
        "Premium and StatZ.")


def cost_cents(energy):
    """80¢ per 100 ⚡; the caller has already checked it is a whole pack."""
    return energy // PACK * CENTS_PER_100


def quote(user):
    w = wallet_for(user)
    tier = membership_for(user).tier
    mult = ENERGY_TOPUP_MULT.get(tier, 1)
    have = w.money_cents or 0
    return {
        "cents_per_100": CENTS_PER_100, "pack": PACK, "min": MIN_PACK, "max": MAX_PACK,
        "balance_cents": have, "balance_energy": w.energy or 0,
        "affordable_energy": min(MAX_PACK, have // CENTS_PER_100 * PACK),
        "topup": {"energy_per_dollar": 100 * mult,
                  "better": 100 * mult > 100 * 100 // CENTS_PER_100,
                  "note": "Adding funds grants ⚡ by plan: per dollar added."},
        "note": NOTE,
    }


class EnergyBuyView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(quote(request.user))

    def post(self, request):
        try:
            energy = int(request.data.get("energy"))
        except (TypeError, ValueError):
            return Response({"detail": "Say how much ⚡ to buy, in whole hundreds. Nothing was charged."},
                            status=status.HTTP_400_BAD_REQUEST)
        if energy < MIN_PACK or energy > MAX_PACK or energy % PACK:
            return Response({"detail": f"Buy ⚡ in whole hundreds, {MIN_PACK:,} to {MAX_PACK:,} at a time. "
                                       "Nothing was charged."}, status=status.HTTP_400_BAD_REQUEST)
        price = cost_cents(energy)
        wallet_for(request.user)
        with transaction.atomic():
            moved = Wallet.objects.filter(user=request.user, money_cents__gte=price).update(
                money_cents=F("money_cents") - price, updated_at=timezone.now())
            if not moved:
                have = wallet_for(request.user).money_cents or 0
                return Response({"detail": f"You need ${price / 100:.2f} for {energy:,} ⚡ and have ${have / 100:.2f}. "
                                           "Nothing was charged.", "price_cents": price, "balance_cents": have},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            log_resource(request.user, Transaction.RES_MONEY, -price, f"Bought {energy:,} ⚡",
                         app_key="energy", target="energy-buy")
            new = award_energy(request.user, energy, f"Bought with ${price / 100:.2f}",
                               app_key="energy", target="energy-buy")
        return Response({"bought": energy, "paid_cents": price, "energy": new, **quote(request.user)},
                        status=status.HTTP_201_CREATED)
