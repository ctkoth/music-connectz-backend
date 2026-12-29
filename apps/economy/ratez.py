"""RateZ — every rating in the app, each one classified for what it is.

Five different things were all called "a rating", and a number with no label is
a number nobody can act on. A member seeing "8.4" had no way to know whether
that was their work, their mixing, their face or them.

    post           the WORK          given directly on a post
    skill          a SKILL you used  derived from the posts that used it
    contribution   your PART of a deal   given by people not on the deal
    overall        YOU               given directly on a profile
    attractiveness YOU               kept apart on purpose

The one that changed: a post rating used to land on the post and stop. It now
lands on the skills that made the post too, for the person who brought each —
so a mix engineer with forty well-rated posts has a rated skill to show for it,
and the price they charge is backed by something.

Nothing here is rated directly except what the member chose to rate. A skill
rating exists only because somebody rated a piece of work that used it, which
is what keeps it a measure of work rather than an opinion about a person.
"""
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import (
    ItemRating,
    OverallRating,
    POST_RATE_UNLOCK_SEC,
    Post,
    PostPart,
    RATING_KINDS,
    RATING_NOTE,
    RATING_REWARD_DAILY_CAP,
    RATING_REWARD_ENERGY,
    SkillRating,
    _median,
    adult_only_reason,
    attractiveness_median,
    badge_effects,
    can_view_post,
    heard_enough_required,
    item_rating_medians,
    overall_median,
    skill_rating_median,
    Transaction,
)

User = get_user_model()


def skills_of(user):
    """Every skill this member has been rated on, with the median and the count.

    Sorted by how much work is behind it, not by score — a 10 from one rating
    should not outrank a 9 from thirty, and showing the count is what lets a
    reader tell those apart.
    """
    rows = {}
    for r in SkillRating.objects.filter(subject=user).values_list("skill", "score"):
        rows.setdefault(r[0], []).append(r[1])
    out = []
    from . import royaltyfactor as rf
    opted = rf.opted_in(user)
    for skill, scores in rows.items():
        rating, detail = (rf.blended_skill_rating(user, skill) if opted and rf.coach_skill_key(skill)
                          else (skill_rating_median(user, skill), None))
        out.append({
            "skill": skill,
            "rating": rating,
            "count": len(scores),
            "kind": "skill",
            # Said when the AI coach is part of the number, so the rating is never unexplained.
            **({"coach": detail["coach"]} if detail and detail.get("coach") else {}),
        })
    out.sort(key=lambda r: (-r["count"], -(r["rating"] or 0)))
    return out


WORK_PER_SKILL = 5      # how many pieces of work are named beside a skill's rating
RATERS_PER_SKILL = 10   # named raters beside a skill (StatZ)
WORK_SCAN = 600         # newest rating rows read in total — bounds the work one request can do

def _work_behind(user, names, viewer):
    """(rater rows by skill, posts by id, work by skill): the posts that gave each skill its rating.

    Two queries whatever the number of skills. Work is only ever a post `viewer` may open;
    `Post.objects` leaves anonymous posts out, so this never names who wrote one.
    """
    rows = list(SkillRating.objects.filter(Q(item_id__startswith="post:") | Q(item_id__startswith="part:"), subject=user, skill__in=names)
                .order_by("-created_at").values_list("skill", "item_id", "score", "rater__username")[:WORK_SCAN])
    parts = {p.id: p for p in PostPart.objects.filter(pk__in={int(i[5:]) for _, i, _, _ in rows if i[:5] == "part:" and i[5:].isdigit()})
             } if any(i[:5] == "part:" for _, i, _, _ in rows) else {}
    by_pair, raters_of = {}, {}         # (skill, post id, part id or None) -> scores; skill -> [(post id, rater, score)]
    for skill, item_id, score, rater in rows:
        kind, _, ref = item_id.partition(":")
        part = parts.get(int(ref)) if kind == "part" and ref.isdigit() else None
        pid = part.post_id if part else int(ref) if kind == "post" and ref.isdigit() else None
        if pid is not None:
            raters_of.setdefault(skill, []).append((pid, rater, score))
            by_pair.setdefault((skill, pid, part.id if part else None), []).append(score)
    posts = {p.id: p for p in Post.objects.filter(pk__in={pid for _, pid, _ in by_pair})}
    work = {}
    for (skill, pid, part_id), scores in by_pair.items():           # newest first, as read
        p = posts.get(pid)
        if p is None or not can_view_post(p, viewer):      # a deleted or unopenable post is no link
            continue
        work.setdefault(skill, []).append({
            "id": p.id, "url": f"/p/{p.id}",
            "title": f"{p.title} · {parts[part_id].name}" if part_id else p.title,
            "item_key": f"part:{part_id}" if part_id else f"post:{p.id}",
            "rating": _median(scores), "count": len(scores),
        })
    for pieces in work.values():
        pieces.sort(key=lambda w: -w["count"])             # stable: ties stay newest-first
    return raters_of, posts, work


