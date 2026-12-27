"""Polls on a post. BoardZ's rules, on PostZ: the same cleaner and the same limits, so there is one kind of poll here.

* The counts show once you have voted or it has closed, so the count can't lead the vote, and nobody is told who chose
  what, the author included.
* It pays nothing, costs nothing and moves no rating or rank.
* The question and answers are fixed once posted: a vote has to mean what it meant when it was cast.
* A scheduled post's poll starts running when the post goes out, not when it was written.
"""
from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .boardz import POLL_DAYS, POLL_MAX, POLL_MIN, POLL_OPTION_MAX
from .models import Post, PostPollVote, can_view_post

NOTE = "One vote each. You can change it until the poll closes, and nobody sees who chose what."
RULES = {"min": POLL_MIN, "max": POLL_MAX, "option_max": POLL_OPTION_MAX, "days": list(POLL_DAYS)}


def polls_for(posts, user):
    """{post id: poll as this member sees it}. Two queries when any of them has a poll, none otherwise."""
    posts = [p for p in posts if p.poll]
    if not posts:
        return {}
    ids = [p.id for p in posts]
    votes = {}
    for pid, choice, n in (PostPollVote.objects.filter(post_id__in=ids).order_by()
                           .values_list("post_id", "choice").annotate(n=Count("id"))):
        votes.setdefault(pid, {})[choice] = n
    mine = dict(PostPollVote.objects.filter(post_id__in=ids, user=user).values_list("post_id", "choice")) \
        if getattr(user, "is_authenticated", False) else {}
    now, out = timezone.now(), {}
    for p in posts:
        closes = parse_datetime(p.poll.get("closes_at") or "")
        closed = bool(closes and closes <= now)
        got, my = votes.get(p.id, {}), mine.get(p.id)
        shown = closed or my is not None
        out[p.id] = {"options": [{"text": o, "votes": got.get(i, 0) if shown else None}
                                 for i, o in enumerate(p.poll.get("options") or [])],
                     "total": sum(got.values()), "mine": my, "closed": closed,
                     "closes_at": p.poll.get("closes_at"), "shown": shown, "note": NOTE}
    return out


class PostPollView(APIView):
    """POST postz/<id>/poll/ {choice}."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        p = Post.everything.select_related("author").filter(pk=pk).first()
        if p is None or not p.poll or not can_view_post(p, request.user):
            return Response({"detail": "That poll is not here."}, status=status.HTTP_404_NOT_FOUND)
        c = request.data.get("choice")
        if isinstance(c, bool) or not isinstance(c, int) or not 0 <= c < len(p.poll["options"]):
            return Response({"detail": "Pick one of the answers."}, status=status.HTTP_400_BAD_REQUEST)
        if polls_for([p], request.user)[p.id]["closed"]:
            return Response({"detail": "This poll has closed. Your vote wasn't counted."}, status=status.HTTP_409_CONFLICT)
        PostPollVote.objects.update_or_create(user=request.user, post=p, defaults={"choice": c})
        return Response(polls_for([p], request.user)[p.id])
