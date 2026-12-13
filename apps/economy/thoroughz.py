"""RankZ 🪜 — the rank ladder: a badge for members whose training is actually thorough, and the rung a coach take earns.

(The module and its API path keep the name `thoroughz`, because a stored key and a live client are not renamed for a
label; what a member READS is RankZ — the group, its page, the heading over the ladder on a score card and its picture.
The rung called "Thorough" is still a rung, at 6.9, inside it.)

Corey's tiers, on the member's Thorough rating (BodieZ, 1 to 10):

    4.9  👍 Acceptable   (the first rung; "average rating" in his art; nothing below 4.9 means anything here)
    5.9  🆗 Alright
    6.9  💯 Thorough
    7.5  🥈 Decent
    8.9  🥇 Legendary
    9.4  🌟 Supreme
    9.9  💎 Perfect

ACCEPTABLE (Corey's art says "≥4.9", the same "or more" the others say) is the bottom rung and ALRIGHT (≥5.9) the one above
it: a member who trains steadily but not yet thoroughly has a mark to hold and a next rung to aim at, instead of nothing
until 6.9. The rating is one decimal, so "4.9 or more" is exact. The member-search "Thorough" filter stays at 6.9
(`THOROUGH_AND_UP`): a filter whose copy says "6.9 or more" must not quietly let in the rungs below it. The GROUP page
lists every rung, because every mark opens onto it and a mark that opened a room its wearer is not in would be a dead end.
The emoji for Acceptable is 👍 and for Alright 🆗, and neither is the star in the art: ⭐ is XP everywhere else in the app
and sits next to Supreme's 🌟. The art keeps Corey's star; the emoji only shows where the art cannot.
ACCEPTABLE PAYS NOTHING EXTRA. His royalty formula, (rating - 5) x 10%, gives -1% at 4.9, and an achievement badge that
took money from the person holding it would be a penalty in an achievement's clothes (penalties are their own, hidden kind,
and only ever come out of a record somebody ELSE settled). So the rung carries no royalty bonus: it is a mark and a next
rung, and the bonus starts at Alright's +9%. `royalty_bonus_for(floor)` is the one place that rule lives.

THE NUMBER IS THE SAME NUMBER. A member's rating is the mean of the Thorough
rating of each lift they logged in the last 28 days (`bodiez.lift_thoroughness`,
the one formula). Nothing is re-scored here, so the badge, the BodyMap and the
routine card can never disagree about what thorough means.

THE SUBSTANCE RULE, said out loud. Thorough is days trained, sets a week and
whether the lift is going up against the member's own earlier best, so this
badge honestly says "trains thoroughly", not "is strong" or "is good". XP and
badges may reward effort; this is effort, plus a progress leg that a muscle hit
daily and going nowhere cannot fake. `NOTHING_PAYS`: the badges carry no effect
on Energy, SpinaZ or price — a rating that paid would be worth faking.

TWO GUARDS THE FORMULA DID NOT HAVE
* `MIN_LIFTS` (3) distinct lifts in the window. Per lift, a 10 needs eight
  training days and a rising top set; one lift trained hard for four weeks is a
  real effort and a narrow one, and "Perfect" for it would say more than the
  evidence does. The cost: someone who really only does one lift gets no badge.
* The badge is TEMPORARY. The window is 28 days; stop training and the rating
  falls, so the mark has to be able to fall with it (recheck_badges).

ONE HELD AT A TIME. The seven badges are a ladder: each check is true only at
its own tier, so climbing replaces the lower mark and the member is not told a
rung "lapsed" when they just stepped past it (`ladder` in models.BADGES).

PRIVACY is BadgeZ's, unchanged: a badge is also a disclosure, so the member's
per-badge switch decides whether it is WORN. Everything on a post, collab or
venue, and membership of the group below, reads `visible=True` badges only.
"""
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

MIN_LIFTS = 3

# (rating, key, name, emoji) — highest first. The emoji are Corey's placeholders
# until his art arrives; `icon` stays "" so the client falls back to the emoji.
TIERS = [
    (9.9, "perfect", "Perfect", "💎"),
    (9.4, "supreme", "Supreme", "🌟"),
    (8.9, "legendary", "Legendary", "🥇"),
    (7.5, "decent", "Decent", "🥈"),
    (6.9, "thorough", "Thorough", "💯"),
    (5.9, "alright", "Alright", "🆗"),
    (4.9, "acceptable", "Acceptable", "👍"),
]
FIRST_RUNG = TIERS[-1][0]            # the floor of the ladder: below it a rating earns nothing here
KEYS = tuple(t[1] for t in TIERS)
# The rung called Thorough 💯 starts here. The member-search "Thorough" filter and the copy that says "6.9 or more" read THIS,
# so adding a rung under Thorough did not widen them.
THOROUGH_FROM = 6.9
THOROUGH_AND_UP = tuple(t[1] for t in TIERS if t[0] >= THOROUGH_FROM)
# What a member reads: the group, its page and the heading over the ladder. Not the API path or any stored key.
GROUP_NAME = "RankZ"
GROUP_EMOJI = "🪜"
_BY_KEY = {t[1]: t for t in TIERS}


