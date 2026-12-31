"""Ratings move royalties: (median − 5) × 10%.

Corey's formula, one line: royalties change by the median rating minus 5, times 10% — each point
above 5 adds 10% and each point below takes 10% off. A median of 5 pays the base rate; 10 pays
150%; 1 pays 60%. It is never zero (a play happened and someone listened), and it is neutral
until `MIN_RATERS` people outside the credits have rated — "nobody has rated it yet" is an empty
measurement, and an empty measurement must not cost or pay anybody (the substance rule).

1. **The track:** `post_factor(post)` applies the formula to the median of what people OUTSIDE
   the credits scored the post, to what the post earns per play.
2. **The skills:** `skill_haircut(post, user)` applies the same formula to each credited person's
   rating in the skill they brought, to their share — a great mix on a weak song and a weak mix on
   a great song are paid differently, which is the point of rating skills at all. (The name is
   older than the formula: it is a haircut below 5 and a bonus above it.)

Because the formula pays a bonus, rating becomes worth gaming, and the guards are the point:
only OUTSIDE raters count, the median not the mean (one rater cannot move it), five of them
before it moves anything, and a rating needs the listen the rating endpoint already requires.
The most it can add is +50% and the most it can take off is 40%; both are constants below.

What it deliberately does not do:

* **It never doubles up on a rated collab split.** A post from a deal whose pot was already
  re-cut by contribution rating (`basis == "rating"`) has had each person's rating applied
  once; applying a skill factor on top would charge (or pay) a rating twice.
* **The AI coach is opt-in and one voice among several.** With
  `Profile.coach_counts_for_skillz` on, a member's coach scores for the matching instrument
  join their listener ratings in `blended_skill_rating` as `COACH_VOTES` votes (the median of
  their recent takes, at least `MIN_COACH_TAKES` of them, so one lucky take cannot carry
  it). It cuts both ways and the opt-in says so before it is pressed. Listeners are the
  majority once four of them have rated.
"""
import re
from collections import defaultdict

from .models import ItemRating, SkillRating

MIN_RATERS = 5                 # outside raters before a post's rating moves its royalty
PIVOT = 5                      # the median that pays the base rate
STEP = 0.10                    # each point above/below the pivot adds/takes this much (Corey: 10%)
LOWEST = round(1 + (1 - PIVOT) * STEP, 4)      # a median of 1  → 0.6
HIGHEST = round(1 + (10 - PIVOT) * STEP, 4)    # a median of 10 → 1.5

# How many listener votes one coach reading is worth. Three (Corey's call, was 2): it can
# stand in for listener ratings or add to them. Listeners are the majority from the fourth
# rating on. The classes (classz.py) read this same number.
COACH_VOTES = 3
MIN_COACH_TAKES = 3            # takes the coach median needs behind it
COACH_WINDOW = 10              # the most recent takes it reads

# The persona-skill names a member's work is rated under, per AI coach. Matched
# case-insensitively and by substring so "Lead Vocalist" and "vocals" both land on SingZ.
# One list: add a skill name here and every place that blends reads it.
COACH_SKILLS = {
    "singz": ("sing", "vocal"),
    "rapz": ("rap", "mc", "emcee"),
    "bassz": ("bass",),           # before GuitarZ: a bass guitar is a bass
    "guitarz": ("guitar",),
    "keyz": ("key", "piano", "synth"),
    "drumz": ("drum", "percussion"),
    "violinz": ("violin", "fiddle", "strings"),
    "saxz": ("sax",),
    "trumpetz": ("trumpet",),
    "flutez": ("flute",),
    "clarinetz": ("clarinet",),
    "producez": ("produc", "beat"),
    "dancez": ("choreo", "ballet", "backup dancer", "backup_dancer", "video dance", "video_dance"),
}

# Dance styles that share a word with music (jazz, latin, tap) or sit inside another skill (locking in "scene blocking"),
# so they count only as the whole name. "Freestyle" is a rapper's skill too and says nothing on its own.
DANCE_SKILLS = {"hip_hop", "contemporary", "jazz", "latin", "street_jazz", "popping", "locking", "tap", "dance", "any_dance",
                "any_dance_style"}
