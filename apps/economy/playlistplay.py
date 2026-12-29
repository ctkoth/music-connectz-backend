"""What a playlist needs to be PLAYED, found, kept and copied (playlistz.py holds the lists themselves).

- **`play` is what a row sounds like**, worked out here so no screen guesses: our own files first (every song of an album), a
  video if there is no sound file, else the provider's own player built by `widgetz` from an id in the link. A row nothing can
  play carries `play: []` and the player steps over it. A file known to be lost is never offered.
- **One batch for a whole list** (`rows`): ratings, link counts and lost files used to be a query or two a track.
- **A link names itself** (`name_for`): asked of three fixed addresses about a track address WE rebuild, so a member can never
  point this server anywhere. A title that can't be read is left blank, never guessed.
- **Keeping a playlist is a bookmark**: private to whoever kept it, shown as a number, pays nothing.
"""
import json
import re
from urllib.parse import urlparse

import requests
from django.db.models import Count, Q

from .crosspost import take_state_for
from .models import (
    LinkCounter, Playlist, PlaylistItem, PlaylistSave, blocked_user_ids, can_view_post, item_rating_medians,
)
from .postz import media_slots
from .widgetz import _internal_for, _player_for

WINDOW = 300          # how many playlists are looked through at once
PAGE = 30
ART = 4               # pictures in a cover made from the tracks
SORTS = ("new", "rated", "kept")
NAME_TIMEOUT = 4
NAME_BYTES = 64 * 1024
# The provider's own player goes on by itself when it can say a track ended.
SAYS_WHEN_DONE = ("youtube", "soundcloud")


# ---- What a row plays -------------------------------------------------------
def _frame(url):
    spec = _player_for(url)
    if not spec:
        return None
    out = {"kind": "frame", "provider": spec["provider"], "label": spec["label"], "src": spec["src"],
           "says_when_done": spec["provider"] in SAYS_WHEN_DONE}
    out.update({k: spec[k] for k in ("height", "aspect") if k in spec})
    return out


def plays_of(post, missing=None):
    """Everything this post plays, in its own order. `missing` is take_state_for's answer for it."""
    lost = (missing or {}).get("kind") if (missing or {}).get("missing") else ""
    found = {"audio": [], "video": []}
    seen = set()
    for kind, url, title in [(post.media_type, post.media_url, "")] + [
            ((i.get("type") or "").lower(), i.get("url"), i.get("title")) for i in (post.items or []) if isinstance(i, dict)]:
        if kind in found and url and url not in seen:
            seen.add(url)
            found[kind].append({"kind": kind, "src": url, "title": str(title or "")[:160]})
    if lost in found and found[lost]:
        found[lost].pop(0)
    if found["audio"] or found["video"]:
        return found["audio"] or found["video"][:1]
    for n, e in enumerate(post.embeds or []):
        if isinstance(e, dict) and e.get("url") and e.get("type"):
            f = {"kind": "frame", "provider": e["type"], "label": str(e.get("title") or e["type"])[:80], "src": e["url"],
                 "says_when_done": e["type"] in SAYS_WHEN_DONE, "index": n}      # `index`: a listen is reported to embedplays
            f.update({k: e[k] for k in ("height", "aspect") if e.get(k)})
            return [f]
    return []


def lookup(items):
    """Everything `item_dict` needs about these rows, in a fixed number of queries."""
    posts = {i.post_id: i.post for i in items if i.post_id and i.post}
    urls = {i.url for i in items if i.kind == PlaylistItem.KIND_LINK and i.url}
    counters = {}
    for c in LinkCounter.objects.filter(url__in=urls).order_by("pk") if urls else []:
        counters.setdefault(c.url, c)
    return {
        "ratings": item_rating_medians([f"post:{i}" for i in posts]),
        "counters": counters,
        "takes": take_state_for([(p, media_slots(p)) for p in posts.values()]) if posts else {},
    }


