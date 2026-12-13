"""RequirementZ — what a poster asks of whoever joins, and where each member stands against it.

The rules are in `gates.py`, and one function (`failing_gate`) enforces them at every door that has ever had a range:
a post, a deal, a room, a battle, a lesson. This module is the two things around it.

  * the LISTS a poster picks from, served so no screen retypes one (the genders, how many mixes and skill types a
    requirement may hold), and
  * the sentence each member is told about THEIR OWN standing, before they decide to hide anything. A requirement
    skips a member whose field is empty or hidden from members, and a cost found out by paying it is a bill: so a
    member is told what hiding costs, in words, where they set the field (`stand`).

It decides nothing about anyone. It reads a profile and says what a requirement would see.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .gates import (GENDERS, MAX_MIXES, MAX_SELECTORS, NAME, _members_can_see, gender_key)

GENDER_RULE = ("Only members who have said they are one of the ones picked. Anybody who hasn't said, who said "
               "something else, or who hides it from members can't meet it: a hidden gender is never read to let "
               "somebody in.")
PERSONALITY_RULE = ("A mix is letters on different axes that must all hold (E and J), and a requirement is met by any "
                    "mix you add (E and J, or I and P). Anybody who hasn't answered an axis a mix asks about, or who "
                    "hides their PersonalitieZ from members, can't meet it. It is a declaration, never a score: "
                    "neither side of an axis is better.")
SKILLS_RULE = ("Met by any one you pick: a whole persona, a skill group, or a single skill. It reads what a member "
               "declared in PersonaZ and nothing else, and a group counts every skill in it, including a member's "
               "\"Any …\" claim for it. Anybody who hides their personas from members can't meet it.")
GENDER_DECLARE = ("Optional, and yours to show or hide in VisibilitieZ. Say it only if you want to be found by it: a "
                  "poster can ask for a gender, and anybody who hasn't said, or hides it, can't meet that.")


def _line(p, field, said, what, said_text):
    """One member's standing for one declared field, in words. Three states, said in this order of importance: nothing
    declared, declared but hidden from members, declared and visible."""
    if not said:
        return {"state": "empty", "line": f"You haven't set your {what}, so a {what} requirement skips you."}
    if not _members_can_see(p, field):
        return {"state": "hidden",
                "line": f"Your {what} is hidden from members, so a {what} requirement skips you. Showing it is your choice."}
    return {"state": "shown", "line": said_text}


def stand(profile):
    """Where this member stands for each choice requirement. Said to the member, never to a poster."""
    from .personalityz import AXES, as_dict
    from .personaz import personas_of
    from .gates import holdings
    gender = gender_key(profile.gender)
    answered = as_dict(profile.personality)
    held = holdings(profile)
    n_skills = len(held["skills"])
    n_personas = len(personas_of(profile))
    return {
        "gender": _line(profile, "gender", bool(gender), "gender",
                        "Members can see your gender, so you can meet a gender requirement."),
        "personality": _line(profile, "personality", bool(answered), "PersonalitieZ",
                             f"You've answered {len(answered)} of {len(AXES)} axes: a requirement on an axis you left "
                             "blank skips you, and one on an axis you answered can see it."),
        "skills": _line(profile, "personas", bool(n_personas), "skill type",
                        f"You hold {n_personas} persona{'' if n_personas == 1 else 's'} and "
                        f"{n_skills} skill{'' if n_skills == 1 else 's'}, so you can meet a requirement for any of them."),
    }


class RequirementZView(APIView):
    """GET /api/economy/requirementz/ — the lists a poster picks from, and where the caller stands."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .models import profile_for
        return Response({
            "name": NAME,
            "genders": {"options": [{"key": k, "label": label} for k, label in GENDERS],
                        "rule": GENDER_RULE, "declare": GENDER_DECLARE},
            "personality": {"max_mixes": MAX_MIXES, "rule": PERSONALITY_RULE},
            "skills": {"max": MAX_SELECTORS, "rule": SKILLS_RULE},
            "mine": stand(profile_for(request.user)),
        })
