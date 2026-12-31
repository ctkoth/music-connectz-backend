"""The files of a recorded lesson, and who may open them.

Unlocking one used to show an ID number: there was no file, no player, and no money moved. A lesson is one or more parts now, in
the order the teacher put them: videos, recordings, PDFs, pictures.

- **A part is not an `Upload`**, because the media address opens any upload for whoever has its name. It leaves by a link signed
  for that one file, good for `LINK_HOURS`, given to the teacher, to whoever unlocked it, and to anybody for a part marked free.
- **What it is is read from its first bytes**, never its name, and it is only ever served as one of the types below.
- It counts as the teacher's storage, and one file is up to what their plan takes.
- **What somebody paid for stays**: once a lesson is sold, its parts can be added to, renamed and moved, not taken out.
"""
import logging
import os

from django.core import signing
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LessonPart, LessonPartDone, LessonPost, LessonPostPurchase

log = logging.getLogger(__name__)
SALT = "lessonz.part"
LINK_HOURS = 6
MAX_PARTS = 60          # the page's bound, not a plan's


def sniff(head):
    """(kind, mime, ext) from a file's first bytes, or None."""
    if head[4:8] == b"ftyp":
        return ("audio", "audio/mp4", ".m4a") if head[8:11] == b"M4A" else ("video", "video/mp4", ".mp4")
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video", "video/webm", ".webm"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06):
        return "audio", "audio/mpeg", ".mp3"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio", "audio/wav", ".wav"
    if head[:4] == b"OggS":
        return "audio", "audio/ogg", ".ogg"
    if head[:4] == b"fLaC":
        return "audio", "audio/flac", ".flac"
    if head[:5] == b"%PDF-":
        return "pdf", "application/pdf", ".pdf"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image", "image/png", ".png"
    if head[:3] == b"\xff\xd8\xff":
        return "image", "image/jpeg", ".jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "image/webp", ".webp"
    return None


def link(part, request):
    return request.build_absolute_uri(reverse("lessonz-part-open", args=[signing.dumps(part.pk, salt=SALT)]))


def part_dict(p, request, opened, done=()):
    return {"id": p.id, "title": p.title, "kind": p.kind, "seconds": p.seconds, "size_bytes": p.size_bytes, "free": p.free,
            "done": p.id in done, "url": link(p, request) if opened or p.free else None}


class PartsView(APIView):
    """POST posts/<id>/parts/ {file, title, seconds, free} · PATCH .../parts/ {order: [ids]}"""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        from .views import AdultVerifiedOnly
        return [AdultVerifiedOnly()]

    def post(self, request, pk):
        from apps.economy.catalog import limits_for
        from apps.economy.models import MB, membership_for, storage_used_bytes

        from .posts import post_dict
        post, f = LessonPost.objects.filter(pk=pk, teacher=request.user).first(), request.FILES.get("file")
        if not post:
            return Response({"detail": "Not yours, or not here."}, status=404)
        if not f:
            return Response({"detail": "Choose a file first."}, status=400)
        head = f.read(16)
        f.seek(0)
        what = sniff(head)
        if not what:
            return Response({"detail": "A lesson takes videos (MP4, MOV, WebM), recordings, PDFs and pictures. That's something else, "
                                       "so nothing was kept."}, status=400)
        if what[2] == ".webm" and str(f.content_type or "").startswith("audio/"):
            what = ("audio", "audio/webm", ".webm")
        n = post.parts.count()
        if n >= MAX_PARTS:
            return Response({"detail": f"A lesson holds {MAX_PARTS} parts. Start a second one for the rest."}, status=409)
        lim = limits_for(membership_for(request.user).tier)
        if f.size > lim["upload_mb"] * MB:
            return Response({"detail": f"That file is over your plan's {lim['upload_mb']} MB for one file. Make it smaller, or cut it "
                                       "into parts."}, status=413)
        if storage_used_bytes(request.user) + f.size > lim["storage_mb"] * MB:
            return Response({"detail": f"There isn't room for it: your plan keeps {lim['storage_mb']} MB. Nothing was kept."}, status=409)
        raw = str(request.data.get("seconds") or "")
        try:
            row = LessonPart(post=post, user=request.user, kind=what[0], mime=what[1], size_bytes=f.size, position=n,
                             title=" ".join(str(request.data.get("title") or "").split())[:120],
                             seconds=int(raw) if raw.isdigit() and len(raw) < 7 else 0,
                             free=str(request.data.get("free")).lower() in ("1", "true"))
            with transaction.atomic():
                row.file.save("part" + what[2], f, save=False)
                if row.file.storage.size(row.file.name) != f.size:
                    raise OSError("short write")
                row.save()
        except Exception:                     # a bucket raises its own errors, not OSError
            log.exception("lessonz: storage refused a part of %s bytes", f.size)
            return Response({"detail": "That file didn't save on our side, so nothing changed. Please try again."}, status=503)
        return Response(post_dict(post, request), status=201)

    def patch(self, request, pk):
        from .posts import post_dict
        post = LessonPost.objects.filter(pk=pk, teacher=request.user).first()
        if not post:
            return Response({"detail": "Not yours, or not here."}, status=404)
        order, have = request.data.get("order"), {p.id: p for p in post.parts.all()}
        if not isinstance(order, list) or sorted(map(str, order)) != sorted(map(str, have)):
            return Response({"detail": "The parts changed while you were moving them. Open the lesson again."}, status=409)
        for i, pid in enumerate(order):
            LessonPart.objects.filter(pk=pid, post=post).update(position=i)
        return Response(post_dict(post, request))


