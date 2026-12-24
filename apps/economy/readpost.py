"""Post this read — the coach's read of SOMEBODY ELSE'S track, as a post.

A reference listen, a Radar read and a linked YouTube video are the coach listening to a performance that is not the
member's. They are deliberately recorded as nothing of the member's (no TakeScore, no XP, no history), which meant the
read had nowhere to go: a member who paid for one to show the person it is about (a singer on Reddit, a friend) had no
way to post it, and a door that is not there is a dead end the member only finds after paying.

The answer is NOT to store the read as a take. It is a SIGNED SNAPSHOT: when the read is made the server signs the few
fields a post needs (score, verdict, what it does well, where it came from, who ran it), and the post is built from that
token and nothing else. So:

* **A request cannot carry a score the coach did not give** — the token is the only source, signed with the Django secret,
  good for a day, and bound to the member and the coach that made it (the lookshare pattern).
* **The post says what it is**, in the post: "A read of somebody else's track — scored by the AI coach. Not my own
  performance." Nobody reads it as the member's own score, and nothing of the member's is measured by posting it.
* **The track rides with it only when the member ticks it** (`include_track`, Corey: post other people's tracks with
  their read, so friends come and join). Two sources, two rules:
    - another member's PUBLIC post: the server takes the recording off that post itself. Never a members-only or private
      one, never a minor's. The maker is told, can delete the repost, and it loses the track the moment their original
      is deleted or stops being public.
    - a file the member attached: their own upload, and only with "I have their OK to post this" ticked (the terms say
      you need the rights to what you post). Without the tick nothing is posted.
  A YouTube read links the video, as before.
* **The post is marked Not my work** (`Post.not_mine`): it carries the disclaimer, no score of the poster's and no
  royalty. A members-only join still pays the poster (Corey: whoever owns the content).
* **Free; one of the day's submissions** (through `postz.create_post`, one path), and the preview shows the exact text
  before the press, so what it says is what it says.

The read stays unsaved: nothing here writes a row but the post the member chooses to make.
"""
from django.conf import settings
from django.core import signing
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .instruments import profile_for_app
from .models import RESTRICTED_JOIN_REWARD_SPINAZ

SALT = "mcz.readpost"
MAX_AGE = 24 * 60 * 60

LINE = "A read of somebody else's track — scored by the AI coach. Not my own performance."
NOTE = ("It says in the post that this is an AI read of somebody else's track and not your own performance. It doesn't tag them, and it is "
        "marked Not my work: it earns you no royalty. It isn't saved to your progress, and posting it "
        "can't touch your scores.")
PERMISSION_LABEL = "I have their OK to post this track"
SHARED = "shared"          # Post.derived["kind"]: a repost of another member's public track
DOOR_NOTE = ("Post the coach's read of this track — to show the person it is about, or anyone. Free. You see exactly what "
             "it will say first, and it counts as one of today's submissions.")


def _clip(v, n):
    return " ".join(str(v or "").replace("<", "").replace(">", "").split())[:n]


def snapshot(user, app_key, payload, source):
    """The signed fields a post is built from, or None when the read has no score to post."""
    score = (payload or {}).get("score")
    if isinstance(score, bool) or not isinstance(score, int):
        return None
    strengths = [_clip(x, 160) for x in ((payload or {}).get("strengths") or [])[:3] if _clip(x, 160)]
    src = {"kind": str(source.get("kind") or "file")[:8],
           "label": _clip(source.get("label"), 80), "url": str(source.get("url") or "")[:200],
           "author": _clip(source.get("author"), 60), "post_id": int(source.get("post_id") or 0) or None,
           "title": _clip(source.get("title"), 80)}
    return {"u": user.pk, "app": app_key, "score": score, "exact": (payload or {}).get("score_exact"),
            "verdict": _clip((payload or {}).get("verdict"), 400), "strengths": strengths,
            "genre": _clip((payload or {}).get("genre"), 60), "src": src}