def skill_showcase(user, viewer):
    """What a profile says for each skill: when it started, the work, the rating, the price.

    `declared_skills` for somebody else's eyes, flat, best-evidenced first. A skill that is not on the
    profile, such as a part credited on a collab, follows only when there is work here to show for it.
    """
    out = [{**s, "persona": per["key"]} for per in declared_skills(user, viewer) for s in per["skills"]]
    declared = {s["skill"] for s in out}
    extra = [r for r in skills_of(user) if r["skill"] not in declared]
    if extra:
        _, _, work = _work_behind(user, [r["skill"] for r in extra], viewer)
        out += [{"persona": "", "skill": r["skill"], "rating": r["rating"], "count": r["count"],
                 "work": work[r["skill"]][:WORK_PER_SKILL], "work_total": len(work[r["skill"]]),
                 "takes": [], "sessions": 0, "learned": None, "periods": [], "years": None}
                for r in extra if r["skill"] in work]
    out.sort(key=lambda s: (-s["count"], -(len(s["takes"]) + s["sessions"])))
    return out


DECLARED_NOTE = (
    "Only skills you have added to your profile can be picked here. A skill's rating is the "
    "median of what members scored the posts that used it, and each rating links to that work."
)


_OWN = object()     # "the member themself", told apart from None, which is a logged-out stranger


