"""The owner gives a member resources, with a message, from their profile.

`POST /api/economy/owner/grant/ {username, give: {energy, spinaz, promptz, money_cents}, message}` and the `GET` that
shows what the member holds and what one gift may be, so the owner reads the numbers BEFORE pressing.

Four rules, each here because a gift tool is where trust leaks:

* **Owner only, checked on the server** (`is_owner`). The profile screen hiding the control is a courtesy, not a lock.
* **It is a gift, not a spend: it costs the owner nothing and says so.** Resources are created for the member, so every
  gift writes its own ledger rows (LogZ shows "Gift from @owner: <message>") and tells the member who gave it and why.
  The rows are written in the same transaction as the balance move, not best-effort like `log_resource`, because an
  unexplained balance is exactly what LogZ exists to stop.
* **XP is not giftable, and it is not an oversight.** ⭐ is SkillZ progression: it shows effort, and a gifted amount would
  be progress nobody made (the substance rule). Ratings and skill levels are the same. Energy, SpinaZ, PromptZ and money
  are balances; a balance can be a gift.
* **A ceiling per gift, as a typo guard.** An extra zero on a cash gift is a real liability, so one gift is bounded
  (`CEILING`); a bigger one is several gifts, each with its own row. It is a guard against a slip, not a policy about
  generosity, and it is one constant.
"""
import re

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Transaction, Wallet, _bump_wallet, notify, wallet_for

# resource -> (wallet column, Transaction resource, label, emoji, ceiling in the wallet's own unit)
RESOURCES = {
    "energy": ("energy", Transaction.RES_ENERGY, "Energy", "⚡", 100_000),
    "spinaz": ("spinaz", Transaction.RES_SPINAZ, "SpinaZ", "🍥", 1_000_000),
    "promptz": ("promptz", Transaction.RES_PROMPTZ, "PromptZ", "🏷️", 100_000),
    "money_cents": ("money_cents", Transaction.RES_MONEY, "Money", "💵", 100_000),   # $1,000 a gift
}
MESSAGE_MAX = 160
NOT_GIFTABLE = ("XP is progress, and a gift of it would be progress nobody made, so it is not on this list. "
                "Ratings and skill levels are the same.")


def clean_message(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:MESSAGE_MAX]


def _shown(key, n):
    emoji = RESOURCES[key][3]
    return f"${n / 100:,.2f} {emoji}" if key == "money_cents" else f"{n:,} {emoji}"


def _target(username):
    return get_user_model().objects.filter(username__iexact=str(username or "").strip()).first()


def _balances(user):
    w = wallet_for(user)
    return {k: getattr(w, col) or 0 for k, (col, *_r) in RESOURCES.items()}


def _owner_only(request):
    from .views import is_owner
    if not is_owner(request.user):
        return Response({"detail": "Only the platform owner gives resources."}, status=status.HTTP_403_FORBIDDEN)
    return None


class OwnerGrantView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        no = _owner_only(request)
        if no:
            return no
        who = _target(request.query_params.get("username"))
        if not who:
            return Response({"detail": "member not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "username": who.username, "balances": _balances(who), "message_max": MESSAGE_MAX,
            "resources": [{"key": k, "label": v[2], "emoji": v[3], "ceiling": v[4], "unit": "cents" if k == "money_cents" else "units"}
                          for k, v in RESOURCES.items()],
            "cost": "Costs you nothing: it is created for them, and written to their LogZ with your name and message.",
            "not_giftable": NOT_GIFTABLE,
        })

    def post(self, request):
        no = _owner_only(request)
        if no:
            return no
        d = request.data or {}
        who = _target(d.get("username"))
        if not who:
            return Response({"detail": "member not found"}, status=status.HTTP_404_NOT_FOUND)
        give = d.get("give")
        if not isinstance(give, dict) or not give:
            return Response({"detail": "Say what to give, e.g. {\"spinaz\": 500}."}, status=status.HTTP_400_BAD_REQUEST)
        clean = {}
        for key, raw in give.items():
            if key == "xp":
                return Response({"detail": NOT_GIFTABLE}, status=status.HTTP_400_BAD_REQUEST)
            if key not in RESOURCES:
                return Response({"detail": f"'{key}' is not a resource you can give.", "allowed": sorted(RESOURCES)},
                                status=status.HTTP_400_BAD_REQUEST)
            # A whole number only: int(1.5) is 1, and a gift quietly rounded is a gift nobody typed.
            whole = isinstance(raw, int) and not isinstance(raw, bool) or (isinstance(raw, str) and raw.strip().isdigit())
            if not whole:
                return Response({"detail": f"{RESOURCES[key][2]}: give a whole number above zero."}, status=status.HTTP_400_BAD_REQUEST)
            n = int(raw)
            if n <= 0:
                return Response({"detail": f"{RESOURCES[key][2]}: give a number above zero."}, status=status.HTTP_400_BAD_REQUEST)
            if n > RESOURCES[key][4]:
                return Response({"detail": (f"{RESOURCES[key][2]}: one gift is at most {_shown(key, RESOURCES[key][4])}. "
                                            "Send more than one gift for more; each gets its own row."), "key": key},
                                status=status.HTTP_400_BAD_REQUEST)
            clean[key] = n
        message = clean_message(d.get("message"))
        note = f"Gift from @{request.user.username}" + (f": {message}" if message else "")
        with transaction.atomic():
            wallet_for(who)
            for key, n in clean.items():
                col, res, _label, _emoji, _ceiling = RESOURCES[key]
                _bump_wallet(who, col, n)
                Transaction.objects.create(
                    user=who, kind=Transaction.KIND_REWARD, resource=res, amount=n,
                    amount_cents=n if key == "money_cents" else 0, dev_tax_cents=0, note=note[:200],
                    app_key="ownergift", target="gift", visibility="restricted")
        parts = ", ".join(f"+{_shown(k, n)}" for k, n in clean.items())
        notify(who, "system", f"@{request.user.username} sent you {parts}" + (f": {message}" if message else "."),
               actor=request.user, item_id="gift")
        return Response({"given": clean, "to": who.username, "message": message,
                         "balances": _balances(who), "summary": parts}, status=status.HTTP_201_CREATED)
