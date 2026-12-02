"""What the member's plan did for them in the last 30 days, in numbers they can check.

A plan's value is invisible until somebody hits a wall, so MembershipZ states it before they do: how many takes the coach scored, how many of
the plan's included Opus takes were used, how many Pro Tools edits, how much of the storage is in use. Every figure is a count of rows that
already exist (nothing is a model's opinion, nothing is estimated) and each carries where to go and open it. It is read-only, costs nothing,
and decides nothing: the limits are the server's own (`limits_for`, `opusincluded`, `dawpro`), read, never retyped.

The per-coach month card already exists (`takescorez.recap`, shared with `recap/share/`); this does not rebuild it. It says WHICH coaches
have enough takes for one (three, `takescorez.MIN_TAKES`) so the member can open it, which is the half that was missing: the card lived
only inside each coach's progress panel and nothing pointed there.
"""
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import dawpro, opusincluded
from .catalog import limits_for
from .models import DawProUse, TakeScore, membership_for, storage_used_bytes
from .takescorez import MIN_TAKES

DAYS = 30


def summary(user, now=None):
    now = now or timezone.now()
    since = now - timedelta(days=DAYS)
    tier = membership_for(user).tier
    lim = limits_for(tier)
    by_app = {r["app_key"]: r["n"] for r in TakeScore.objects.filter(user=user, created_at__gte=since).values("app_key").annotate(n=Count("id"))}
    pro = DawProUse.objects.filter(user=user, at__gte=since)
    cap_mb = lim.get("storage_mb")
    used_mb = round(storage_used_bytes(user) / 1048576, 1)
    return {
        "days": DAYS, "tier": tier,
        "takes": {"count": sum(by_app.values()), "by_coach": by_app,
                  "recap_ready": sorted(k for k, n in by_app.items() if n >= MIN_TAKES), "recap_needs": MIN_TAKES,
                  "open_in": {"tab": "singz", "target": "singz:progress"}},
        "opus": opusincluded.state(user),
        "pro_tools": {"edits": pro.exclude(kind="pitch").count(), "pitch": pro.filter(kind="pitch").count(),
                      "daily_limit": dawpro.cap_for(user), "daily_pitch_limit": dawpro.cap_for(user, "pitch"),
                      "open_in": {"tab": "arsenal", "target": ""}},
        "storage": {"used_mb": used_mb, "limit_mb": cap_mb,
                    "open_in": {"tab": "filez", "target": ""}},
        "note": "Counts of what you actually did in the last 30 days. Nothing here is estimated, and none of it changes a score or a price.",
    }


class PlanMonthView(APIView):
    """GET /api/economy/planmonth/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(summary(request.user))
