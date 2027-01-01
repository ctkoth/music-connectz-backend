"""CalendarZ: every date the platform already holds for a member, in one place, from the apps that own them.

It stores NOTHING. Each event is read from the row that already has the date (a Lilith task's due time, a deal's escrow
release, a battle's voting close, a Sonday card's start and due, a routine's training day, a scheduled campaign, a member's
birthday) and carries `open_in`, so a date is never a dead end: pressing it lands on the control in the app that owns it.

Rules that are easy to get backwards:

* **A birthday follows its owner's own setting.** `visibility` keeps birthday PRIVATE unless the member widened it, and only
  `can_see` answers that (with an Audience, so it is a handful of queries, not one per member). Month and day only; the year
  is never served. A member in the other age group is left out, as everywhere else people meet.
* **Only your own things, plus the people you are connected to.** Tasks, routines and campaigns are yours; deals and battles
  are the ones you are in; boards are the ones you own or were given. Nobody's calendar can be read through this.
* **Filters narrow, search narrows further.** `member` (a username) and `group` (friends, fans or one of your own groups)
  keep the events that involve those people; `sources` picks kinds; `q` is the app search's own rule (every word must appear
  somewhere in the title, the people or the kind). Birthdays and deals with nobody in them are left out by a member filter,
  never shown as if they matched.
* **Free, and it pays nothing.** A window is at most a year and at most MAX_EVENTS events, and it says when it was cut.
"""
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .audience import Audience
from .models import (Battle, BattleEntry, BodieZRoutine, CollabDeal, CollabParticipant, Follow, Group, GroupMember,
                     LilithTask, ParcelCampaign, Profile, SondayCard, blocked_user_ids, is_minor)
from .visibility import can_see

MAX_DAYS = 400
MAX_EVENTS = 1000
BIRTHDAY_PEOPLE = 600

SOURCES = [
    {"key": "lilith", "emoji": "✅", "label": "Lilith tasks"},
    {"key": "collab", "emoji": "🤝", "label": "Collabs"},
    {"key": "battle", "emoji": "🪖", "label": "Battles"},
    {"key": "sonday", "emoji": "🗂️", "label": "Sonday cards"},
    {"key": "bodiez", "emoji": "💪", "label": "Training days"},
    {"key": "parcel", "emoji": "📨", "label": "Scheduled sends"},
    {"key": "birthday", "emoji": "🎂", "label": "Birthdays"},
    {"key": "lesson", "emoji": "🎓", "label": "Lessons"},
    {"key": "mine", "emoji": "📌", "label": "My events"},
]
SRC = {s["key"]: s for s in SOURCES}
NOTE = ("Everything here is read from the app that owns it, and pressing a date opens that app. It stores nothing and "
        "pays nothing. A birthday shows only if its owner lets you see it, month and day only.")


def _ev(source, ident, title, start, who=(), end=None, all_day=True, open_in=None):
    return {"id": f"{source}:{ident}", "source": source, "emoji": SRC[source]["emoji"], "title": title,
            "start": start.isoformat(), "end": end.isoformat() if end else None, "all_day": all_day,
            "who": sorted(set(who)), "open_in": open_in or {}}


def matches(event, q):
    """The app search's rule: every typed word must appear somewhere in what the event says (its title, people, kind, and for
    the member's own events the note and the place)."""
    words = str(q or "").strip().lower().split()
    if not words:
        return True
    hay = (f"{event['title']} {' '.join(event['who'])} {SRC[event['source']]['label']} {event['source']} "
           f"{event.get('note', '')} {event.get('location', '')}").lower()
    return all(w.lstrip("@") in hay for w in words)


def _window(request):
    today = timezone.localdate()
    def parse(v, default):
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return default
    start = parse(request.query_params.get("from"), today.replace(day=1))
    end = parse(request.query_params.get("to"), start + timedelta(days=41))
    if end < start:
        end = start
    return start, min(end, start + timedelta(days=MAX_DAYS))


def _dt(d, end=False):
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


def _group_members(me, key):
    """User ids in a group filter: friends, fans, or one of the member's own groups ('g<id>')."""
    if key == "friends":
        a = set(Follow.objects.filter(follower=me).values_list("following_id", flat=True))
        return a & set(Follow.objects.filter(following=me).values_list("follower_id", flat=True))
    if key == "fans":
        a = set(Follow.objects.filter(follower=me).values_list("following_id", flat=True))
        return set(Follow.objects.filter(following=me).values_list("follower_id", flat=True)) - a
    if key.startswith("g") and key[1:].isdigit():
        return set(GroupMember.objects.filter(group_id=int(key[1:]), group__owner=me).values_list("member_id", flat=True))
    return None


