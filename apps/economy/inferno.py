"""InfernoZ: swipe through members who are looking for the same thing you are, and match when you both say yes.

Tinder's shape, with this platform's rules put in front of it:

* **Verified 18+, both ways, and nobody is in the deck unless they turned it on.** This is a place to meet strangers for a
  single date or a short collab, so a typed birthday (or none, which counts as an adult elsewhere) is not enough: both the
  swiper and the card must have passed the ID check (`Profile.verified_18plus`, the same gate BattleZ money uses). Opting in
  is its own act, and turning it off takes the member out of every deck at once. Cost: fewer members until they verify.
* **What you are looking for is stated, not guessed**: a one-time date, or a short-term collab. A card is shown only to somebody open to
  at least one of the same things, and the card says which. Nothing is inferred from behaviour.
* **A pass is silent and a like is silent until it is mutual.** Nobody is told they were passed on, and nobody is told they
  were liked; the first either side hears of it is a match, which is a thing both of them chose.
* **People who already liked you come first**, so a swipe that could be a match is not buried behind strangers.
* **It pays nothing and costs nothing.** A swipe that paid would be farmed with a thousand likes. The one ceiling is an abuse
  guard, `DAILY_LIKES`, said on the screen before it is reached; passes are not counted.
* **A card shows only what its owner already lets you see** (`can_see`), never the birthday or the location.
* **A match opens a conversation, it does not start one.** The messaging rules (age group, blocks) still decide.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .audience import Audience
from .models import (InfernoMatch, InfernoProfile, InfernoSwipe, Profile, blocked_user_ids, notify, profile_for)
from .personaz import personas_of
from .visibility import can_see

INTENTS = [
    {"key": "date", "emoji": "❤️‍🔥", "label": "A one-time date", "about": "One date, nothing longer promised."},
    {"key": "collab", "emoji": "⚡", "label": "A short-term collab", "about": "Make something together for a short while."},
]
KEYS = {i["key"] for i in INTENTS}
DECK = 10
DAILY_LIKES = 100
ADULT_ONLY = ("InfernoZ is for adults and needs the 18+ ID check, because it is for meeting strangers. You can verify in "
              "ProfileZ. Collabs and battles stay open to everyone from CollabZ and BattleZ.")
NOTE = ("Free, and it pays nothing. You only appear if you turn it on, and only to members who are looking for the same "
        "thing. A pass is silent, and a like stays silent until it is mutual.")


def _adult(user):
    """Passed the 18+ ID check. The one gate, for the swiper and for every card."""
    return bool(profile_for(user).verified_18plus)


def _state(me):
    ip = InfernoProfile.objects.filter(user=me).first()
    return {"on": bool(ip and ip.on), "intents": [k for k in (ip.intents if ip else []) if k in KEYS]}


def _card(p, me, aud, request, mine):
    def shown(field):
        return can_see(p, field, me, aud)
    from .social import _avatar_url
    return {"username": p.user.username,
            "name": p.display_name if shown("display_name") else "",
            "bio": (p.bio or "")[:280] if shown("bio") else "",
            "avatar": _avatar_url(p, request) if shown("avatar") else None,
            "personas": [x.get("name") for x in personas_of(p) if isinstance(x, dict)][:4] if shown("personas") else [],
            "intents": [k for k in (p.user.inferno.intents or []) if k in KEYS and k in mine]}


def _pair(x, y):
    return (x, y) if x.id < y.id else (y, x)


class InfernoStateView(APIView):
    """GET inferno/ — your opt-in, the intents, the rules. POST {on, intents} — set them."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        since = timezone.now() - timedelta(hours=24)
        used = InfernoSwipe.objects.filter(user=request.user, like=True, created_at__gte=since).count()
        return Response({"intents": INTENTS, "state": _state(request.user), "note": NOTE, "adult_only": not _adult(request.user),
                         "adult_reason": ADULT_ONLY if not _adult(request.user) else "",
                         "verify_in": {"tab": "profilez", "target": "verify-18"}, "daily_likes": DAILY_LIKES,
                         "likes_left": max(0, DAILY_LIKES - used)})

    def post(self, request):
        if not _adult(request.user):
            return Response({"detail": ADULT_ONLY, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)
        d = request.data or {}
        if not isinstance(d.get("on", False), bool):
            return Response({"detail": "on must be true or false."}, status=status.HTTP_400_BAD_REQUEST)
        intents = [k for k in dict.fromkeys(d.get("intents") or []) if k in KEYS] if "intents" in d else None
        ip, _ = InfernoProfile.objects.get_or_create(user=request.user)
        if "on" in d:
            ip.on = d["on"]
        if intents is not None:
            ip.intents = intents
        if ip.on and not ip.intents:
            return Response({"detail": "Pick what you are looking for first: a one-time date, a short-term collab, or both."},
                            status=status.HTTP_400_BAD_REQUEST)
        ip.save()
        return Response({"state": _state(request.user)})


class InfernoDeckView(APIView):
    """GET inferno/deck/?intent= — the next cards."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        if not _adult(me):
            return Response({"detail": ADULT_ONLY, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)
        mine = _state(me)
        if not mine["on"]:
            return Response({"cards": [], "off": True, "detail": "Turn InfernoZ on, and say what you are looking for, to see cards."})
        want = request.query_params.get("intent")
        wanted = [want] if want in KEYS and want in mine["intents"] else mine["intents"]
        seen = set(InfernoSwipe.objects.filter(user=me).values_list("target_id", flat=True))
        liked_me = set(InfernoSwipe.objects.filter(target=me, like=True).values_list("user_id", flat=True))
        skip = seen | blocked_user_ids(me) | {me.id}
        pool = [p for p in (Profile.objects.filter(user__inferno__on=True, verified_18plus=True).exclude(user_id__in=skip)
                            .select_related("user", "user__inferno").order_by("-user__inferno__updated_at")[:300])
                if set(p.user.inferno.intents or []) & set(wanted)]
        pool.sort(key=lambda p: p.user_id not in liked_me)      # people who already said yes lead
        pool = pool[:DECK]
        aud = Audience(me, [p.user_id for p in pool])
        return Response({"cards": [_card(p, me, aud, request, set(wanted)) for p in pool], "off": False})


class InfernoSwipeView(APIView):
    """POST inferno/swipe/ {username, like: bool} — answer one card."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me = request.user
        if not _adult(me):
            return Response({"detail": ADULT_ONLY, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)
        d = request.data or {}
        if not isinstance(d.get("like"), bool):
            return Response({"detail": "like must be true or false."}, status=status.HTTP_400_BAD_REQUEST)
        from django.contrib.auth import get_user_model
        other = get_user_model().objects.filter(username__iexact=str(d.get("username", "")).strip()).select_related("inferno").first()
        mine = InfernoProfile.objects.filter(user=me, on=True).first()
        ip = getattr(other, "inferno", None) if other else None
        if (other is None or other.id == me.id or mine is None or ip is None or not ip.on or not _adult(other)
                or other.id in blocked_user_ids(me)):
            return Response({"detail": "That card is not available."}, status=status.HTTP_404_NOT_FOUND)
        if d["like"]:
            since = timezone.now() - timedelta(hours=24)
            if InfernoSwipe.objects.filter(user=me, like=True, created_at__gte=since).count() >= DAILY_LIKES:
                return Response({"detail": f"That is {DAILY_LIKES} likes in a day, and it renews rolling over 24 hours. "
                                           "Passing is not limited. Nothing was recorded."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        InfernoSwipe.objects.update_or_create(user=me, target=other, defaults={"like": d["like"]})
        if not d["like"] or not InfernoSwipe.objects.filter(user=other, target=me, like=True).exists():
            return Response({"matched": False})
        common = sorted(set(mine.intents or []) & set(ip.intents or []))
        a, b = _pair(me, other)
        m, created = InfernoMatch.objects.get_or_create(a=a, b=b, defaults={"intents": common})
        if created:
            for u, v in ((me, other), (other, me)):
                notify(u, "system", f"It's a match with @{v.username} on InfernoZ.", actor=v, item_id=f"inferno:{m.id}")
        return Response({"matched": True, "match": _match_row(m, me)})


def _match_row(m, me):
    other = m.b if m.a_id == me.id else m.a
    return {"id": m.id, "username": other.username, "intents": m.intents, "at": m.created_at.isoformat(),
            "open_in": {"tab": "messagez", "target": "messagez-compose", "to": other.username}}


class InfernoMatchesView(APIView):
    """GET inferno/matches/ — who you matched with, newest first."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        blocked = blocked_user_ids(me)
        rows = InfernoMatch.objects.filter(Q(a=me) | Q(b=me)).select_related("a", "b")[:200]
        return Response({"matches": [_match_row(m, me) for m in rows
                                     if (m.b_id if m.a_id == me.id else m.a_id) not in blocked]})
