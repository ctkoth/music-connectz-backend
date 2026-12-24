"""BodieZ wave: a rest time that belongs to a lift (Strong, Hevy and Jefit all have it).

The rest clock had ONE target for a whole workout, so a heavy squat and a curl were given the same rest.
`BodieZLiftRest` is one row per member per lift: `GET bodiez/lift-rests/` serves them all (one read for every card) and
`PUT bodiez/exercises/<id>/rest/ {seconds}` sets one; null or blank gives the lift back to the workout's rest.

  * **The member's own number.** Nothing is suggested from what they lifted; with none set, the routine's goal decides, as before.
  * **It belongs to the lift, not to a routine**, so it holds in a custom session, a copied routine and next year. The cost:
    one lift cannot rest 3 minutes in one routine and 1 in another.
  * Private, free, no plan number (a setting on a lift, not a count of things a member makes). It never travels with a
    published or shared routine.
  * **It moves no record, rating or badge.** Its one other reader is the end-of-session report, which compares the rest that was
    measured with the rest that was set, both facts.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BodieZExercise, BodieZLiftRest

REST_MIN, REST_MAX = 5, 900
STEPS = (30, 45, 60, 75, 90, 120, 150, 180, 240, 300)
NOTE = "This lift's own rest, in every workout. Only you see it, it changes no score, and it's free."
PROBLEM = f"Rest is a whole number of seconds, {REST_MIN} to {REST_MAX}."


def clean_seconds(raw):
    """(ok, seconds or None). Blank clears; anything that is not a whole number in range is refused, never rounded."""
    if raw is None or raw == "":
        return True, None
    if isinstance(raw, (bool, float)):
        return False, None
    s = str(raw).strip()
    if not s.isascii() or not s.isdigit() or len(s) > 4 or not REST_MIN <= int(s) <= REST_MAX:
        return False, None
    return True, int(s)


def rests_for(user, exercise_ids=None):
    qs = BodieZLiftRest.objects.filter(user=user)
    if exercise_ids is not None:
        qs = qs.filter(exercise_id__in=exercise_ids)
    return dict(qs.values_list("exercise_id", "seconds"))


def own_target(user, sets, goal_seconds):
    """The average rest this workout's sets were MEANT to have, when at least one of those rests was set by the member.

    The rest measured on a set was taken after the set BEFORE it, so it answers to that earlier lift. None when no rest was
    the member's own (the goal's figure already says it), or when some rest had nothing to be compared with. Read against
    the rests as they are set now, as the report reads the routine as it is now.
    """
    order = sorted((s for s in sets if s.created_at), key=lambda s: (s.created_at, s.pk))
    after = [prev.exercise_id for prev, s in zip(order, order[1:]) if s.rest_seconds is not None]
    if not after:
        return None
    own = rests_for(user, set(after))
    if not own:
        return None
    targets = [own.get(i, goal_seconds) for i in after]
    return None if None in targets else round(sum(targets) / len(targets))


class BodieZLiftRestsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"rests": {str(i): s for i, s in rests_for(request.user).items()},
                         "steps": list(STEPS), "min": REST_MIN, "max": REST_MAX, "note": NOTE})


class BodieZLiftRestView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, exercise_id):
        ex = BodieZExercise.objects.visible(request.user).filter(pk=exercise_id).first()
        if not ex:
            return Response({"detail": "No such lift."}, status=404)
        if "seconds" not in request.data:
            return Response({"detail": PROBLEM}, status=400)
        ok, seconds = clean_seconds(request.data["seconds"])
        if not ok:
            return Response({"detail": PROBLEM}, status=400)
        if seconds is None:
            BodieZLiftRest.objects.filter(user=request.user, exercise=ex).delete()
        else:
            BodieZLiftRest.objects.update_or_create(user=request.user, exercise=ex, defaults={"seconds": seconds})
        return Response({"exercise_id": ex.pk, "seconds": seconds})
