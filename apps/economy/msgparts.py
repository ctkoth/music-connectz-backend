"""What a message can carry, the same in a direct message and in a group chat: files, and a card for something made here.

- **Only the sender's own uploads**, named by our address for them. What is kept is the upload's id; the address is made each
  time it is read, so a request can never put somebody else's address (or a tracking picture) in front of the reader. They are
  the sender's storage and stay in their FileZ; if the file is deleted there, the message says so.
- **Pictures, sound and video open in place. Everything else is only ever a download**, by a link that runs out, and programs
  and web pages are refused: a message is the easiest way there is to get one in front of a stranger.
- **Taking a message back** (`wipe`) empties it for everybody. If somebody has already reported it the words stay on record
  for the platform owner, or taking it back would be how to beat a report.
"""
import re

from django.core import signing
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .itemcards import cards, may_post
from .media import stable_media_url
from .models import Report, Upload

MAX_FILES = 6
LINK_HOURS = 6
SALT = "messagez.file"
MEDIA = ("image", "audio", "video")
REFUSED = {"exe", "msi", "bat", "cmd", "com", "scr", "ps1", "vbs", "js", "mjs", "jar", "apk", "xapk", "dmg", "pkg", "app", "sh",
           "lnk", "reg", "hta", "html", "htm", "xhtml", "shtml", "php", "py", "iso", "img"}
RULES = {"max": MAX_FILES, "note": "Files count toward your storage and stay in your FileZ. Programs and web pages can't be sent."}
_URL = re.compile(r"/api/economy/media/(\d+)/[^/?#]+$")
WORD = {"image": "a picture", "audio": "a recording", "video": "a video", "file": "a file"}


def kind_of(u):
    k = (u.content_type or "").split("/")[0]
    # An SVG is a document that can carry a script. Fine inside an <img>, not as something to open.
    return k if k in MEDIA and "svg" not in u.content_type else "file"


def clean(user, d):
    """(items, about, problem) from a request."""
    raw, ids = d.get("items") or [], []
    if not isinstance(raw, list) or len(raw) > MAX_FILES:
        return None, "", f"Up to {MAX_FILES} files on a message. Nothing was sent."
    for it in raw:
        m = _URL.search(str(it.get("url", ""))) if isinstance(it, dict) else None
        if not m or int(m.group(1)) in ids:
            return None, "", "Add files from your device or your FileZ. Nothing was sent."
        ids.append(int(m.group(1)))
    mine = {u.id: u for u in Upload.objects.filter(user=user, pk__in=ids)} if ids else {}
    out = []
    for i in ids:
        u = mine.get(i)
        if u is None:
            return None, "", "One of those files isn't in your FileZ any more. Nothing was sent."
        if u.name.rsplit(".", 1)[-1].lower() in REFUSED:
            return None, "", f"{u.name[:60]} is a program or a web page, and those can't be sent. Nothing was sent."
        out.append({"upload": i, "type": kind_of(u), "title": u.name[:160]})
    about = str(d.get("about") or "")[:80]
    if about and may_post(about, user)[2]:
        return None, "", "That can't be sent: it's private, gone, or not yours to pass on."
    return out, about, None


def summary(m):
    """One line for a list, a notice or an email."""
    if m.deleted_at:
        return "Message deleted"
    if m.body:
        return m.body
    items = m.items or []
    if len(items) > 1:
        return f"Sent {len(items)} files"
    if items:
        return f"Sent {WORD.get(items[0].get('type'), 'a file')}"
    return "Sent something made here" if m.about else ("Sent a recording" if getattr(m, "media_url", "") else "")


def lookup(messages, user, request, blocked=None):
    """Everything the parts of these messages need, in one query a kind however many messages."""
    live = [m for m in messages if not m.deleted_at]
    ids = {i["upload"] for m in live for i in (m.items or [])}
    ups = {u.id: u for u in Upload.objects.filter(pk__in=ids)} if ids else {}
    return {"ups": ups, "cards": cards([m.about for m in live if m.about], user, blocked), "request": request}


def parts(m, found):
    """{"items", "about"} as the screen draws them."""
    if m.deleted_at:
        return {"items": [], "about": None}
    items = []
    for i in m.items or []:
        u = found["ups"].get(i["upload"])
        if u is None or u.missing_since:
            items.append({"type": i["type"], "title": i["title"], "gone": True})
            continue
        row = {"type": i["type"], "title": u.name[:160], "size": u.size_bytes, "url": stable_media_url(u, found["request"])}
        if i["type"] == "file":
            row["url"] = found["request"].build_absolute_uri(reverse("economy-message-file", args=[signing.dumps(u.pk, salt=SALT)]))
        items.append(row)
    about = None
    if m.about:
        about = found["cards"].get(m.about) or {"gone": True, "title": "Something you can't open: it's private or gone."}
    return {"items": items, "about": about}


class MessageAttachView(APIView):
    """GET messages/attach/?q= — what you already made or uploaded, to put on a message: {things: [cards], files: [uploads]}."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .itemcards import made_by
        words = str(request.query_params.get("q") or "").lower().split()[:6]
        hit = lambda *t: all(w in " ".join(t).lower() for w in words)  # noqa: E731
        things = [c for c in made_by(request.user, 60 if words else 12) if hit(c["title"], c["label"])]
        ups = Upload.objects.filter(user=request.user, missing_since__isnull=True).order_by("-id")
        for w in words:
            ups = ups.filter(name__icontains=w)
        files = [{"type": kind_of(u), "title": u.name[:160], "size": u.size_bytes, "url": stable_media_url(u, request)}
                 for u in ups[:60] if u.name.rsplit(".", 1)[-1].lower() not in REFUSED]
        return Response({"things": things[:80], "files": files[:40], "max": MAX_FILES})


def wipe(m, ref):
    """Take a message back for everybody. `ref` is what a report on it would be filed under."""
    m.deleted_at, m.pinned_at = timezone.now(), None
    fields = ["deleted_at", "pinned_at"]
    if not Report.objects.filter(item_id=ref).exists():
        m.body, m.items, m.about, m.edit_history = "", [], "", []
        fields += ["body", "items", "about", "edit_history"]
        if hasattr(m, "media_url"):
            m.media_url = m.media_type = ""
            fields += ["media_url", "media_type"]
    m.save(update_fields=fields)
    m.reactions.all().delete()


class MessageFileView(APIView):
    """A file somebody was sent, by a link signed for it. Always a download: nothing a member sent is ever run as a page of ours."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        from .narrator import ranged
        try:
            u = Upload.objects.get(pk=signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600))
        except signing.BadSignature:
            return Response({"detail": "That link has run out. Open the chat again."}, status=status.HTTP_403_FORBIDDEN)
        except Upload.DoesNotExist:
            return Response({"detail": "That file isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
        name = "".join(c if c.isascii() and (c.isalnum() or c in " -_.") else "_" for c in u.name).strip()[:120] or "file"
        saves_as, kind = f'attachment; filename="{name}"', "application/octet-stream"
        if getattr(u.file.storage, "bucket_name", None):
            return HttpResponseRedirect(u.file.storage.url(u.file.name, expire=3600, parameters={
                "ResponseContentDisposition": saves_as, "ResponseContentType": kind}))
        try:
            r = ranged(request, u.file.storage.open(u.file.name), u.size_bytes, kind)
        except Exception:  # noqa: BLE001
            return Response({"detail": "That file isn't here any more."}, status=status.HTTP_404_NOT_FOUND)
        if r.status_code < 400:
            r["Content-Disposition"], r["Cache-Control"], r["X-Content-Type-Options"] = saves_as, "private, no-store", "nosniff"
        return r
