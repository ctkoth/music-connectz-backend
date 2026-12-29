"""Parts of a track: rated one by one, paid one by one (Corey, Dec 2026).

A track is rarely one person's work from top to bottom. The author splits it into PARTS (Verse 1, Chorus, Bridge...), says who
made each one, and listeners rate each part as well as the whole. The royalty then follows the parts:

  * the pot is split across the parts by their length (equally when any part has no times);
  * each part's slice moves by THAT part's own median from people OUTSIDE the credits, by Corey's formula
    (`royaltyfactor.curve`, (median - 5) x 10%), once `MIN_RATERS` of them have rated it. A part nobody outside has judged
    yet uses the track's overall rating instead, so a half-rated track is never half-paid;
  * the part's slice is split equally between the people credited on it;
  * the Brolic badge bonus is added per part, gated on that part (or on the track while the part has no rating of its own).

Why a part's own rating REPLACES the overall one for that part, rather than stacking: both measure the same listening, and
paying a rating twice is the mistake `skill_haircut` already refuses to make on a rated collab split. For the same reason a
track with parts skips the per-skill haircut: each person's rating IS the rating of the part they made.

Only people outside the credits may rate a part (anyone credited on ANY part of the track is outside nobody), and the rating
asks for the same listen the track does.

The structure is locked once any part has been rated, so the author cannot re-credit or re-cut parts after the room has judged
them. Nothing here writes a rating; it reads them.
"""
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import royaltyfactor as rf
from .models import ItemRating, Post, PostPart
from .ratez import rating_reward

MAX_PARTS = 12
NAME_MAX = 60
MAX_SECONDS = 60 * 60 * 3
SKILLS_PER_PART = 5
PART_MIN_RATERS = 3        # a part needs 3 raters (Corey), where the whole track still needs royaltyfactor.MIN_RATERS (5)

NOTE = ("Each part is rated by people outside the credits, and each part's share of the royalty moves by its own rating: "
        f"(median - {rf.PIVOT}) x {int(rf.STEP * 100)}%, once {PART_MIN_RATERS} raters have rated it. The AI coach counts as "
        f"{rf.COACH_VOTES} raters when a credited member who has let it count had it score this track, so the coach alone "
        "is enough. Once a part has its own rating that is the one that pays, even when the whole track is rated higher. A "
        "part with too few raters follows the whole track's rating. The people credited on a part split its share equally.")


def item_of(part):
    return f"part:{part.id}"


def credited_names(post):
    names = {post.author.username}
    for c in (post.contributors or []):
        if isinstance(c, dict) and c.get("username"):
            names.add(c["username"])
    return names


def parts_of(post):
    return list(PostPart.objects.filter(post=post).order_by("position"))


def skill_choices(post, names):
    """{username: [their declared skills]}, the ones the post already names first. Somebody who hides their personas offers none
    unless it is the author's own part."""
    from .gates import _members_can_see
    from .models import profile_for
    from .postz import declared_skill_names
    out = {}
    for u in get_user_model().objects.filter(username__in=names):
        ok = declared_skill_names(u) if u.id == post.author_id or _members_can_see(profile_for(u), "personas") else ()
        used = [s for s in (post.skills_used or []) if s in ok]
        out[u.username] = used + sorted(s for s in ok if s not in used)
    return out


def clean_parts(post, raw):
    """(rows, error). Rows are {name, start_s, end_s, credits, skills}; credits only from the track's own credited people, and
    skills only ones that person has on their profile."""
    if not isinstance(raw, list) or not raw:
        return None, "Send at least one part."
    if len(raw) > MAX_PARTS:
        return None, f"A track can have up to {MAX_PARTS} parts."
    allowed = credited_names(post)
    choices = skill_choices(post, allowed)
    rows = []
    for r in raw:
        if not isinstance(r, dict):
            return None, "Each part needs a name."
        name = " ".join(str(r.get("name") or "").split())[:NAME_MAX]
        if not name:
            return None, "Each part needs a name."

        def secs(v):
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return f if 0 <= f <= MAX_SECONDS else None
        start, end = secs(r.get("start_s")), secs(r.get("end_s"))
        if start is not None and end is not None and end <= start:
            return None, f"'{name}' ends before it starts."
        credits = []
        for u in (r.get("credits") or []):
            u = str(u or "").strip()
            if u and u in allowed and u not in credits:
                credits.append(u)
            elif u and u not in allowed:
                return None, f"@{u} isn't credited on this track, so they can't be credited on a part."
        credits = credits or [post.author.username]
        given = r.get("skills") if isinstance(r.get("skills"), dict) else {}
        skills = {}
        for u in credits:
            picked = list(dict.fromkeys(str(s).strip()[:60] for s in (given.get(u) if isinstance(given.get(u), list) else []) if str(s).strip()))
            missing = [s for s in picked if s not in choices.get(u, ())]
            if missing:
                return None, f"{missing[0]} isn't one of @{u}'s skills, so it can't be credited on '{name}'. They add it in PersonaZ."
            if picked:
                skills[u] = picked[:SKILLS_PER_PART]
        rows.append({"name": name, "start_s": start, "end_s": end, "credits": credits, "skills": skills})
    return rows, None


