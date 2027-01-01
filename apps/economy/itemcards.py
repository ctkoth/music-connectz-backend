"""What a member-made thing is called, who made it and where it opens: one small card for any `<kind>:<ref>`.

BoardZ puts one on a thread, and the social bar hands one to "Send to any app", so a battle, a playlist, a score, a shared
picture or a beat can go wherever a post can. A card is only ever for something with a page of its own that the person asking
may open; anything else has no card, whatever the reason. One query a kind, however many cards.
"""
from .models import Battle, BeatZ, MerchItem, NoteShare, Opportunity, Playlist, Post, ScoreShare, SharedItem, blocked_user_ids, can_view_post, is_minor

LABEL = {"post": "Post", "score": "Coach score", "battle": "Battle", "playlist": "Playlist", "shared": "Shared piece", "beat": "Beat", "job": "Opportunity",
         "lesson": "Recorded lesson", "offer": "Live lesson", "note": "Note", "merch": "For sale"}
PATH = {"post": "/p/{}", "score": "/s/{}", "battle": "/b/{}", "playlist": "/pl/{}", "shared": "/x/{}", "beat": "/beat?b={}", "job": "/opportunitie?o={}",
        "lesson": "/l/c{}", "offer": "/l/{}", "note": "/n/{}", "merch": "/merch?i={}"}
ITEM_MAX = 80


def _ints(refs):
    return [int(r) for r in refs if r.isdigit() and len(r) < 12]


def _posts(refs, user):
    # `Post.objects` leaves anonymous posts out, so one can never be named here.
    return {str(p.id): (p.author, p.title) for p in Post.objects.filter(pk__in=_ints(refs)).select_related("author") if can_view_post(p, user)}


def _scores(refs, user):
    from .instruments import INSTRUMENTS
    out = {}
    for s in ScoreShare.objects.filter(token__in=refs).select_related("user"):
        exact = (s.payload or {}).get("score_exact")
        n = f"{exact:.1f}" if isinstance(exact, (int, float)) else s.score
        out[s.token] = (s.user, f"{n}/10 from {INSTRUMENTS.get(s.app_key, {}).get('label') or 'the AI coach'}")
    return out


def _battles(refs, user):
    return {str(b.id): (b.host, b.title or "A battle") for b in Battle.objects.filter(pk__in=_ints(refs)).select_related("host")}


def _playlists(refs, user):
    return {str(p.id): (p.owner, p.title) for p in Playlist.objects.filter(pk__in=_ints(refs)).exclude(visibility="private").select_related("owner")}


def _shared(refs, user):
    from .sharez import LABEL as WHAT
    return {s.token: (s.owner, f"A {WHAT.get(s.kind, 'piece')}") for s in SharedItem.objects.filter(token__in=refs).select_related("owner")}


def _beats(refs, user):
    return {str(b.id): (b.producer, b.title) for b in BeatZ.objects.filter(pk__in=_ints(refs), listed=True).select_related("producer")}


def _jobs(refs, user):
    from .opportunitiez import live, shown_to
    return {str(o.id): (o.owner, o.title) for o in shown_to(live().filter(pk__in=_ints(refs)), user).select_related("owner")}


def _lessons(refs, user):
    from apps.lessonz.models import VIS_PUBLIC, LessonPost
    return {str(p.id): (p.teacher, p.title) for p in LessonPost.objects.filter(pk__in=_ints(refs), is_active=True, visibility=VIS_PUBLIC).select_related("teacher")}


def _offers(refs, user):
    from apps.lessonz.models import LessonOffer
    return {str(o.id): (o.teacher, o.title) for o in LessonOffer.objects.filter(pk__in=_ints(refs), is_active=True).select_related("teacher")}


def _notes(refs, user):
    return {n.token: (n.owner, n.title) for n in NoteShare.objects.filter(token__in=refs, work__trashed_ms__isnull=True).select_related("owner")}


def _merch(refs, user):
    from .merch import on_sale
    return {str(i.id): (i.seller, i.title) for i in on_sale().filter(pk__in=_ints(refs)).select_related("seller")}


_READ = {"post": _posts, "score": _scores, "battle": _battles, "playlist": _playlists, "shared": _shared, "beat": _beats, "job": _jobs,
         "lesson": _lessons, "offer": _offers, "note": _notes, "merch": _merch}


def _found(items, user):
    by_kind = {}
    for it in set(items):
        kind, _, ref = str(it or "").partition(":")
        if kind in _READ and ref and len(it) <= ITEM_MAX:
            by_kind.setdefault(kind, []).append(ref)
    return {f"{k}:{ref}": got for k, refs in by_kind.items() for ref, got in _READ[k](refs, user).items()}


def cards(items, user, blocked=None):
    """{item: card} for the ones this member may open."""
    found = _found([i for i in items if i], user)
    if not found:
        return {}
    blocked = blocked_user_ids(user) if blocked is None else blocked
    out = {}
    for item, (maker, title) in found.items():
        if maker is not None and maker.id in blocked:
            continue
        kind, _, ref = item.partition(":")
        out[item] = {"item": item, "kind": kind, "label": LABEL[kind], "title": (title or "Untitled")[:160],
                     "by": maker.username if maker else "", "path": PATH[kind].format(ref)}
    return out


def may_post(item, user):
    """(card, maker, problem) for putting `item` in front of a board. The same answer for gone, blocked and the other age group:
    a board must not say which."""
    no = "That can't go on a board: it's private, gone, or not yours to pass on."
    found = _found([item], user).get(item)
    if not found:
        return None, None, no
    maker = found[0]
    if item.startswith("post:") and Post.objects.filter(pk=int(item[5:]), visibility="private").exists():
        return None, None, "That post is private, so nobody on a board could open it."
    if maker is not None and maker.id != user.id and is_minor(maker) != is_minor(user):
        return None, None, no
    card = cards([item], user).get(item)
    return (card, maker, None) if card else (None, None, no)


def made_by(user, n=12):
    """Cards for the newest things this member made that somebody else can open, newest of each kind first."""
    from apps.lessonz.models import LessonOffer, LessonPost
    rows = [("post", Post.objects.filter(author=user).exclude(visibility="private"), "pk"), ("score", ScoreShare.objects.filter(user=user), "token"),
            ("beat", BeatZ.objects.filter(producer=user), "pk"), ("playlist", Playlist.objects.filter(owner=user), "pk"),
            ("battle", Battle.objects.filter(host=user), "pk"), ("lesson", LessonPost.objects.filter(teacher=user), "pk"),
            ("offer", LessonOffer.objects.filter(teacher=user), "pk"), ("job", Opportunity.objects.filter(owner=user), "pk"),
            ("shared", SharedItem.objects.filter(owner=user), "token"), ("note", NoteShare.objects.filter(owner=user), "token"),
            ("merch", MerchItem.objects.filter(seller=user, active=True), "pk")]
    items = [f"{kind}:{ref}" for kind, qs, field in rows for ref in qs.order_by("-pk").values_list(field, flat=True)[:n]]
    found = cards(items, user)
    return [found[i] for i in items if i in found]
