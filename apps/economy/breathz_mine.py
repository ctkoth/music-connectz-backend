"""BreathZ, the member's own part: patterns they make, breaths they measure, the days they came, and a daily nudge.

- **Own patterns** are whole seconds, at least OWN_MIN_SECONDS long, and earn the smallest shipped amount inside the same five a day. How many is
  the plan's (`breath_patterns`, a LadderZ row); over it only a NEW one is refused.
- **A test is a measurement the member's own device made**, so it pays nothing, moves no rating, and nothing outside BreathZ reads it: a number a
  client reports is one anybody could type. No breath-HOLDING test, on purpose: competing with yourself to hold your breath is how people faint.
- **The nudge only tells**, once a day, from the chosen hour in their own time, and never on a day they have already breathed.
"""
from collections import Counter
from decimal import Decimal

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import TIER_LIMITS, higher_tiers_keep
from .models import BreathPattern, BreathReminder, BreathTest, membership_for

OWN_MIN_SECONDS, OWN_MAX_SECONDS, OWN_XP = 60, 1200, 15
RANGES = {"in": (1, 20), "hold": (0, 20), "out": (1, 40), "rest": (0, 20), "rounds": (1, 40)}
TEST_KINDS, TESTS_KEPT = ("note", "hiss"), 200
TEST_NOTE = ("Measured on your device: only the length and how level it was are kept, never the sound. Private to you, and it never changes a "
             "score or earns anything. Stop if you feel light-headed.")
REMIND_NOTE = ("An in-app notice, and a push if you allowed them, at the hour you pick in your own time, only on a day you haven't breathed yet. "
               "It pays nothing. Turn it off any time.")


def _zone(user):
    from .models import UserPreferences
    from .push import tz_of
    return tz_of(UserPreferences.objects.filter(user=user).first() or UserPreferences())


def pattern_of(user, key):
    """An own pattern in the shape of a shipped one, or None. `key` is "own:<id>"."""
    head, _, pk = str(key).partition(":")
    row = BreathPattern.objects.filter(user=user, pk=int(pk)).first() if head == "own" and pk.isdigit() else None
    return as_pattern(row) if row else None


def as_pattern(r):
    steps = [(ph, n) for ph, n in (("in", r.breathe_in), ("hold", r.hold), ("out", r.breathe_out), ("hold", r.rest)) if n]
    whole = sum(n for _, n in steps) * r.rounds
    said = f"In for {r.breathe_in}" + (f", hold {r.hold}" if r.hold else "") + f", out for {r.breathe_out}" + (f", hold {r.rest}" if r.rest else "") + "."
    return {"id": r.id, "key": f"own:{r.id}", "label": r.name, "what": said, "why": "", "xp": OWN_XP, "rounds": r.rounds,
            "min_seconds": max(OWN_MIN_SECONDS - 5, whole - 5), "steps": steps, "for": []}


def mine(user):
    """What BreathZ serves about this member beside the shipped patterns."""
    from apps.skillz.models import TrainingEvent
    from .breathz import APP_KEY, _pattern_dict
    tier, zone, now = membership_for(user).tier, _zone(user), timezone.now()
    since = now - timezone.timedelta(days=31)
    days = Counter(t.astimezone(zone).date() for t in TrainingEvent.objects.filter(
        profile__user=user, profile__app_key=APP_KEY, created_at__gte=since).values_list("created_at", flat=True))
    today = now.astimezone(zone).date()
    r = BreathReminder.objects.filter(user=user).first()
    tests = {k: [] for k in TEST_KINDS}
    for t in BreathTest.objects.filter(user=user):
        tests[t.kind].append({"id": t.id, "seconds": float(t.seconds), "wobble": float(t.wobble), "at": t.created_at.isoformat()})
    own = [as_pattern(p) for p in BreathPattern.objects.filter(user=user)]
    return {"own": [{**_pattern_dict(p), "id": p["id"]} for p in own], "own_min_seconds": OWN_MIN_SECONDS,
            "own_limit": TIER_LIMITS.get(tier, TIER_LIMITS["free"]).get("breath_patterns"),
            "own_next": higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("breath_patterns"), tier, "keeps"),
            "days": [{"day": d.isoformat(), "n": n} for d, n in sorted(days.items()) if (today - d).days < 30], "today": today.isoformat(),
            "tests": tests, "test_note": TEST_NOTE,
            "reminder": {"on": bool(r and r.on), "hour": r.hour if r else 18, "note": REMIND_NOTE}}