def royalty_bonus_for(floor):
    """The royalty bonus a rung pays, in whole percent: Corey's formula at its floor, (rating - 5) x 10%, and never
    below zero. At 4.9 the formula says -1%, and an achievement does not take pay from the member who holds it, so the
    bottom rung pays nothing extra rather than less. Every rung's `royalty_bonus_pct` reads this (a test holds them to it)."""
    return max(0, round((floor - 5) * 10))

CAVEAT = (
    "Your RankZ rank is how completely you train, from your finished sessions in the "
    "last 28 days — days trained, working sets a week, and whether each lift is "
    "going up against your own earlier best. It is not how strong you are next "
    "to anyone else, it pays nothing except the royalty bonus each rung states (and only on a track five or more "
    f"people outside the credits have rated), it means nothing below {FIRST_RUNG:g}, and it needs at least "
    f"{MIN_LIFTS} different lifts in those 28 days."
)


def tier_for(rating):
    """The badge key for a rating (pass the UNROUNDED mean), or None below the first rung (and None itself)."""
    if rating is None:
        return None
    for floor, key, _name, _emoji in TIERS:
        if rating >= floor:
            return key
    return None


def title_for(exact):
    """{"key", "name", "emoji", "at"} for the rung an exact rating has earned, or None below the first one."""
    key = tier_for(exact)
    if not key:
        return None
    floor, _k, name, emoji = _BY_KEY[key]
    return {"key": key, "name": name, "emoji": emoji, "at": floor}


def ladder_text():
    """The ladder as one sentence, lowest rung first, read off TIERS so no screen copy retypes a threshold:
    "Acceptable 👍 from 4.9, Alright 🆗 from 5.9, ..."."""
    return ", ".join(f"{name} {emoji} from {floor:g}" for floor, _k, name, emoji in sorted(TIERS))


def next_rung(rating):
    """The rung above this rating as {"rating", "label", "key", "name", "emoji"}, or None at the top.
    Below the ladder it is the first rung. The public name of `_next_rung`, for the screens that say what is next."""
    nxt = _next_rung(rating)
    if not nxt:
        return None
    floor = nxt["rating"]
    for t_floor, key, name, emoji in TIERS:
        if t_floor == floor:
            return {**nxt, "key": key, "name": name, "emoji": emoji}
    return nxt


def member_rating(user, now=None):
    """{"rating": int|None, "exact": float|None, "lifts": n} — the member's Thorough rating.

    `rating` is the whole number shown on screen; `exact` (one decimal) is what the rungs read.

    None (never 0) when fewer than MIN_LIFTS lifts were logged in the window.
    The two sides of a one-arm lift are one lift, as in the routine rating.
    """
    from collections import defaultdict
    from .bodiez import BodieZSet, lift_thoroughness

    sets = (BodieZSet.objects.filter(session__user=user, session__ended_at__isnull=False)
            .select_related("exercise", "session"))
    per_lift = defaultdict(list)
    for r in lift_thoroughness(sets, now).values():
        per_lift[r["exercise_id"]].append(r["rating"])
    if len(per_lift) < MIN_LIFTS:
        return {"rating": None, "exact": None, "lifts": len(per_lift)}
    lifts = [sum(v) / len(v) for v in per_lift.values()]
    mean = max(1, min(10, sum(lifts) / len(lifts)))
    return {"rating": round(mean), "exact": round(mean, 1), "lifts": len(lifts)}


def badge_key_for(user):
    """The ladder key this member is on right now. Computed once per user
    object, because `recheck_badges` asks five checks the same question."""
    cached = getattr(user, "_thorough_key", None)
    if cached is not None and cached[0] > timezone.now().timestamp() - 5:
        return cached[1]
    key = tier_for(member_rating(user)["exact"])
    try:
        user._thorough_key = (timezone.now().timestamp(), key)
    except Exception:
        pass
    return key


def mark_of(key, awarded_at=None):
    """The compact mark that rides on a post, deal or venue."""
    _floor, k, name, emoji = _BY_KEY[key]
    return {"key": k, "name": name, "emoji": emoji, "rating": _floor,
            "label": f"{name} {emoji}", "open_in": "groupz", "target": "thorough"}