def declared_skills(user, viewer=_OWN):
    """The skills this member has LEARNED (declared on their profile), each with its rating
    and the work that earned it. What the "Skills used on this" picker offers.

    The picker used to offer the whole catalogue, so a member could tick a skill they had never
    said they had, and the skill rating then landed on a claim nobody had made. Now the list IS
    the profile: a skill not on it is not here, and the way to get it here is PersonaZ.

    The rating is the same number everywhere (`skills_of`, which is `skill_rating_median` and the
    opt-in coach blend), never a second formula. `None`, never 0, when nothing has rated it yet —
    an empty rating invites a real one and a fake one ends the question.

    Work is read from the rating rows (`SkillRating.item_id`), so a link is only ever to a post
    that actually produced a rating, and only one `viewer` may open. WHO rated is only ever told to
    the member themself.
    """
    from .models import profile_for
    from .personaz import personas_of, rate_unit_of

    from .postz import declared_skill_names
    from .skillcredit import practice_behind
    from .social import _periods_of, _skill_years, skill_activity

    own = viewer is _OWN or (viewer is not None and viewer.pk == user.pk)
    viewer = user if own else viewer
    personas = personas_of(profile_for(user))
    seen = declared_skill_names(user)           # the one rule, shared with the write paths
    names = sorted(seen)

    rated = {r["skill"]: r for r in skills_of(user) if r["skill"] in seen}

    raters_of, posts, work = _work_behind(user, names, viewer)
    takes, sessions = practice_behind(user, seen, viewer)

    # WHO rated is StatZ's (or the sample's); the numbers and counts stay everybody's. A rater is
    # named only beside a post the owner may open, so this never names someone on a hidden post.
    from .statz_trial import has_statz
    show_raters = own and has_statz(user)
    out, claimed = [], set()
    for persona in personas:
        skills = []
        for s in persona.get("skills") or []:
            name = str((s or {}).get("name") or "").strip()[:60] if isinstance(s, dict) else ""
            if not name or name in claimed:
                continue
            claimed.add(name)
            r = rated.get(name)
            years = _skill_years(s)
            active, last_played = skill_activity(s)
            raw = {pr.get("start"): pr for pr in (s.get("periods") or []) if isinstance(pr, dict)}
            stints = [{"start": a, **({"end": b} if b else {}),
                       **({"precision": "year"} if raw.get(a, {}).get("precision") == "year" else {}),
                       **({"end_precision": "year"} if b and raw.get(a, {}).get("end_precision") == "year" else {})}
                      for a, b in _periods_of(s)]
            earliest = min(stints, key=lambda x: x["start"], default=None)
            pieces = work.get(name, [])
            skills.append({
                "skill": name,
                "rating": r["rating"] if r else None,
                "count": r["count"] if r else 0,
                **({"coach": r["coach"]} if r and r.get("coach") else {}),
                # The member's own price. Set by them, never worked out from the rating beside it.
                **({"rate_cents": s["rate_cents"], "rate_unit": rate_unit_of(s)} if s.get("rate_cents") else {}),
                # Coach takes and BodieZ workouts the member credited to this skill.
                "takes": takes.get(name, []),
                "sessions": sessions.get(name, 0),
                # Experience is time SERVED on the skill, summed from the stints the member declared
                # (never elapsed time, never inferred). None, not 0, when it was never dated.
                #   `learned` is the date they say they learned it (the earliest stint), `periods` the
                #   stints themselves, so the screen can say how long that is from today in the
                #   same words PersonaZ uses.
                "learned": earliest["start"] if earliest else None,
                # "year" when the member only knew the year they learned it: the screen then says the
                # year and "about", and never claims a month or a day nobody gave.
                "learned_precision": ("year" if earliest and earliest.get("precision") == "year"
                                      else ("day" if earliest else None)),
                "periods": stints,
                "years": years,
                "active": active if years is not None else None,
                "last_played": last_played,
                # "year" when the stop was only known to the year, so the screen shows the year alone.
                "last_played_precision": next(("year" if x.get("end_precision") == "year" else "day"
                                               for x in stints if last_played and x.get("end") == last_played), None),
                # True when ANY date on the skill is a year only, so the length is worded "about".
                "approximate": any(x.get("precision") == "year" or x.get("end_precision") == "year" for x in stints),
                "work": pieces[:WORK_PER_SKILL],
                "work_total": len(pieces),
                **({"raters_locked": not show_raters} if own else {}),
                **({"raters": [{"username": u, "score": sc, "post_id": pid, "title": posts[pid].title}
                               for pid, u, sc in raters_of.get(name, [])
                               if pid in posts and can_view_post(posts[pid], user)][:RATERS_PER_SKILL]}
                   if show_raters else {}),
            })
        if skills:
            out.append({"key": persona.get("key") or persona.get("name") or "",
                        "name": persona.get("name") or persona.get("key") or "",
                        "skills": skills})
    return out