def door(user, app_key, payload, source):
    """The `exports` entry a reference / Radar result carries, or None when there is nothing to post."""
    snap = snapshot(user, app_key, payload, source)
    if snap is None:
        return None
    return {"key": "post_read", "kind": "post_read", "label": "Post this read", "tab": "postz", "target": "",
            "token": signing.dumps(snap, salt=SALT), "carry": {}, "cost": None, "note": DOOR_NOTE}


def _open(user, app_key, token):
    try:
        snap = signing.loads(str(token or ""), salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return None
    if not isinstance(snap, dict) or snap.get("u") != user.pk or snap.get("app") != app_key:
        return None
    return snap


def track_of(src_post):
    """(url, "audio"|"video") of a post's recording, or ("", "")."""
    items = [(src_post.media_url, src_post.media_type)]
    items += [(i.get("url"), i.get("type")) for i in (src_post.items or []) if isinstance(i, dict)]
    for url, kind in items:
        kind = str(kind or "").split("/")[0]
        if url and kind in ("audio", "video"):
            return str(url)[:500], kind
    return "", ""


def source_track(user, post_id):
    """(post, url, kind, why_not) for reposting another member's track."""
    from .models import Post, is_minor
    p = Post.objects.select_related("author").filter(pk=post_id or 0).first()
    if p is None or p.visibility != "public":
        return None, "", "", "Only a public post's track can go with it. The post will link to it instead."
    if p.not_mine:
        return None, "", "", "That post is itself somebody else's track, so it isn't copied again."
    if is_minor(p.author):
        return None, "", "", "Their track stays on their own post. The post will link to it instead."
    url, kind = track_of(p)
    if not url:
        return None, "", "", "That post has no recording to include."
    return p, url, kind, ""


def track_offer(user, snap):
    """What the screen may offer: the recording to go with the read, or the reason it can't."""
    src = snap.get("src") or {}
    kind = src.get("kind")
    if kind == "post":
        post, _url, _kind, why = source_track(user, src.get("post_id"))
        return {"kind": "post", "available": post is not None, "needs_permission": False,
                "note": why or f"Their track plays in your post. @{post.author.username} is told and can remove it."}
    if kind == "file":
        return {"kind": "file", "available": True, "needs_permission": True, "permission_label": PERMISSION_LABEL,
                "note": "The file is saved as one of your uploads, counts toward your storage, and plays in the post."}
    return {"kind": kind, "available": False, "needs_permission": False, "note": "The post links the video."}


def withdraw(source):
    """Take the recording back off every repost of `source` (deleted, or no longer public)."""
    from .models import Post
    Post.objects.filter(derived__kind=SHARED, derived__id=source.pk).update(media_url="", media_type="")


def _on_delete(sender, instance, **kwargs):
    withdraw(instance)


def _on_save(sender, instance, created=False, update_fields=None, **kwargs):
    if created or instance.visibility == "public":
        return
    if update_fields is None or "visibility" in update_fields:
        withdraw(instance)


def connect():
    """The maker's own delete, or making the post non-public, takes the track off every repost."""
    from django.db.models.signals import post_save, pre_delete
    from .models import Post
    pre_delete.connect(_on_delete, sender=Post, dispatch_uid="mcz_readpost_delete")
    post_save.connect(_on_save, sender=Post, dispatch_uid="mcz_readpost_save")


def text_of(snap, label):
    """(title, description) — built only from the signed snapshot."""
    src = snap.get("src") or {}
    shown = snap.get("exact") if isinstance(snap.get("exact"), (int, float)) and not isinstance(snap.get("exact"), bool) else snap["score"]
    title = f"{label} read of somebody else's track · {shown}/10"
    lines = [LINE]
    if snap.get("genre"):
        lines.append(snap["genre"])
    where = ""
    if src.get("kind") == "post" and src.get("title"):
        where = f"The track: “{src['title']}” by {src.get('author') or 'another member'}"
    elif src.get("kind") == "link" and src.get("url"):
        where = f"The track: {src['url']}"
    elif src.get("label"):
        where = f"The track: {src['label']}"
    if where:
        lines.append(where)
    if snap.get("verdict"):
        lines += ["", snap["verdict"]]
    if snap.get("strengths"):
        lines += ["", "What it does well:"] + [f"· {x}" for x in snap["strengths"]]
    return title, "\n".join(lines).strip()


class ReadPostView(APIView):
    """/api/<key>/read/post/ — GET ?token= previews the post; POST {token, visibility} makes it."""
    permission_classes = [IsAuthenticated]
    app_key = "singz"

    def _snap(self, request, token):
        return _open(request.user, self.app_key, token)

    def get(self, request):
        from .models import submission_cap_for, submissions_used_today
        snap = self._snap(request, request.query_params.get("token"))
        if snap is None:
            return Response({"detail": "That read has expired — run it again to post it. (Nothing here was charged.)"},
                            status=status.HTTP_404_NOT_FOUND)
        label = profile_for_app(self.app_key)["label"]
        title, description = text_of(snap, label)
        return Response({"title": title, "description": description, "source": snap.get("src"),
                         "track": track_offer(request.user, snap),
                         "join_reward_spinaz": RESTRICTED_JOIN_REWARD_SPINAZ,
                         "submissions": {"used": submissions_used_today(request.user),
                                         "cap": submission_cap_for(request.user)},
                         "note": NOTE})

    def post(self, request):
        from .postz import create_post
        d = request.data or {}
        snap = self._snap(request, d.get("token"))
        if snap is None:
            return Response({"detail": "That read has expired — run it again to post it."},
                            status=status.HTTP_404_NOT_FOUND)
        vis = str(d.get("visibility") or "public").lower()
        if vis not in ("public", "restricted"):
            vis = "public"
        label = profile_for_app(self.app_key)["label"]
        title, description = text_of(snap, label)
        body = {"title": title, "description": description, "genre": snap.get("genre") or "", "visibility": vis,
                "not_mine": True}
        source = None
        if str(d.get("include_track") or "").lower() in ("1", "true", "yes", "on"):
            src = snap.get("src") or {}
            if src.get("kind") == "post":
                source, url, kind, why = source_track(request.user, src.get("post_id"))
                if source is None:
                    return Response({"detail": why}, status=status.HTTP_409_CONFLICT)
            elif src.get("kind") == "file":
                if str(d.get("permission") or "").lower() not in ("1", "true", "yes", "on"):
                    return Response({"detail": f"Tick \u201c{PERMISSION_LABEL}\u201d to include the track. "
                                               "Nothing was posted."}, status=status.HTTP_400_BAD_REQUEST)
                from .crosspost import upload_behind
                url = str(d.get("media_url") or "")[:500]
                up = upload_behind(url, [request.user])
                kind = str(getattr(up, "content_type", "") or "").split("/")[0]
                if up is None or kind not in ("audio", "video"):
                    return Response({"detail": "Attach the track from your own uploads. Nothing was posted."},
                                    status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({"detail": "This read has no track to include."},
                                status=status.HTTP_400_BAD_REQUEST)
            body["media_url"], body["media_type"] = url, kind
        post, _info, err = create_post(request.user, body)
        if err:
            refused, code = err
            return Response(refused, status=code)
        if source is not None:
            post.derived = {"id": source.pk, "kind": SHARED, "title": source.title[:160],
                            "author": source.author.username, "author_id": source.author_id}
            post.save(update_fields=["derived"])
            from .models import notify
            notify(source.author, "system",
                   f"@{request.user.username} posted your track \u201c{source.title[:80]}\u201d with a coach read. "
                   "Open it — you can remove it.", actor=request.user, item_id=f"post:{post.pk}")
        base = (getattr(settings, "FRONTEND_URL", "") or "https://musicconnectz.net").rstrip("/")
        return Response({"post_id": post.pk, "url": f"/p/{post.pk}", "link": f"{base}/p/{post.pk}"},
                        status=status.HTTP_201_CREATED)