class PartView(APIView):
    """PATCH parts/<id>/ {title?, free?} · DELETE parts/<id>/ · POST parts/<id>/ {done} (a student's own place)"""
    parser_classes = [JSONParser]

    def get_permissions(self):
        from .views import AdultVerifiedOnly
        return [IsAuthenticated()] if self.request.method == "POST" else [AdultVerifiedOnly()]

    def _mine(self, request, pk):
        return LessonPart.objects.select_related("post").filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        from .posts import post_dict
        p = self._mine(request, pk)
        if not p:
            return Response({"detail": "Not yours, or not here."}, status=404)
        if "title" in request.data:
            p.title = " ".join(str(request.data["title"] or "").split())[:120]
        if isinstance(request.data.get("free"), bool):
            p.free = request.data["free"]
        p.save(update_fields=["title", "free"])
        return Response(post_dict(p.post, request))

    def delete(self, request, pk):
        from .posts import post_dict
        p = self._mine(request, pk)
        if not p:
            return Response({"detail": "Not yours, or not here."}, status=404)
        n = LessonPostPurchase.objects.filter(post=p.post).count()
        if n:
            return Response({"detail": f"{n} student{'' if n == 1 else 's'} already unlocked this lesson, so its parts stay. You can add "
                                       "to it, or rename and move them."}, status=409)
        post, storage, name = p.post, p.file.storage, p.file.name
        p.delete()
        if post.is_active and not post.parts.exists():
            LessonPost.objects.filter(pk=post.pk).update(is_active=False)     # nothing left to sell
            post.is_active = False
        try:
            storage.delete(name)
        except Exception:  # noqa: BLE001 - the row is gone; a storage hiccup is not the member's problem
            log.exception("lessonz: could not remove %r", name)
        return Response(post_dict(post, request))

    def post(self, request, pk):
        from .posts import opened_by
        p = LessonPart.objects.select_related("post").filter(pk=pk).first()
        if not p or not (p.free and p.post.visible_to(request.user) or opened_by(p.post, request.user)):
            return Response({"detail": "That part isn't here."}, status=404)
        if request.data.get("done") is False:
            LessonPartDone.objects.filter(part=p, student=request.user).delete()
        else:
            LessonPartDone.objects.get_or_create(part=p, student=request.user)
        return Response({"done": request.data.get("done") is not False})


class PartOpenView(APIView):
    """A part, by a link signed for it. A <video> sends no sign-in, so the link is the permission."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        from apps.economy.narrator import ranged
        try:
            p = LessonPart.objects.get(pk=signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600))
        except signing.BadSignature:
            return Response({"detail": "That link has run out. Open the lesson again."}, status=403)
        except LessonPart.DoesNotExist:
            return Response({"detail": "That part isn't here."}, status=404)
        # In a bucket, the bucket sends it: an hour of video would otherwise hold one of our few threads the whole time.
        if getattr(p.file.storage, "bucket_name", None):
            r = HttpResponseRedirect(p.file.storage.url(p.file.name, parameters={"ResponseContentType": p.mime}, expire=LINK_HOURS * 3600))
        else:
            try:
                r = ranged(request, p.file.storage.open(p.file.name), p.file.storage.size(p.file.name), p.mime)
            except OSError:
                return Response({"detail": "That part isn't here."}, status=404)
        r["Cache-Control"] = "private, no-store"
        r["X-Content-Type-Options"] = "nosniff"
        r["Content-Disposition"] = f'inline; filename="part{os.path.splitext(p.file.name)[1]}"'
        return r