# The same rule for acting and mime. Drama and comedy are both an actor's and a mime's, so they say nothing on their own.
ACT_SKILLS = {"any_acting", "any_acting_skill", "acting", "scene_work", "character_development", "monologues", "improv", "stage_acting",
              "screen_acting", "emotional_range"}
MIME_SKILLS = {"any_mime", "any_mime_skill", "mime", "lipsync", "pantomime", "character_movement"}
WHOLE_NAME = {**{k: "dancez" for k in DANCE_SKILLS}, **{k: "actz" for k in ACT_SKILLS}, **{k: "mimez" for k in MIME_SKILLS}}

# A DeeJay's beatmatching and beat juggling are not beat making, and no coach scores them.
DJ_SKILLS = ("beatmatch", "beat juggl", "beat_juggl")

RULE = (f"What a track earns per play moves by its median rating minus {PIVOT}, times {int(STEP * 100)}%: a "
        f"{PIVOT} pays the base rate, a 10 pays {round(HIGHEST * 100)}% and a 1 pays {round(LOWEST * 100)}%. "
        f"Until {MIN_RATERS} people outside the credits have rated it, nothing changes — an unrated track "
        "is not a badly-rated one.")


BADGE_RULE = (f"A Brolic badge adds its own bonus to your track royalties, from the same formula: the badge's score minus "
              f"{PIVOT}, times {int(STEP * 100)}%. It only counts on a track that {MIN_RATERS} or more people outside the "
              "credits have rated, and it is lost when the badge lapses.")


def badge_bonus_pct(user, cache=None):
    """The royalty bonus, in percent, the member's Brolic badge is worth right now (0 with none). Read from the held
    badge, never stored, so a lapsed badge takes its bonus with it. `cache` is a dict a batch passes so a run reads each
    member once."""
    if cache is not None and user.id in cache:
        return cache[user.id]
    from .models import badge_effects
    pct = int(badge_effects(user).get("royalty_bonus_pct", 0) or 0)
    if cache is not None:
        cache[user.id] = pct
    return pct


BADGE_STACK_MAX = 2.0       # the most a track can ever pay against its base: rating factor + badge bonus, ADDED


def with_badge_bonus(share_cents, pct, rated, factor=1.0):
    """A credited person's share with their badge bonus ADDED to the rating factor, not multiplied by it.

    `share_cents` already carries the track's rating `factor`, so the bonus is `pct` of the share as it would have been at
    the base rate (share / factor). A track's multiplier is therefore factor + pct/100: at most 1.5 + 0.49 = 1.99, under
    `BADGE_STACK_MAX`, where multiplying would have reached 2.24 (Corey asked for the cap; the platform pays this money).

    Only on a track with enough OUTSIDE raters (`rated`, the same gate the rating factor uses), so a badge never pays on a
    track nobody outside the credits has judged."""
    if not rated or pct <= 0 or share_cents <= 0:
        return share_cents
    bonus = round(share_cents * (pct / 100) / max(factor, LOWEST))
    return share_cents + max(1, bonus)


def curve(median):
    """(median − PIVOT) × STEP added to 1. Pure; None → neutral."""
    if median is None:
        return 1.0
    m = min(10.0, max(1.0, float(median)))
    return round(1 + (m - PIVOT) * STEP, 4)


def _median(values):
    v = sorted(values)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def post_rating(post):
    """(median, outside raters) of a post — raters not credited on it."""
    credited = {post.author_id}
    for c in (post.contributors or []):
        if isinstance(c, dict) and c.get("username"):
            credited.add(c["username"])
    rows = ItemRating.objects.filter(item_id=f"post:{post.id}").select_related("user")
    scores = [r.score for r in rows if r.user_id not in credited and r.user.username not in credited]
    return _median(scores), len(scores)


def post_factor(post):
    median, n = post_rating(post)
    if n < MIN_RATERS:
        return {"factor": 1.0, "median": median, "raters": n, "applied": False}
    return {"factor": curve(median), "median": median, "raters": n, "applied": True}