def weights(parts):
    """{part id: share of the pot}, by length when every part has times, else equal. Sums to 1."""
    spans = []
    for p in parts:
        ok = p.start_s is not None and p.end_s is not None and p.end_s > p.start_s
        spans.append((p.end_s - p.start_s) if ok else None)
    if parts and all(spans):
        total = sum(spans)
        return {p.id: s / total for p, s in zip(parts, spans)}
    return {p.id: 1 / len(parts) for p in parts}


def coach_reading(post, part):
    """The AI coach's reading of this track for a part, or None.

    Only from a credited member who let the coach count (`Profile.coach_counts_for_skillz`, the same consent skill ratings use,
    because it can lower a rating as well as raise one), and only from the coach's read of THIS track (`TakeScore.ref`), the
    member's latest. The coach scores each part beside the whole (`coachsections`), so it is that member's own score on this
    part; a take from before it did falls back to the whole take, and `whole_take` says so. It counts as
    `COACH_VOTES` raters, so a credited member's coach reading alone can satisfy `PART_MIN_RATERS`."""
    from .coachsections import score_for
    from .models import TakeScore
    names = part.credits or [post.author.username]
    scores, whole = [], False
    for u in get_user_model().objects.filter(username__in=names):
        if not rf.opted_in(u):
            continue
        takes = list(TakeScore.objects.filter(user=u, ref=f"post:{post.id}", overall__isnull=False).order_by("-created_at")[:10])
        own = next((v for t in takes if (v := score_for(t, part, u.username)) is not None), None)
        if own is None and takes:
            own, whole = takes[0].overall, True
        if own is not None:
            scores.append(own)
    if not scores:
        return None
    return {"median": round(rf._median(scores), 1), "takes": len(scores), "votes": rf.COACH_VOTES, "whole_take": whole}


def summaries(posts):
    """{post id: [part]} for a page of posts: who made each part, what they used, its own rating. Two queries, or one when no
    post has parts."""
    by_post, names = {}, {p.id: credited_names(p) for p in posts}
    parts = list(PostPart.objects.filter(post_id__in=list(names)).order_by("post_id", "position"))
    scores = {}
    if parts:
        for item, score, who in (ItemRating.objects.filter(item_id__in=[item_of(p) for p in parts])
                                 .values_list("item_id", "score", "user__username")):
            scores.setdefault(item, []).append((score, who))
    anonymous = {p.id for p in posts if p.anonymous}
    for p in parts:
        hide = p.post_id in anonymous
        got = [s for s, who in scores.get(item_of(p), []) if who not in names[p.post_id]]
        by_post.setdefault(p.post_id, []).append({
            "id": p.id, "name": p.name, "start_s": p.start_s, "end_s": p.end_s, "credits": [] if hide else p.credits or [],
            "skills": {} if hide else p.skills or {}, "median": rf._median(got), "raters": len(got)})
    return by_post


def part_rating(post, part, credited=None):
    """{median, raters (people), coach, counted} for one part. People credited anywhere on the track never count as
    outside; the coach, when it counts, adds `COACH_VOTES` copies of its score to the list the median is taken over."""
    credited = credited if credited is not None else credited_names(post)
    rows = ItemRating.objects.filter(item_id=item_of(part)).select_related("user")
    scores = [r.score for r in rows if r.user.username not in credited]
    people = len(scores)
    coach = coach_reading(post, part)
    if coach:
        scores = scores + [coach["median"]] * coach["votes"]
    return {"median": rf._median(scores), "raters": people, "coach": coach, "counted": len(scores)}


def part_pots(post, base_cents, pf, parts=None):
    """One dict per part: its slice of `base_cents` AFTER its factor. `pf` is the track's own `post_factor`, used for a
    part nobody outside has rated yet."""
    parts = parts if parts is not None else parts_of(post)
    credited = credited_names(post)
    w = weights(parts)
    out = []
    for p in parts:
        r = part_rating(post, p, credited)
        # A part with its own rating is paid by IT, higher or lower than the track's: a track rated 10 does not lift a part
        # rated 3, and a part rated 9 is not held down by a track rated 6. Too few raters and it follows the track.
        own = r["counted"] >= PART_MIN_RATERS
        factor = rf.curve(r["median"]) if own else pf["factor"]
        applied = own or bool(pf["applied"])
        raw = base_cents * w[p.id]
        pot = round(raw * factor) if raw > 0 else 0
        out.append({"part": p, "weight": w[p.id], "median": r["median"], "raters": r["raters"], "coach": r["coach"],
                    "counted": r["counted"], "own_rating": own,
                    "factor": factor, "applied": applied, "pot": max(1, pot) if raw > 0 else 0})
    return out


