"""Crediting work to a SKILL: coach takes and BodieZ workouts, the way a post already does.

A persona has skills, and a skill is a start date, the work that shows it, how that work was rated, and
a price. Posts said which skills they used; a coached take and a workout said nothing, so a lifter with
two hundred logged sessions had an empty "Bodybuilding".

The rules:

* Only a skill the member has declared (`postz.undeclared_refusal`), the same rule posts follow.
* A read by the design coach (DesignZ) is credited to the kind of design it saw, and to any skill the member asked about.
* A read by the code coach (DevelopZ) is credited to the language and the kind of work it saw, the same way.
* A read by the writing coach (SentenceZ) is credited like a take, to the skills the member says the words show.
* It is credit, never a score. A workout adds to a count and touches no rating; a take shows the number
  its coach already gave.
* A profile says HOW MANY workouts, never the lifts, weights, dates or notes in them. Coach takes follow
  the member's `coach_best` setting, because they are the same numbers.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BodieZSession, CodeScore, DesignScore, Post, TakeScore, WriteScore, profile_for
from .postz import declared_skill_names, undeclared_refusal

SKILLS_MAX = 10
WRITING = ("sentencez", "SentenceZ")      # the writing coach: its reads are WriteScores, not takes
DESIGN = ("designz", "DesignZ")          # the design coach: its reads are DesignScores
CODE = ("developz", "DevelopZ")          # the code coach: its reads are CodeScores


def clean_skills(user, raw, keep=()):
    """(skills, None), or ([], (payload, status)) when one is not on the member's profile."""
    if not isinstance(raw, list):
        return [], ({"detail": "skills_used must be a list."}, status.HTTP_400_BAD_REQUEST)
    names = list(dict.fromkeys(s.strip()[:60] for s in raw if isinstance(s, str) and s.strip()))
    if len(names) > SKILLS_MAX:
        return [], ({"detail": f"Up to {SKILLS_MAX} skills on one."}, status.HTTP_400_BAD_REQUEST)
    refused = undeclared_refusal(user, names, keep=keep or [])
    return ([], refused) if refused else (names, None)


def routine_skills(user, routine):
    """What the member last credited this routine to, so it is said once and not every time."""
    if routine is None:
        return []
    last = (BodieZSession.objects.filter(user=user, routine=routine, ended_at__isnull=False)
            .order_by("-ended_at").first())
    ok = declared_skill_names(user) if last and last.skills_used else ()
    return [s for s in (last.skills_used if last else []) if s in ok]


def skills_for_take(user, app_key, source="", ref=""):
    """The skills a new take is credited to before anybody is asked.

    A take of the member's own post is a take of that post's skills. Otherwise the coach's own instrument
    says, but only when exactly ONE declared skill fits it: with two, the member picks.
    """
    from .royaltyfactor import coach_skill_key
    ok = declared_skill_names(user)
    if source == "post" and str(ref).startswith("post:") and str(ref)[5:].isdigit():
        post = Post.objects.filter(pk=int(str(ref)[5:]), author=user).first()
        used = [s for s in (post.skills_used or []) if s in ok] if post else []
        if used:
            return used[:SKILLS_MAX]
    fits = [s for s in ok if coach_skill_key(s) == app_key]
    return fits if len(fits) == 1 else []


def practice_behind(user, names, viewer):
    """({skill: [best take per coach]}, {skill: finished workouts}) for the skills in `names`."""
    from .instruments import INSTRUMENTS
    from .visibility import can_see
    takes, sessions = {}, {}
    if not names:
        return takes, sessions
    for used in (BodieZSession.objects.filter(user=user, ended_at__isnull=False).exclude(skills_used=[])
                 .values_list("skills_used", flat=True)):
        for s in set(used or []) & set(names):
            sessions[s] = sessions.get(s, 0) + 1
    if viewer == user or can_see(profile_for(user), "coach_best", viewer):
        best = {}
        for app, overall, used in (TakeScore.objects.filter(user=user, overall__isnull=False).exclude(skills_used=[])
                                   .values_list("app_key", "overall", "skills_used")):
            for s in set(used or []) & set(names):
                top, n = best.get((s, app), (0, 0))
                best[(s, app)] = (max(top, overall), n + 1)
        for (app, _), model in ((WRITING, WriteScore), (DESIGN, DesignScore), (CODE, CodeScore)):
            for overall, used in (model.objects.filter(user=user, overall__isnull=False).exclude(skills_used=[])
                                  .values_list("overall", "skills_used")):
                for s in set(used or []) & set(names):
                    top, n = best.get((s, app), (0, 0))
                    best[(s, app)] = (max(top, overall), n + 1)
        for (s, app), (top, n) in sorted(best.items(), key=lambda kv: -kv[1][0]):
            label = dict((WRITING, DESIGN, CODE)).get(app) or INSTRUMENTS.get(app, {}).get("label")
            if label:
                takes.setdefault(s, []).append({"app": app, "label": label, "best": top, "count": n})
    return takes, sessions


class TakeSkillsView(APIView):
    """POST /api/economy/takescorez/<id>/skills/ {"skills_used": [...]} — which of your skills a take was of."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        take = TakeScore.everything.filter(pk=pk, user=request.user).first()
        if not take:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        skills, refused = clean_skills(request.user, request.data.get("skills_used"), keep=take.skills_used)
        if refused:
            return Response(refused[0], status=refused[1])
        take.skills_used = skills
        take.save(update_fields=["skills_used"])
        return Response({"id": take.pk, "skills_used": skills})


class WriteSkillsView(APIView):
    """POST /api/economy/writecoach/<id>/skills/ {"skills_used": [...]} — which of your skills a piece of writing shows. Free."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        row = WriteScore.objects.filter(pk=pk, user=request.user).first()
        if not row:
            return Response({"detail": "That read isn't here."}, status=status.HTTP_404_NOT_FOUND)
        skills, refused = clean_skills(request.user, request.data.get("skills_used"), keep=row.skills_used)
        if refused:
            return Response(refused[0], status=refused[1])
        row.skills_used = skills
        row.save(update_fields=["skills_used"])
        return Response({"id": row.pk, "skills_used": skills})