def _no(detail, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": detail}, status=code)


class _Mine(APIView):
    permission_classes = [IsAuthenticated]

    def whole(self, code=200):
        from .breathz import state
        return Response(state(self.request.user), status=code)


class BreathPatternsView(_Mine):
    def post(self, request):
        d, got = request.data or {}, {}
        name = " ".join(str(d.get("name") or "").replace("<", "").replace(">", "").split())[:30]
        if not name:
            return _no("Give it a name.")
        for k, (lo, hi) in RANGES.items():
            v = d.get(k, lo)
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                return _no(f"Each part is whole seconds: in 1 to 20, out 1 to 40, a hold up to 20, and 1 to 40 rounds.")
            got[k] = v
        whole = (got["in"] + got["hold"] + got["out"] + got["rest"]) * got["rounds"]
        if not OWN_MIN_SECONDS <= whole <= OWN_MAX_SECONDS:
            return _no(f"It lasts {whole} seconds. A pattern has to be between {OWN_MIN_SECONDS} seconds and {OWN_MAX_SECONDS // 60} minutes.")
        tier = membership_for(request.user).tier
        cap = TIER_LIMITS.get(tier, TIER_LIMITS["free"]).get("breath_patterns")
        if cap is not None and BreathPattern.objects.filter(user=request.user).count() >= cap:
            more = higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("breath_patterns"), tier, "keeps")
            return _no(f"Your plan keeps {cap} patterns of your own" + (f"; {more}" if more else "") + ". Every one you have stays.", status.HTTP_402_PAYMENT_REQUIRED)
        BreathPattern.objects.create(user=request.user, name=name, breathe_in=got["in"], hold=got["hold"], breathe_out=got["out"],
                                     rest=got["rest"], rounds=got["rounds"])
        return self.whole(status.HTTP_201_CREATED)


class BreathPatternView(_Mine):
    def delete(self, request, pk):
        if not BreathPattern.objects.filter(user=request.user, pk=pk).delete()[0]:
            return _no("No such pattern.", status.HTTP_404_NOT_FOUND)
        return self.whole()


class BreathTestsView(_Mine):
    def post(self, request):
        d = request.data or {}
        if d.get("kind") not in TEST_KINDS:
            return _no("A test is one long note or one long hiss.")
        try:
            secs, wob = (round(Decimal(str(float(d.get(k)))), 1) for k in ("seconds", "wobble"))
            if not (1 <= secs <= 180 and 0 <= wob <= 60):
                raise ValueError
        except (TypeError, ValueError, ArithmeticError):
            return _no("That measurement couldn't be read, so nothing was kept.")
        BreathTest.objects.create(user=request.user, kind=d["kind"], seconds=secs, wobble=wob)
        old = BreathTest.objects.filter(user=request.user).order_by("-created_at", "-id").values_list("id", flat=True)[TESTS_KEPT:]
        BreathTest.objects.filter(id__in=list(old)).delete()
        return self.whole(status.HTTP_201_CREATED)


class BreathTestView(_Mine):
    def delete(self, request, pk):
        if not BreathTest.objects.filter(user=request.user, pk=pk).delete()[0]:
            return _no("No such test.", status.HTTP_404_NOT_FOUND)
        return self.whole()


class BreathReminderView(_Mine):
    def put(self, request):
        d = request.data or {}
        if "hour" in d and (isinstance(d["hour"], bool) or not isinstance(d["hour"], int) or not 0 <= d["hour"] <= 23):
            return _no("The hour is a whole number from 0 to 23.")
        if "on" in d and not isinstance(d["on"], bool):
            return _no("Say whether it is on (true or false).")
        r, _ = BreathReminder.objects.get_or_create(user=request.user)
        if "hour" in d:
            r.hour, r.told_for = d["hour"], None
        if "on" in d:
            r.on = d["on"]
        r.save()
        return self.whole()


def sweep(now=None):
    """Tell everybody who is due. Claimed before it is sent, so two runs send one."""
    from apps.skillz.models import TrainingEvent
    from .breathz import APP_KEY
    from .models import Notification, UserPreferences
    from .push import tz_of
    now, sent = now or timezone.now(), 0
    rows = list(BreathReminder.objects.filter(on=True).select_related("user"))
    prefs = {p.user_id: p for p in UserPreferences.objects.filter(user_id__in=[r.user_id for r in rows])}
    for r in rows:
        local = now.astimezone(tz_of(prefs.get(r.user_id) or UserPreferences()))
        day, began = local.date(), local.replace(hour=0, minute=0, second=0, microsecond=0)
        if local.hour < r.hour or r.told_for == day:
            continue
        if TrainingEvent.objects.filter(profile__user=r.user, profile__app_key=APP_KEY, created_at__gte=began).exists():
            continue
        if not BreathReminder.objects.filter(pk=r.pk).exclude(told_for=day).update(told_for=day):
            continue
        Notification.objects.create(user=r.user, kind="habit_reminder", text="🫁 Two minutes of breathing before you sing, rap or sleep?", item_id="breathz:go")
        sent += 1
    return sent
