"""BoardZ: message boards, where a member starts a thread on a topic and others reply.

What is deliberate, and what each choice traded away:

* **A closed list of boards, the server's** (`BOARDS`). A member cannot make a board, so there is no board named for somebody
  to be pointed at, and the screen types none of it. Traded away: a niche has to fit one of eight rooms.
* **A board is shown inside one age group** (`BoardPost.adult_group`, stamped when somebody posts). Boards are where
  strangers meet; adults and minors do not meet here, the same rule as member search and DMs. Traded away: a member who
  turns 18 keeps their old posts in the old group.
* **Blocks hide both ways**, and a hidden post is simply absent, never "hidden because of a block".
* **Votes sort, and nothing else.** Up and down on a thread or a reply (the platform's one vote table, `Reaction`, keyed
  `board:<id>`) order "Top" and "Best". They pay nobody, move no rating or rank, and nobody can vote for themselves. A post at
  `FOLD_AT` or lower arrives folded, one tap from being read: folding is not hiding.
* **There is no "Hot".** With a small community it would be the "Active" list with a formula nobody can check. Traded away:
  what Reddit opens on; add it when a board moves faster than a person reads.
* **A deleted reply that others answered keeps its place, emptied** (`remove`), or their answers would lose what they were
  about. Deleting a thread still takes everything in it, and the screen says so first.
* **You are told when somebody answers YOU** (your thread, your reply, @you) or a thread you follow, never because you once
  said something there. One unread notice a thread. Someone who can't be told is one sentence whatever the reason (`UNTOLD`),
  or a mention would say who is under 18 or has blocked you.
* **Anything made here can be put on a thread** (`about`, a card from `itemcards.py`): a post, a score, a battle, a playlist, a
  shared piece, a beat. Somebody else's only when it has a page the poster can open, its maker is in the same age group and no
  block stands, and its maker is told. Files are the author's own uploads.
* **A poll shows its counts once you have voted or it has closed**, so the count can't lead the vote. Nobody is told who chose
  what, the thread's author included.
* **It pays nothing and costs nothing.** A board that paid for posts would be farmed by the first account that wrote
  "great" forty times; a board that charged would be empty. The one ceiling is an abuse guard (`DAILY_POSTS`), not a tier.
* **A thread rises when it gets a reply**, so a live thread is on top of "Active".
* **Reporting and removal are the platform's existing ones** (`board:<id>` through /report/ and the owner's moderation), and
  the author may delete their own post (a thread takes its replies with it).
"""
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import CharField, Count, Exists, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, Concat
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog
from .itemcards import cards, may_post
from .media import stable_media_url
from .models import (Block, BoardMark, BoardPollVote, BoardPost, Notification, Reaction, Upload, blocked_user_ids, is_minor,
                     membership_for, minor_user_ids, notify)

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
LABEL = {b["key"]: f"{b['emoji']} {b['label']}" for b in BOARDS}
# Lists that cross every board. Never a board's own key.
FEEDS = [
    {"key": "all", "emoji": "🗞️", "label": "Every board", "about": "The latest from all of them."},
    {"key": "mine", "emoji": "🙋", "label": "Yours", "about": "Threads you started or replied in."},
    {"key": "following", "emoji": "🔔", "label": "Following", "about": "Threads you asked to be told about."},
    {"key": "saved", "emoji": "🔖", "label": "Saved", "about": "Threads you kept for later. Only you see this."},
]
FEED_KEYS = {f["key"] for f in FEEDS}
assert not KEYS & FEED_KEYS and "search" not in KEYS and all(len(k) <= 16 for k in KEYS)
SORTS = [{"key": "active", "label": "Active"}, {"key": "new", "label": "New"}, {"key": "top", "label": "Top"},
         {"key": "unanswered", "label": "No replies yet"}]
TOP_SPANS = [{"key": "week", "label": "This week", "days": 7}, {"key": "month", "label": "This month", "days": 30},
             {"key": "all", "label": "All time", "days": None}]