def marks_for(user_ids):
    """{user_id: mark} for a page of rows, in ONE query.

    Reads only badges the holder chose to show, so a card can never be the
    place a hidden badge leaks out of. A member holds one rung at a time; if
    the table ever disagrees, the higher one wins.
    """
    from .models import Badge
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    out = {}
    order = {k: i for i, k in enumerate(KEYS)}      # perfect first
    for uid, key in (Badge.objects.filter(user_id__in=ids, key__in=KEYS, visible=True)
                     .values_list("user_id", "key")):
        if uid not in out or order[key] < order[out[uid]["key"]]:
            out[uid] = mark_of(key)
    return out


def marks_by_username(usernames):
    """{username: mark}; for rows that carry a name and no id (deal participants).
    One joined query, so a page of deals or venues pays one read for its marks."""
    from .models import Badge
    names = {n for n in usernames if n}
    if not names:
        return {}
    out = {}
    order = {k: i for i, k in enumerate(KEYS)}
    for name, key in (Badge.objects.filter(user__username__in=names, key__in=KEYS, visible=True)
                      .values_list("user__username", "key")):
        if name not in out or order[key] < order[out[name]["key"]]:
            out[name] = mark_of(key)
    return out


def _next_rung(rating):
    """The next rung up, or None at the top. Below the ladder it is the first."""
    above = [t for t in reversed(TIERS) if rating is None or t[0] > rating]
    if not above:
        return None
    floor, _k, name, emoji = above[0]
    return {"rating": floor, "label": f"{name} {emoji}"}


def marks_for_posts(posts):
    """{username: mark} for the authors AND credited contributors of a page of
    posts, in two queries however long the page is."""
    names = set()
    for p in posts:
        names.add(p.author.username)
        for c in (p.contributors or []):
            if isinstance(c, dict) and c.get("username"):
                names.add(c["username"])
    return marks_by_username(names)


def marks_for_deals(deals):
    """{username: mark} for every participant and the starter of a page of deals."""
    names = set()
    for d in deals:
        names.add(d.initiator.username)
        for c in (d.participants or []):
            if isinstance(c, dict) and c.get("username"):
                names.add(c["username"])
    return marks_by_username(names)


GROUP_MEMBER_CAP = 200
GROUP_POST_CAP = 20


class ThoroughZView(APIView):
    """GET /api/economy/thoroughz/ — the RankZ group (the path keeps its old name; a client already calls it).

    Everyone wearing a rank badge, grouped by rung, with the newest posts
    of the group on top. Yours: where you stand and why, so the climb is
    readable BEFORE you train for it (the cost/gain rule: this costs nothing,
    pays nothing, and says what it takes).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .models import Badge, Post, can_view_post
        mine = member_rating(request.user)
        my_key = tier_for(mine["exact"])
        wearing = marks_for([request.user.id]).get(request.user.id)

        order = {k: i for i, k in enumerate(KEYS)}
        rows = (Badge.objects.filter(key__in=KEYS, visible=True)
                .select_related("user").order_by("-awarded_at"))[:GROUP_MEMBER_CAP * 2]
        best = {}
        for b in rows:
            cur = best.get(b.user_id)
            if cur is None or order[b.key] < order[cur.key]:
                best[b.user_id] = b
        held = sorted(best.values(), key=lambda b: (order[b.key], b.user.username.lower()))[:GROUP_MEMBER_CAP]

        tiers = []
        for floor, key, name, emoji in TIERS:
            members = [b.user.username for b in held if b.key == key]
            tiers.append({"key": key, "name": name, "emoji": emoji, "rating": floor,
                          "label": f"{name} {emoji}", "count": len(members), "members": members})

        author_ids = list(best)
        posts = []
        if author_ids:
            qs = (Post.objects.filter(author_id__in=author_ids).exclude(visibility="private")
                  .select_related("author").order_by("-created_at")[:GROUP_POST_CAP * 3])
            marks = marks_for(author_ids)
            for p in qs:
                if not can_view_post(p, request.user):
                    continue
                posts.append({"id": p.id, "title": p.title, "author": p.author.username,
                              "media_type": p.media_type, "created_at": p.created_at.isoformat(),
                              "mark": marks.get(p.author_id), "open_in": "social:post",
                              "url": f"/p/{p.id}" if p.visibility == "public" else ""})
                if len(posts) >= GROUP_POST_CAP:
                    break

        return Response({
            "group": {"name": GROUP_NAME, "emoji": GROUP_EMOJI, "icon": ""},
            "caveat": CAVEAT,
            "min_lifts": MIN_LIFTS,
            "mine": {"rating": mine["rating"], "exact": mine["exact"], "lifts": mine["lifts"], "tier": my_key,
                     "wearing": wearing,
                     "next": _next_rung(mine["exact"]),
                     "open_in": "badgez"},
            "tiers": tiers,
            # Group posts first: the page exists to be a room, and a room is its work.
            "posts": posts,
            "members": sum(t["count"] for t in tiers),
        })
