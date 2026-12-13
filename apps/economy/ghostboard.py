"""Lyric leaderboards, by genre and by literary device.

Opt-in per read: nothing is listed until its writer presses the button, and a board shows the handle, the number and
the genre, never the lyrics. One row per member per board (their best), only reads of MIN_WORDS or more (one clever
line is not a verse), identical words count once for whoever scored them first, and a viewer sees only their own age
group with blocks honoured. The numbers are the coach's; nothing here scores anything. Free.
"""
import re

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import literary
from .models import WriteScore, blocked_user_ids, may_contact

GENRES = ["Hip Hop", "Trap", "Boom Bap", "Drill", "R&B", "Soul", "Pop", "Rock", "Country", "Singer-Songwriter", "Spoken Word"]
MIN_WORDS, TOP, SCAN = 20, 25, 2000
RULE = (f"Only reads you put here are listed: your handle, score and genre, never your words. Your best one counts, "
        f"it needs {MIN_WORDS}+ words, and they must be your own. Scores are the AI coach's.")


def _words(text):
    return re.findall(r"[a-z0-9']+", text.lower())


def board(viewer, genre="", device=""):
    """Best listed read per member, highest first. A device board ranks that device's best single use."""
    rows = (WriteScore.objects.filter(read__ranked=True).select_related("user").order_by("created_at")[:SCAN])
    blocked, seen, best = set(blocked_user_ids(viewer)), {}, {}
    for r in rows:
        owner = seen.setdefault(" ".join(_words(r.text)), r.user_id)
        if owner != r.user_id or r.user_id in blocked or (genre and r.read.get("genre") != genre):
            continue
        if device:
            score = max((d["score"] for d in r.read.get("devices", []) if d.get("key") == device), default=None)
        else:
            score = r.overall
        if score is not None and (r.user_id not in best or score > best[r.user_id][0]):
            best[r.user_id] = (score, r)
    out = []
    for score, r in sorted(best.values(), key=lambda x: (-x[0], x[1].created_at)):
        if r.user_id != viewer.id and not may_contact(viewer, r.user):
            continue
        out.append({"rank": len(out) + 1, "username": r.user.username, "score": score,
                    "genre": r.read.get("genre", ""), "you": r.user_id == viewer.id})
    mine = next((x for x in out if x["you"]), None)
    return out[:TOP], mine


class GhostBoardView(APIView):
    """GET /api/economy/ghostboard/?genre=&device="""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        genre = request.query_params.get("genre", "")
        device = request.query_params.get("device", "")
        genre = genre if genre in GENRES else ""
        device = device if device in literary.DEVICES else ""
        rows, mine = board(request.user, genre, device)
        return Response({"rows": rows, "mine": mine, "genre": genre, "device": device, "genres": GENRES,
                         "devices": [{"key": k, "name": v[0]} for k, v in literary.DEVICES.items()], "rule": RULE})


class GhostRankView(APIView):
    """POST /api/economy/writecoach/<id>/rank/ {on} - put one of your own reads on the boards, or take it off."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        row = WriteScore.objects.filter(user=request.user, pk=pk).first()
        if not row:
            return Response({"detail": "Not found."}, status=404)
        on = request.data.get("on") is True
        if on and len(_words(row.text)) < MIN_WORDS:
            return Response({"detail": f"A leaderboard read needs {MIN_WORDS} words or more."}, status=400)
        row.read = {**(row.read or {}), "ranked": on}
        row.save(update_fields=["read"])
        return Response({"ranked": on})