PAGE = 30
REPLY_MAX = 200          # replies in one read; the rest are a press away
TITLE_MAX = 120
DAILY_POSTS = 60         # threads and replies together: an abuse guard, not a plan's number
DAILY_THREADS = 10
MAX_FILES = 4
MAX_MENTIONS = 5
TELL_MAX = 200           # followers told about one reply
FOLD_AT = -5
POLL_MIN, POLL_MAX, POLL_OPTION_MAX = 2, 6, 80
POLL_DAYS = (1, 3, 7, 14)
KIND = "board_reply"
NOTE = ("Free, and it pays nothing. Boards are shown to members in your age group. Report anything that is not "
        "right; the platform owner can remove it.")
VOTE_NOTE = "Votes put the most useful things first. They are free, pay nobody and never touch a rating."
UNTOLD = "{} can't be told about this one."
GONE = "That thread is not here."
_MENTION = re.compile(r"(?<![\w.])@([A-Za-z0-9_]{3,20})\b")
_MEDIA = re.compile(r"/api/economy/media/(\d+)/[^/?#]+$")


def _bad(detail, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": detail}, status=code)


def _group(user):
    return not is_minor(user)


def _is_owner(user):
    return bool(user.is_staff or user.is_superuser)


# ---- who can see what ------------------------------------------------------

def _shown(user, blocked):
    """Every post this member may read: their age group's, not removed, nobody blocked either way, in nobody blocked's thread."""
    return (BoardPost.objects.filter(adult_group=_group(user), deleted_at__isnull=True)
            .exclude(user_id__in=blocked).exclude(parent__user_id__in=blocked))


def _visible_thread(user, pk, blocked=None):
    blocked = blocked_user_ids(user) if blocked is None else blocked
    return _shown(user, blocked).filter(pk=pk, parent__isnull=True).select_related("user").first()


def _visible_post(user, pk):
    return _shown(user, blocked_user_ids(user)).filter(pk=pk).select_related("user", "parent").first()


# ---- votes -----------------------------------------------------------------

def vote_key(pk):
    return f"board:{pk}"


def _with_score(qs):
    votes = (Reaction.objects.filter(item_id=Concat(Value("board:"), Cast(OuterRef("pk"), CharField())))
             .order_by().values("item_id").annotate(n=Sum("value")).values("n"))
    return qs.annotate(score=Coalesce(Subquery(votes, output_field=IntegerField()), 0))


def _votes(user, ids):
    """({id: net}, {id: mine}) in one query each, however many posts."""
    keys = {vote_key(i): i for i in ids}
    net = {keys[r["item_id"]]: r["n"] or 0 for r in Reaction.objects.filter(item_id__in=list(keys)).order_by()
           .values("item_id").annotate(n=Sum("value"))}
    mine = {keys[k]: v for k, v in Reaction.objects.filter(user=user, item_id__in=list(keys)).values_list("item_id", "value")}
    return net, mine


# ---- rows ------------------------------------------------------------------

def _items(p):
    return [{"type": i.get("type"), "url": i.get("url"), "title": i.get("title", "")} for i in (p.items or [])]


def _row(p, author_name, uid=None, net=None, my=None):
    gone = p.deleted_at is not None
    history = p.edit_history or []
    score = (net or {}).get(p.id, 0)
    return {"mine": p.user_id == uid and not gone, "id": p.id, "user": "" if gone else author_name, "title": p.title,
            "body": "" if gone else p.body, "at": p.created_at.isoformat(), "deleted": gone,
            "reply_to": p.reply_to_id, "items": [] if gone else _items(p),
            "score": score, "my_vote": (my or {}).get(p.id, 0), "folded": score <= FOLD_AT,
            "edited_at": p.edited_at.isoformat() if p.edited_at and not gone else None,
            "edited_by_owner": bool(any((e or {}).get("by") == "owner" for e in history)),
            "report": f"board:{p.id}"}


def _new_counts(user, ids, blocked):
    """{thread: replies by other people since this member last opened it}. A thread they never opened has no number."""
    seen = {m.thread_id: m.read_at for m in BoardMark.objects.filter(user=user, thread_id__in=ids, read_at__isnull=False)}
    out = dict.fromkeys(seen, 0)
    if seen:
        for parent, at in (BoardPost.objects.filter(parent_id__in=list(seen), deleted_at__isnull=True, created_at__gt=min(seen.values()))
                           .exclude(user=user).exclude(user_id__in=blocked).values_list("parent_id", "created_at")):
            if at > seen[parent]:
                out[parent] += 1
    return out


def _thread_rows(user, rows, blocked):
    ids = [p.id for p in rows]
    net, my = _votes(user, ids)
    fresh = _new_counts(user, ids, blocked)
    about = cards([p.about for p in rows], user, blocked)
    return [dict(_row(p, p.user.username, user.id, net, my), replies=p.replies_n, last_activity=p.last_activity_at.isoformat(),
                 board=p.board, board_label=LABEL.get(p.board, p.board), new=fresh.get(p.id, 0), pinned=p.pinned, locked=p.locked,
                 answered=p.answer_id is not None, has_poll=bool(p.poll), about=about.get(p.about)) for p in rows]


def _offset(request):
    try:
        return max(0, int(request.query_params.get("offset", 0)))
    except ValueError:
        return 0


def threads(user, key, sort="active", span="week", offset=0):
    """One page of threads on a board or one of the lists that cross them all."""
    blocked = blocked_user_ids(user)
    qs = _shown(user, blocked).filter(parent__isnull=True).select_related("user").annotate(
        replies_n=Count("replies", filter=Q(replies__deleted_at__isnull=True) & ~Q(replies__user_id__in=blocked)))
    if key in KEYS:
        qs = qs.filter(board=key)
    elif key == "mine":
        qs = qs.filter(Q(user=user) | Exists(BoardPost.objects.filter(parent=OuterRef("pk"), user=user, deleted_at__isnull=True)))
    elif key == "saved":
        qs = qs.filter(Exists(BoardMark.objects.filter(thread=OuterRef("pk"), user=user, saved=True)))
    elif key == "following":
        qs = qs.filter(Exists(BoardMark.objects.filter(thread=OuterRef("pk"), user=user, follow=True)))
    # A pinned thread leads its own board's opening list and nowhere else.
    order = ["-pinned"] if key in KEYS and sort == "active" else []
    if sort == "new":
        order += ["-created_at"]
    elif sort == "top":
        days = next(s["days"] for s in TOP_SPANS if s["key"] == span)
        if days:
            qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=days))
        qs = _with_score(qs)
        order += ["-score", "-replies_n", "-last_activity_at"]
    else:
        if sort == "unanswered":
            qs = qs.filter(replies_n=0)
        order += ["-last_activity_at"]
    rows = list(qs.order_by(*order, "-id")[offset:offset + PAGE + 1])
    return {"threads": _thread_rows(user, rows[:PAGE], blocked), "next_offset": offset + PAGE if len(rows) > PAGE else None}


