"""Skill contracts on a CollabZ deal: who is paid what percent of the song, per skill (Corey, Dec 2026).

The deal's starter writes the contract — one row per skill, who brought it and the percent of the song's royalty it
earns — and everyone on the deal SIGNS it by accepting the deal (the acceptance that already exists). Then the song's
earnings follow the contract, moved by how listeners rated each skill:

  * the percents add to exactly 100 before anybody can sign, and any change takes every signature but the starter's
    away again, so nobody is ever paid under terms they did not agree to;
  * a skill earns only when the person who brought it is credited on the post — named on the contract and never in the
    song earns nothing;
  * each row's percent is multiplied by Corey's formula, (median - 5) x 10% (`royaltyfactor.curve`): first the rating of
    THAT skill on THIS song from people outside the credits (item `skill:<post id>:<skill>`, once `MIN_RATERS` have
    rated), else the member's own rating in that skill (the same gate `skill_haircut` uses), else the agreed percent;
  * the adjusted figures are scaled back to 100%, so the song's whole earnings stay with the people who made it — a
    bonus is paid out of the lower-rated rows, never out of nothing;
  * no row falls under HALF its agreed percent, whatever the ratings say;
  * nobody inside the credits counts as a rater, so a partner cannot rate another down to take their money.

A contract that is not signed by everyone changes nothing: the post is paid the way it was before contracts existed.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import royaltyfactor as rf

FLOOR = 0.5            # a row never falls under this share of its agreed percent
MAX_ROWS = 20
SKILL_MAX = 60

NOTE = ("Each skill earns its agreed percent of the song's royalties, moved by how listeners outside the credits rate "
        f"that skill on this song: (median - {rf.PIVOT}) x {int(rf.STEP * 100)}% once {rf.MIN_RATERS} have rated it, "
        "else the member's own rating in that skill. The shares are scaled back to 100%, so a higher rating takes a "
        f"bigger slice of the same total, and no skill ever gets under {int(FLOOR * 100)}% of what was agreed. A skill "
        "earns only once the person who brought it is credited on the song. Changing the split asks everyone to sign again.")


def _names(deal):
    return [p.get("username") for p in (deal.participants or []) if isinstance(p, dict) and p.get("username")]


def clean_split(rows, deal):
    """(rows, error). Rows are [{skill, username, pct}] with whole percents adding to exactly 100."""
    if not isinstance(rows, list) or not rows:
        return None, "Add at least one skill."
    if len(rows) > MAX_ROWS:
        return None, f"At most {MAX_ROWS} skills."
    names = set(_names(deal)) | {deal.initiator.username}
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            return None, "Each skill needs a name, a person and a percent."
        skill = str(r.get("skill") or "").strip()[:SKILL_MAX]
        who = str(r.get("username") or "").strip().lstrip("@")
        try:
            pct = int(r.get("pct"))
        except (TypeError, ValueError):
            return None, f"{skill or 'A skill'} needs a whole-number percent."
        if not skill:
            return None, "Every row needs a skill."
        if who not in names:
            return None, f"@{who} isn't on this deal."
        if not 1 <= pct <= 100:
            return None, f"{skill}: the percent has to be between 1 and 100."
        if (skill.lower(), who) in seen:
            return None, f"{skill} for @{who} is listed twice."
        seen.add((skill.lower(), who))
        out.append({"skill": skill, "username": who, "pct": pct})
    total = sum(r["pct"] for r in out)
    if total != 100:
        return None, f"The percents add to {total}%. They have to add to exactly 100%."
    return out, None


def split_of(deal):
    rows = getattr(deal, "skill_split", None) or []
    return [r for r in rows if isinstance(r, dict) and r.get("skill") and r.get("username")]


def signed(deal):
    """True when there is a contract and everyone on the deal has accepted it."""
    from .collab import _accepted
    if not split_of(deal):
        return False
    return all(_accepted(deal, p) for p in (deal.participants or []) if isinstance(p, dict) and p.get("username"))


def item_for(post_id, skill):
    return f"skill:{post_id}:{skill}"


def _credited(post):
    names = {c.get("username") for c in (post.contributors or []) if isinstance(c, dict)}
    names.add(post.author.username)
    return names


def _song_rating(post, skill, insiders):
    """Median of outside ratings of this skill on this song, and how many; None below MIN_RATERS."""
    from .models import ItemRating
    scores = sorted(ItemRating.objects.filter(item_id=item_for(post.pk, skill))
                    .exclude(user__username__in=list(insiders)).values_list("score", flat=True))
    if len(scores) < rf.MIN_RATERS:
        return None, len(scores)
    return rf._median(scores), len(scores)


def _member_rating(user, skill):
    from .models import SkillRating
    n = SkillRating.objects.filter(subject=user, skill=skill).count()
    if n < rf.MIN_RATERS and not (rf.coach_skill_key(skill) and rf.opted_in(user)):
        return None
    rating, _ = rf.blended_skill_rating(user, skill)
    return rating


def plan(post, deal=None):
    """Each row with its rating, where the rating came from, the factor and the final percent. [] with no contract."""
    deal = deal or post.source_deal
    rows = split_of(deal) if deal else []
    if not rows:
        return []
    credited = _credited(post)
    insiders = credited | set(_names(deal)) | {deal.initiator.username}
    users = {u.username: u for u in get_user_model().objects.filter(username__in=[r["username"] for r in rows])}
    out = []
    for r in rows:
        row = {**r, "earns": r["username"] in credited, "rating": None, "raters": 0, "from": "agreed", "factor": 1.0}
        if row["earns"]:
            med, n = _song_rating(post, r["skill"], insiders)
            row["raters"] = n
            if med is not None:
                row.update(rating=med, **{"from": "song"})
            elif users.get(r["username"]) is not None:
                m = _member_rating(users[r["username"]], r["skill"])
                if m is not None:
                    row.update(rating=m, **{"from": "member"})
            if row["rating"] is not None:
                row["factor"] = rf.curve(row["rating"])
        out.append(row)
    return _final(out)


def _final(rows):
    """Adjust, scale back to 100, and hold every earning row at or above FLOOR of its agreed percent."""
    live = [r for r in rows if r["earns"]]
    for r in rows:
        r["final_pct"] = 0.0
    if not live:
        return rows
    agreed = sum(r["pct"] for r in live)
    base = {id(r): r["pct"] * 100.0 / agreed for r in live}     # agreed shares among those who delivered
    fixed, free = {}, list(live)
    while free:
        left = 100.0 - sum(fixed.values())
        adj = {id(r): base[id(r)] * r["factor"] for r in free}
        total = sum(adj.values()) or 1.0
        share = {k: v * left / total for k, v in adj.items()}
        low = [r for r in free if share[id(r)] < base[id(r)] * FLOOR - 1e-9]
        if not low:
            fixed.update(share)
            break
        for r in low:
            fixed[id(r)] = base[id(r)] * FLOOR
            free.remove(r)
    for r in live:
        r["final_pct"] = round(fixed.get(id(r), 0.0), 2)
    return rows


def active(post):
    deal = getattr(post, "source_deal", None)
    return deal is not None and signed(deal)


def shares(post, cents):
    """[(user, cents)] for a post whose deal has a signed contract; sums to exactly `cents`."""
    rows = [r for r in plan(post) if r["final_pct"] > 0]
    if not rows or cents <= 0:
        return []
    per = {}
    for r in rows:
        per[r["username"]] = per.get(r["username"], 0.0) + r["final_pct"]
    users = {u.username: u for u in get_user_model().objects.filter(username__in=list(per))}
    raw = {n: cents * p / 100.0 for n, p in per.items() if n in users}
    out = {n: int(v) for n, v in raw.items()}
    for n in sorted(raw, key=lambda n: raw[n] - out[n], reverse=True)[:cents - sum(out.values())]:
        out[n] += 1
    return [(users[n], c) for n, c in out.items() if c > 0]


def _skill_owner(ref):
    """Resolver for `skill:<post id>:<skill>` social items: the member the signed contract credits for it."""
    from .models import Post
    pid, _, skill = str(ref).partition(":")
    try:
        post = Post.objects.select_related("source_deal").filter(pk=int(pid)).first()
    except ValueError:
        return False, None
    if post is None or post.source_deal is None:
        return False, None
    for r in split_of(post.source_deal):
        if r["skill"] == skill:
            return True, get_user_model().objects.filter(username=r["username"]).first()
    return False, None


def view_of(deal, user):
    from .models import Post
    post = Post.objects.filter(source_deal=deal).order_by("-id").first()
    rows = plan(post, deal) if post else [{**r, "earns": None, "final_pct": None} for r in split_of(deal)]
    if post:
        for r in rows:
            r["item"] = item_for(post.pk, r["skill"])
    return {"rows": rows, "signed": signed(deal), "note": NOTE, "floor": FLOOR, "post_id": post.pk if post else None,
            "can_edit": user.id == deal.initiator_id and deal.status not in ("released", "refunded", "cancelled")}


class CollabSplitView(APIView):
    """GET /collab/<id>/split/ → the contract and what each row earns now; PUT {rows} (the starter) → set it."""
    permission_classes = [IsAuthenticated]

    def _deal(self, request, pk):
        from .models import CollabDeal
        deal = CollabDeal.objects.select_related("initiator").filter(pk=pk).first()
        if deal is None or request.user.username not in set(_names(deal)) | {deal.initiator.username}:
            return None
        return deal

    def get(self, request, pk):
        deal = self._deal(request, pk)
        if deal is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(view_of(deal, request.user))

    def put(self, request, pk):
        from .models import CollabDeal
        with transaction.atomic():
            deal = CollabDeal.objects.select_for_update().select_related("initiator").filter(pk=pk).first()
            if deal is None or request.user.username not in set(_names(deal)) | {deal.initiator.username}:
                return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
            if request.user.id != deal.initiator_id:
                return Response({"detail": "Only the person who started the deal writes the split."},
                                status=status.HTTP_403_FORBIDDEN)
            if deal.status in ("released", "refunded", "cancelled"):
                return Response({"detail": "This deal is finished, so its split can't change."},
                                status=status.HTTP_409_CONFLICT)
            rows, err = clean_split((request.data or {}).get("rows"), deal)
            if err:
                return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
            resigned = []
            if rows != split_of(deal):
                parts = list(deal.participants or [])
                for p in parts:
                    if isinstance(p, dict) and p.get("username") != deal.initiator.username and p.pop("accepted_at", None):
                        resigned.append(p["username"])
                    elif isinstance(p, dict) and p.get("username") == deal.initiator.username:
                        p["accepted_at"] = p.get("accepted_at") or timezone.now().isoformat()
                deal.participants = parts
                deal.skill_split = rows
                deal.save(update_fields=["participants", "skill_split", "updated_at"])
        if resigned:
            from .models import notify
            for u in get_user_model().objects.filter(username__in=resigned):
                notify(u, "collab", f"The skill split on \"{deal.title}\" changed. Read it and accept again to sign.",
                       actor=request.user)
        out = view_of(deal, request.user)
        out["asked_to_sign_again"] = resigned
        return Response(out)