def coach_skill_key(skill):
    s = (skill or "").lower()
    if s.startswith(DJ_SKILLS):
        return None
    whole = WHOLE_NAME.get(re.sub(r"[^a-z]+", "_", s).strip("_"))
    if whole:
        return whole
    s = s.replace("graph", "")          # choreography, typography and photography are not rapping
    for app_key, needles in COACH_SKILLS.items():
        if any(n in s for n in needles):
            return app_key
    return None


def _coach_median(user, app_key):
    from .models import TakeScore
    rows = list(TakeScore.objects.filter(user=user, app_key=app_key, overall__isnull=False)
                .order_by("-created_at").values_list("overall", flat=True)[:COACH_WINDOW])
    return (_median(rows), len(rows)) if len(rows) >= MIN_COACH_TAKES else (None, len(rows))


def opted_in(user):
    from .models import profile_for
    return bool(getattr(profile_for(user), "coach_counts_for_skillz", False))


def battle_coach_reading(user, battle):
    """The AI coach's reading of a contestant's performance in THIS battle, or None.

    Only for a member who opted in (the same switch as skill ratings), and only takes made since
    the battle was created, so an old take cannot carry a new fight. One battle take is one
    performance, so it needs 1 take, not MIN_COACH_TAKES. A freestyle/cypher reads RapZ; a plain
    battle reads the coach the member used most in that window."""
    if not opted_in(user):
        return None
    from django.db.models import Count
    from .models import TakeScore
    rows = TakeScore.objects.filter(user=user, overall__isnull=False, created_at__gte=battle.created_at)
    if getattr(battle, "kind", "") in ("freestyle", "cypher"):
        app_key = "rapz"
    else:
        top = rows.values("app_key").annotate(n=Count("id")).order_by("-n").first()
        app_key = top["app_key"] if top else None
    if not app_key:
        return None
    scores = list(rows.filter(app_key=app_key).order_by("-created_at").values_list("overall", flat=True)[:COACH_WINDOW])
    if not scores:
        return None
    return {"app_key": app_key, "takes": len(scores), "median": _median(scores)}


def blend_with_coach(human_scores, coach_median):
    """Listener scores plus the coach's COACH_VOTES votes."""
    if coach_median is None:
        return _median(human_scores) if human_scores else None
    return round((sum(human_scores) + coach_median * COACH_VOTES) / (len(human_scores) + COACH_VOTES), 1)


def blended_skill_rating(user, skill):
    """(rating, detail) — listener ratings, plus the coach's reading when the member opted in
    and the skill has a coach. `detail` says what went into the number, so a screen never
    shows a rating it cannot explain."""
    human = list(SkillRating.objects.filter(subject=user, skill=skill).values_list("score", flat=True))
    detail = {"listeners": len(human), "coach": None}
    app_key = coach_skill_key(skill)
    coach = None
    if app_key and opted_in(user):
        med, n = _coach_median(user, app_key)
        detail["coach"] = {"app_key": app_key, "takes": n, "median": med, "used": med is not None}
        coach = med
    if coach is None:
        return (_median(human) if human else None), detail
    total = sum(human) + coach * COACH_VOTES
    return round(total / (len(human) + COACH_VOTES), 1), detail


def counted_skill_rating(post, user):
    """The rating that counts for what `user` brought to this post, or None. The mean of their rating in each skill
    the post credits them for, and only skills that have enough behind them (`MIN_RATERS` ratings, or the coach's
    opt-in): the same gate `skill_haircut` uses, so the split and the haircut can never disagree about who is rated.
    Not rated yet is None and never a 5 — "nobody has rated this" must stay different from "rated average"."""
    from .models import skills_for_post
    mine = {skill for u, skill in skills_for_post(post) if u.id == user.id}
    values = []
    for skill in mine:
        n = SkillRating.objects.filter(subject=user, skill=skill).count()
        if n < MIN_RATERS and not (coach_skill_key(skill) and opted_in(user)):
            continue
        rating, _ = blended_skill_rating(user, skill)
        if rating is not None:
            values.append(rating)
    return round(sum(values) / len(values), 2) if values else None