# ---- writing ---------------------------------------------------------------

def clean_items(user, raw, request=None):
    """(items, problem). Only this member's own uploads, by their stable address; the kind is the file's, not the request's."""
    if not raw:
        return [], None
    if not isinstance(raw, list) or len(raw) > MAX_FILES:
        return None, f"Up to {MAX_FILES} files on a post."
    ids = []
    for it in raw:
        m = _MEDIA.search(str((it or {}).get("url", "")) if isinstance(it, dict) else "")
        if not m or int(m.group(1)) in ids:
            return None, "Add files from your device or FileZ."
        ids.append(int(m.group(1)))
    mine = {u.id: u for u in Upload.objects.filter(user=user, pk__in=ids)}
    out = []
    for i in ids:
        u = mine.get(i)
        kind = (u.content_type or "").split("/")[0] if u else ""
        if kind not in ("image", "audio", "video"):
            return None, "Boards take pictures, recordings and videos of your own."
        out.append({"upload": i, "type": kind, "url": stable_media_url(u, request), "title": u.name[:160]})
    return out, None


def clean_poll(raw):
    """(poll, problem)."""
    if not raw:
        return {}, None
    options = [" ".join(str(o).split())[:POLL_OPTION_MAX] for o in (raw.get("options") or [])] if isinstance(raw, dict) and isinstance(raw.get("options"), list) else []
    options = [o for o in options if o]
    if not POLL_MIN <= len(options) <= POLL_MAX or len({o.lower() for o in options}) != len(options):
        return None, f"A poll needs {POLL_MIN} to {POLL_MAX} different answers."
    days = raw.get("days", 7)
    if days not in POLL_DAYS or isinstance(days, bool):
        return None, f"A poll runs {', '.join(map(str, POLL_DAYS[:-1]))} or {POLL_DAYS[-1]} days."
    return {"options": options, "closes_at": (timezone.now() + timedelta(days=days)).isoformat()}, None


