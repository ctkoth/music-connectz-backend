"""Cross-user VenueZ (host/join events) and RateZ attractiveness.

Money moves between real users' wallets with the developer tax enforced
server-side (via pay_between). Attractiveness is a community-aggregated median
that gates venues, mirroring the collab/battle filter.
"""
from .owner_moderate import public_history
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import activity
from .audience import Audience
from .visibility import can_see, redact
from .models import (RATING_REWARD_ENERGY, 
    apply_post_rating,
    public_name,
    AttractivenessRating,
    adult_only_reason,
    is_minor,
    profile_is_minor,
    Face,
    FaceRating,
    OverallRating,
    Profile,
    Reaction,
    ItemRating,
    item_rating_median,
    SocialComment,
    profile_for,
    attractiveness_median,
    attractiveness_medians,
    attractiveness_shown_medians,
    overall_median,
    overall_medians,
    face_median,
    membership_for,
    profile_age,
    haversine_km,
    Follow,
    follow_counts,
    follow_edges_for,
    relationship,
    energy_rate_per_hour,
    notify,
    spend_energy,
    post_interaction_block,
    reward_for_rating,
    Post,
    blocked_user_ids,
    Block,
    Badge,
    badge_effects,
    recheck_badges,
    may_be_explicit,
    chinese_zodiac_for,
    zodiac_for,
    ListenProgress, record_listen, LISTEN_REQUIRED_SEC,
)
from .badgez import worn_badges, worn_badges_by_user
from .catalog import AVATAR_MAX_MB, limits_for, over_char_limit
from .gates import clean_gates, failing_gate, member_metrics
from .personaz import clean_link, clean_persona, links_of, personas_of, rate_unit_of
from .personalityz import (AXES as PERSONALITY_AXES, as_dict as personality_dict,
                           clean_code as clean_personality, filter_reason,
                           matches as personality_matches, wanted_from)
from .religionz import clean_religion
from .politicz import clean_politics
from .languagez import clean_languages

User = get_user_model()


class AttractivenessView(APIView):
    """GET my attractiveness median + opt-in; POST toggles the opt-in."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        m = membership_for(request.user)
        return Response({
            "median": attractiveness_median(request.user),
            "count": AttractivenessRating.objects.filter(target=request.user).count(),
            "public": m.attractiveness_public,
        })

    def post(self, request):
        m = membership_for(request.user)
        m.attractiveness_public = bool(request.data.get("public", True))
        m.save(update_fields=["attractiveness_public", "updated_at"])
        return Response({"public": m.attractiveness_public})


class AttractivenessRateView(APIView):
    """Rate another user's attractiveness (1-10). Upserts one rating per rater."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        username = str(request.data.get("target_username", "")).strip()
        try:
            score = int(request.data.get("score"))
        except (TypeError, ValueError):
            return Response({"detail": "score (1-10) required"}, status=status.HTTP_400_BAD_REQUEST)
        if not (1 <= score <= 10):
            return Response({"detail": "score must be 1-10"}, status=status.HTTP_400_BAD_REQUEST)
        target = User.objects.filter(username=username).first()
        if not target:
            return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
        if target.id == request.user.id:
            return Response({"detail": "can't rate yourself"}, status=status.HTTP_400_BAD_REQUEST)
        # Both ends of the transaction have to be adults. A minor must not rate
        # anyone on looks, and a minor must not BE rated — the second is the one
        # that matters most and the one a rater-only check would miss.
        for who in (request.user, target):
            reason = adult_only_reason(who)
            if reason:
                return Response({"detail": reason, "adult_only": True},
                                status=status.HTTP_403_FORBIDDEN)

        _, created = AttractivenessRating.objects.update_or_create(
            rater=request.user, target=target, defaults={"score": score}
        )
        earned = reward_for_rating(request.user, f"@{target.username}") if created else 0
        m = membership_for(target)
        return Response({
            "earned_energy": earned,
            "target": target.username,
            "median": attractiveness_median(target) if m.attractiveness_public else None,
            "public": m.attractiveness_public,
        })


# ---- FaceZ (community-rated faces) ----
def _face_dict(f, request):
    my = FaceRating.objects.filter(rater=request.user, face=f).values_list("score", flat=True).first()
    return {
        "id": f.id,
        "owner": f.owner.username,
        "mine": f.owner_id == request.user.id,
        "name": f.name,
        "url": request.build_absolute_uri(f.image.url) if f.image else None,
        "tagged": f.tagged.username if f.tagged_id else "",
        "open_to_ratings": f.open_to_ratings,
        "median": face_median(f),
        "count": f.ratings.count(),
        "my_rating": my,
    }


RATINGS_NOTE = ("Open to ratings puts this face in the feed where adult members rate it 1-10; the median shows on the "
                "face. It is off for a new face, and you can switch it off any time — ratings already given stay counted.")


def faces_cap(user):
    from .catalog import limits_for
    from .models import membership_for
    return limits_for(membership_for(user).tier).get("facez_faces")


class FaceZView(APIView):
    """GET your faces + a feed of others' faces to rate; POST uploads a face."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        mine = [_face_dict(f, request) for f in request.user.faces.all()[:500]]
        # The feed is faces to RATE, which is rating people on looks — the
        # same adult-only surface as AttractivenessRateView. It had no wall:
        # a minor could rate strangers' faces and a minor's face sat in every
        # stranger's feed. Both directions are closed now, exactly as there.
        why = adult_only_reason(request.user)
        feed = [] if why else [
            _face_dict(f, request)
            for f in Face.objects.exclude(owner=request.user).filter(open_to_ratings=True).select_related("owner", "owner__mcz_profile")
                                 .order_by("-created_at")[:120]
            if not is_minor(f.owner)
        ][:60]
        from .ratez import rating_reward
        cap = faces_cap(request.user)
        return Response({"mine": mine, "feed": feed, "feed_locked": why,
                         "rating_reward": rating_reward(request.user),
                         "faces_limit": cap, "faces_full": cap is not None and len(mine) >= cap,
                         "faces_ladder": {t: limits_for(t)["facez_faces"] for t in ("free", "premium", "statz")},
                         "ratings_note": RATINGS_NOTE})

    def post(self, request):
        img = request.FILES.get("image")
        if not img:
            return Response({"detail": "image (multipart) required"}, status=status.HTTP_400_BAD_REQUEST)
        cap = faces_cap(request.user)
        if cap is not None and request.user.faces.count() >= cap:
            from .catalog import higher_tiers_keep, limits_for
            from .models import membership_for
            words = higher_tiers_keep(lambda t: limits_for(t)["facez_faces"], membership_for(request.user).tier)
            return Response({"detail": f"Your tier keeps {cap} faces — delete one"
                                       + (f", or upgrade ({words})." if words else " to make room."),
                             "faces_limit": cap},
                            status=status.HTTP_403_FORBIDDEN)
        tagged = None
        tname = str(request.data.get("tagged", "")).strip()
        if tname:
            tagged = User.objects.filter(username=tname).first()
        open_ = str(request.data.get("open_to_ratings", "")).lower() in ("1", "true", "yes", "on")
        f = Face.objects.create(owner=request.user, image=img, name=str(request.data.get("name", ""))[:80], tagged=tagged,
                                open_to_ratings=open_)
        if tagged and tagged.id != request.user.id:
            notify(tagged, "like", f"@{request.user.username} tagged you on FaceZ 🙂", actor=request.user, item_id=f"face:{f.id}")
        return Response({"face": _face_dict(f, request)}, status=status.HTTP_201_CREATED)


class FaceDetailView(APIView):
    """PATCH {open_to_ratings, name} on your own face; DELETE removes it."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        f = request.user.faces.filter(pk=pk).first()
        if not f:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        fields = []
        if "open_to_ratings" in request.data:
            f.open_to_ratings = str(request.data.get("open_to_ratings")).lower() in ("1", "true", "yes", "on")
            fields.append("open_to_ratings")
        if "name" in request.data:
            f.name = str(request.data.get("name") or "")[:80]
            fields.append("name")
        if fields:
            f.save(update_fields=fields)
        return Response({"face": _face_dict(f, request)})

    def delete(self, request, pk):
        f = request.user.faces.filter(pk=pk).first()
        if not f:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        f.image.delete(save=False)
        f.delete()
        return Response({"deleted": pk})


class FaceRateView(APIView):
    """Rate someone else's face 1-10 (one per rater per face, upserted)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        f = Face.objects.filter(pk=pk).first()
        if not f:
            return Response({"detail": "face not found"}, status=status.HTTP_404_NOT_FOUND)
        if f.owner_id == request.user.id:
            return Response({"detail": "can't rate your own face"}, status=status.HTTP_400_BAD_REQUEST)
        if not f.open_to_ratings:
            return Response({"detail": "This face isn't open to ratings."}, status=status.HTTP_403_FORBIDDEN)
        # Rating a face is rating somebody on looks: adults only, both ends.
        for who in (request.user, f.owner):
            reason = adult_only_reason(who)
            if reason:
                return Response({"detail": reason, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)
        try:
            score = int(request.data.get("score"))
        except (TypeError, ValueError):
            return Response({"detail": "score (1-10) required"}, status=status.HTTP_400_BAD_REQUEST)
        if not (1 <= score <= 10):
            return Response({"detail": "score must be 1-10"}, status=status.HTTP_400_BAD_REQUEST)
        _, created = FaceRating.objects.update_or_create(rater=request.user, face=f, defaults={"score": score})
        earned = reward_for_rating(request.user, "FaceZ") if created else 0
        return Response({"id": f.id, "median": face_median(f), "count": f.ratings.count(),
                         "my_rating": score, "earned_energy": earned})


# ---- SubstanceZ stances.
#
# "Do you use this" is the wrong question — sometimes and often are different
# lives, and a member who is sober BY CHOICE is saying something a blank list
# cannot say. Stored as {key: stance}, which is what the search filter has
# always read; the UI was sending a bare list of keys, so `subs.get(k)` hit a
# list and answered AttributeError — a 500 on Social ConnectZ for anyone who
# had saved SubstanceZ at all.
#
# The list, the frequency scale and the cleaner live in substancez.py and are
# re-exported here so the names this module always had keep working.
from .substancez import (ACTIVE_STANCES, STANCE_LEGACY, STANCES, clean_substances,  # noqa: E402,F401
                         visible_substances, within as substance_within)


# ---- Cross-user profiles ----
# Adult-only under Play's Families policy. Kept next to PROFILE_FIELDS so a new
# sensitive field is added one line above the list that decides who may set it.
ADULT_ONLY_PROFILE_FIELDS = ("attracted_to", "asexual")

PROFILE_FIELDS = ("display_name", "bio", "location", "gender", "birthday", "sign",
                  "nationalities", "regions", "substances", "sober",
                  "attracted_to", "asexual", "traits", "personas", "links",
                  "external_followers", "personality", "religion", "politics", "languages",
                  "pronouns", "headline", "status", "genres", "influences", "gear", "inventory", "label",
                  "timezone", "pinned_post_id", "cover_url")


# Everything in PROFILE_FIELDS used to be written STRAIGHT off the request
# body — `setattr(p, f, d[f])`, with `substances` the single exception. That is
# the writer that produced "{'name': 'Independent Artist', 'emoji': '🎤',
# 'skills': []}" as the name of somebody's persona: `/api/auth/me/` normalizes
# a persona and this endpoint did not, so whichever client used this door wrote
# whatever it happened to be holding, and the profile column kept it.
#
# Three other things rode in through the same gap, and each is worse than the
# one that got noticed:
#
#   * `links` is rendered as `<a href>` on the member card AND on the
#     logged-out public profile. An unvalidated URL there is a stored
#     `javascript:` waiting for the next person to open somebody's page —
#     React warns about it and still puts it in the DOM.
#   * Nothing capped a list, so a profile row could be made arbitrarily large,
#     and that row is serialized into every member card and search result.
#   * `birthday` set here skipped the zodiac recompute and the explicit-voice
#     revocation that the same edit performs on `/api/auth/me/`, so the sign
#     went stale and a stored `voice_explicit` outlived the birthday that
#     justified it. (The READ still re-applies the age gate, which is why that
#     one was contained rather than exploitable — but a second writer that
#     forgets what the first one does is a bug that only stays contained by
#     luck.)
#
# One cleaner per field, in the one place both writers can reach.
# Bounds the work one request can ask of the cleaner. Not a tier: see `links_over_cap`.
LINKS_CEILING = 1000


def links_over_cap(user, current, new):
    """The ceiling `new` breaks for this member, or None if the list fits.

    The ceiling is the tier's `profile_links`, or what the member ALREADY holds if
    that is more — so a number moving never takes a link away, it only stops more
    being added. (It was a silent 50 before; somebody may hold 50 on a tier that now
    says 25.) Editing, reordering and removing are always allowed, because a list
    that is no longer than the one stored can never be refused.
    """
    cap = limits_for(membership_for(user).tier)["profile_links"]
    if cap is None:
        # Unlimited (StatZ): the only bound is the cleaner's own work bound, which is not a tier.
        allowed = LINKS_CEILING
    else:
        allowed = max(cap, len(current or []))
    return None if len(new) <= allowed else allowed


def _links_ceiling(p):
    """What the owner of this profile is told about their portfolio's ceiling."""
    tier_cap = limits_for(membership_for(p.user).tier)["profile_links"]
    if tier_cap is None:
        return {"links_limit": None, "links_tier_cap": None, "links_unlimited": True}
    return {"links_limit": max(tier_cap, len(links_of(p))), "links_tier_cap": tier_cap, "links_unlimited": False}