class CalendarView(APIView):
    """GET calendarz/?from=&to=&sources=a,b&q=&member=&group="""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        start, end = _window(request)
        want = [s for s in str(request.query_params.get("sources", "")).split(",") if s in SRC] or list(SRC)
        out = []
        if "lilith" in want:
            for t in LilithTask.objects.filter(user=me, trashed_at__isnull=True, done_at__isnull=True,
                                               due__gte=_dt(start), due__lte=_dt(end, True)):
                local = timezone.localtime(t.due)
                out.append(_ev("lilith", t.id, t.title, local, all_day=False,
                               open_in={"tab": "lilith", "target": "lilith:main"}))
        if "collab" in want:
            deals = CollabDeal.objects.filter(participant_rows__user=me).exclude(
                status__in=[CollabDeal.STATUS_CANCELLED, CollabDeal.STATUS_REFUNDED]).distinct()
            people = {}
            for d in deals:
                people[d.id] = []
            for r in CollabParticipant.objects.filter(deal_id__in=people).select_related("user"):
                people[r.deal_id].append(r.user.username)
            for d in deals:
                who = people.get(d.id, [])
                name = d.title or "Collab"
                for when, label in ((d.created_at, "started"), (d.auto_release_at, "escrow releases"), (d.delivered_at, "delivered")):
                    if when and start <= timezone.localtime(when).date() <= end:
                        out.append(_ev("collab", f"{d.id}:{label.split()[0]}", f"{name} — {label}", timezone.localtime(when).date(),
                                       who, open_in={"tab": "collabz", "target": "collabz-deals"}))
        if "battle" in want:
            mine = Battle.objects.filter(Q(host=me) | Q(entries__user=me), ends_at__gte=_dt(start), ends_at__lte=_dt(end, True)).distinct()
            for b in mine.select_related("host"):
                who = [b.host.username] + list(BattleEntry.objects.filter(battle=b).values_list("user__username", flat=True))
                out.append(_ev("battle", b.id, f"{b.title} — voting closes", timezone.localtime(b.ends_at), who, all_day=False,
                               open_in={"tab": "battlez", "target": "battlez-list"}))
        if "sonday" in want:
            cards = SondayCard.objects.filter(
                Q(board__user=me) | Q(board__permissions__user=me), deleted_at__isnull=True, board__deleted_at__isnull=True
            ).filter(Q(due_date__gte=start, due_date__lte=end) | Q(start_date__gte=start, start_date__lte=end)).distinct()[:300]
            for c in cards:
                if c.start_date and start <= c.start_date <= end:
                    out.append(_ev("sonday", f"{c.id}:s", f"{c.title} — starts", c.start_date, open_in={"tab": "sonday", "target": "sonday:main"}))
                if c.due_date and start <= c.due_date <= end:
                    out.append(_ev("sonday", f"{c.id}:d", f"{c.title} — due", c.due_date, open_in={"tab": "sonday", "target": "sonday:main"}))
        if "bodiez" in want:
            for r in BodieZRoutine.objects.filter(user=me, scheduled_for__gte=start, scheduled_for__lte=end):
                out.append(_ev("bodiez", r.id, r.title, r.scheduled_for, open_in={"tab": "bodiez", "target": "bodiez:main"}))
        if "parcel" in want:
            for c in ParcelCampaign.objects.filter(sender=me, status="scheduled", send_at__gte=_dt(start), send_at__lte=_dt(end, True)):
                out.append(_ev("parcel", c.id, c.subject, timezone.localtime(c.send_at), all_day=False,
                               open_in={"tab": "parcel", "target": "parcel-compose"}))
        if "lesson" in want:
            from apps.lessonz.models import STATUS_ACCEPTED, STATUS_COMPLETED, LessonBooking
            for b in LessonBooking.objects.filter(Q(student=me) | Q(offer__teacher=me), status__in=(STATUS_ACCEPTED, STATUS_COMPLETED),
                                                  starts_at__gte=_dt(start), starts_at__lte=_dt(end, True)).select_related("offer__teacher", "student"):
                other = b.student if b.offer.teacher_id == me.id else b.offer.teacher
                out.append(_ev("lesson", b.id, b.offer.title, timezone.localtime(b.starts_at), [other.username], timezone.localtime(b.ends_at),
                               all_day=False, open_in={"tab": "lessonz", "target": "lessonz-bookings"}))
        if "birthday" in want:
            out.extend(self._birthdays(me, start, end))
        if "mine" in want:
            from .calendarz_mine import mine_events
            out.extend(mine_events(me, start, end, _ev))

        member = str(request.query_params.get("member", "")).strip().lstrip("@").lower()
        if member:
            out = [e for e in out if member in (w.lower() for w in e["who"])]
        group = str(request.query_params.get("group", "")).strip().lower()
        if group:
            ids = _group_members(me, group)
            if ids is not None:
                from django.contrib.auth import get_user_model
                names = {n.lower() for n in get_user_model().objects.filter(id__in=ids).values_list("username", flat=True)}
                out = [e for e in out if names & {w.lower() for w in e["who"]}]
        q = request.query_params.get("q", "")
        out = [e for e in out if matches(e, q)]
        out.sort(key=lambda e: (e["start"], e["id"]))
        cut = len(out) > MAX_EVENTS
        groups = [{"key": "friends", "label": "Friends"}, {"key": "fans", "label": "Fans"}] + [
            {"key": f"g{g.id}", "label": g.title or g.kind.title()} for g in Group.objects.filter(owner=me)]
        return Response({"from": start.isoformat(), "to": end.isoformat(), "events": out[:MAX_EVENTS], "cut": cut,
                         "sources": SOURCES, "groups": groups, "note": NOTE})

    @staticmethod
    def _birthdays(me, start, end):
        ids = set(Follow.objects.filter(follower=me).values_list("following_id", flat=True))
        ids |= set(Follow.objects.filter(following=me).values_list("follower_id", flat=True))
        ids -= blocked_user_ids(me)
        ids = set(list(ids)[:BIRTHDAY_PEOPLE])
        if not ids:
            return []
        aud = Audience(me, ids)
        mine_minor = is_minor(me)
        out = []
        for p in Profile.objects.filter(user_id__in=ids).exclude(birthday="").select_related("user"):
            try:
                b = date.fromisoformat(str(p.birthday)[:10])
            except ValueError:
                continue
            if not can_see(p, "birthday", me, aud) or is_minor(p.user) != mine_minor:
                continue
            for year in range(start.year, end.year + 1):
                try:
                    when = b.replace(year=year)
                except ValueError:      # 29 February in a common year
                    when = date(year, 2, 28)
                if start <= when <= end:
                    out.append(_ev("birthday", f"{p.user_id}:{year}", f"{p.user.username}'s birthday", when, [p.user.username],
                                   open_in={"tab": "social", "target": "social:main"}))
        return out