def _clean_title(raw):
    title = " ".join(str(raw or "").split())
    if len(title) < 3 or len(title) > TITLE_MAX:
        return None, f"Give the thread a title of 3 to {TITLE_MAX} characters."
    return title, None


def _body_problem(user, body):
    cap = catalog.over_char_limit(body, membership_for(user).tier)
    return f"Posts on your plan are up to {cap:,} characters." if cap else None


def _ceiling(user, thread):
    """The daily guard, said with nothing posted. A removed reply still counts, or deleting would reset it."""
    since = timezone.now() - timedelta(hours=24)
    today = BoardPost.objects.filter(user=user, created_at__gte=since)
    if today.count() >= DAILY_POSTS:
        n, what = DAILY_POSTS, "board posts"
    elif thread and today.filter(parent__isnull=True).count() >= DAILY_THREADS:
        n, what = DAILY_THREADS, "new threads"
    else:
        return None
    return _bad(f"That is {n} {what} in a day. It resets rolling, 24 hours after each. Nothing was posted.",
                status.HTTP_429_TOO_MANY_REQUESTS)


def _create(request, key, parent, title="", reply_to=None):
    user, d = request.user, request.data
    body = str(d.get("body", "")).strip()
    items, bad = clean_items(user, d.get("items"), request)
    poll, bad_poll = clean_poll(d.get("poll")) if parent is None else ({}, None)
    if bad or bad_poll:
        return _bad(bad or bad_poll)
    about, maker = "", None
    if parent is None and d.get("about"):
        about = str(d.get("about"))
        _, maker, bad = may_post(about, user)
        if bad:
            return _bad(bad)
    if not body and not items and not poll and not about:
        return _bad("Write something first.")
    bad = _body_problem(user, body)
    if bad:
        return _bad(bad)
    full = _ceiling(user, parent is None)
    if full:
        return full
    p = BoardPost.objects.create(board=key, user=user, parent=parent, title=title, body=body, items=items, poll=poll, about=about,
                                 reply_to=reply_to, adult_group=_group(user))
    now = timezone.now()
    if parent is not None:
        BoardPost.objects.filter(pk=parent.pk).update(last_activity_at=now)
    # Your own post never comes back to you as something new.
    BoardMark.objects.update_or_create(user=user, thread=parent or p, defaults={"read_at": now})
    untold = tell(p, parent or p, reply_to, maker)
    return Response({**_row(p, user.username, user.id), "untold": untold}, status=status.HTTP_201_CREATED)