INVENTORY_KINDS = ("instrument", "microphone", "interface", "monitors", "outboard", "software", "controller",
                   "clothing", "other")
INVENTORY_WHERE = ("home", "studio", "stage")
INVENTORY_MAX = 100


def clean_inventory(value):
    """[{name, kind, where, note}] — declared by the member, what an artist or a studio uses.
    A closed kind and place; free text is trimmed and de-marked. Repeats of one name fold.
    The ceiling is flat, not a tier: a studio has many things, and a tier that said whether
    somebody may list their own microphone would be the ladder rule's counter-example."""
    out, seen = [], set()
    for x in (value if isinstance(value, list) else []):
        if not isinstance(x, dict):
            continue
        name = " ".join(str(x.get("name", "")).replace("<", " ").replace(">", " ").split())[:80]
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        kind = x.get("kind") if x.get("kind") in INVENTORY_KINDS else "other"
        where = x.get("where") if x.get("where") in INVENTORY_WHERE else "home"
        row = {"name": name, "kind": kind, "where": where,
               "note": " ".join(str(x.get("note", "")).split())[:120]}
        # A photo is optional and only ever one we host or an https image, so a
        # member cannot put a javascript: or data: URL on somebody else's screen.
        photo = str(x.get("photo") or "").strip()[:500]
        if photo.startswith("/api/economy/media/") or photo.startswith("https://"):
            row["photo"] = photo
        # What it is worth, the member's way: an exact price OR a 1-10 $ level
        # (1 the cheapest thing they own, 10 the dearest). One or the other, never
        # both — two numbers that disagree about one guitar would be worse than none.
        from .inventoryz import clean_value
        row.update(clean_value(x))
        out.append(row)
        if len(out) >= INVENTORY_MAX:
            break
    return out


def gear_names(p):
    """Every lower-cased gear name a member declared: the plain list plus the inventory."""
    names = {str(g).strip().lower() for g in (p.gear or []) if isinstance(g, str)}
    names |= {str(i.get("name", "")).strip().lower() for i in (p.inventory or []) if isinstance(i, dict)}
    return names


def clean_profile_field(field, value):
    """The stored form of one PROFILE_FIELDS value, from whatever came in."""
    if field == "substances":
        return clean_substances(value)
    if field == "personas":
        return [clean_persona(x) for x in value][:50] if isinstance(value, list) else []
    if field == "links":
        if not isinstance(value, list):
            return []
        # A hard ceiling on what ONE request may make the cleaner chew through,
        # well above every tier. What a member may actually HOLD is
        # `links_over_cap`, which knows the tier; this only bounds the work.
        return [l for l in (clean_link(x) for x in value[:LINKS_CEILING]) if l]
    if field in ("nationalities", "regions", "traits", "attracted_to"):
        return [str(x)[:60] for x in value][:30] if isinstance(value, list) else []
    if field == "personality":
        # One cleaner, reached by both writers. It takes the code or a
        # per-axis dict and never refuses a save — an unrecognised letter
        # becomes "hasn't said" rather than 400ing a profile edit.
        return clean_personality(value)
    if field == "politics":
        return clean_politics(value)
    if field == "religion":
        # Same rule: an unrecognised key becomes "hasn't said" rather than
        # 400ing a profile edit. See religionz.py.
        return clean_religion(value)
    if field == "languages":
        # A list rather than one value — a member commonly speaks several.
        # Unrecognised entries drop rather than refusing the whole save.
        return clean_languages(value)
    if field == "asexual":
        return bool(value)
    if field == "external_followers":
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0
    if field == "birthday":
        # Recomputed below alongside `sign`, so the two cannot disagree.
        return str(value or "").strip()[:10] if isinstance(value, str) else ""
    if field == "gender":
        # The column is 24 wide. 120 passed on SQLite and would be a 500 on Postgres (see CLAUDE.md "Testing").
        return str(value or "").strip()[:24]
    if field in ("display_name", "location", "sign"):
        return str(value or "")[:120]
    if field in ("pronouns", "headline", "status", "label", "timezone"):
        cap = {"pronouns": 24, "headline": 100, "status": 60, "label": 100, "timezone": 48}[field]
        text = " ".join(str(value or "").split())[:cap]
        if field == "timezone":
            import re
            return text if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}", text or "-") else ""
        return text
    if field == "inventory":
        return clean_inventory(value)
    if field in ("genres", "influences", "gear"):
        cap = {"genres": 8, "influences": 12, "gear": 20}[field]
        out, seen = [], set()
        for x in (value if isinstance(value, list) else []):
            t = " ".join(str(x).split())[:60]
            if t and t.lower() not in seen:
                seen.add(t.lower()); out.append(t)
        return out[:cap]
    if field == "pinned_post_id":
        try:
            return int(value) if value not in (None, "", 0, "0") else None
        except (TypeError, ValueError):
            return None
    if field == "cover_url":
        # Only one of our own uploads, so a profile can't frame an outside page.
        # The upload endpoint answers with an ABSOLUTE url (the frontend is on
        # another origin), so keep only the path and rebuild the host on read.
        from urllib.parse import urlparse
        raw = str(value or "").strip()
        u = urlparse(raw)
        if u.scheme not in ("", "http", "https"):
            return ""
        path = u.path[:300]
        return path if path.startswith("/api/economy/media/") else ""
    return value


def cover_abs(path, request=None):
    """A stored cover path, absolute when a request is there to say the host."""
    if not path:
        return ""
    return request.build_absolute_uri(path) if request is not None else path


def _pinned(p):
    """The member's pinned post, only while it is theirs and still public."""
    if not p.pinned_post_id:
        return None
    post = Post.objects.filter(pk=p.pinned_post_id, author_id=p.user_id,
                               visibility="public").values("id", "title").first()
    return post


def _avatar_url(p, request):
    try:
        return request.build_absolute_uri(p.avatar.url) if p.avatar else None
    except ValueError:
        return None


def _periods_of(skill):
    """Every stint on a skill, as [(start, end_or_None)].

    Back-compat: the original shape was a single `start` and nothing else, so a
    skill with no `periods` is read as one still-open stint. Nobody's saved data
    changes meaning until they add an end date.
    """
    if not isinstance(skill, dict):
        return []
    periods = skill.get("periods")
    if isinstance(periods, list) and periods:
        out = []
        for pr in periods:
            if isinstance(pr, dict) and pr.get("start"):
                out.append((str(pr["start"]), str(pr.get("end") or "") or None))
        return out
    return [(str(skill["start"]), None)] if skill.get("start") else []


def _as_date(value):
    import datetime
    try:
        y, m, d = (int(x) for x in str(value).split("-"))
        return datetime.date(y, m, d)
    except (ValueError, TypeError):
        return None


def _years_and_days(a, b):
    """Exact whole calendar years from a to b, plus the leftover days.

    Not `(b - a).days / 365.2425` — that under-reports an exact anniversary,
    because nine calendar years can be 3287 days and 3287 / 365.2425 is 8.9995.
    Someone hitting nine years today would have read eight.
    """
    years = b.year - a.year - ((b.month, b.day) < (a.month, a.day))
    try:
        anniversary = a.replace(year=a.year + years)
    except ValueError:          # 29 Feb into a non-leap year
        anniversary = a.replace(year=a.year + years, day=28)
    return years, (b - anniversary).days


def _skill_years(skill):
    """Whole years actually served on a skill — the SUM of its stints.

    This used to be `today - start`, which is elapsed time, not experience. A
    member who played 1999-2013 and stopped was credited 26 years instead of
    14: a number nobody could have earned, printed next to their name.
    """
    import datetime
    today = datetime.date.today()
    years, days = 0, 0
    counted = False
    for start, end in _periods_of(skill):
        a = _as_date(start)
        if not a:
            continue
        b = _as_date(end) or today
        if b > today:
            b = today
        if b <= a:
            continue
        y, d = _years_and_days(a, b)
        years += y
        days += d
        counted = True
    if not counted:
        return None
    return years + days // 365


def skill_activity(skill):
    """(is_active, last_played) — 14 years still going is not 14 years that
    stopped in 2013, and a collaborator is choosing between those two."""
    periods = _periods_of(skill)
    if not periods:
        return False, None
    if any(end is None for _, end in periods):
        return True, None
    return False, max(end for _, end in periods if end)


def profile_skill_rate(p, pick=min):
    """The member's hourly skill rate in cents, across every dated skill.

    `min` by default: a price gate asks "can I afford this person", and the
    honest answer is their cheapest skill, not their dearest.
    """
    rates = []
    for persona in personas_of(p):
        for s in (persona.get("skills") or []):
            # Only HOURLY prices: a per-work price is not comparable with a rate per hour.
            if isinstance(s, dict) and s.get("rate_cents") and rate_unit_of(s) == "hour":
                try:
                    rates.append(int(s["rate_cents"]))
                except (TypeError, ValueError):
                    pass
    return pick(rates) if rates else None


