"""The owner's usage charts as other people may see them: totals, and nobody named but the owner.

WHO may open them is the owner's own visibility setting (`platform_charts`: Private, Restricted to members, Public, or FriendZ /
FanZ / PartnerZ / one of their GroupZ), read by the same `visibility.can_see` as every profile field. Private until they change it.

WHAT they see is not a setting. Members were told in the privacy policy that only the owner reads which apps they open, so no
audience gets a member's name, amounts, or a row so small it points at somebody: under MIN_PEOPLE members, a row's member half is
withheld, and a plan split with a group that small in it is too.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .memberpath import by_key, member_rows, tier_of
from .owner_purchases import collect

MIN_PEOPLE = 5
KINDS = {"plan": "Plans", "funds": "Wallet funds", "credits": "PromptZ", "merch": "Merch", "beat": "Beats"}
NOTE = (f"Totals for the last 30 days. Members are never named, and anything fewer than {MIN_PEOPLE} members did is left out. "
        "Purple is the platform owner.")


def safe(rows):
    out = []
    for r in rows:
        members = [p for p in r["people"] if p["tier"] != "owner"]
        mine = sum(p["n"] for p in r["people"] if p["tier"] == "owner")
        shown = members if len(members) >= MIN_PEOPLE else []
        if not shown and not mine:
            continue
        split = {}
        for p in shown:
            split.setdefault(p["tier"], []).append(p["n"])
        whole = all(len(v) >= MIN_PEOPLE for v in split.values())
        out.append({"key": r["key"], "total": mine + sum(p["n"] for p in shown), "owner": mine, "members": len(shown),
                    "tiers": {k: sum(v) for k, v in split.items()} if whole else None})
    return sorted(out, key=lambda r: (-r["total"], r["key"]))


class SharedChartsView(APIView):
    """GET owner/charts/shared/ : open to whoever the owner's setting lets in, signed in or not."""
    permission_classes = [AllowAny]

    def get(self, request):
        from .models import profile_for
        from .views import platform_owner
        from .visibility import can_see
        owner = platform_owner()
        if not owner or not can_see(profile_for(owner), "platform_charts", request.user):
            return Response({"shared": False, "detail": "These charts aren't shared with you."})
        since = timezone.now() - timedelta(days=30)
        members = member_rows(since)
        items, _cut = collect(since)
        bought = [{"username": u.username, "tier": tier_of(u),
                   "bought": [{"kind": k, "times": sum(1 for i in items[u.pk] if i["kind"] == k)} for k in {i["kind"] for i in items[u.pk]}]}
                  for u in get_user_model().objects.filter(pk__in=items).select_related("membership")]
        return Response({"shared": True, "owner": owner.username, "note": NOTE,
                         "apps": safe(by_key(members, "tabs", "app")), "files": safe(by_key(members, "downloads", "file")),
                         "purchases": [{**r, "key": KINDS.get(r["key"], r["key"])} for r in safe(by_key(bought, "bought", "kind"))]})