def skill_haircut(post, user):
    """The factor on one contributor's share from the skills they brought, or 1.0.
    Averaged over those skills so bringing five does not multiply a bad one five times."""
    from .models import skills_for_post
    mine = [skill for u, skill in skills_for_post(post) if u.id == user.id]
    if not mine:
        return 1.0
    factors = []
    for skill in set(mine):
        n = SkillRating.objects.filter(subject=user, skill=skill).count()
        if n < MIN_RATERS and not (coach_skill_key(skill) and opted_in(user)):
            factors.append(1.0)
            continue
        rating, _ = blended_skill_rating(user, skill)
        factors.append(curve(rating) if rating is not None else 1.0)
    return round(sum(factors) / len(factors), 4)


# ----------------------------------------------------------------------- the API
from rest_framework import status                                   # noqa: E402
from rest_framework.permissions import IsAuthenticated              # noqa: E402
from rest_framework.response import Response                        # noqa: E402
from rest_framework.views import APIView                            # noqa: E402

COACH_OPT_IN_NOTE = (
    f"Your AI coach scores for an instrument can count toward the matching skill rating, as {COACH_VOTES} "
    f"votes beside the ratings listeners give your tracks (the median of your last {COACH_WINDOW} takes, "
    f"once you have {MIN_COACH_TAKES}). That rating moves what your share of a track's royalties is. "
    "It also counts in a battle: your AI coach's reading of the take you made in it joins the judges' "
    "ratings the same way, and it can change who wins. "
    f"It cuts both ways: a strong run of takes can raise it and a weak one can lower it. With fewer than "
    f"{COACH_VOTES + 1} listener ratings the coach is the larger share of the number; from {COACH_VOTES + 1} on, "
    "listeners are. You can switch it off any time.")


class SkillzCoachView(APIView):
    """GET → the choice, what it does and what is behind each coach skill; POST {enabled}."""
    permission_classes = [IsAuthenticated]

    def _state(self, request):
        from .instruments import profile_for_app
        on = opted_in(request.user)
        rows = []
        for app_key in COACH_SKILLS:
            med, n = _coach_median(request.user, app_key)
            rows.append({"app_key": app_key, "label": profile_for_app(app_key)["label"],
                         "takes": n, "median": med, "enough": med is not None})
        return {"enabled": on, "note": COACH_OPT_IN_NOTE, "coach_votes": COACH_VOTES,
                "min_takes": MIN_COACH_TAKES, "window": COACH_WINDOW, "coaches": rows}

    def get(self, request):
        return Response(self._state(request))

    def post(self, request):
        from .models import profile_for
        enabled = (request.data or {}).get("enabled")
        if not isinstance(enabled, bool):
            return Response({"detail": "Say yes or no."}, status=status.HTTP_400_BAD_REQUEST)
        p = profile_for(request.user)
        p.coach_counts_for_skillz = enabled
        p.save(update_fields=["coach_counts_for_skillz", "updated_at"])
        return Response(self._state(request))


class RoyaltyRatingsView(APIView):
    """GET → the rule, and what each of MY posts' rating does to what it earns — said
    before the track earns it, not found out in a payout."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .models import Post
        out = []
        for post in Post.objects.filter(author=request.user).order_by("-created_at")[:30]:
            pf = post_factor(post)
            out.append({"post_id": post.id, "title": post.title, "median": pf["median"],
                        "raters": pf["raters"], "factor": pf["factor"], "applied": pf["applied"],
                        "pct": round(pf["factor"] * 100),
                        "why": (f"{pf['raters']} outside ratings, median {pf['median']:g}/10." if pf["applied"] else
                                f"{pf['raters']} of {MIN_RATERS} outside ratings so far — the base rate until then.")})
        return Response({"rule": RULE, "min_raters": MIN_RATERS,                          "pivot": PIVOT, "step_pct": int(STEP * 100),
                         "lowest_pct": round(LOWEST * 100), "highest_pct": round(HIGHEST * 100),
                         "badge_rule": BADGE_RULE, "badge_bonus_pct": badge_bonus_pct(request.user), "posts": out})