def profile_max_experience(p):
    """A member's greatest skill experience in years — max over every skill's
    summed stints and every persona's own "since". None when nothing is dated."""
    best = None
    # A persona is either {"key", "name", "skills": [...]} or, from before the
    # skill picker existed, a bare key string; `personas_of` turns both — and
    # the printed-dict form that a since-fixed writer left behind — into the
    # one shape. Skipping the non-dicts here instead is what threw this
    # member's dated skills away, silently, on the metric that measures them.
    for persona in personas_of(p):
        # A persona's own `start` reads as one open stint, by the same sum.
        for dated in [{"start": persona.get("start")}, *(persona.get("skills") or [])]:
            yrs = _skill_years(dated)
            if yrs is not None and (best is None or yrs > best):
                best = yrs
    return best


def _card_relationship(p, viewer, b):
    """`relationship(viewer, member)` for a list card, from the batched follow edges when there are some."""
    if not viewer or not getattr(viewer, "is_authenticated", False):
        return {"is_following": False, "follows_me": False, "label": "none"}
    if viewer.id == p.user_id:
        return {"is_following": False, "follows_me": False, "label": "self"}
    edge = b.get("edges", {}).get(p.user_id) if b else None
    if edge is None:
        return relationship(viewer, p.user)
    followers, following = edge
    i_follow, they_follow = viewer.id in followers, viewer.id in following
    label = "friends" if (i_follow and they_follow) else "fan" if they_follow else "following" if i_follow else "none"
    return {"is_following": i_follow, "follows_me": they_follow, "label": label}


def _profile_card(p, request=None, badges=None, audience=None, batched=None):
    """Compact card for search results.

    `badges` lets a listing pass in rows it has already loaded in bulk; left
    alone, the card fetches its own.
    """
    from .inventoryz import inventory_shown
    m = getattr(p.user, "membership", None)
    # Built whole, then redacted in one pass — see `visibility.redact`. Doing it
    # per key here would mean a field added below is exposed until somebody
    # remembers to guard it, which is how a privacy control rots.
    viewer = getattr(request, "user", None) if request else None
    # `batched` is the whole page's numbers, fetched once by MembersView.
    # Without it each card was six queries of its own — two rating medians,
    # a FaceZ join, a membership read and two follow counts — and the search
    # walks up to 500 profiles. Measured at 8.3 queries per member.
    #
    # None means "nobody batched for me", which is right for the single-card
    # callers (a public profile, a member modal): one card's six queries is
    # not worth a batching call site.
    b = batched or {}
    _attractiveness = (b["attract"].get(p.user_id) if "attract" in b
                       else attractiveness_shown_medians([p.user_id]).get(p.user_id))
    return redact({
        "username": p.user.username,
        "display_name": p.display_name or p.user.username,
        "real_name": public_name(p, viewer, audience),
        "avatar": _avatar_url(p, request) if request else None,
        "gender": p.gender,
        "sign": p.sign,
        # Derived from the birthday on read rather than stored beside it. A
        # second column would need every writer of `birthday` to remember it —
        # which is exactly how `sign` itself got out of step once already (see
        # the two-writers note in CLAUDE.md).
        "sign_cn": chinese_zodiac_for(p.birthday),
        "regions": p.regions,
        "nationalities": p.nationalities,
        # Social ConnectZ's directory renders a persona label + city per
        # card, same as the full profile does — leaving these off the
        # compact card meant the search list either showed nothing real for
        # either, or had to fake them (which is how the demo SEED array in
        # the frontend happened in the first place). personas_of repairs a
        # mangled row the same way it does everywhere else personas are read
        # (see personaz.py and the two-writers note in CLAUDE.md).
        "location": p.location,
        "personas": personas_of(p),
        "sober": p.sober,
        # The code AND the per-axis form, because the profile screen renders
        # four toggles and the card renders one string. Neither should have to
        # re-derive the other, and a client splitting the letters itself would
        # be the second place the slot order lives.
        "personality": p.personality,
        "personality_axes": personality_dict(p.personality),
        "religion": p.religion,
        "politics": p.politics,
        "languages": p.languages,
        "pronouns": p.pronouns, "headline": p.headline, "status": p.status, "genres": p.genres,
        "influences": p.influences, "gear": p.gear, "label": p.label,
        # What each piece is WORTH is its own setting (inventory_value); the pieces are not.
        "inventory": inventory_shown(p, viewer, audience),
        "timezone": p.timezone, "cover_url": cover_abs(p.cover_url, request),
        # Only on a single card (batched is None) — the member search would
        # pay one query per row for it.
        "pinned_post": _pinned(p) if batched is None else None,
        "attracted_to": p.attracted_to,
        # ONE call, two keys. These are the same number under two names —
        # older clients read `median`, newer ones `attractiveness` — and
        # computing it twice was a second query per card on a screen that
        # renders up to five hundred of them.
        "median": _attractiveness,
        "attractiveness": _attractiveness,
        "overall": (b["overall"].get(p.user_id) if "overall" in b
                    else overall_median(p.user)),
        "age": profile_age(p),
        "shares_location": bool(p.share_location and p.lat is not None and p.lng is not None),
        "tier": m.tier if m else "free",
        "founding": bool(m and m.founding),
        "lifetime": bool(m and m.lifetime),
        "experience_years": profile_max_experience(p),
        # BadgeZ, worn. The title is the one this member picked out of the
        # badges they hold; the chips are the badges they chose to show. Both
        # come off the instant they flip the switch in BadgeZ, because the
        # profile is the surface that switch exists to control.
        "badge_title": p.badge_title,
        "badges": worn_badges(p.user, badges),
        # Coarse recency, never a time (activity.py says why); redacted by the member's own `last_active` setting.
        "last_active": activity.bucket(p.last_active_at),
        # How the VIEWER stands with this member, so a list can show Follow / Following / Follow back without a
        # request per row. From the page's own follow edges when the search batched them (no query), else read.
        "relationship": _card_relationship(p, viewer, b),
        **follow_counts(p.user, edges=b["edges"].get(p.user_id) if "edges" in b else None),
    }, p, viewer, audience)


def _profile_full(p, request, recheck=False):
    from .skillzhub import best_scores
    from .ratez import skill_showcase
    from .songcredits import song_credits
    """The whole profile. `recheck` re-runs the badge checks first.

    Opening your own ProfileZ is the moment to find out you earned something,
    so the badge is on the card when you arrive rather than the next time some
    unrelated code path happens to run. Only ever for your own profile —
    re-checking a stranger's would let anybody move somebody else's badges by
    looking at them.
    """
    mine = p.user_id == request.user.id
    if mine and recheck:
        recheck_badges(p.user)
        # A lapsed badge takes its title down with it, and that happens on a
        # different Profile instance to this one. Read the row back or the
        # card shows a title the member no longer holds.
        p.refresh_from_db()
    card = _profile_card(p, request)
    card.update({
        "bio": p.bio, "location": p.location, "birthday": p.birthday,
        "substances": p.substances, "asexual": p.asexual, "traits": p.traits,
        "personas": personas_of(p), "links": links_of(p), "mine": mine,
        "my_attractiveness": AttractivenessRating.objects.filter(rater=request.user, target=p.user).values_list("score", flat=True).first(),
        "my_overall": OverallRating.objects.filter(rater=request.user, target=p.user).values_list("score", flat=True).first(),
        "overall_count": OverallRating.objects.filter(target=p.user).count(),
        "relationship": relationship(request.user, p.user),
        "energy_per_hour": energy_rate_per_hour(p.user) if mine else None,
        # The portfolio's ceiling, stated to its owner before they add anything.
        # `links_limit` is what they may hold NOW (their tier's, or what they
        # already have if that is more — see links_over_cap); `links_tier_cap` is
        # the tier's own number, so the screen can say when somebody is over it.
        **(_links_ceiling(p) if mine else {}),
        "verified_18plus": p.verified_18plus,
        # What the badges on this card add up to — yours only. An effect total
        # is a read of somebody's economy, not a thing to publish about them.
        "badge_effects": badge_effects(p.user) if mine else {},
        # You should be able to see that you're hiding something. The count
        # only: naming the hidden badge here would undo the hiding.
        "badges_hidden": (Badge.objects.filter(user=p.user, visible=False).count()
                          if mine else 0),
        # Cross-pollination: the badges are shown here and changed in BadgeZ,
        # so the card carries the way there.
        "badges_open_in": "badgez",
        # The best score each coach has given them; redacted below unless their setting lets this viewer see it.
        "coach_best": best_scores(p.user),
        # Each rated skill with the work that earned it. Hidden with `personas`.
        "skill_ratings": skill_showcase(p.user, request.user),
        # Parts on SongZ songs they confirmed, with that coach's number. Same setting as the row above.
        "song_credits": song_credits(p.user, request.user),
        # Coarse recency, redacted below unless the member's `last_active` setting lets this viewer see it.
        "last_active": activity.bucket(p.last_active_at),
    })
    # The keys added just above (substances, birthday, location) went on AFTER
    # `_profile_card` ran `redact`, so for anybody who was not the owner they
    # were served whatever the member's settings said — `substances` is
    # PRIVATE by default and was readable by every signed-in member, a minor
    # included, with its frequencies. Redact the finished card again.
    redact(card, p, request.user)
    if not mine and "substances" in card:
        # …and the wall, which can_see does not know about.
        card["substances"] = visible_substances(p, request.user)
    return card


def _post_author_id(item):
    """Whose post this item is, or None when it is not a post.

    Needed because a comment on your OWN post earns nothing — the blueprint
    says "on another user's post" and means it, and paying somebody to talk to
    themselves is the faucet with no disguise. Read once per request rather
    than once per comment.
    """
    if not str(item or "").startswith("post:"):
        return None
    try:
        return (Post.everything.filter(pk=int(str(item).split(":", 1)[1]))
                .values_list("author_id", flat=True).first())
    except (ValueError, IndexError):
        return None


def _anon_author_id(item):
    """The author's id when `item` is an ANONYMOUS post, else None. Their own
    comments on it read as Anonymous, and nobody is shown as a fan of them."""
    if not str(item or "").startswith("post:"):
        return None
    try:
        return (Post.everything.filter(pk=int(str(item).split(":", 1)[1]), anonymous=True)
                .values_list("author_id", flat=True).first())
    except (ValueError, IndexError):
        return None


# Item kinds the social layer KNOWS, each resolved to the thing it names and its owner.
# The endpoint has always taken any string, and rating pays the rater — so an invented
# id was paid like a real one. A kind added here must point at something that exists,
# and its owner is the one notified (and may not like or rate their own). Kinds that
# predate this (post, battle, playlist, comment...) keep their old handling for now; the
# audit's plan is to move each in here as it gets its bar.
def _score_owner(ref):
    from .models import ScoreShare
    share = ScoreShare.objects.filter(token=ref).select_related("user").first()
    return (share is not None), (share.user if share else None)


def _battle_owner(ref):
    from .models import Battle, BattleEntry
    # A take in a battle is "battle:<id>:entry:<id>", and it belongs to whoever entered it, not to the host. Reading the
    # whole thing as a battle number answered 404 to every rating of a take, so no battle could be decided.
    battle, _, entry = str(ref).partition(":entry:")
    if entry:
        if not (battle.isdigit() and entry.isdigit()):
            return False, None
        e = BattleEntry.objects.select_related("user").filter(pk=entry, battle_id=battle).first()
        return (e is not None), (e.user if e else None)
    try:
        b = Battle.objects.select_related("host").filter(pk=int(ref)).first()
    except ValueError:
        return False, None
    return (b is not None), (b.host if b else None)