# ---- Lists of playlists -----------------------------------------------------
def card_facts(lists, user):
    """Counts, keeps, collaborators, ratings and pictures for a page of playlists: a fixed number of queries."""
    ids = [p.id for p in lists]
    facts = {i: {"count": 0, "posts": 0, "kept": 0, "saved": False, "people": [], "art": []} for i in ids}
    if not ids:
        return facts
    for pid, kind, n in PlaylistItem.objects.filter(playlist_id__in=ids).values_list("playlist_id", "kind").annotate(n=Count("id")).order_by():
        facts[pid]["count"] += n
        if kind == PlaylistItem.KIND_POST:
            facts[pid]["posts"] += n
    for pid, n in PlaylistSave.objects.filter(playlist_id__in=ids).values_list("playlist_id").annotate(n=Count("id")).order_by():
        facts[pid]["kept"] = n
    if getattr(user, "is_authenticated", False):
        for pid in PlaylistSave.objects.filter(playlist_id__in=ids, user=user).values_list("playlist_id", flat=True):
            facts[pid]["saved"] = True
    from .models import PlaylistCollaborator
    for pid, name in PlaylistCollaborator.objects.filter(playlist_id__in=ids).values_list("playlist_id", "user__username"):
        facts[pid]["people"].append(name)
    for i in (PlaylistItem.objects.filter(playlist_id__in=ids, kind=PlaylistItem.KIND_POST, post__isnull=False, position__lte=24)
              .select_related("post")):
        art = facts[i.playlist_id]["art"]
        if len(art) < ART and can_view_post(i.post, user):
            pic = media_slots(i.post).get("image")
            if pic and pic not in art:
                art.append(pic)
    ratings = item_rating_medians([p.item_key for p in lists])
    for p in lists:
        facts[p.id]["rating"] = ratings.get(p.item_key)
    return facts


def find(user, q="", sort="new", offset=0):
    """(page of playlists other people made, offset of the next page or None). Empty ones are left out: there is nothing to play."""
    qs = (Playlist.objects.select_related("owner").exclude(visibility="private").exclude(owner=user)
          .exclude(owner_id__in=blocked_user_ids(user)).filter(items__isnull=False))
    for w in q.split()[:6]:
        if w.startswith("@") and len(w) > 1:
            qs = qs.filter(owner__username__istartswith=w[1:])
            continue
        # A track's name is searched only while the track itself may be read: the row keeps the title of a post made private.
        qs = qs.filter(Q(title__icontains=w) | Q(description__icontains=w) | Q(owner__username__iexact=w)
                       | Q(items__kind=PlaylistItem.KIND_LINK, items__title__icontains=w)
                       | Q(items__kind=PlaylistItem.KIND_LINK, items__artist__icontains=w)
                       | Q(items__post__visibility__in=("public", "restricted"), items__title__icontains=w))
    ids = list(qs.order_by("-updated_at", "-id").values_list("id", flat=True).distinct()[:WINDOW])
    rows = {p.id: p for p in Playlist.objects.select_related("owner").filter(id__in=ids)}
    lists = [rows[i] for i in ids if i in rows]
    if sort == "rated":
        med = item_rating_medians([p.item_key for p in lists])
        lists.sort(key=lambda p: med.get(p.item_key) or 0, reverse=True)
    elif sort == "kept":
        n = dict(PlaylistSave.objects.filter(playlist_id__in=ids).values_list("playlist_id").annotate(n=Count("id")).order_by())
        lists.sort(key=lambda p: n.get(p.id, 0), reverse=True)
    nxt = offset + PAGE
    return lists[offset:nxt], (nxt if nxt < len(lists) else None)


# ---- Links ------------------------------------------------------------------
def our_post_id(url):
    """The post a pasted /p/<id> address is, or None. It goes in as the post, with the post's own rules."""
    at = _internal_for(url)
    return int(at["key"]) if at and at["kind"] == "post" and str(at["key"]).isdigit() and len(str(at["key"])) < 12 else None


def _ask(url):
    """(where to ask, the address asked about) for a link we can name, rebuilt from its own parts."""
    spec = _player_for(url)
    if not spec:
        return None
    if spec["provider"] == "youtube":
        return "https://www.youtube.com/oembed", "https://www.youtube.com/watch?v=" + spec["src"].rsplit("/", 1)[-1]
    if spec["provider"] == "spotify":
        return "https://open.spotify.com/oembed", "https://open.spotify.com/" + "/".join(spec["src"].split("/")[-2:])
    if spec["provider"] == "soundcloud":
        return "https://soundcloud.com/oembed", "https://soundcloud.com" + urlparse(url).path
    return None


def name_for(url):
    """(title, artist) as the provider itself gives them, or blanks. Never raises."""
    ask = _ask(url)
    if not ask:
        return "", ""
    try:
        with requests.get(ask[0], params={"url": ask[1], "format": "json"}, timeout=NAME_TIMEOUT, stream=True,
                          allow_redirects=False, headers={"User-Agent": "MusicConnectZ/1"}) as r:
            if r.status_code != 200:
                return "", ""
            raw = b""
            for chunk in r.iter_content(16 * 1024):
                raw += chunk
                if len(raw) > NAME_BYTES:
                    return "", ""
        d = json.loads(raw)
    except (requests.RequestException, ValueError):
        return "", ""
    if not isinstance(d, dict):
        return "", ""

    def words(v):
        return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""
    title, artist = words(d.get("title")), words(d.get("author_name"))
    if artist and title.endswith(f" by {artist}"):         # how SoundCloud words it
        title = title[: -len(f" by {artist}")]
    return title[:200], re.sub(r" - Topic$", "", artist)[:160]
