"""Where each signed-in member goes — for the platform owner, and nobody else.

The anonymous tab counts (`tabopens.py`) say WHAT is used and never who. This is the other half, on purpose separate: a row per
thing a signed-in member did — where they JOINED from, a TAB they opened, an app file they pressed DOWNLOAD on — readable only by
the owner (`is_owner`, checked on the server), so the owner can see where a beginner got lost. It is app navigation only: no
content, no message, no search, nothing a member wrote. It is disclosed in the privacy policy, and a member's deletion cascades it.

- `join` is written once, and only for an account made in the last `JOIN_WINDOW_MIN` minutes, so a member cannot rewrite where
  they came from later and the client cannot invent a history for an old account.
- Rows are capped per member per day and kept `KEEP_DAYS` days (swept when the owner reads), so it cannot grow without bound.
"""
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Max
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import MemberStep

SLUG = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,23}$")
KINDS = ("join", "tab", "download")
DOWNLOADS = ("apk", "exe", "exe-portable", "aab")
JOIN_WINDOW_MIN = 30
PER_DAY = 300
KEEP_DAYS = 90
LOG_ROWS = 200
NOTE = ("Members only: your own owner and staff accounts are left out. Only you see this. It is which screens a signed-in member opened, where they joined from and which app file they pressed "
        "download on: navigation only, never what they wrote, said or searched. The privacy policy says so, and a member's "
        "deletion removes their rows.")


class MemberStepView(APIView):
    """POST {kind, key} — the member's own step. Anything unrecognised is dropped without an error (a count must never break a page)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        d = request.data if hasattr(request.data, "get") else {}
        kind, key = d.get("kind"), str(d.get("key") or "").strip().lower()[:24]
        if kind not in KINDS or (key and not SLUG.match(key)):
            return Response(status=status.HTTP_204_NO_CONTENT)
        if kind == "download" and key not in DOWNLOADS:
            return Response(status=status.HTTP_204_NO_CONTENT)
        u = request.user
        if kind == "join":
            fresh = u.date_joined >= timezone.now() - timedelta(minutes=JOIN_WINDOW_MIN)
            if not fresh or MemberStep.objects.filter(user=u, kind="join").exists():
                return Response(status=status.HTTP_204_NO_CONTENT)
        elif not key:
            return Response(status=status.HTTP_204_NO_CONTENT)
        day = timezone.now() - timedelta(hours=24)
        if MemberStep.objects.filter(user=u, at__gte=day).count() >= PER_DAY:
            return Response(status=status.HTTP_204_NO_CONTENT)
        MemberStep.objects.create(user=u, kind=kind, key=key)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _clock(dt):
    return dt.isoformat() if dt else None


class MemberPathView(APIView):
    """GET owner/members/path/?days=7|30|90[&user=<username>] — every member with where they joined from, last seen, the tabs they
    opened (counts, most first), the files they downloaded, and — for one member — their steps in order."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner sees this."}, status=status.HTTP_403_FORBIDDEN)
        try:
            days = int(request.query_params.get("days", 30))
        except (TypeError, ValueError):
            days = 30
        days = days if days in (7, 30, 90) else 30
        now = timezone.now()
        MemberStep.objects.filter(at__lt=now - timedelta(days=KEEP_DAYS)).delete()
        since = now - timedelta(days=days)
        User = get_user_model()
        # The owner reads this to see what MEMBERS do, so their own (and staff) accounts are not in it. Same rule as `is_owner`.
        others = User.objects.filter(is_staff=False, is_superuser=False)
        joins = {s.user_id: s for s in MemberStep.objects.filter(kind="join")}
        tabs, downs = {}, {}
        for r in (MemberStep.objects.filter(at__gte=since, kind="tab").values("user_id", "key")
                  .annotate(n=Count("id"), last=Max("at")).order_by("-n")):
            tabs.setdefault(r["user_id"], []).append({"app": r["key"], "opens": r["n"], "last": _clock(r["last"])})
        for r in (MemberStep.objects.filter(kind="download").values("user_id", "key").annotate(n=Count("id"), last=Max("at"))):
            downs.setdefault(r["user_id"], []).append({"file": r["key"], "times": r["n"], "last": _clock(r["last"])})
        members = []
        for u in others.order_by("-date_joined")[:500]:
            j = joins.get(u.pk)
            t = tabs.get(u.pk, [])
            members.append({
                "username": u.username, "joined": _clock(u.date_joined),
                "joined_from": (j.key or "direct") if j else "unknown",      # "unknown": joined before this was recorded
                "recorded": bool(j),
                "last_seen": _clock(getattr(getattr(u, "membership", None), "last_seen", None)),
                "tabs": t[:12], "tabs_total": sum(x["opens"] for x in t),
                "downloads": downs.get(u.pk, []),
            })
        who = request.query_params.get("user")
        trail = None
        if who:
            tu = others.filter(username__iexact=who).first()
            if tu:
                trail = [{"kind": s.kind, "key": s.key or "direct", "at": _clock(s.at)}
                         for s in MemberStep.objects.filter(user=tu, at__gte=since).order_by("at")[:300]]
        log = [{"username": s.user.username, "kind": s.kind, "key": s.key or "direct", "at": _clock(s.at)}
               for s in MemberStep.objects.filter(at__gte=since, user__is_staff=False, user__is_superuser=False)
               .select_related("user").order_by("-at", "-id")[:LOG_ROWS]]
        got = {k: sorted({m["username"] for m in members if any(d["file"] == k for d in m["downloads"])}) for k in DOWNLOADS}
        return Response({"days": days, "members": members, "downloads": {k: v for k, v in got.items() if v},
                         "log": log, "trail": trail, "trail_user": who or "", "note": NOTE})