def _playlist_owner(ref):
    # A private playlist is only for its owner and the collaborators they invited, so
    # it is not an item anybody else can like, rate or comment on.
    from .models import Playlist
    try:
        pl = Playlist.objects.select_related("owner").filter(pk=int(ref)).first()
    except ValueError:
        return False, None
    if pl is None or pl.visibility == "private":
        return False, None
    return True, pl.owner


# Where each kind's PUBLIC page lives (the frontend's own routes). A kind with no
# address cannot be shared as a link, and the bar says so instead of offering a
# button that copies nothing.
SHARE_PATHS = {"post": "/p/{ref}", "score": "/s/{ref}", "battle": "/b/{ref}", "playlist": "/pl/{ref}",
               # A skill on a song (skillsplit.py) shares the song's own page: "skill:<post id>:<skill>".
               "skill": "/p/{ref}",
               # Anything a maker made and its maker shared (sharez.py): pictures, videos, manga, pieces, files.
               "shared": "/x/{ref}"}


def _skill_owner(ref):
    from .skillsplit import _skill_owner as resolve
    return resolve(ref)


ITEM_KINDS = {
    "score": {"label": "take", "resolve": _score_owner},
    "battle": {"label": "battle", "resolve": _battle_owner},
    "playlist": {"label": "playlist", "resolve": _playlist_owner},
    "skill": {"label": "part of this song", "resolve": _skill_owner},
    "shared": {"label": "piece", "resolve": lambda ref: __import__("apps.economy.sharez", fromlist=["owner_of"]).owner_of(ref)},
}


def share_for(item):
    """{path, who} for an item that has a public page, else None.

    `who` is the sentence the Share control shows BEFORE it is pressed: sharing
    never widens who can open the thing, because the page runs its own check.
    """
    kind, _, ref = str(item or "").partition(":")
    tmpl = SHARE_PATHS.get(kind)
    if not tmpl or not ref:
        return None
    if kind == "skill":
        kind, ref = "post", ref.split(":", 1)[0]
    if kind == "battle":
        ref = ref.split(":", 1)[0]              # a take is shared as the battle it is in
    who = "Anyone with the link can open it."
    if kind == "post":
        try:
            vis = Post.everything.filter(pk=int(ref)).values_list("visibility", flat=True).first()
        except ValueError:
            return None
        if vis == "private":
            return {"path": "", "who": "Private — only its author can open it, so there is nothing to share."}
        if vis in ("members", "restricted"):
            who = "Members only — anyone else is asked to sign in first."
    return {"path": tmpl.format(ref=ref), "who": who}


def opens_for(item):
    """Other apps this item opens in, each `{label, tab, target}`.

    The cross-pollination rule: a thing seen in one app is never a dead end. A
    post's own doors are richer (`crosspost.destinations_for`, priced, with what
    each still needs) and PostZ renders those; this is the list for every other
    kind. Labels say what the door does, and none costs anything — a door that
    spent something would say so here, before the press.
    """
    kind, _, ref = str(item or "").partition(":")
    if kind == "score":
        from .models import ScoreShare
        key = ScoreShare.objects.filter(token=ref).values_list("app_key", flat=True).first() or ""
        out = [{"label": "Open its coach", "tab": key, "target": ""}] if key else []
        return out + [{"label": "Send it in a message", "tab": "messagez", "target": ""}]
    if kind == "battle":
        return [{"label": "Open in BattleZ", "tab": "battlez", "target": ""},
                {"label": "Send it in a message", "tab": "messagez", "target": ""}]
    if kind == "playlist":
        return [{"label": "Open in PlaylistZ", "tab": "playlistz", "target": ""},
                {"label": "Send it in a message", "tab": "messagez", "target": ""}]
    if kind == "post":
        return [{"label": "Open it in the feed", "tab": "postz", "target": ""}]
    if kind == "shared":
        from .models import SharedItem
        from .sharez import OPENS
        k = SharedItem.objects.filter(token=ref).values_list("kind", flat=True).first()
        return [{"label": a, "tab": t, "target": ""} for a, t in OPENS.get(k, [])] + \
            [{"label": "Send it in a message", "tab": "messagez", "target": ""}]
    return []


def item_card(item, user):
    from .itemcards import cards
    if str(item or "").startswith("skill:"):          # a skill on a song sends the song
        item = "post:" + str(item).split(":")[1]
    return cards([item], user).get(item)


def item_kind(item):
    """(spec, exists, owner) for a registered kind; (None, None, None) otherwise."""
    kind, _, ref = str(item or "").partition(":")
    spec = ITEM_KINDS.get(kind)
    if not spec or not ref:
        return None, None, None
    exists, owner = spec["resolve"](ref)
    return spec, exists, owner


def promoz_hold_minutes():
    from .promoz import HOLD_MINUTES
    return HOLD_MINUTES


