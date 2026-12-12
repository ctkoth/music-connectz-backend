"""BoardZ: message boards, where a member starts a thread on a topic and others reply.

What is deliberate, and what each choice traded away:

* **A closed list of boards, the server's** (`BOARDS`). A member cannot make a board, so there is no board named for somebody
  to be pointed at, and the screen types none of it. Traded away: a niche has to fit one of eight rooms.
* **A board is shown inside one age group** (`BoardPost.adult_group`, stamped when somebody posts). Boards are where
  strangers meet; adults and minors do not meet here, the same rule as member search and DMs. Traded away: a member who
  turns 18 keeps their old posts in the old group.
* **Blocks hide both ways**, and a hidden post is simply absent, never "hidden because of a block".
* **It pays nothing and costs nothing.** A board that paid for posts would be farmed by the first account that wrote
  "great" forty times; a board that charged would be empty. The one ceiling is an abuse guard (`DAILY_POSTS`), not a tier.
* **Replies are in the order they happened** and the thread rises when it gets one, so a live thread is on top.
* **Reporting and removal are the platform's existing ones** (`board:<id>` through /report/ and the owner's moderation), and
  the author may delete their own post (a thread takes its replies with it).
"""
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog
from .models import BoardPost, blocked_user_ids, is_minor, membership_for

BOARDS = [
    {"key": "intro", "emoji": "👋", "label": "Introductions", "about": "Say who you are and what you make."},
    {"key": "collab", "emoji": "🤝", "label": "Looking for collaborators", "about": "Who you need, what you bring, what it is for."},
    {"key": "feedback", "emoji": "🎧", "label": "Feedback on my work", "about": "Share something and say what kind of feedback you want."},
    {"key": "gear", "emoji": "🎛️", "label": "Gear and software", "about": "Instruments, plugins, DAWs, what works."},
    {"key": "battles", "emoji": "🪖", "label": "Battles and cyphers", "about": "Call-outs, rules, who is up for what."},
    {"key": "venues", "emoji": "📍", "label": "Venues and gigs", "about": "Rooms, open mics, bookings, tips."},
    {"key": "learn", "emoji": "🎓", "label": "Learning and lessons", "about": "Questions, resources, who teaches what."},
    {"key": "general", "emoji": "🪧", "label": "Anything else", "about": "Everything that fits nowhere above."},
    # Where a musician's audience already is. Each is a board about USING that service: getting heard, the rules, what
    # worked. Names are used only to say what the board is about; nothing here is run by or connected to them.
    {"key": "soundcloud", "emoji": "☁️", "label": "SoundCloud", "about": "Uploads, reposts, groups, getting plays.", "group": "services"},
    {"key": "spotify", "emoji": "🎧", "label": "Spotify", "about": "Playlists, pitching, royalties, Spotify for Artists.", "group": "services"},
    {"key": "youtube", "emoji": "▶️", "label": "YouTube", "about": "Music videos, Shorts, channels, monetising.", "group": "services"},
    {"key": "tiktok", "emoji": "🎵", "label": "TikTok", "about": "Short clips, sounds, trends, going viral.", "group": "services"},
    {"key": "instagram", "emoji": "📸", "label": "Instagram", "about": "Reels, stories, growing a following.", "group": "services"},
    {"key": "applemusic", "emoji": "🍎", "label": "Apple Music", "about": "Getting on it, Apple Music for Artists.", "group": "services"},
    {"key": "bandcamp", "emoji": "💿", "label": "Bandcamp", "about": "Selling direct, merch, Bandcamp Fridays.", "group": "services"},
    {"key": "distribution", "emoji": "📦", "label": "Distributors", "about": "DistroKid, TuneCore, CD Baby and the rest: what each costs and does.", "group": "services"},
]
KEYS = {b["key"] for b in BOARDS}
PAGE = 30
REPLY_MAX = 200
TITLE_MAX = 120
DAILY_POSTS = 20
NOTE = ("Free, and it pays nothing. Boards are shown to members in your age group. Report anything that is not "
        "right; the platform owner can remove it.")


def _row(p, author_name, uid=None):
    return {"mine": p.user_id == uid, "id": p.id, "user": author_name, "title": p.title, "body": p.body, "at": p.created_at.isoformat(),
            "edited_by_owner": bool(p.edit_history and any(e.get("by") == "owner" for e in p.edit_history)),
            "report": f"board:{p.id}"}


def _group(user):
    return not is_minor(user)


def _clean(text, limit_for):
    text = str(text or "").strip()
    return text, (None if len(text) <= limit_for else limit_for)