class DeclaredSkillsView(APIView):
    """GET /api/economy/ratez/skills/ — the caller's own learned skills, for the picker.

    Own only: there is no username parameter, because this is a list to pick FROM and nobody
    posts as somebody else. `open_in` is the control that adds a skill when the list is empty
    or short, so the screen offers the jump rather than a dead end.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        personas = declared_skills(request.user)
        skills = [s for p in personas for s in p["skills"]]
        return Response({
            "personas": personas,
            "total": len(skills),
            "rated": sum(1 for s in skills if s["rating"] is not None),
            "note": DECLARED_NOTE,
            "open_in": {"tab": "personaz", "target": "", "label": "Add skills in PersonaZ"},
        })


def posts_of(user, viewer, limit=50):
    """The member's posts the VIEWER may see, and what each scored.

    It listed every post the member had ever made, private ones included, to
    anybody who asked by username — title, score and all. The feed's own
    visibility rule decides now, the same check /p/<id> runs.

    Medians and counts are fetched once for the whole list, not once per post:
    fifty posts used to be a hundred queries.
    """
    posts = [p for p in Post.objects.filter(author=user).order_by("-created_at")[:limit]
             if can_view_post(p, viewer)]
    keys = [f"post:{p.id}" for p in posts]
    medians = item_rating_medians(keys)
    counts = dict(ItemRating.objects.filter(item_id__in=keys)
                  .values_list("item_id").annotate(n=Count("id")))
    return [{
        "id": p.id, "title": p.title, "kind": "post",
        "item_key": f"post:{p.id}",
        "rating": medians.get(f"post:{p.id}"),
        "count": counts.get(f"post:{p.id}", 0),
        "skills_used": p.skills_used or [],
        "co_owned": bool(p.contributors),
        "url": f"/p/{p.id}",
    } for p in posts]


def contribution_of(user):
    """What the room thought this member did on their deals.

    Contribution ratings are ItemRatings keyed `collab:<deal>:<username>`,
    given by people NOT on the deal — the number that re-cuts a split when a
    deal pays on rating. RATING_KINDS has always declared this kind and the
    dashboard never served it.
    """
    suffix = f":{user.username}"
    rows = (ItemRating.objects.filter(item_id__startswith="collab:", item_id__endswith=suffix)
            .values_list("item_id", "score"))
    by_deal = {}
    for item_id, score in rows:
        parts = item_id.split(":")
        if len(parts) == 3 and parts[2] == user.username:
            by_deal.setdefault(parts[1], []).append(score)
    all_scores = [x for v in by_deal.values() for x in v]
    return {
        "kind": "contribution", "of": "your part of a deal",
        "median": _median(all_scores) if all_scores else None,
        "count": len(all_scores), "deals": len(by_deal),
    }


class RatezView(APIView):
    """GET /api/economy/ratez/ — every rating about a member, by kind.

    `?username=` reads someone else's; without it, your own.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        username = (request.query_params.get("username") or "").strip()
        user = (User.objects.filter(username__iexact=username).first()
                if username else request.user)
        if not user:
            return Response({"detail": "member not found"}, status=status.HTTP_404_NOT_FOUND)

        skills = skills_of(user)
        posts = posts_of(user, request.user)
        rated_posts = [p for p in posts if p["rating"] is not None]

        return Response({
            "username": user.username,
            "mine": user.id == request.user.id,
            # The taxonomy itself, served rather than hardcoded on the client,
            # so a label can't drift from what the number actually measures.
            "kinds": RATING_KINDS,
            "post": {
                "kind": "post", "of": "the work",
                "posts": posts,
                # The average of what their work scored — NOT an average of
                # averages across skills, which would double-count a post that
                # used four of them.
                "median": (round(sum(p["rating"] for p in rated_posts) / len(rated_posts), 1)
                           if rated_posts else None),
                "rated": len(rated_posts), "total": len(posts),
            },
            "skill": {
                "kind": "skill", "of": "a skill you used",
                "skills": skills,
                "note": "Nobody rates a skill directly. Rating a post rates "
                        "every skill that went into it, for whoever brought it.",
            },
            "overall": {
                "kind": "overall", "of": "you",
                "median": overall_median(user),
                "count": OverallRating.objects.filter(target=user).count(),
            },
            "contribution": contribution_of(user),
            # Rating people on looks is adults-only in BOTH directions (Play
            # Families) — AttractivenessRateView and FaceZ already hold that
            # line, and this read did not: anybody could read anybody's,
            # a minor's included, by username. Locked with the reason now.
            "attractiveness": (
                {"kind": "attractiveness", "of": "you", "median": None,
                 "locked": adult_only_reason(request.user) or adult_only_reason(user)}
                if (adult_only_reason(request.user) or adult_only_reason(user)) else
                {"kind": "attractiveness", "of": "you",
                 "median": attractiveness_median(user),
                 "note": "Kept apart from the rest on purpose — it is not a "
                         "judgement of anybody's work."}),
        })


def rating_reward(user):
    """The gain a rating pays this member right now, for showing BEFORE they rate."""
    left, cap = rating_reward_left(user)
    return {"resource": "energy", "amount": RATING_REWARD_ENERGY if left else 0,
            "left_today": left, "cap": cap,
            "public_bonus_pct": 25, "per_collaborator_pct": 10}


