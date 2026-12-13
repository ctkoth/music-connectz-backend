"""BadgeZ — a title you wear and an effect you feel.

The rule that decides what belongs here: **a badge that only looks nice is a
sticker.** Every badge in this catalogue changes a number the member can point
at, and every effect is read by the system it affects rather than described in
copy nobody enforces. That is the same standard the rest of this app got held
to — a screen that states a rate has to be a screen something pays.

Two halves, deliberately separate:

* **The title** is what other members see — "Owner", "Founding Fifty". Titles
  are the achievement layer, and they are OPT-IN per badge, because an
  achievement is also a disclosure. "Straight Shooter" tells the room you have
  ten clean deals; "Bug Hunter" tells them you file bugs. A member decides
  which of those is anybody's business.
* **The effect** applies whether or not the badge is shown. Hiding a title must
  never cost somebody the thing they earned — that would make privacy
  expensive, which is the same as not offering it.

Earned vs gifted. Most badges are EARNED from evidence already in the database
(deals shipped, ratings given, accounts verified), so they cannot be claimed,
only met. A few are GIFTED by the owner, and those say so on their face —
knowing which is which is the difference between a leaderboard and a favour.
"""
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .badgez_personalities import KEYS as PERSONALITY_KEYS, drop_hidden, shown_to
from .models import (
    BADGES,
    Badge,
    badge_effects,
    badges_for,
    grant_badge,
    membership_for,
    profile_for,
    recheck_badges,
)


def badge_dict(b, mine=False):
    spec = BADGES.get(b.key, {})
    return {
        "key": b.key,
        "name": spec.get("name", b.key),
        "emoji": spec.get("emoji", "🏅"),
        # Real artwork where it exists; the emoji carries the rest.
        "icon": spec.get("icon", ""),
        "title": spec.get("title", ""),
        "desc": spec.get("desc", ""),
        "how": spec.get("how", ""),
        "gifted": spec.get("gifted", False),
        # A temporary badge tracks a live median and can lapse. Saying so on
        # the row is the difference between losing it and being blindsided by
        # losing it.
        "temporary": spec.get("temporary", False),
        # A declared badge (PersonalitieZ) is what the member SAYS, not something they do.
        "declared": spec.get("declared", False),
        "effects": spec.get("effects", {}),
        "effect_note": spec.get("effect_note", ""),
        "awarded_at": b.awarded_at.isoformat(),
        "awarded_by": b.awarded_by.username if b.awarded_by else "",
        # Privacy is per badge and only the holder sees the switch.
        **({"visible": b.visible} if mine else {}),
    }


def badge_chip(b):
    """A badge as it is WORN — the compact form ProfileZ puts on a member card.

    A chip carries the art, the title, and what the badge DOES. That last one
    is the point: a badge on a profile that explains nothing is the sticker
    this file exists to refuse, and the member reading somebody else's card is
    exactly the person deciding whether one is worth going after. `open_in`
    makes it a door into BadgeZ rather than a fact with nowhere to take it.
    """
    spec = BADGES.get(b.key, {})
    return {
        "key": b.key,
        "name": spec.get("name", b.key),
        "emoji": spec.get("emoji", "🏅"),
        "icon": spec.get("icon", ""),
        "title": spec.get("title", ""),
        "desc": spec.get("desc", ""),
        "how": spec.get("how", ""),
        "gifted": spec.get("gifted", False),
        "temporary": spec.get("temporary", False),
        "effect_note": spec.get("effect_note", ""),
        "awarded_at": b.awarded_at.isoformat() if b.awarded_at else "",
        "open_in": "badgez",
    }


def worn_badges(user, rows=None):
    """The badges a member has chosen to SHOW, ready to sit on their profile.

    Only visible ones, always — a profile card must never be the place a
    hidden badge leaks out of, or the privacy switch in BadgeZ is decoration.
    `rows` lets a listing hand over badges it has already loaded.
    """
    return [badge_chip(b) for b in
            (badges_for(user, only_visible=True) if rows is None else rows)]