def _may_be_told(author, ids):
    """Which of these members may hear from `author`: same age group, no block either way."""
    ids = set(ids) - {author.id}
    if not ids:
        return set()
    minors = minor_user_ids(ids)
    ids = {i for i in ids if (i in minors) == is_minor(author)}
    ids -= set(Block.objects.filter(blocker=author, blocked_id__in=ids).values_list("blocked_id", flat=True))
    return ids - set(Block.objects.filter(blocked=author, blocker_id__in=ids).values_list("blocker_id", flat=True))


def tell(p, thread, reply_to=None, maker=None):
    """Tell the people this post is for. Returns a sentence for each @name that can't be told. Never fails the post."""
    try:
        User = get_user_model()
        author, name = p.user, f"@{p.user.username}"
        words = list(dict.fromkeys(m.group(1).lower() for m in _MENTION.finditer(p.body or "")))
        named = {}
        if words:
            q = Q()
            for w in words[:MAX_MENTIONS]:
                q |= Q(username__iexact=w)
            named = {u.username.lower(): u.id for u in User.objects.filter(q, is_active=True)}
        marks = dict(BoardMark.objects.filter(thread=thread, follow__isnull=False).values_list("user_id", "follow"))
        why = {maker.id: "put your work on a board"} if maker is not None else {}
        if p.parent_id:
            for uid in [u for u, on in marks.items() if on][:TELL_MAX]:
                why[uid] = "replied in a thread you follow"
            why[thread.user_id] = "replied to your thread"
            if reply_to is not None:
                why[reply_to.user_id] = "replied to you"
            why = {u: w for u, w in why.items() if marks.get(u) is not False}
        for uid in named.values():
            why[uid] = "mentioned you"
        ok = _may_be_told(author, why)
        # Nobody hears from a thread they can't open.
        if thread.user_id != author.id:
            ok -= {b for b in ok if b != thread.user_id and Block.objects.filter(
                Q(blocker_id=b, blocked_id=thread.user_id) | Q(blocker_id=thread.user_id, blocked_id=b)).exists()}
        waiting = set(Notification.objects.filter(kind=KIND, read=False, user_id__in=ok, item_id__startswith=f"board:{thread.id}:")
                      .values_list("user_id", flat=True))
        for u in User.objects.filter(pk__in=ok - waiting, is_active=True):
            notify(u, KIND, f"{name} {why[u.id]}: {thread.title}", actor=author, item_id=f"board:{thread.id}:{p.id}")
        return [UNTOLD.format(f"@{w}") for w in words if w != author.username.lower() and named.get(w) not in ok]
    except Exception:       # telling people is never a reason to lose somebody's post
        return []


def remove(p):
    """Take a post down. A thread goes with everything in it; a reply others answered keeps its place, emptied."""
    with transaction.atomic():
        ids = [p.id] + ([] if p.parent_id else list(p.replies.values_list("id", flat=True)))
        Reaction.objects.filter(item_id__in=[vote_key(i) for i in ids]).delete()
        BoardPost.objects.filter(answer=p).update(answer=None)
        if p.parent_id and p.answers.exists():
            BoardPost.objects.filter(pk=p.pk).update(body="", items=[], edit_history=[], deleted_at=timezone.now())
        else:
            p.delete()


# ---- views -----------------------------------------------------------------

