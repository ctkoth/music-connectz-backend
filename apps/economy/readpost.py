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
* **It never carries the other person's recording**, and it does not tag them: naming a stranger's work next to a number
  is allowed, notifying them about it is not ours to do on a member's behalf. The post links the original when it is a
  YouTube address (rebuilt from the id) or a PostZ post (its own page).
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

SALT = "mcz.readpost"
MAX_AGE = 24 * 60 * 60

LINE = "A read of somebody else's track — scored by the AI coach. Not my own performance."
NOTE = ("It says in the post that this is an AI read of somebody else's track and not your own performance. It carries "
        "no recording and doesn't tag them. It isn't saved to your progress, and posting it can't touch your scores.")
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
        post, _info, err = create_post(request.user, {"title": title, "description": description,
                                                      "genre": snap.get("genre") or "", "visibility": vis})
        if err:
            body, code = err
            return Response(body, status=code)
        base = (getattr(settings, "FRONTEND_URL", "") or "https://musicconnectz.net").rstrip("/")
        return Response({"post_id": post.pk, "url": f"/p/{post.pk}", "link": f"{base}/p/{post.pk}"},
                        status=status.HTTP_201_CREATED)