def worn_badges_by_user(user_ids):
    """{user_id: [Badge, ...]} for a whole page of profiles, in one query.

    Member search builds up to a hundred cards. Asking per card would put a
    hundred queries behind a search that already does enough work.
    """
    out = {}
    for b in (Badge.objects.filter(user_id__in=list(user_ids), visible=True)
              .order_by("awarded_at")):
        if b.key in BADGES:
            out.setdefault(b.user_id, []).append(b)
    return out


def public_badge_chip(b):
    """What a logged-out visitor sees on a shared profile.

    The badge and what it took to get one; not what it pays. Effects are a
    read of somebody's economy and belong behind the login — the catalogue
    inside the app already explains them to anyone who can act on them.
    """
    chip = badge_chip(b)
    return {k: chip[k] for k in ("key", "name", "emoji", "icon", "title", "desc", "how")}


class BadgezView(APIView):
    """GET /api/economy/badgez/ — the catalogue, what you hold, and what it does.

    `?username=` reads someone else's, showing only what they chose to show.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        username = (request.query_params.get("username") or "").strip()
        user = (User.objects.filter(username__iexact=username).first()
                if username else request.user)
        if not user:
            return Response({"detail": "member not found"}, status=status.HTTP_404_NOT_FOUND)
        mine = user.id == request.user.id

        if mine:
            # Re-check on read so a badge earned by yesterday's tenth collab is
            # waiting when you open the tab, rather than the next time some
            # unrelated code path happens to run.
            recheck_badges(user)

        held = badges_for(user, only_visible=not mine)
        p = profile_for(user)
        if not mine:
            # Their personality badge is as private as their personality.
            held = drop_hidden(held, p, request.user, key=lambda b: b.key)
        return Response({
            "username": user.username,
            "mine": mine,
            "badges": [badge_dict(b, mine=mine) for b in held],
            # The title being worn, and the ones available to wear.
            "title": p.badge_title,
            "titles": [BADGES[b.key]["title"] for b in held
                       if BADGES.get(b.key, {}).get("title") and b.visible],
            # The whole catalogue, so a member can see what is worth going after
            # instead of being surprised by a badge they never knew existed.
            "catalogue": [{"key": k, **{f: v for f, v in spec.items() if f != "check"}}
                          for k, spec in BADGES.items()],
            "effects": badge_effects(user) if mine else {},
        })

    def patch(self, request):
        """Show/hide a badge, or wear a title."""
        d = request.data or {}
        p = profile_for(request.user)

        if "key" in d and "visible" in d:
            b = Badge.objects.filter(user=request.user, key=str(d["key"])[:40]).first()
            if not b:
                return Response({"detail": "You don't hold that badge."},
                                status=status.HTTP_404_NOT_FOUND)
            b.visible = bool(d["visible"])
            b.save(update_fields=["visible"])
            # Hiding the badge that supplied your title takes the title down
            # with it — otherwise the title would leak what the switch was
            # meant to conceal.
            if not b.visible and p.badge_title == BADGES.get(b.key, {}).get("title"):
                p.badge_title = ""
                p.save(update_fields=["badge_title", "updated_at"])

        if "title" in d:
            wanted = str(d["title"])[:60]
            allowed = {BADGES[x.key]["title"] for x in badges_for(request.user)
                       if BADGES.get(x.key, {}).get("title") and x.visible}
            if wanted and wanted not in allowed:
                return Response(
                    {"detail": "That title isn't yours to wear — badges you hold "
                               "and have chosen to show are the ones you can wear.",
                     "titles": sorted(allowed)},
                    status=status.HTTP_403_FORBIDDEN,
                )
            p.badge_title = wanted
            p.save(update_fields=["badge_title", "updated_at"])

        return self.get(request)


class BadgeGiftView(APIView):
    """POST /api/economy/badgez/gift/ — the owner hands out a gifted badge.

    Only badges marked `gifted` can be given. An earned badge handed out by
    favour would make every earned badge unreadable, since nobody could tell
    which ones were met and which were granted.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner gifts badges."},
                            status=status.HTTP_403_FORBIDDEN)
        from django.contrib.auth import get_user_model
        User = get_user_model()
        d = request.data or {}
        key = str(d.get("key", ""))[:40]
        spec = BADGES.get(key)
        if not spec:
            return Response({"detail": "No such badge.",
                             "keys": sorted(BADGES)}, status=status.HTTP_400_BAD_REQUEST)
        if not spec.get("gifted"):
            return Response(
                {"detail": f"'{spec['name']}' is earned, not gifted — it lands by "
                           "itself when the member meets it.",
                 "how": spec.get("how", "")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target = User.objects.filter(username__iexact=str(d.get("username", ""))).first()
        if not target:
            return Response({"detail": "member not found"}, status=status.HTTP_404_NOT_FOUND)

        badge, created = grant_badge(target, key, by=request.user)
        return Response({
            "granted": created, "badge": badge_dict(badge),
            "username": target.username,
            "tier": membership_for(target).tier,
            "effects": badge_effects(target),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


HOLDERS_CAP = 100


class BadgeHoldersView(APIView):
    """GET /api/economy/badgez/holders/?key= — everybody wearing this badge.

    A badge on somebody's card is a door, not a sticker: tapping it shows who
    else holds it and what it does (Corey: "shows other items with the same
    badge"). Only badges their holders chose to SHOW are listed — the same
    `visible` switch every card reads, so a hidden badge, and every penalty
    (hidden until its holder shows it), leaks nowhere.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        key = str(request.query_params.get("key") or "")[:40]
        spec = BADGES.get(key)
        if not spec:
            return Response({"detail": "No such badge."}, status=status.HTTP_404_NOT_FOUND)
        rows = (Badge.objects.filter(key=key, visible=True).select_related("user")
                .order_by("-awarded_at")[:HOLDERS_CAP])
        count = Badge.objects.filter(key=key, visible=True).count()
        if key in PERSONALITY_KEYS:
            # Everybody wearing a personality badge has said their type, so the list would be a
            # list of who declared what: only those whose field THIS viewer may see. The count
            # follows `personalityz.shared_by` (anyone not Private, so it names nobody) but is
            # never under the list it sits above.
            from .audience import Audience
            from .models import Profile
            from .visibility import PRIVATE, level_for
            profiles = {p.user_id: p for p in Profile.objects.filter(user_id__in=[b.user_id for b in rows])}
            aud = Audience(request.user, [b.user_id for b in rows])
            # Age groups, as member search has them: adults and teens do not discover each other here.
            # PersonalitieZ is open to teens, so its holders list may not be a cross-age directory.
            from .models import is_minor
            mine_minor = is_minor(request.user)
            rows = [b for b in rows if b.user_id in profiles and is_minor(b.user) == mine_minor
                    and shown_to(profiles[b.user_id], request.user, aud)]
            everyone = Badge.objects.filter(key=key, visible=True).values_list("user_id", flat=True)
            count = max(len(rows), sum(1 for p in Profile.objects.filter(user_id__in=everyone).only("user", "visibility")
                                       if level_for(p, "personality") != [PRIVATE]))
        mine = Badge.objects.filter(key=key, user=request.user).first()
        return Response({
            "badge": {"key": key, **{f: spec.get(f, "") for f in
                                     ("name", "emoji", "icon", "title", "desc", "how", "effect_note")},
                      "temporary": spec.get("temporary", False), "penalty": spec.get("penalty", False)},
            "holders": [{"username": b.user.username, "since": b.awarded_at.isoformat()} for b in rows],
            "count": count,
            "mine": ({"held": True, "visible": mine.visible} if mine else {"held": False}),
        })