class BoardListView(APIView):
    """GET boardz/ — every board with how many threads this member's age group has on it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        counts = dict(_shown(request.user, blocked_user_ids(request.user)).filter(parent__isnull=True)
                      .order_by().values_list("board").annotate(n=Count("id")))
        return Response({"boards": [dict(b, group=b.get("group", "community"), threads=counts.get(b["key"], 0)) for b in BOARDS],
                         "feeds": FEEDS, "sorts": SORTS, "top_spans": TOP_SPANS, "note": NOTE, "vote_note": VOTE_NOTE,
                         "daily_posts": DAILY_POSTS, "title_max": TITLE_MAX, "files_max": MAX_FILES,
                         "poll": {"min": POLL_MIN, "max": POLL_MAX, "option_max": POLL_OPTION_MAX, "days": POLL_DAYS}})


class BoardView(APIView):
    """GET boardz/<key>/?sort=&span=&offset= — threads. POST {title, body, items?, poll?, about?} — start one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, key):
        if key not in KEYS and key not in FEED_KEYS:
            return _bad("No such board.", status.HTTP_404_NOT_FOUND)
        sort, span = request.query_params.get("sort", "active"), request.query_params.get("span", "week")
        if sort not in {s["key"] for s in SORTS} or span not in {s["key"] for s in TOP_SPANS}:
            return _bad("No such order.")
        return Response({"board": next(b for b in BOARDS + FEEDS if b["key"] == key), "sort": sort, "span": span, "note": NOTE,
                         **threads(request.user, key, sort, span, _offset(request))})

    def post(self, request, key):
        if key not in KEYS:
            return _bad("No such board.", status.HTTP_404_NOT_FOUND)
        title, bad = _clean_title(request.data.get("title"))
        return _bad(bad) if bad else _create(request, key, None, title)


def _poll(t, user):
    if not t.poll:
        return None
    closes = parse_datetime(t.poll.get("closes_at") or "")
    closed = bool(closes and closes <= timezone.now())
    votes = dict(t.poll_votes.order_by().values_list("choice").annotate(n=Count("id")))
    mine = t.poll_votes.filter(user=user).values_list("choice", flat=True).first()
    shown = closed or mine is not None
    return {"options": [{"text": o, "votes": votes.get(i, 0) if shown else None} for i, o in enumerate(t.poll["options"])],
            "total": sum(votes.values()), "mine": mine, "closed": closed, "closes_at": t.poll.get("closes_at"), "shown": shown,
            "note": "One vote each. You can change it until the poll closes, and nobody sees who chose what."}