class BoardListView(APIView):
    """GET boardz/ — every board with how many threads this member's age group has on it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        counts = dict(BoardPost.objects.filter(parent__isnull=True, adult_group=_group(request.user))
                      .values_list("board").annotate(n=Count("id")))
        return Response({"boards": [dict(b, group=b.get("group", "community"), threads=counts.get(b["key"], 0)) for b in BOARDS], "note": NOTE,
                         "daily_posts": DAILY_POSTS, "title_max": TITLE_MAX})


class BoardView(APIView):
    """GET boardz/<key>/?offset= — threads, newest activity first. POST {title, body} — start one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, key):
        if key not in KEYS:
            return Response({"detail": "No such board."}, status=status.HTTP_404_NOT_FOUND)
        try:
            offset = max(0, int(request.query_params.get("offset", 0)))
        except ValueError:
            offset = 0
        blocked = blocked_user_ids(request.user)
        qs = (BoardPost.objects.filter(board=key, parent__isnull=True, adult_group=_group(request.user))
              .exclude(user_id__in=blocked).select_related("user").annotate(replies_n=Count("replies"))
              .order_by("-last_activity_at"))
        rows = list(qs[offset:offset + PAGE + 1])
        return Response({"board": next(b for b in BOARDS if b["key"] == key),
                         "threads": [dict(_row(p, p.user.username, request.user.id), replies=p.replies_n,
                                          last_activity=p.last_activity_at.isoformat()) for p in rows[:PAGE]],
                         "next_offset": offset + PAGE if len(rows) > PAGE else None, "note": NOTE})

    def post(self, request, key):
        if key not in KEYS:
            return Response({"detail": "No such board."}, status=status.HTTP_404_NOT_FOUND)
        title = " ".join(str(request.data.get("title", "")).split())
        if len(title) < 3 or len(title) > TITLE_MAX:
            return Response({"detail": f"Give the thread a title of 3 to {TITLE_MAX} characters."}, status=400)
        return _create(request, key, None, title)


def _create(request, key, parent, title=""):
    tier = membership_for(request.user).tier
    body = str(request.data.get("body", "")).strip()
    if not body:
        return Response({"detail": "Write something first."}, status=status.HTTP_400_BAD_REQUEST)
    cap = catalog.over_char_limit(body, tier)
    if cap:
        return Response({"detail": f"Posts on your plan are up to {cap:,} characters."}, status=status.HTTP_400_BAD_REQUEST)
    since = timezone.now() - timedelta(hours=24)
    if BoardPost.objects.filter(user=request.user, created_at__gte=since).count() >= DAILY_POSTS:
        return Response({"detail": f"That is {DAILY_POSTS} board posts in a day. It resets rolling, 24 hours after each. "
                                   "Nothing was posted."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    p = BoardPost.objects.create(board=key, user=request.user, parent=parent, title=title, body=body,
                                 adult_group=_group(request.user))
    if parent is not None:
        BoardPost.objects.filter(pk=parent.pk).update(last_activity_at=timezone.now())
    return Response(_row(p, request.user.username, request.user.id), status=status.HTTP_201_CREATED)


def _visible_thread(request, pk):
    t = BoardPost.objects.filter(pk=pk, parent__isnull=True, adult_group=_group(request.user)).select_related("user").first()
    if t is None or t.user_id in blocked_user_ids(request.user):
        return None
    return t


class BoardThreadView(APIView):
    """GET boardz/thread/<id>/ — the thread and its replies, oldest first. POST {body} — reply."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        t = _visible_thread(request, pk)
        if t is None:
            return Response({"detail": "That thread is not here."}, status=status.HTTP_404_NOT_FOUND)
        blocked = blocked_user_ids(request.user)
        replies = list(t.replies.filter(adult_group=t.adult_group).exclude(user_id__in=blocked)
                       .select_related("user").order_by("created_at")[:REPLY_MAX])
        return Response({"thread": _row(t, t.user.username, request.user.id), "board": t.board,
                         "replies": [_row(r, r.user.username, request.user.id) for r in replies], "note": NOTE})

    def post(self, request, pk):
        t = _visible_thread(request, pk)
        if t is None:
            return Response({"detail": "That thread is not here."}, status=status.HTTP_404_NOT_FOUND)
        return _create(request, t.board, t)


class BoardPostDeleteView(APIView):
    """DELETE boardz/post/<id>/ — your own post. A thread takes its replies with it."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        n, _ = BoardPost.objects.filter(pk=pk, user=request.user).delete()
        return Response({"deleted": bool(n)}, status=status.HTTP_200_OK if n else status.HTTP_404_NOT_FOUND)