class SocialView(APIView):
    """Cross-user reactions + comments for any item.

    GET  /api/economy/social/?item=<id>            → {up, down, my, comments:[...]}
    POST /api/economy/social/react/  {item, value} → toggle like(+1)/dislike(-1)/clear(0)
    POST /api/economy/social/comment/ {item, body} → add a comment
    """

    permission_classes = [IsAuthenticated]

    def _comment_quote(self, item, user):
        """What commenting costs THIS member on THIS item, before they press it.

        Your own post is always free (answering your commenters), and so are the
        first COMMENT_FREE_PER_DAY comments of the day anywhere; after that each
        costs COMMENT_ENERGY. Edits are never charged."""
        from datetime import timedelta
        from django.utils import timezone
        from .catalog import COMMENT_ENERGY, COMMENT_FREE_PER_DAY
        own = False
        if item.startswith("post:"):
            try:
                own = Post.everything.filter(pk=int(item.split(":", 1)[1]), author_id=user.id).exists()
            except ValueError:
                pass
        today = timezone.now() - timedelta(hours=24)
        used = SocialComment.objects.filter(user=user, created_at__gte=today).count()
        free_left = max(0, COMMENT_FREE_PER_DAY - used)
        return {"comment_cost_energy": 0 if (own or free_left) else COMMENT_ENERGY,
                "comment_free_left": free_left, "comment_free_per_day": COMMENT_FREE_PER_DAY}

    def _moods(self, item, user):
        from . import moods
        counts, mine = moods.summary(item, user)
        return {"list": moods.catalog(), "quick": list(moods.QUICK), "counts": counts, "mine": mine}

    def _payload(self, item, request):
        ups = Reaction.objects.filter(item_id=item, value=1).count()
        downs = Reaction.objects.filter(item_id=item, value=-1).count()
        mine = Reaction.objects.filter(item_id=item, user=request.user).first()
        from . import karmaz
        rows = list(SocialComment.objects.filter(item_id=item).select_related("user")[:100])
        ids = [c.id for c in rows]
        # An hour after a comment lands, the votes on it decide what it paid
        # its author. Settled here, lazily, on the same read that shows it —
        # the shape `collab.maybe_auto_release` uses, and for the same reason:
        # a member must never be left waiting on a cron nobody is watching.
        # `manage.py settle_comment_karma` is the sweep for comments nobody
        # happens to open.
        author_id = _post_author_id(item)
        karmaz.settle_visible(rows, post_author_id=author_id)
        # SuperfanZ 🫶 (superfanz.py): the artist's top fans, as this viewer may
        # see them. Their comments pin first — the one perk the status carries,
        # and attention is what a fan wants from an artist anyway.
        from .superfanz import top_ids
        anon_id = _anon_author_id(item)
        fans = top_ids(author_id, request.user) if author_id and not anon_id else set()
        # Two queries for the whole list rather than two per comment. A
        # hundred comments must not be two hundred lookups on a feed read,
        # which is the rule the feed's own query-count test already holds.
        karma = karmaz.karma_map(ids)
        my_votes = karmaz.my_votes(request.user, ids)
        comments = [
            {"id": c.id, "user": "Anonymous" if anon_id and c.user_id == anon_id else c.user.username, "body": c.body, "at": c.created_at.isoformat(),
             "edited_at": c.edited_at.isoformat() if c.edited_at else None,
             # An owner's moderation edit is shown as having happened, never with the text it replaced.
             "edit_history": public_history(c.edit_history),
             # The last change was the platform owner's (moderation), so it reads as that and not as the author's own edit.
             "edited_by_owner": bool(c.edit_history and (c.edit_history[-1] or {}).get("by") == "owner"),
             # Up and down on a comment, and this member's own vote. The same
             # Reaction table a post's votes live in, keyed "comment:<id>" —
             # not a second vote model.
             **karma.get(c.id, {"up": 0, "down": 0, "net": 0}),
             "my_vote": my_votes.get(c.id, 0),
             # What it earned, once settled. Zero after settling is a real
             # answer ("nobody voted it up"); null means not settled yet.
             "karma_energy": c.karma_energy if c.karma_settled_at else None,
             "superfan": c.user_id in fans,
             # Which comment it answers (one level deep), and whether it is mine to take back.
             "parent": c.parent_id, "mine": c.user_id == request.user.id}
            for c in rows
        ]
        # Stable: superfans first, everyone else in the order they already had.
        comments.sort(key=lambda c: not c["superfan"])
        my_r = ItemRating.objects.filter(user=request.user, item_id=item).first()
        heard = ListenProgress.objects.filter(user=request.user, item_id=item).first()
        return {
            "item": item, "up": ups, "down": downs, "my": mine.value if mine else 0, "comments": comments,
            "comments_total": len(rows) if len(rows) < 100 else SocialComment.objects.filter(item_id=item).count(),
            "rating": item_rating_median(item), "my_rating": my_r.score if my_r else None,
            "rating_count": ItemRating.objects.filter(item_id=item).count(),
            "my_rating_at": my_r.created_at.isoformat() if (my_r and my_r.created_at) else None,
            "my_rating_edited_at": my_r.edited_at.isoformat() if (my_r and my_r.edited_at) else None,
            "my_rating_history": (my_r.edit_history or []) if my_r else [],
            # How far through it this member is, so the control can say "12s
            # to go" rather than only refusing once pressed. The condition
            # belongs beside the button, not in the error.
            "listened_sec": heard.seconds if heard else 0,
            "listen_finished": bool(heard and heard.finished),
            "listen_required_sec": LISTEN_REQUIRED_SEC,
            # The gain half, before the press: what a first rating pays the rater.
            "rating_reward_energy": RATING_REWARD_ENERGY,
            # The other two of the five controls, served so the bar never
            # guesses: where this item can be linked to, and where it opens.
            "share": share_for(item),
            "opens": opens_for(item),
            # What "Send to any app" carries: its name, its maker and its page (itemcards.py). None when it has no page.
            "card": item_card(item, request.user),
            # Moods: the server's list, how many of each, and this member's own.
            "moods": self._moods(item, request.user),
            **self._comment_quote(item, request.user),
        }

    def get(self, request):
        item = (request.query_params.get("item") or "").strip()
        if not item:
            return Response({"detail": "item required"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self._payload(item, request))

    def _rate_skills(self, item, rater, score):
        """A post rating is also a rating of every skill that made the post, and a part's of the skills used on it.

        `battle:…`, `playlist:…` and `collab:…` items are rated as
        themselves and have no skill behind them to credit.
        """
        if item.startswith("part:"):
            from .models import PostPart, apply_part_rating
            part = PostPart.objects.filter(pk=item[5:]).first() if item[5:].isdigit() else None
            return apply_part_rating(rater, part, score) if part else []
        if not item.startswith("post:"):
            return []
        try:
            post = Post.everything.select_related("author").get(pk=int(item.split(":", 1)[1]))
        except (ValueError, Post.DoesNotExist):
            return []
        return apply_post_rating(rater, post, score)

    def _unrate_skills(self, item, rater):
        """A rating taken back comes off the skills too. Taking back a part's lets the same member's whole-track one count again."""
        from .models import PostPart, SkillRating
        if not item.startswith(("post:", "part:")):
            return
        SkillRating.objects.filter(rater=rater, item_id=item).delete()
        part = PostPart.objects.filter(pk=item[5:]).first() if item.startswith("part:") and item[5:].isdigit() else None
        whole = ItemRating.objects.filter(user=rater, item_id=f"post:{part.post_id}").first() if part else None
        if whole:
            self._rate_skills(whole.item_id, rater, whole.score)

    def _notify_target(self, item, kind, text, actor):
        """If the item is a post, tell its author about the interaction. A part tells the people who made it."""
        if item.startswith("part:") and item[5:].isdigit():
            from .models import PostPart
            part = PostPart.objects.filter(pk=item[5:]).first()
            for u in User.objects.filter(username__in=part.credits or []) if part else []:
                if u.id != actor.id:
                    notify(u, kind, text.replace("your post", f"your part, {part.name},"), actor=actor, item_id=f"post:{part.post_id}")
            return
        spec, exists, owner = item_kind(item)
        if spec:
            if exists and owner is not None and owner.id != actor.id:
                notify(owner, kind, text.replace("your post", f"your {spec['label']}"), actor=actor, item_id=item)
            return
        if not item.startswith("post:"):
            return
        try:
            post = Post.everything.select_related("author").get(pk=int(item.split(":", 1)[1]))
        except (ValueError, Post.DoesNotExist):
            return
        notify(post.author, kind, text, actor=actor, item_id=item)

    def _mood(self, request, item):
        """Set, change or clear this member's mood on an item. Free, pays nothing."""
        from . import moods
        from .models import MoodReaction, can_view_post
        mood = moods.clean((request.data or {}).get("mood", ""))
        if mood is None:
            return Response({"detail": "That isn't one of the moods."}, status=status.HTTP_400_BAD_REQUEST)
        spec, exists, owner = item_kind(item)
        if spec:
            if not exists:
                return Response({"detail": "That isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
            label = spec["label"]
        elif item.startswith("post:"):
            try:
                post = Post.everything.select_related("author").get(pk=int(item.split(":", 1)[1]))
            except (ValueError, Post.DoesNotExist):
                return Response({"detail": "That isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
            if not can_view_post(post, request.user):
                return Response({"detail": "That isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
            owner, label = post.author, "post"
        else:
            return Response({"detail": "You can't react to that."}, status=status.HTTP_400_BAD_REQUEST)
        if mood and owner is not None and owner.id == request.user.id:
            return Response({"detail": f"You can't react to your own {label}. Others can, from the link."},
                            status=status.HTTP_403_FORBIDDEN)
        if not mood:
            MoodReaction.objects.filter(user=request.user, item_id=item).delete()
        else:
            _row, created = MoodReaction.objects.update_or_create(
                user=request.user, item_id=item, defaults={"mood": mood})
            if created:
                emoji = next(e for k, e, _l in moods.MOODS if k == mood)
                self._notify_target(item, "like", f"@{request.user.username} reacted {emoji} to your post", request.user)
        return Response(self._payload(item, request))

    def post(self, request, action=None):
        item = str((request.data or {}).get("item", "")).strip()[:160]
        if not item:
            return Response({"detail": "item required"}, status=status.HTTP_400_BAD_REQUEST)
        promo_paid = promo_held = 0  # 🍥 a promoted post paid / is holding for what this call did (see promoz); reported, never assumed
        promo_why = ""
        if action == "listened":
            # A heartbeat from the player: "I played N more seconds of this".
            # Credited through record_listen, which clamps the claim to the
            # wall clock — see ListenProgress. The client is trusted to say it
            # was playing, and NOT trusted about how long.
            row = record_listen(request.user, item,
                                (request.data or {}).get("seconds", 0),
                                bool((request.data or {}).get("finished")))
            if row.finished or row.seconds >= 30:
                from . import promoz
                from .clientip import client_ip
                promo_paid = promoz.on_action(request.user, item, "listen", client_ip(request) or "")
            return Response({"item": item, "listened_sec": row.seconds,
                             "finished": row.finished,
                             "listen_required_sec": LISTEN_REQUIRED_SEC,
                             # What a promoted post ACTUALLY paid for this heartbeat (🍥), 0 when nothing.
                             "promo_paid": promo_paid})
        if action == "mood":
            return self._mood(request, item)
        spec, exists, owner = item_kind(item)
        if spec and action in ("react", "comment", "rate"):
            if not exists:
                return Response({"detail": "That isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
            wants = (request.data or {}).get("value", (request.data or {}).get("score", 0))
            if (owner is not None and owner.id == request.user.id and action in ("react", "rate")
                    and (request.data or {}).get("comment_id") is None and str(wants) not in ("0", "")):
                return Response({"detail": f"You can't like or rate your own {spec['label']}. "
                                           "Others can, from the link."}, status=status.HTTP_403_FORBIDDEN)
        if action == "react":
            try:
                value = int((request.data or {}).get("value", 0))
            except (TypeError, ValueError):
                value = 0
            value = max(-1, min(1, value))
            # Voting on a COMMENT rather than the item. Same table, same
            # up/down, and the one that pays — a comment's karma is what
            # decides what its author earns an hour later, so it needed a
            # signal and had none.
            comment_id = (request.data or {}).get("comment_id")
            if comment_id is not None:
                from . import karmaz
                c = SocialComment.objects.filter(pk=comment_id, item_id=item).select_related("user").first()
                if not c:
                    return Response({"detail": "comment not found"}, status=status.HTTP_404_NOT_FOUND)
                out = karmaz.vote_on_comment(request.user, c, value)
                return Response({**self._payload(item, request), "voted": out})
            if value == 0:
                Reaction.objects.filter(user=request.user, item_id=item).delete()
            else:
                Reaction.objects.update_or_create(user=request.user, item_id=item, defaults={"value": value})
                if value == 1:
                    self._notify_target(item, "like", f"@{request.user.username} liked your post 👍", request.user)
                    from .follow_notify import fan_out
                    fan_out(request.user, "like", f"@{request.user.username} liked a post 👍", item_id=item)
        elif action == "comment":
            # Was hardcoded [:500], which silently cut a Premium member's 1,500
            # characters and refused a StatZ member the unlimited they paid for.
            body = str((request.data or {}).get("body", "")).strip()
            cap = over_char_limit(body, membership_for(request.user).tier)
            if cap:
                return Response(
                    {"detail": f"That comment is over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                     "char_limit": cap},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            comment_id = (request.data or {}).get("comment_id")
            if comment_id is not None and (request.data or {}).get("delete") is True:
                # Take your own back, at any time. What people answered stays. A comment that cost ⚡ isn't refunded, and
                # one a promoted post was holding 🍥 for pays nothing (promoz checks that it still stands).
                gone, _ = SocialComment.objects.filter(pk=comment_id, user=request.user, item_id=item).delete()
                if not gone:
                    return Response({"detail": "That comment isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
                return Response(self._payload(item, request))
            if comment_id is not None:
                # Edit your own comment within the tier's edit window.
                from datetime import timedelta
                from django.utils import timezone
                from .catalog import edit_window_for
                c = SocialComment.objects.filter(pk=comment_id, user=request.user).first()
                if not c:
                    return Response({"detail": "comment not found"}, status=status.HTTP_404_NOT_FOUND)
                window = edit_window_for(membership_for(request.user).tier)
                if timezone.now() > c.created_at + timedelta(seconds=window):
                    return Response({"detail": "edit_window_passed", "window_seconds": window}, status=status.HTTP_403_FORBIDDEN)
                if not body:
                    return Response({"detail": "body required"}, status=status.HTTP_400_BAD_REQUEST)
                c.edit_history = (c.edit_history or []) + [{"body": c.body, "at": timezone.now().isoformat()}]
                c.body = body
                c.edited_at = timezone.now()
                c.save(update_fields=["body", "edit_history", "edited_at"])
                return Response(self._payload(item, request))
            if not body:
                return Response({"detail": "body required"}, status=status.HTTP_400_BAD_REQUEST)
            blocked = post_interaction_block(item, request.user, "comment")
            if blocked:
                return Response(blocked, status=status.HTTP_403_FORBIDDEN)
            answered = None
            if (request.data or {}).get("reply_to") is not None:
                answered = SocialComment.objects.select_related("user", "parent").filter(
                    pk=(request.data or {}).get("reply_to") if str((request.data or {}).get("reply_to")).isdigit() else 0,
                    item_id=item).first()
                if answered is None:
                    return Response({"detail": "The comment you're answering was taken down. Nothing was posted or charged."},
                                    status=status.HTTP_404_NOT_FOUND)
            cost = self._comment_quote(item, request.user)["comment_cost_energy"]
            with transaction.atomic():
                if cost and spend_energy(request.user, cost, "Comment", app_key="postz",
                                         target=item) is None:
                    return Response({
                        "detail": f"Your free comments for today are used; another costs {cost} ⚡ and you "
                                  "are out. Nothing was posted or charged. Commenting on your own post is free.",
                        "insufficient": True, "resource": "energy",
                        "cost": {"resource": "energy", "amount": cost},
                    }, status=status.HTTP_402_PAYMENT_REQUIRED)
                made = SocialComment.objects.create(user=request.user, item_id=item, body=body,
                                                    parent=(answered.parent or answered) if answered else None)
            from . import promoz
            from .clientip import client_ip
            got = promoz.on_action_result(request.user, item, "comment", client_ip(request) or "", len(body), body, made.pk)
            promo_paid, promo_held, promo_why = got["paid"], got["held"], got["why"]
            self._notify_target(item, "comment", f"@{request.user.username} commented on your post 💬", request.user)
            from .mentionz import tell_comment
            tell_comment(made, owner_id=item_kind(item)[2].id if item_kind(item)[2] else _post_author_id(item),
                         answered=answered, anonymous=_anon_author_id(item) == request.user.id)
            from .follow_notify import fan_out
            fan_out(request.user, "comment", f"@{request.user.username} commented 💬", item_id=item)
        elif action == "rate":
            try:
                score = int((request.data or {}).get("score", 0))
                visibility = str((request.data or {}).get("visibility", "restricted"))
            except (TypeError, ValueError):
                score = 0
                visibility = "restricted"
            reason = " ".join(str((request.data or {}).get("reason", "") or "").split())[:200]
            if score == 0:
                ItemRating.objects.filter(user=request.user, item_id=item).delete()
                self._unrate_skills(item, request.user)
            elif 1 <= score <= 10:
                blocked = post_interaction_block(item, request.user, "rate")
                if blocked:
                    return Response(blocked, status=status.HTTP_403_FORBIDDEN)
                existing = ItemRating.objects.filter(user=request.user, item_id=item).first()
                if existing is None:
                    ItemRating.objects.create(user=request.user, item_id=item, score=score, reason=reason)
                    from .follow_notify import fan_out
                    fan_out(request.user, "rate", f"@{request.user.username} rated {score}/10", item_id=item)
                    try:
                        from .welcome_reward import on_rating
                        on_rating(request.user, item)
                    except Exception:
                        pass
                    # Apply collaboration bonus if rating a post with multiple contributors
                    collab_mult = 1.0
                    post_author = None
                    if item.startswith("post:"):
                        try:
                            # NOT recheck_badges — it is imported at module level
                            # and used below, outside this branch. Re-importing
                            # it here makes it local to the whole method, so
                            # rating anything that is not a post (a face, a
                            # member, a battle entry) reached line 774 with the
                            # name unbound and answered 500.
                            from .models import collaboration_multiplier, check_post_progression
                            post_id = item.split(":")[1]
                            post = Post.everything.get(id=post_id)
                            post_author = post.author
                            collab_mult = collaboration_multiplier(post)
                            # Check if this rating unlocks BattleZ or CollabZ
                            check_post_progression(post)
                        except Exception:
                            pass
                    reward_for_rating(request.user, item, visibility=visibility, collab_multiplier=collab_mult)
                    from .battlez import judged_battle
                    judged, both = judged_battle(request.user, item)
                    if judged:
                        from .signbonus import try_award
                        try_award(request.user, "battle_judge", stretch=both)
                    self._rate_skills(item, request.user, score)
                    self._notify_target(item, "rate", f"@{request.user.username} rated your post {score}/10 ⭐", request.user)
                    # Check for badge progress: rater gets Rater's Guild and Streak
                    recheck_badges(request.user)
                    # Post author gets Battle Starter, Collab Architect, Multi-Craft
                    if post_author:
                        recheck_badges(post_author)
                else:
                    # Changing your rating is an edit — only within the tier's window.
                    from datetime import timedelta
                    from django.utils import timezone
                    from .catalog import edit_window_for
                    window = edit_window_for(membership_for(request.user).tier)
                    anchor = existing.created_at or existing.updated_at
                    if anchor and timezone.now() > anchor + timedelta(seconds=window):
                        return Response({"detail": "edit_window_passed", "window_seconds": window}, status=status.HTTP_403_FORBIDDEN)
                    if existing.score != score:
                        existing.edit_history = (existing.edit_history or []) + [{"score": existing.score, "at": timezone.now().isoformat()}]
                        existing.score = score
                        if reason:
                            existing.reason = reason
                        existing.edited_at = timezone.now()
                        existing.save(update_fields=["score", "reason", "edit_history", "edited_at"])
                    elif reason and reason != existing.reason:
                        # Same score, a reason added or reworded — inside the same window.
                        existing.reason = reason
                        existing.save(update_fields=["reason"])
                    # Changing your mind has to move the skill ratings it fed too, or
                    # the two disagree from then on. This sat inside the branch above
                    # (reason-only edits) when the reason field arrived, so a changed
                    # SCORE stopped reaching the skills; it is idempotent, so it runs
                    # for every edit rather than being remembered per branch.
                    self._rate_skills(item, request.user, score)
            else:
                return Response({"detail": "score must be 1-10 (or 0 to clear)"}, status=status.HTTP_400_BAD_REQUEST)
        out = self._payload(item, request)
        if promo_paid:
            out["promo_paid"] = promo_paid
        if promo_held:
            out["promo_held"] = promo_held
            out["promo_hold_minutes"] = promoz_hold_minutes()
        if promo_why:
            out["promo_why"] = promo_why
        return Response(out)


class ProfileView(APIView):
    """GET your profile; POST upserts it (public, searchable by others)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Your own ProfileZ re-checks your badges on the way in, so the tab
        # that displays them is also the tab that notices you earned one.
        return Response(_profile_full(profile_for(request.user), request, recheck=True))

    def post(self, request):
        p = profile_for(request.user)
        d = request.data
        # The bio is covered by the tier character limit. Nothing checked it
        # before, so on Postgres a Premium member writing their full 1,500
        # characters into a varchar(500) took a DataError and got a 500.
        if "bio" in d:
            cap = over_char_limit(str(d["bio"] or ""), membership_for(request.user).tier)
            if cap:
                return Response(
                    {"detail": f"Your bio is over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                     "char_limit": cap},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        # Sexual orientation is the other adult-only surface. A minor is not
        # refused the whole profile save over it — that would lose everything
        # else they just typed — the two fields are simply dropped, and the
        # response says so rather than pretending they were stored.
        # Write first, judge after. The wall has to be evaluated against the
        # profile as it WILL be saved: judging the stored row let a member set a
        # teen birthday and an orientation in one request and keep both, because
        # at the top of that request their age was still unknown.
        # The portfolio has a ceiling per tier and it is SAID, not applied by
        # quietly cutting the list — the flat 50 this replaced dropped everything
        # past it and answered 200, so somebody who pasted 60 links saw a clean
        # save and 10 of them gone. Like the bio, it is judged before anything is
        # written, so one over-long list does not lose the rest of the edit.
        if "links" in d:
            # The cleaner stops at LINKS_CEILING without saying so, so a list past it is refused
            # here, in words, before anything is cut. Unlimited tiers still meet this bound.
            raw = d["links"] if isinstance(d["links"], list) else []
            if len(raw) > LINKS_CEILING:
                return Response(
                    {"detail": (f"This list has {len(raw)} links, and one save takes up to {LINKS_CEILING}. "
                                "Remove some and save again.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            incoming = clean_profile_field("links", d["links"])
            over = links_over_cap(request.user, links_of(p), incoming)
            if over is not None:
                tier_cap = limits_for(membership_for(request.user).tier)["profile_links"]
                return Response(
                    {"detail": (f"Your profile holds up to {over} links and this list has {len(incoming)}. "
                                "Remove some, or move up a tier in MembershipZ for more room."),
                     "links_limit": over, "links_tier_cap": tier_cap, "links_count": len(incoming)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        for f in PROFILE_FIELDS:
            if f in d:
                setattr(p, f, clean_profile_field(f, d[f]))
        if "birthday" in d:
            # The same two consequences /api/auth/me/ applies to this edit. A
            # second writer that forgets them leaves the sign stale and an
            # explicit voice standing on a birthday that no longer earns it.
            p.sign = zodiac_for(p.birthday)
            if p.voice_explicit and not may_be_explicit(p):
                p.voice_explicit = False
        minor = profile_is_minor(p)
        blocked = [f for f in ADULT_ONLY_PROFILE_FIELDS if minor and f in d]
        if minor:
            # Clear anything set before the wall existed, or before a birthday
            # was filled in. Leaving it stored would mean the disclosure on the
            # Play form is still true for accounts we now say it isn't.
            p.attracted_to, p.asexual = [], False
        # Sober by choice is a claim, not the absence of one. It is mutually
        # exclusive with declaring use — holding both would be incoherent on a
        # filter somebody relies on to find people living the same way.
        if p.sober:
            p.substances = {}
        p.save()
        out = _profile_full(p, request)
        if blocked:
            out["not_saved"] = blocked
            out["not_saved_reason"] = adult_only_reason(request.user)
        return Response(out)


class ProfileAvatarView(APIView):
    """Set the current user's profile picture: a new file (multipart 'avatar'), or an
    image already in their FileZ ({upload_id}) — the same checks either way."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    # A profile picture is displayed at 56–80px. Anything past a few MB is a
    # mistake or an abuse, whatever the member's upload tier allows elsewhere.
    # From catalog, so the screen that checks it before uploading and the view
    # that refuses it afterwards cannot disagree.
    MAX_MB = AVATAR_MAX_MB

    def post(self, request):
        f = request.FILES.get("avatar")
        if not f and request.data.get("upload_id") not in (None, ""):
            return self._from_filez(request)
        if not f:
            return Response({"detail": "avatar file required"}, status=status.HTTP_400_BAD_REQUEST)

        content_type = (getattr(f, "content_type", "") or "").lower()
        if not content_type.startswith("image/"):
            return Response(
                {"detail": "That file isn't an image. Use a JPG, PNG, WebP or GIF."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if f.size > self.MAX_MB * 1024 * 1024:
            return Response(
                {"detail": f"That image is too big — keep a profile picture under {self.MAX_MB}MB."},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        p = profile_for(request.user)
        try:
            p.avatar = f
            p.save(update_fields=["avatar", "updated_at"])
        except Exception as exc:  # storage (bucket/disk) or image handling
            # A bare 500 told the member "something went wrong" and told us nothing. Log the trace,
            # and answer with a sentence and the error's type (never its text: it can carry bucket
            # names or paths) so the next report says what actually failed.
            import logging
            logging.getLogger(__name__).exception("avatar save failed for user %s", request.user.pk)
            return Response(
                {"detail": "We couldn't store that picture just now. Nothing was changed — try again, "
                           f"or pick a different photo. (error: {type(exc).__name__})"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(_profile_full(p, request))

    def _from_filez(self, request):
        """An image the member already uploaded, copied into the avatar slot. Only their
        own file, only an image, under the same size ceiling, and not one storage lost."""
        import os
        from django.core.files.base import ContentFile
        try:
            pk = int(request.data.get("upload_id"))
        except (TypeError, ValueError):
            return Response({"detail": "Pick a file."}, status=status.HTTP_400_BAD_REQUEST)
        u = request.user.uploads.filter(pk=pk).first()
        if not u:
            return Response({"detail": "That file isn't in your FileZ."}, status=status.HTTP_404_NOT_FOUND)
        if not (u.content_type or "").lower().startswith("image/"):
            return Response({"detail": "That file isn't an image. Pick a JPG, PNG, WebP or GIF."},
                            status=status.HTTP_400_BAD_REQUEST)
        if u.size_bytes > self.MAX_MB * 1024 * 1024:
            return Response({"detail": f"That image is too big for a profile picture — keep it under {self.MAX_MB}MB."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            with u.file.open("rb") as fh:
                data = fh.read()
        except Exception:
            return Response({"detail": "That file couldn't be read from storage."},
                            status=status.HTTP_410_GONE)
        p = profile_for(request.user)
        p.avatar.save(os.path.basename(u.file.name) or f"avatar-{u.pk}", ContentFile(data), save=False)
        p.save(update_fields=["avatar", "updated_at"])
        return Response(_profile_full(p, request))

    def delete(self, request):
        """Remove the picture and fall back to the default PersonaZ art."""
        p = profile_for(request.user)
        if p.avatar:
            p.avatar.delete(save=False)
            p.avatar = None
            p.save(update_fields=["avatar", "updated_at"])
        return Response(_profile_full(p, request))


class ProfileRateView(APIView):
    """Rate another member's profile picture: dimension = overall | attractiveness,
    score 1-10. Upserts one rating per rater/target/dimension."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        username = str(request.data.get("target_username", "")).strip()
        dimension = str(request.data.get("dimension", "overall")).strip().lower()
        if dimension not in ("overall", "attractiveness"):
            return Response({"detail": "dimension must be overall|attractiveness"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            score = int(request.data.get("score"))
        except (TypeError, ValueError):
            return Response({"detail": "score (1-10) required"}, status=status.HTTP_400_BAD_REQUEST)
        if not (1 <= score <= 10):
            return Response({"detail": "score must be 1-10"}, status=status.HTTP_400_BAD_REQUEST)
        target = User.objects.filter(username=username).first()
        if not target:
            return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
        if target.id == request.user.id:
            return Response({"detail": "can't rate yourself"}, status=status.HTTP_400_BAD_REQUEST)

        # Same wall, second door. This endpoint takes a `dimension` and quietly
        # reaches the same table — a check on the other view alone would have
        # been a lock on the front door with the back one open.
        if dimension != "overall":
            for who in (request.user, target):
                reason = adult_only_reason(who)
                if reason:
                    return Response({"detail": reason, "adult_only": True},
                                    status=status.HTTP_403_FORBIDDEN)

        model = OverallRating if dimension == "overall" else AttractivenessRating
        _, created = model.objects.update_or_create(rater=request.user, target=target, defaults={"score": score})
        earned = reward_for_rating(request.user, f"@{target.username}") if created else 0
        return Response({
            "earned_energy": earned,
            "target": target.username,
            "dimension": dimension,
            "overall": overall_median(target),
            "attractiveness": attractiveness_shown_medians([target.id]).get(target.id),
        })


class FollowView(APIView):
    """POST {username, action: follow|unfollow} → updated counts + relationship.
    GET ?username= → that user's counts + your relationship to them."""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _follow_quote(me, target):
        """What following `target` costs `me` right now — quoted on GET so the
        button can say it. Free: following back, and the first FOLLOW_FREE_PER_DAY
        new follows in 24 hours."""
        from datetime import timedelta
        from django.utils import timezone
        from .catalog import FOLLOW_ENERGY, FOLLOW_FREE_PER_DAY
        if Follow.objects.filter(follower=me, following=target).exists():
            return {"follow_cost_energy": 0, "follow_free_left": None}
        used = Follow.objects.filter(follower=me, created_at__gte=timezone.now() - timedelta(hours=24)).count()
        left = max(0, FOLLOW_FREE_PER_DAY - used)
        back = Follow.objects.filter(follower=target, following=me).exists()
        return {"follow_cost_energy": 0 if (back or left) else FOLLOW_ENERGY, "follow_free_left": left}

    def get(self, request):
        username = (request.query_params.get("username") or "").strip()
        target = User.objects.filter(username=username).first()
        if not target:
            return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
        return Response({"username": target.username, **follow_counts(target),
                         "relationship": relationship(request.user, target),
                         **self._follow_quote(request.user, target), **_hear_about(request.user, target)})

    def post(self, request):
        username = str((request.data or {}).get("username", "")).strip()
        action = str((request.data or {}).get("action", "follow")).lower()
        target = User.objects.filter(username=username).first()
        if not target:
            return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
        if target.id == request.user.id:
            return Response({"detail": "can't follow yourself"}, status=status.HTTP_400_BAD_REQUEST)
        if action == "unfollow":
            Follow.objects.filter(follower=request.user, following=target).delete()
        elif action == "notify":
            # What this follower hears about this person. Only a current follow carries it.
            from .follow_notify import clean_kinds
            updated = Follow.objects.filter(follower=request.user, following=target).update(
                notify_kinds=clean_kinds((request.data or {}).get("kinds")))
            if not updated:
                return Response({"detail": "Follow them first, then choose what you hear about them."},
                                status=status.HTTP_400_BAD_REQUEST)
        else:
            if target.id in blocked_user_ids(request.user):
                return Response({"detail": "You've blocked this user (or they blocked you)."}, status=status.HTTP_403_FORBIDDEN)
            cost = self._follow_quote(request.user, target)["follow_cost_energy"]
            with transaction.atomic():
                if cost and spend_energy(request.user, cost, f"Follow @{target.username}",
                                         app_key="social", target=f"profile:{target.username}") is None:
                    return Response({
                        "detail": f"Your free follows for today are used; another costs {cost} ⚡ and you are out. "
                                  "Nothing was charged. Following back someone who follows you is free.",
                        "insufficient": True, "resource": "energy",
                        "cost": {"resource": "energy", "amount": cost},
                    }, status=status.HTTP_402_PAYMENT_REQUIRED)
                _, created = Follow.objects.get_or_create(follower=request.user, following=target)
            if created:
                mutual = Follow.objects.filter(follower=target, following=request.user).exists()
                notify(target, "follow",
                       f"@{request.user.username} {'is now your friend 🤝' if mutual else 'followed you'}",
                       actor=request.user, item_id=f"profile:{request.user.username}")
        return Response({"username": target.username, **follow_counts(target), "relationship": relationship(request.user, target),
                         **_hear_about(request.user, target)})


def _hear_about(me, target):
    """What `me` hears about `target`, and the switches on offer. Empty kinds when not following."""
    from .follow_notify import options
    f = Follow.objects.filter(follower=me, following=target).first()
    return {"notify_kinds": list(f.notify_kinds) if f else [], "notify_options": options()}


# Coordinates are kept to two decimals: about a kilometre. Distance is the only thing anyone
# else is ever shown (a card's `distance_km`, a venue's range gate), and a distance computed from
# an exact point, asked from enough places, narrows to the member's front door. Approximate is
# what the screen promises, so it is what is stored.
LOCATION_DECIMALS = 2
LOCATION_MINOR_REASON = ("Location sharing is for members 18 and over. Nothing was stored, "
                         "and everything else on your profile works as before.")


class ProfileLocationView(APIView):
    """Opt-in approximate location for in-person distance filtering (CollabZ, VenueZ, BattleZ,
    lessons, member search).
    POST {share: bool, lat, lng}. Turning share off clears the coordinates.

    Adults only: a minor's save is refused the same way orientation is, not stored. Coordinates
    are rounded before they are kept (`LOCATION_DECIMALS`), never after."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        p = profile_for(request.user)
        share = bool(request.data.get("share", True))
        if share and profile_is_minor(p):
            return Response({"detail": LOCATION_MINOR_REASON, "adult_only": True},
                            status=status.HTTP_403_FORBIDDEN)
        p.share_location = share
        if not share:
            p.lat = p.lng = None
        else:
            try:
                lat = float(request.data.get("lat"))
                lng = float(request.data.get("lng"))
            except (TypeError, ValueError):
                return Response({"detail": "lat and lng required when sharing"}, status=status.HTTP_400_BAD_REQUEST)
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                return Response({"detail": "lat/lng out of range"}, status=status.HTTP_400_BAD_REQUEST)
            p.lat, p.lng = round(lat, LOCATION_DECIMALS), round(lng, LOCATION_DECIMALS)
        p.save(update_fields=["share_location", "lat", "lng", "updated_at"])
        return Response({"share_location": p.share_location, "has_location": p.lat is not None})


class MemberProfileView(APIView):
    """View any member's public profile by username."""

    permission_classes = [IsAuthenticated]

    def get(self, request, username):
        # Resolve the USER first. Profile rows are created lazily, so a member
        # who has never opened ProfileZ has none — and looking the profile up
        # directly 404'd them, which made them unopenable from the online list
        # even though the account is perfectly real.
        user = User.objects.filter(username__iexact=username).first()
        if not user:
            return Response({"detail": "profile not found"}, status=status.HTTP_404_NOT_FOUND)
        p = profile_for(user)
        # recheck only bites on your own profile; _profile_full enforces that.
        out = _profile_full(p, request, recheck=True)
        # Said on the card BEFORE Message/Call is pressed, not as a refusal after.
        from .gates import reach_block
        b = None if p.user_id == request.user.id else reach_block(request.user, p.user)
        out["reach_block"] = b["detail"] if b else None
        from .ratez import rating_reward
        out["rating_reward"] = rating_reward(request.user)
        return Response(out)


VYBEZ_MINOR_REASON = ("VybeZ is for finding someone, and that part of Music ConnectZ is 18+. "
                      "Collabs, battles, the coach and posting stay open at any age — and you can still "
                      "find collaborators your own age in CollabZ.")


def member_genres(p):
    """Every genre a member has declared, lower-cased: the profile's own list, each persona's and each persona skill's."""
    out = {str(g).strip().lower() for g in (p.genres or []) if isinstance(g, str)}
    for persona in personas_of(p):
        out |= {g.strip().lower() for g in persona.get("genres") or []}
        for sk in persona.get("skills") or []:
            if isinstance(sk, dict):
                out |= {str(g).strip().lower() for g in (sk.get("genres") or []) if isinstance(g, str)}
    return out


class MembersView(APIView):
    """Search members by multi-select metrics: regions, genders, signs, sober.

    OR within a metric, AND across metrics — mirrors the client filter.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        # VybeZ is the "find a person" surface, and dating is 18+ (Corey's call; the reasons
        # are in CLAUDE.md). It names itself with ?vybez=1 so the gate is on the SURFACE, not on
        # the search: this same endpoint is what CollabZ, BattleZ and MessageZ pick people with,
        # and a minor choosing a collaborator their own age is not dating. Unknown ages count as
        # adults, as everywhere else (`is_minor`).
        if request.query_params.get("vybez") and is_minor(request.user):
            return Response({"detail": VYBEZ_MINOR_REASON, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)

        def multi(key):
            raw = request.query_params.get(key, "")
            return [x for x in raw.split(",") if x]

        regions = multi("regions")
        genders = multi("genders")
        signs = multi("signs")
        # The other zodiac is a filter too — it is the one people in the
        # diaspora this app is built for are more likely to search on.
        signs_cn = multi("signs_cn")
        # ReligionZ: ?religions=catholic,sunni — same shape as signs/genders,
        # a declared single value matched against a closed list.
        religions = multi("religions")
        # PoliticZ: same shape, but only ever matched for a member whose setting lets THIS viewer see it (below).
        politics_wanted = multi("politics")
        # LanguageZ: ?languages=en,es — a member passes if they declared ANY
        # of the selected languages, same OR-within-a-metric rule `regions`
        # already follows just below. The FILTER matches on presence, not
        # level — "can we talk at all" is the search question; the level
        # itself is for the card to show, not for this to gate on.
        languages = multi("languages")
        # GenreZ: ?genres=hip hop,metal — a member passes if ANY wanted genre is one
        # they declared on their profile or on a skill of a persona. Declared, never inferred.
        gear_wanted = [g.strip().lower() for g in multi("gear") if g.strip()]
        genres_wanted = {g.strip().lower() for g in multi("genres")}
        # SubstanceZ multi-select: substance keys the searcher wants sober-friendly.
        # A member passes if, on every selected substance, they are NOT active
        # ("use"/"sometimes"). Undeclared counts as sober-friendly.
        substances = multi("substances")
        # "Okay with up to": a member who avoids THC but is fine with someone
        # who rarely has a drink can say so. Unset keeps the old meaning —
        # anyone active at all is filtered out. See substancez.within for how
        # a legacy "yes" (frequency unknown) is treated.
        substance_max = request.query_params.get("substance_max", "")
        sober_only = request.query_params.get("sober") in ("1", "true", "True")
        # The other direction, for the SubstanceZ and PreferenceZ apps: members
        # who DECLARE using any of ?uses=, or being attracted to any of
        # ?attracted=. Adult-only both ways — see metricz.py.
        from .metricz import matches as metric_matches  # metricz imports this module
        uses = multi("uses")
        # ?use_freq=often,daily narrows ?uses= to members who declared it at
        # one of those frequencies. Ignored without `uses`.
        use_freq = multi("use_freq")
        attracted = multi("attracted")
        # PersonaZ: ?personas=producer,mixengineer — members who hold ANY of
        # them. The PersonaZ screen's "who else is a Producer" door.
        persona_keys = set(multi("personas"))
        # HealthZ: ?condition=asthma — members who chose to let ADULTS find them by that condition.
        # The terms are whatever the searcher typed, matched as text against shared conditions only
        # (healthz.shared_map is the one reader and fails closed). Up to five.
        condition_terms = [t.strip().lower() for t in multi("condition") if t.strip()][:5]
        # ?condition_not=anxiety — hide members who chose to be findable by that. Your own view only: it
        # removes names from YOUR list and gates nothing (no room, deal or booking reads it), and it can only
        # ever act on conditions a member opted to share, so it reveals nothing the include filter doesn't.
        condition_not = [t.strip().lower() for t in multi("condition_not") if t.strip()][:5]
        adult_wall = bool(adult_only_reason(request.user))
        if (uses or attracted or substances) and adult_wall:
            # SubstanceZ and PreferenceZ are adult-only in BOTH directions. The
            # avoid filter is a SubstanceZ read too: stepping `substance_max`
            # up one frequency at a time reads a declared frequency off the
            # results, so it is inside the wall with `uses`.
            uses = attracted = substances = []
        if (condition_terms or condition_not) and adult_wall:
            condition_terms, condition_not = [], []   # a minor's search reads nothing of anyone's, so it can't filter on it
        # PersonalitieZ: ?ie=I&tf=F, or ?personality=INFP for all four.
        #
        # It lands HERE rather than in a dating screen of its own because
        # MembersView is the one member search on the platform — every surface
        # that finds a person comes through it, so a filter added once is a
        # filter CollabZ, BattleZ, VenueZ, MessageZ and VybeZ all get. A
        # personality field that only worked in the dating app would be the
        # fourth copy of a profile filter within a year.
        personality_wanted = wanted_from(request.query_params)
        personality_undeclared = 0

        def num(key):
            try:
                return float(request.query_params.get(key))
            except (TypeError, ValueError):
                return None

        # Range gates. When a min/max is set, members outside it (or with no
        # value for that metric) are excluded — the range "gates exclusive".
        # All five ranges through one spec, so search and a gated post agree
        # about what "outside the range" means. Skill rating and skill price
        # were missing entirely.
        # The attractiveness range is an ADULT's standard to set: a searcher who is a known minor has it ignored
        # (the number is not served for minors either — `attractiveness_shown_medians`).
        _attr = [None, None] if is_minor(request.user) else [num("attr_min"), num("attr_max")]
        gates = clean_gates({
            "exp": [num("exp_min"), num("exp_max")],            # years since a skill's start date
            "skill": [num("skill_min"), num("skill_max")],      # what the work that used a skill was rated
            "rating": [num("rating_min"), num("rating_max")],
            "price": [num("price_min"), num("price_max")],
            "attract": _attr,
            "age": [num("age_min"), num("age_max")],
            "km": [None, num("max_km")],
            # ThuroZ / SeXi: the rating gate with the number chosen once (classz.py).
            "thuro": request.query_params.get("thuro") in ("1", "true"),
            "sexi": request.query_params.get("sexi") in ("1", "true"),
            "thorough": request.query_params.get("thorough") in ("1", "true"),
            # RankZ: a MINIMUM rung, by key ("decent") or by its floor (7.5). Read from the rung a member wears.
            "rank": request.query_params.get("rank_min"),
        })

        me = profile_for(request.user)
        origin = (me.lat, me.lng) if (me.share_location and me.lat is not None) else (None, None)

        results = []
        qs = list(Profile.objects.exclude(user=request.user).exclude(user_id__in=blocked_user_ids(request.user)).select_related("user", "user__membership")[:500])
        # Discovery stays inside the age group. This search is how members find each
        # other (VybeZ is built on it) and it mixed every age: an adult could browse
        # fifteen-year-olds and the reverse. A known minor sees only known minors; an
        # adult sees no known minors. Unknown ages count as adults, as everywhere.
        viewer_minor = profile_is_minor(profile_for(request.user))
        qs = [p for p in qs if profile_is_minor(p) == viewer_minor]
        # Every card wears its badges, so load them for the whole page in one
        # query. Per-card would be five hundred of them behind one search.
        worn = worn_badges_by_user(p.user_id for p in qs)
        # What this viewer is to every member on the page — friend, fan,
        # PartnerZ, in one of their groups — resolved ONCE for the whole set.
        # Asked per card it is four questions five hundred times, on a screen
        # that is otherwise a handful of queries. Same reason the badges above
        # are loaded in one go.
        aud = Audience(request.user, [p.user_id for p in qs])
        # The six per-card reads, fetched once for the whole page. Same shape
        # as `worn` and `aud` directly above, which were already batched — the
        # numbers on the card were not, so a 40-member search cost 322
        # queries and VybeZ fires this search from three text inputs.
        card_ids = [p.user_id for p in qs]
        from . import thoroughz
        from .classz import classes_for
        from .models import Membership, _median, attractiveness_stats, overall_scores
        # The scores carry the count behind each median, so the classes ride the same
        # reads the medians always cost (plus one for the coach's voice).
        _overall, _attract = overall_scores(card_ids), attractiveness_stats(card_ids)
        _hidden = set(Membership.objects.filter(user_id__in=card_ids, attractiveness_public=False)
                      .values_list("user_id", flat=True))
        batched = {
            "attract": {k: v[0] for k, v in _attract.items() if k not in _hidden},
            "overall": {k: _median(v) for k, v in _overall.items()},
            "edges": follow_edges_for(card_ids),
            "classes": classes_for(qs, overall=_overall, attract=_attract),
        }
        # The rung each member WEARS, for the whole page in one query, and only when the search asked for a rank at all.
        _rank = ({uid: float(m["rating"]) for uid, m in thoroughz.marks_for(card_ids).items()}
                 if "rank" in gates else {})
        # Who has a skill rating at all, in one query: everybody else is out of a skill-rating range without a read each.
        from .models import SkillRating
        _skill_rated = (set(SkillRating.objects.filter(subject_id__in=card_ids).values_list("subject_id", flat=True))
                        if "skill" in gates else set())
        class_skipped = 0
        from .healthz import shared_map
        shared_conditions = shared_map(qs, request.user) if (condition_terms or condition_not) else {}
        for p in qs:
            if regions and not (set(regions) & set(p.regions or [])):
                continue
            matched_conditions = []
            if condition_not and any(t in n.lower() for n in shared_conditions.get(p.user_id, []) for t in condition_not):
                continue
            if condition_terms:
                matched_conditions = [n for n in shared_conditions.get(p.user_id, [])
                                      if any(t in n.lower() for t in condition_terms)]
                if not matched_conditions:
                    continue
            if genders and p.gender not in genders:
                continue
            if signs and p.sign not in signs:
                continue
            if religions and p.religion not in religions:
                continue
            if politics_wanted and (p.politics not in politics_wanted or not can_see(p, "politics", request.user, aud)):
                continue
            if languages and not (set(languages) & set((p.languages or {}).keys())):
                continue
            if signs_cn:
                cn = chinese_zodiac_for(p.birthday)
                if not cn or cn["animal"] not in signs_cn:
                    continue
            if sober_only and not (p.sober and can_see(p, "sober", request.user, aud)):
                continue
            if personality_wanted and not personality_matches(p.personality, personality_wanted):
                # Counted apart from an ordinary miss. An empty grid has two
                # completely different causes — nobody matches, or nobody has
                # said — and on a field this new the second is usually the
                # real one. `filter_reason` is what stops a searcher
                # concluding there are no Introverts here.
                if not personality_dict(p.personality).keys() >= personality_wanted.keys():
                    personality_undeclared += 1
                continue
            if gear_wanted and not any(w in n for w in gear_wanted for n in gear_names(p)):
                continue
            if genres_wanted and not genres_wanted & member_genres(p):
                continue
            if persona_keys and not persona_keys & {str(x.get("key") or "") for x in personas_of(p)}:
                continue
            if uses and not metric_matches("substancez", p, uses, use_freq, request.user, aud):
                continue
            if attracted and not metric_matches("preferencez", p, attracted):
                continue
            if substances:
                # What THIS viewer may know — a minor's, or one the member has
                # kept private, reads as undeclared (see visible_substances).
                subs = visible_substances(p, request.user, aud)
                if any(subs.get(k) in ACTIVE_STANCES
                       and not (substance_max and substance_within(subs[k], substance_max))
                       for k in substances):
                    continue
            metrics = member_metrics(p, origin)
            # The shown attractiveness number and the member's own switch are already read for the whole page; hand
            # them to the gate so an attractiveness range costs no read per member (it was two or three each).
            metrics._cache["attract"] = batched["attract"].get(p.user_id)
            metrics._cache["attract_opted_out"] = p.user_id in _hidden
            # The classes are already known for the whole page; hand them to the gate
            # so "ThuroZ only" costs no read per member.
            for _ck in ("thuro", "sexi", "thorough"):
                metrics._cache[_ck] = _ck in batched["classes"].get(p.user_id, ())
            if "skill" in gates:
                metrics.has_skill_ratings = p.user_id in _skill_rated
            if "rank" in gates:
                metrics._cache["rank"] = _rank.get(p.user_id)
            if gates and failing_gate(metrics, gates):
                if any(gates.get(k) and not metrics.get(k) for k in ("thuro", "sexi", "thorough")):
                    class_skipped += 1
                continue
            # The distance GATE lives in the spec above; this is the number
            # shown on the card. Computed once in member_metrics either way.
            dist = metrics.get("km")
            card = _profile_card(p, request, badges=worn.get(p.user_id, []),
                                 audience=aud, batched=batched)
            card["distance_km"] = dist
            card["classes"] = batched["classes"].get(p.user_id, [])
            if matched_conditions:
                # Only what THIS search asked about, never the member's other conditions.
                card["matched_conditions"] = matched_conditions
            if uses:
                # How often, for the substances THIS search asked about and no
                # others — the card of a member found under THC says how often
                # THC, and discloses nothing else they declared. Already inside
                # the adult-only wall above.
                subs = visible_substances(p, request.user, aud)
                card["use_frequency"] = {k: subs[k] for k in uses if subs.get(k) in ACTIVE_STANCES}
            results.append(card)
        # Nearest first when a distance origin exists. Distance WINS over the
        # Sexy badge's boost on purpose: "who is near me" is a real need, and
        # being rated attractive is not a reason to bury someone closer.
        if origin[0] is not None:
            results.sort(key=lambda c: (c.get("distance_km") is None, c.get("distance_km") or 0))
        else:
            # Any badge whose effect is a discovery boost, read off the effect
            # rather than the key "sexy", so the next badge to carry it works
            # without a second edit here. Visible badges only, as before.
            # Read from the page's own worn badges, which are already loaded
            # above. The query it replaces pulled every boosted holder on the
            # platform into every search, and sorting only ever reaches `qs`.
            from .models import BADGES
            boost_keys = {k for k, sp in BADGES.items() if sp.get("effects", {}).get("social_boost")}
            boosted = {p.user.username for p in qs
                       if any(b.key in boost_keys for b in worn.get(p.user_id, []))}
            results.sort(key=lambda c: c.get("username") not in boosted)
        return Response({
            "members": results[:100],
            "origin_shared": origin[0] is not None,
            "personality_note": filter_reason(personality_wanted, personality_undeclared),
            # A class filter with nobody in it has two causes, and the searcher is told
            # which: how many members it left out, and that most are simply not rated yet.
            "class_note": (
                f"{class_skipped} member{'' if class_skipped == 1 else 's'} left out by the class filter. "
                "A class needs at least 3 voices behind a rating, so most are not rated enough yet rather than rated low."
                if class_skipped else ""),
        })