class BoardThreadView(APIView):
    """GET boardz/thread/<id>/?offset= — the thread and its replies, oldest first. POST {body, items?, reply_to?} — reply.
    PATCH {saved?, follow?, answer?, pinned?, locked?}."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        user = request.user
        blocked = blocked_user_ids(user)
        t = _visible_thread(user, pk, blocked)
        if t is None:
            return _bad(GONE, status.HTTP_404_NOT_FOUND)
        offset = _offset(request)
        rows = list(t.replies.filter(adult_group=t.adult_group).exclude(user_id__in=blocked)
                    .select_related("user").order_by("created_at", "id")[offset:offset + REPLY_MAX + 1])
        more, rows = len(rows) > REPLY_MAX, rows[:REPLY_MAX]
        net, my = _votes(user, [t.id] + [r.id for r in rows])
        mark = BoardMark.objects.filter(user=user, thread=t).first()
        since = mark.read_at if mark else None
        if offset == 0:
            BoardMark.objects.update_or_create(user=user, thread=t, defaults={"read_at": timezone.now()})
            Notification.objects.filter(user=user, kind=KIND, read=False, item_id__startswith=f"board:{t.id}:").update(read=True)
        replies = [dict(_row(r, r.user.username, user.id, net, my),
                        new=bool(since and r.created_at > since and r.user_id != user.id and r.deleted_at is None)) for r in rows]
        live = {r["id"] for r in replies if not r["deleted"]}
        return Response({
            "thread": dict(_row(t, t.user.username, user.id, net, my), about=cards([t.about], user, blocked).get(t.about), pinned=t.pinned, locked=t.locked,
                           poll=_poll(t, user), answer=t.answer_id),
            "board": t.board, "board_label": LABEL.get(t.board, t.board), "replies": replies,
            "next_offset": offset + REPLY_MAX if more else None, "live": len(live),
            "people": sorted({r.user.username for r in rows if r.deleted_at is None} | {t.user.username}, key=str.lower)[:50],
            "saved": bool(mark and mark.saved), "follow": mark.follow if mark and mark.follow is not None else t.user_id == user.id,
            "moderator": _is_owner(user), "note": NOTE})

    def post(self, request, pk):
        t = _visible_thread(request.user, pk)
        if t is None:
            return _bad(GONE, status.HTTP_404_NOT_FOUND)
        if t.locked:
            return _bad("This thread is closed to new replies. Nothing was posted.", status.HTTP_409_CONFLICT)
        to = request.data.get("reply_to")
        if to in (None, "", 0) or to == t.id:
            return _create(request, t.board, t)
        r = _visible_post(request.user, to) if isinstance(to, int) and not isinstance(to, bool) else None
        if r is None or r.parent_id != t.id:
            return _bad("That reply is gone. Nothing was posted.", status.HTTP_409_CONFLICT)
        return _create(request, t.board, t, reply_to=r)

    def patch(self, request, pk):
        user, d = request.user, request.data
        t = _visible_thread(user, pk)
        if t is None:
            return _bad(GONE, status.HTTP_404_NOT_FOUND)
        for k in ("saved", "follow", "pinned", "locked"):
            if k in d and not isinstance(d[k], bool):
                return _bad(f"{k} is true or false.")
        if ("pinned" in d or "locked" in d) and not _is_owner(user):
            return _bad("Only the platform owner pins or closes a thread.", status.HTTP_403_FORBIDDEN)
        if "answer" in d:
            if t.user_id != user.id:
                return _bad("Only the person who asked can pick the answer.", status.HTTP_403_FORBIDDEN)
            a = d["answer"]
            if a is not None and not (isinstance(a, int) and not isinstance(a, bool) and _shown(user, blocked_user_ids(user)).filter(pk=a, parent=t).exists()):
                return _bad("Pick a reply in this thread.")
            t.answer_id = a
        for k in ("pinned", "locked"):
            if k in d:
                setattr(t, k, d[k])
        t.save(update_fields=["answer", "pinned", "locked"])
        marks = {k: d[k] for k in ("saved", "follow") if k in d}
        mark = (BoardMark.objects.update_or_create(user=user, thread=t, defaults=marks)[0] if marks
                else BoardMark.objects.filter(user=user, thread=t).first())
        return Response({"answer": t.answer_id, "pinned": t.pinned, "locked": t.locked, "saved": bool(mark and mark.saved),
                         "follow": mark.follow if mark and mark.follow is not None else t.user_id == user.id})


class BoardPostView(APIView):
    """PATCH boardz/post/<id>/ {title?, body?, items?} — your own post, marked edited. DELETE — take it down."""
    permission_classes = [IsAuthenticated]

    def _mine(self, request, pk):
        return BoardPost.objects.filter(pk=pk, user=request.user, deleted_at__isnull=True).select_related("user").first()

    def patch(self, request, pk):
        p, d = self._mine(request, pk), request.data
        if p is None:
            return _bad("That is not a post of yours.", status.HTTP_404_NOT_FOUND)
        was = {"body": p.body, "title": p.title, "at": timezone.now().isoformat()}
        if "title" in d and p.parent_id is None:
            title, bad = _clean_title(d["title"])
            if bad:
                return _bad(bad)
            p.title = title
        if "items" in d:
            items, bad = clean_items(request.user, d["items"], request)
            if bad:
                return _bad(bad)
            p.items = items
        if "body" in d:
            p.body = str(d["body"] or "").strip()
            # Words already up may always stay: only a longer post answers to the plan.
            bad = _body_problem(request.user, p.body) if len(p.body) > len(was["body"]) else None
            if bad:
                return _bad(bad)
        if not (p.body or p.items or p.poll or p.about):
            return _bad("Write something, or delete it instead.")
        p.edit_history = ((p.edit_history or []) + [was])[-20:]
        p.edited_at = timezone.now()
        p.save(update_fields=["title", "body", "items", "edit_history", "edited_at"])
        net, my = _votes(request.user, [p.id])
        return Response(_row(p, p.user.username, request.user.id, net, my))

    def delete(self, request, pk):
        p = self._mine(request, pk)
        if p is None:
            return Response({"deleted": False}, status=status.HTTP_404_NOT_FOUND)
        remove(p)
        return Response({"deleted": True})


class BoardVoteView(APIView):
    """POST boardz/post/<id>/vote/ {value: 1 | -1 | 0}."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        v = request.data.get("value")
        if isinstance(v, bool) or v not in (1, -1, 0):
            return _bad("A vote is up, down or cleared.")
        p = _visible_post(request.user, pk)
        if p is None:
            return _bad("That post is not here.", status.HTTP_404_NOT_FOUND)
        if p.user_id == request.user.id:
            return _bad("You can't vote on your own post.", status.HTTP_403_FORBIDDEN)
        if v:
            Reaction.objects.update_or_create(user=request.user, item_id=vote_key(p.id), defaults={"value": v})
        else:
            Reaction.objects.filter(user=request.user, item_id=vote_key(p.id)).delete()
        net, _ = _votes(request.user, [p.id])
        return Response({"id": p.id, "score": net.get(p.id, 0), "my_vote": v})