def part_shares(pots, ratio=1.0):
    """[(user, cents, applied, factor)] -- one entry per person per part, each part's slice split equally between the
    people credited on it. `ratio` scales every slice (the original author's cut comes off first)."""
    User = get_user_model()
    names = {u for p in pots for u in (p["part"].credits or [])}
    users = {u.username: u for u in User.objects.filter(username__in=names)}
    out = []
    for p in pots:
        cents = int(round(p["pot"] * ratio))
        who = [users[u] for u in (p["part"].credits or []) if u in users] or [p["part"].post.author]
        base, rem = divmod(cents, len(who))
        for i, u in enumerate(who):
            out.append((u, base + (1 if i < rem else 0), p["applied"], p["factor"]))
    return out


def part_dict(post, p, pot, viewer=None):
    median = pot["median"]
    d = {"id": p.id, "item": item_of(p), "position": p.position, "name": p.name,
         "start_s": p.start_s, "end_s": p.end_s, "credits": p.credits or [], "skills": p.skills or {},
         "share_pct": round(pot["weight"] * 100, 1),
         "median": median, "raters": pot["raters"], "needed": PART_MIN_RATERS, "counted": pot["counted"],
         "coach": pot["coach"],
         "pays_pct": round(pot["factor"] * 100) if pot["applied"] else 100,
         "why": (f"{pot['raters']} outside ratings"
                 + (f" and the AI coach ({pot['coach']['median']:g}/10, counts as {pot['coach']['votes']})" if pot["coach"] else "")
                 + f", median {median:g}/10." if pot["own_rating"] else
                 f"{pot['counted']} of {PART_MIN_RATERS} raters so far - it follows the whole track's rating until then.")}
    if viewer is not None:
        mine = ItemRating.objects.filter(user=viewer, item_id=item_of(p)).values_list("score", flat=True).first()
        d["my_score"] = mine
    return d


class PostPartsView(APIView):
    """GET /api/economy/postz/<id>/parts/  -> the parts with their ratings and what each pays, before anyone rates.
    PUT  /api/economy/postz/<id>/parts/ {parts: [{name, start_s, end_s, credits}]} -> the author sets them
    (locked once any part has been rated). Free."""
    permission_classes = [IsAuthenticated]

    def _post(self, request, pk):
        from .models import can_view_post
        post = Post.objects.select_related("author").filter(pk=pk).first()
        if post is None or not can_view_post(post, request.user):
            return None
        return post

    def _payload(self, post, request):
        parts = parts_of(post)
        pf = rf.post_factor(post)
        pots = part_pots(post, 100, pf, parts)
        mine = post.author_id == request.user.id
        credited = credited_names(post)
        return {"post": post.id, "parts": [part_dict(post, pot["part"], pot, request.user) for pot in pots],
                "overall": {"median": pf["median"], "raters": pf["raters"]},
                "can_edit": mine, "locked": self._locked(parts),
                "may_rate": request.user.username not in credited,
                "credit_choices": sorted(credited) if mine else [],
                "skill_choices": skill_choices(post, credited) if mine else {},
                "note": NOTE, "max_parts": MAX_PARTS, "rating_reward": rating_reward(request.user)}

    @staticmethod
    def _locked(parts):
        return bool(parts) and ItemRating.objects.filter(item_id__in=[item_of(p) for p in parts]).exists()

    def get(self, request, pk):
        post = self._post(request, pk)
        if post is None:
            return Response({"detail": "No such post."}, status=status.HTTP_404_NOT_FOUND)
        return Response(self._payload(post, request))

    def put(self, request, pk):
        post = self._post(request, pk)
        if post is None:
            return Response({"detail": "No such post."}, status=status.HTTP_404_NOT_FOUND)
        if post.author_id != request.user.id:
            return Response({"detail": "Only the author sets a track's parts."}, status=status.HTTP_403_FORBIDDEN)
        existing = parts_of(post)
        if self._locked(existing):
            return Response({"detail": "Somebody has already rated a part, so the parts and who is credited can't change now."},
                            status=status.HTTP_409_CONFLICT)
        rows, err = clean_parts(post, (request.data or {}).get("parts"))
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        from django.db import transaction
        with transaction.atomic():
            PostPart.objects.filter(post=post).delete()
            for i, r in enumerate(rows):
                PostPart.objects.create(post=post, position=i, **r)
        return Response(self._payload(post, request))

    def delete(self, request, pk):
        post = self._post(request, pk)
        if post is None or post.author_id != request.user.id:
            return Response({"detail": "No such post."}, status=status.HTTP_404_NOT_FOUND)
        if self._locked(parts_of(post)):
            return Response({"detail": "Somebody has already rated a part, so the parts can't be removed now."},
                            status=status.HTTP_409_CONFLICT)
        PostPart.objects.filter(post=post).delete()
        return Response(self._payload(post, request))