def rating_reward_left(user):
    """How many more ratings today still pay, so the gain is stated honestly.

    Same count reward_for_rating makes: a +1 ⚡ that the cap has already
    used up is not a gain, and showing it beside the button would be a promise
    the server then breaks.
    """
    day_ago = timezone.now() - timedelta(hours=24)
    paid = Transaction.objects.filter(
        user=user, resource=Transaction.RES_ENERGY,
        note__startswith=RATING_NOTE, created_at__gte=day_ago,
    ).count()
    cap = RATING_REWARD_DAILY_CAP + badge_effects(user).get("rating_cap_bonus", 0)
    return max(0, cap - paid), cap


class RateQueueView(APIView):
    """GET /api/economy/ratez/queue/ — work by other members you haven't rated.

    The other half of RateZ: the dashboard shows what you've been given, this
    is where you give. Only posts the rate endpoint would ACCEPT — not yours,
    past the unlock window, visible to you — so nothing here is a button that
    answers 403.

    `needs_listen` is the substance rule carried through: a track you have not
    heard is not one you can score, so those rows open the post's own player
    rather than offering a number beside the title.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        cutoff = timezone.now() - timedelta(seconds=POST_RATE_UNLOCK_SEC)
        rated = ItemRating.objects.filter(user=me, item_id__startswith="post:").values_list("item_id", flat=True)
        rated_ids = {int(k.split(":", 1)[1]) for k in rated if k.split(":", 1)[1].isdigit()}
        qs = (Post.objects.exclude(author=me).exclude(visibility="private")
              .filter(created_at__lte=cutoff).exclude(pk__in=rated_ids)
              .select_related("author").order_by("-created_at")[:60])
        posts = [p for p in qs if can_view_post(p, me)][:20]
        keys = [f"post:{p.id}" for p in posts]
        medians = item_rating_medians(keys)
        counts = dict(ItemRating.objects.filter(item_id__in=keys)
                      .values_list("item_id").annotate(n=Count("id")))
        left, cap = rating_reward_left(me)
        # How much of each one this member has already heard — one query, so
        # the queue can say "8s to go" and unlock rating in place.
        from .models import LISTEN_REQUIRED_SEC, ListenProgress
        heard = {lp.item_id: lp for lp in ListenProgress.objects.filter(user=me, item_id__in=keys)}

        def play(p):
            """The recording to play in the queue card itself, so rating never
            means leaving the queue to find the post."""
            if p.media_type in ("audio", "video") and p.media_url:
                return p.media_type, p.media_url
            for it in (p.items or []):
                kind = (it.get("type") or "").lower()
                if kind in ("audio", "video") and it.get("url"):
                    return kind, it["url"]
            return "", ""

        def listened(p):
            lp = heard.get(f"post:{p.id}")
            return (lp.seconds if lp else 0), bool(lp and lp.finished)

        rows = []
        for p in posts:
            gated = heard_enough_required(p)
            secs, done = listened(p)
            kind, url = play(p)
            rows.append({
                "id": p.id, "item_key": f"post:{p.id}", "title": p.title,
                "author": p.author.username, "media_type": p.media_type or "",
                # Gated AND not yet heard enough — the rate endpoint's own rule.
                "needs_listen": gated and not (done or secs >= LISTEN_REQUIRED_SEC),
                "listen_gated": gated,
                "listened_sec": min(secs, LISTEN_REQUIRED_SEC),
                "listen_required_sec": LISTEN_REQUIRED_SEC,
                "play_kind": kind, "play_url": url,
                "genre": p.genre or "",
                "rating": medians.get(f"post:{p.id}"),
                "count": counts.get(f"post:{p.id}", 0),
                "skills_used": p.skills_used or [],
                "url": f"/p/{p.id}",
            })
        return Response({
            "reward": {"resource": "energy", "amount": RATING_REWARD_ENERGY if left else 0,
                       "left_today": left, "cap": cap},
            "posts": rows,
        })


class RatingKindsView(APIView):
    """GET /api/economy/ratez/kinds/ — what each rating in this app measures."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"kinds": RATING_KINDS})