class BoardPollView(APIView):
    """POST boardz/thread/<id>/poll/ {choice}."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        t = _visible_thread(request.user, pk)
        if t is None or not t.poll:
            return _bad("That poll is not here.", status.HTTP_404_NOT_FOUND)
        c = request.data.get("choice")
        if isinstance(c, bool) or not isinstance(c, int) or not 0 <= c < len(t.poll["options"]):
            return _bad("Pick one of the answers.")
        if _poll(t, request.user)["closed"]:
            return _bad("This poll has closed. Your vote wasn't counted.", status.HTTP_409_CONFLICT)
        BoardPollVote.objects.update_or_create(user=request.user, thread=t, defaults={"choice": c})
        return Response(_poll(t, request.user))


def _snippet(body, words, size=160):
    """A run of the post's own words around the first one that matched."""
    flat = " ".join((body or "").split())
    low = flat.lower()
    at = min([i for i in (low.find(w) for w in words) if i >= 0] or [0])
    a = max(0, at - 50)
    return ("…" if a else "") + flat[a:a + size] + ("…" if len(flat) > a + size else "")


class BoardSearchView(APIView):
    """GET boardz/search/?q=&board=&offset= — threads and replies, newest first. Every word has to be there; @name is who wrote it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        words = str(request.query_params.get("q", ""))[:120].lower().split()[:8]
        names = [w[1:] for w in words if w.startswith("@") and len(w) > 1]
        words = [w for w in words if not w.startswith("@")]
        if not names and not any(len(w) > 1 for w in words):
            return Response({"results": [], "next_offset": None})
        board = request.query_params.get("board", "")
        if board and board not in KEYS:
            return _bad("No such board.")
        qs = _shown(request.user, blocked_user_ids(request.user)).filter(Q(parent__isnull=True) | Q(parent__deleted_at__isnull=True))
        if board:
            qs = qs.filter(board=board)
        for n in names:
            qs = qs.filter(user__username__iexact=n)
        for w in words:
            qs = qs.filter(Q(title__icontains=w) | Q(body__icontains=w))
        offset = _offset(request)
        rows = list(qs.select_related("user", "parent").order_by("-created_at", "-id")[offset:offset + PAGE + 1])
        return Response({"results": [{"id": p.id, "thread": p.parent_id or p.id, "title": p.parent.title if p.parent_id else p.title,
                                      "reply": bool(p.parent_id), "board": p.board, "board_label": LABEL.get(p.board, p.board),
                                      "user": p.user.username, "at": p.created_at.isoformat(), "snippet": _snippet(p.body, words)}
                                     for p in rows[:PAGE]],
                         "next_offset": offset + PAGE if len(rows) > PAGE else None})
