"""JournalZ wave 5 — a daily reminder to write (Day One's), free, off until the member turns it on.

It only TELLS: an in-app notice (and a push for anybody who allowed them) at the member's chosen hour in their OWN day, and only on a day
they have not written an entry for. It pays nothing, counts nothing (no streak pressure beyond the streak that already exists) and never
fires twice for one local day (`told_for` is claimed with one conditional update before the notice is made, so two cron runs send one).
It never goes late: from the hour onward the same day, so a missed hourly run is caught up, and a day already written for is skipped.
Uses the existing `habit_reminder` kind, so the member's notification switches and quiet hours apply.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils import timezone

from .models import JournalEntry, JournalReminder

NOTE = ("An in-app notice, and a push if you allowed them, at the hour you pick in your own time — only on a day you have not "
        "written for yet. It pays nothing and counts nothing. Free; turn it off any time.")


def _state(r):
    return {"on": bool(r and r.on), "hour": r.hour if r else 20, "note": NOTE}


class JournalReminderView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_state(JournalReminder.objects.filter(user=request.user).first()))

    def put(self, request):
        d = request.data or {}
        r, _ = JournalReminder.objects.get_or_create(user=request.user)
        if "hour" in d:
            try:
                h = int(d["hour"])
            except (TypeError, ValueError):
                h = -1
            if not 0 <= h <= 23:
                return Response({"detail": "The hour is a whole number from 0 to 23."}, status=status.HTTP_400_BAD_REQUEST)
            r.hour = h
            r.told_for = None            # "tell me at 10 instead" works today
        if "on" in d:
            if not isinstance(d["on"], bool):
                return Response({"detail": "Say whether it is on (true or false)."}, status=status.HTTP_400_BAD_REQUEST)
            r.on = d["on"]
        r.save()
        return Response(_state(r))


def sweep(now=None):
    from .models import Notification, UserPreferences
    from .push import tz_of
    now = now or timezone.now()
    sent = 0
    rows = list(JournalReminder.objects.filter(on=True).select_related("user"))
    prefs = {p.user_id: p for p in UserPreferences.objects.filter(user_id__in=[r.user_id for r in rows])}
    for r in rows:
        p = prefs.get(r.user_id)
        local = now.astimezone(tz_of(p) if p else tz_of(UserPreferences()))
        day = local.date()
        if local.hour < r.hour or r.told_for == day:
            continue
        if JournalEntry.objects.filter(author=r.user, day=day).exists():
            continue
        won = JournalReminder.objects.filter(pk=r.pk).exclude(told_for=day).update(told_for=day)
        if not won:
            continue
        Notification.objects.create(user=r.user, kind="habit_reminder", text="📓 Your journal is waiting — a few honest lines is a day kept.",
                                    item_id="journalz:write")
        sent += 1
    return sent
