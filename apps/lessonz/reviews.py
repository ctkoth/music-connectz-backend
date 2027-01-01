"""Reviews, from people who had the lesson.

A score from 1 to 10 and a few words. Only somebody whose live lesson was paid out, or who unlocked a recorded one, may write
one, and never the teacher. One each for a listing; writing again replaces it. It never touches a skill rating or what anybody
is paid. No score is shown until there is one.
"""
from django.db.models import Avg, Count
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LessonBooking, LessonOffer, LessonPartDone, LessonPost, LessonPostPurchase, LessonReview


def summary(refs):
    """{ref: {"score", "n"}} for a page of listings, in one query. A listing nobody reviewed isn't in it."""
    rows = LessonReview.objects.filter(ref__in=list(refs)).values("ref").annotate(a=Avg("score"), n=Count("id"))
    return {r["ref"]: {"score": round(float(r["a"]), 1), "n": r["n"]} for r in rows}


def listing(ref):
    kind, _, pk = str(ref or "").partition(":")
    model = {"offer": LessonOffer, "post": LessonPost}.get(kind)
    return model.objects.select_related("teacher").filter(pk=int(pk)).first() if model and pk.isdigit() and len(pk) < 15 else None


def may_review(user, ref):
    """Did they have it?"""
    kind, _, pk = ref.partition(":")
    if kind == "offer":
        return LessonBooking.objects.filter(offer_id=pk, student=user, money="paid", status="completed").exists()
    bought = LessonPostPurchase.objects.filter(post_id=pk, student=user).first()
    # A free lesson costs a second account nothing to unlock, so there they have to have gone through some of it.
    return bool(bought and (bought.amount > 0 or LessonPartDone.objects.filter(part__post_id=pk, student=user).exists()))


class ReviewsView(APIView):
    """GET reviews/?ref=offer:12 · POST reviews/ {ref, score, text}"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ref = str(request.query_params.get("ref") or "")
        item = listing(ref)
        if not item:
            return Response({"detail": "That lesson isn't here."}, status=404)
        from apps.economy.models import blocked_user_ids
        rows = (LessonReview.objects.filter(ref=ref).exclude(student_id__in=blocked_user_ids(request.user))
                .select_related("student").order_by("-updated_at")[:50])
        return Response({"reviews": [{"id": r.id, "by": r.student.username, "score": r.score, "text": r.text,
                                      "at": r.updated_at, "mine": r.student_id == request.user.id} for r in rows],
                         "summary": summary([ref]).get(ref), "can_review": may_review(request.user, ref)})

    def post(self, request):
        from apps.economy.models import notify
        ref, score = str(request.data.get("ref") or ""), request.data.get("score")
        item = listing(ref)
        if not item:
            return Response({"detail": "That lesson isn't here."}, status=404)
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 10:
            return Response({"detail": "Pick a score from 1 to 10."}, status=400)
        if item.teacher_id == request.user.id or not may_review(request.user, ref):
            return Response({"detail": "Only somebody who had this lesson can review it."}, status=403)
        text = " ".join(str(request.data.get("text") or "").split())
        if len(text) > 500:
            return Response({"detail": "Keep it to 500 characters."}, status=400)
        row, made = LessonReview.objects.update_or_create(student=request.user, ref=ref,
                                                          defaults={"teacher": item.teacher, "score": score, "text": text})
        if made:
            notify(item.teacher, "lesson", f"@{request.user.username} gave {item.title[:80]} {score}/10.", actor=request.user,
                   item_id="lessonz:teach")
        return Response({"id": row.id, "summary": summary([ref])[ref]}, status=201 if made else 200)
