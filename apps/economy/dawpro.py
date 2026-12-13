"""Arsenal's Pro Tools edits: open on every plan, a few times a day.

Consolidate, Freeze, Commit, Crossfade, Cut at hits, Ripple delete, Conform to grid (Beat Detective), a warp (Elastic Audio:
warp markers or Warp to grid) and a change of a track's pitch all run in the member's own browser on the member's
own audio, and nothing about the audio is sent here. What the server holds is only the number: **a tier says how OFTEN, never whether** —
Free 3, Premium 6, StatZ 12 in a rolling 24 hours (`catalog.TIER_LIMITS["daw_pro_runs"]`, Corey's numbers, the same as PaneZ and Clean
ConnectZ). It costs no ⚡, 🍥 or 🏷️, and the screen reads `state()` BEFORE the button is pressed, because a limit is a price.

* **An edit counts when it has finished.** The screen asks `GET` first ("2 of 3 left today"), runs the edit, then `POST`s to record it. A
  failed or cancelled edit is never posted, so it costs nothing.
* **What puts a member back where they were is never counted**: Unfreeze, Heal and Undo are not in `KINDS`, and neither are the safety
  switches (Rec Safe, Solo Safe) or moving about (Spot, jumping to a hit). A number that could trap a track frozen, or stop somebody
  locking a take against being recorded over, would be the door-out the ladder rule exists to prevent.
* **The record is the gate.** `POST` refuses past the number, writing nothing. The screen also runs the edit on the member's own device,
  so this is a plan's shape and not a security boundary — the same as every other client-run feature on this ladder.
* **Rolling, not a calendar day** (a UTC midnight is early evening in New York), counted as rows, so nothing drifts.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import limits_for
from .models import DawProUse, membership_for

WINDOW_HOURS = 24
KEY = "daw_pro_runs"
# One closed list, so a typo is a 400 and not a quietly different row, and so the day's spending can be read back by kind.
KINDS = ("consolidate", "freeze", "commit", "crossfade", "cuthits", "ripple", "tempo", "conform", "warp", "pitch")


PITCH_KEY = "daw_pitch_runs"     # pitch has its own day, so trying a few pitches never spends the day's Consolidates and Freezes


def _key(kind):
    return PITCH_KEY if kind == "pitch" else KEY


def cap_for(user, kind="freeze"):
    """This member's number for that kind's pool: an int, or None for unlimited."""
    return limits_for(membership_for(user).tier).get(_key(kind))


def used_since(user, now=None, kind="freeze"):
    now = now or timezone.now()
    qs = DawProUse.objects.filter(user=user, at__gte=now - timedelta(hours=WINDOW_HOURS))
    return (qs.filter(kind="pitch") if kind == "pitch" else qs.exclude(kind="pitch")).count()


def _next(user, kind="freeze"):
    tier = membership_for(user).tier
    if tier == "free":
        return limits_for("premium").get(_key(kind))
    if tier == "premium":
        return limits_for("statz").get(_key(kind))
    return False


def state(user, kind="freeze"):
    cap, used = cap_for(user, kind), used_since(user, kind=kind)
    nxt = _next(user, kind)
    return {
        "limit": cap, "used": used, "unlimited": cap is None,
        "left": None if cap is None else max(0, cap - used),
        "can": cap is None or used < cap,
        "next_limit": nxt,                 # False on the top plan; None = unlimited
        "near": cap is not None and used >= cap - 1,
        "upgrade": ({"tab": "membershipz", "target": "membershipz-plans"} if nxt is not False else None),
        "window_hours": WINDOW_HOURS,
        "kinds": list(KINDS),
        "cost": "Free — no ⚡, 🍥 or 🏷️. An edit that finishes uses one of today's.",
        "note": "Failed or cancelled edits aren't counted. Unfreeze, Heal and Undo are never counted, and nor are Rec Safe, Solo Safe, Spot "
                "or jumping to a hit. Your audio never leaves this device.",
    }


class DawProView(APIView):
    """GET the number, before the press. POST {kind} records one finished edit (refused past the number, nothing written)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({**state(request.user), "pitch": state(request.user, "pitch")})

    def post(self, request):
        kind = str(request.data.get("kind") or "")
        if kind not in KINDS:
            return Response({"detail": f"kind must be one of: {', '.join(KINDS)}."}, status=status.HTTP_400_BAD_REQUEST)
        st = state(request.user, kind)
        if not st["can"]:
            nxt = st["next_limit"]
            more = "" if nxt is False else f" The next plan up allows {'any number' if nxt is None else nxt} a day."
            what = "pitch changes" if kind == "pitch" else "edits"   # its own line: a nested same-quote f-string needs Python 3.12
            return Response({"detail": f"You've used {st['used']} of {st['limit']} {what} in the last "
                                       f"{WINDOW_HOURS} hours — your plan's number.{more} Nothing was charged.",
                             "pro": st}, status=status.HTTP_403_FORBIDDEN)
        DawProUse.objects.create(user=request.user, kind=kind)
        return Response({"pro": state(request.user, kind)}, status=status.HTTP_201_CREATED)
