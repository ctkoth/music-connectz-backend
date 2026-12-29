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
from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import MemberStep

SLUG = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,23}$")
KINDS = ("join", "tab", "download")
DEVICES = ("phone", "tablet", "desktop")
DOWNLOADS = ("apk", "exe", "exe-portable", "aab")
# Anything else a member downloads is kept as "<app>.<file type>" ("songz.png"): never the file's name or what is in it.
TYPES = ("wav", "mp3", "m4a", "ogg", "flac", "webm", "mp4", "mov", "png", "jpg", "jpeg", "webp", "gif", "svg", "pdf", "txt", "md",
         "csv", "json", "mid", "zip", "docx", "imagez", "file")
MADE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,28}\.(%s)$" % "|".join(TYPES))
OWN_LOG_ROWS = 50        # the owner's own opens are in the log too, but never enough of them to push the members out
JOIN_WINDOW_MIN = 30
PER_DAY = 300
KEEP_DAYS = 90
LOG_ROWS = 200
NOTE = ("Your own account is here too, in purple. Names are for you only. It is which screens a signed-in member opened, where they joined from and what they pressed "
        "download on (the app and the type of file), and whether that was on a phone, tablet or computer (recorded from Dec 29, 2026): never a file's name, or what they wrote, said or searched. Downloads other than the app itself are recorded from Dec 2026. The privacy policy says so, and a member's "
        "deletion removes their rows.")


class MemberStepView(APIView):
    """POST {kind, key, device?} — the member's own step. Anything unrecognised is dropped without an error (a count must never break a page)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        d = request.data if hasattr(request.data, "get") else {}
        kind, key = d.get("kind"), str(d.get("key") or "").strip().lower()[:40]
        if kind not in KINDS or (key and not (MADE if kind == "download" and "." in key else SLUG).match(key)):
            return Response(status=status.HTTP_204_NO_CONTENT)
        if kind == "download" and "." not in key and key not in DOWNLOADS:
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
        device = d.get("device")
        MemberStep.objects.create(user=u, kind=kind, key=key, device=device if device in DEVICES else "")
        return Response(status=status.HTTP_204_NO_CONTENT)


def tier_of(user):
    """owner / free / premium / statz as it is now. The owner's charts are coloured by it (Corey: purple, gray, blue, green)."""
    if user.is_staff or user.is_superuser:
        return "owner"
    t = getattr(getattr(user, "membership", None), "tier", "") or "free"
    return t if t in ("premium", "statz") else "free"


def _clock(dt):
    return dt.isoformat() if dt else None


def by_key(members, field, name):
    """The same rows turned round: per app (or per file), how many times and by whom, most used first."""
    out = {}
    for m in members:
        for x in m[field]:
            row = out.setdefault(x[name], {"key": x[name], "total": 0, "people": []})
            n = x.get("opens", x.get("times", 0))
            row["total"] += n
            row["people"].append({"username": m["username"], "tier": m["tier"], "n": n})
    for row in out.values():
        row["people"].sort(key=lambda p: (-p["n"], p["username"].lower()))
    return sorted(out.values(), key=lambda r: (-r["total"], r["key"]))


def member_rows(since):
    """Every member (the owner first, so the cap can never drop them) with every app they opened and every file they downloaded."""
    joins = {s.user_id: s for s in MemberStep.objects.filter(kind="join")}
    tabs, downs = {}, {}
    steps = MemberStep.objects.filter(at__gte=since).values("user_id", "key").annotate(n=Count("id"), last=Max("at")).order_by("-n", "key")
    for r in steps.filter(kind="tab"):
        tabs.setdefault(r["user_id"], []).append({"app": r["key"], "opens": r["n"], "last": _clock(r["last"])})
    for r in steps.filter(kind="download"):
        downs.setdefault(r["user_id"], []).append({"file": r["key"], "times": r["n"], "last": _clock(r["last"])})
    # Every kind of screen each member was on in the window, the most used first.
    screens = {}
    for r in (MemberStep.objects.filter(at__gte=since).exclude(device="").values("user_id", "device")
              .annotate(n=Count("id")).order_by("-n", "device")):
        screens.setdefault(r["user_id"], []).append(r["device"])
    members = []
    for u in (get_user_model().objects.select_related("membership")
              .order_by("-is_superuser", "-is_staff", "-date_joined")[:500]):
        j = joins.get(u.pk)
        t = tabs.get(u.pk, [])
        members.append({
            "username": u.username, "tier": tier_of(u), "joined": _clock(u.date_joined),
            "joined_from": (j.key or "direct") if j else "unknown",      # "unknown": joined before this was recorded
            "recorded": bool(j),
            "last_seen": _clock(getattr(getattr(u, "membership", None), "last_seen", None)),
            "devices": screens.get(u.pk, []),
            "tabs": t, "tabs_total": sum(x["opens"] for x in t),
            "downloads": downs.get(u.pk, []),
        })
    return members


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
        members = member_rows(since)
        who = request.query_params.get("user")
        trail = None
        if who:
            tu = get_user_model().objects.filter(username__iexact=who).first()
            if tu:
                trail = [{"kind": s.kind, "key": s.key or "direct", "device": s.device, "at": _clock(s.at)}
                         for s in MemberStep.objects.filter(user=tu, at__gte=since).order_by("at")[:300]]
        rows = MemberStep.objects.filter(at__gte=since).select_related("user", "user__membership").order_by("-at", "-id")
        mine = Q(user__is_staff=True) | Q(user__is_superuser=True)
        log = sorted([*rows.exclude(mine)[:LOG_ROWS], *rows.filter(mine)[:OWN_LOG_ROWS]], key=lambda s: (s.at, s.pk), reverse=True)
        log = [{"username": s.user.username, "tier": tier_of(s.user), "kind": s.kind, "key": s.key or "direct", "device": s.device,
                "at": _clock(s.at)} for s in log]
        got = {k: sorted({m["username"] for m in members if any(d["file"] == k for d in m["downloads"])}) for k in DOWNLOADS}
        return Response({"days": days, "members": members, "downloads": {k: v for k, v in got.items() if v},
                         "apps": by_key(members, "tabs", "app"), "files": by_key(members, "downloads", "file"),
                         "log": log, "trail": trail, "trail_user": who or "", "note": NOTE})
