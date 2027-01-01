"""The pictures of a MerchZ listing, and the files a buyer gets.

- **A picture** is open to everybody. **A file on sale** has no address on any screen until somebody has paid: then it leaves by a
  link signed for that one file, good for `LINK_HOURS`.
- Files only ever download. Programs and web pages are refused: a zip from a stranger is risk enough.
- They are the seller's storage, and one file is up to what their plan takes.
- **Once something has sold, its files can be added to and not taken out.** Somebody paid for them.
"""
import logging

from django.core import signing
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import MB, MerchFile, MerchItem, membership_for, storage_used_bytes

log = logging.getLogger(__name__)
SALT = "merchz.file"
LINK_HOURS = 6
MAX_PHOTOS = 6          # the page's bounds, not a plan's
MAX_FILES = 20


def files_of(it):
    return [f for f in it.files.all() if not f.photo]


def _photo_url(ref, stored, request):
    return request.build_absolute_uri(reverse("economy-merch-photo", args=[ref, stored.name.rsplit("/", 1)[-1]]))


def photo_urls(it, request):
    """[{id, url}]. The one from before there could be several has no id and comes first."""
    first = [{"id": None, "url": _photo_url(f"i{it.pk}", it.image, request)}] if it.image else []
    return first + [{"id": f.pk, "url": _photo_url(f"f{f.pk}", f.file, request)} for f in it.files.all() if f.photo]


def links(it, request):
    """The files of a listing somebody has paid for."""
    return [{"name": f.name, "size_bytes": f.size_bytes,
             "url": request.build_absolute_uri(reverse("economy-merch-take", args=[signing.dumps(f.pk, salt=SALT)]))} for f in files_of(it)]


def _refused(f, photo):
    """(mime, problem)"""
    from apps.lessonz.files import sniff

    from .msgparts import REFUSED
    head = f.read(16)
    f.seek(0)
    what = sniff(head)
    if photo:
        return (what[1], "") if what and what[0] == "image" else ("", "A picture is a JPG, PNG or WebP. Nothing was kept.")
    if not f.size:
        return "", "That file is empty."
    low = head.lstrip().lower()
    if f.name.rsplit(".", 1)[-1].lower() in REFUSED or head[:2] in (b"MZ", b"#!") or head[:4] == b"\x7fELF" or low[:5] in (b"<!doc", b"<html"):
        return "", "Programs and web pages can't be sold here. Nothing was kept."
    return what[1] if what else "application/octet-stream", ""


class MerchFilesView(APIView):
    """POST merch/<id>/files/ {file, photo?: 1}"""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        from .catalog import limits_for
        from .merch import one
        it, f = MerchItem.objects.filter(pk=pk, seller=request.user).first(), request.FILES.get("file")
        if not it:
            return Response({"detail": "Not yours, or not here."}, status=404)
        if not f:
            return Response({"detail": "Choose a file first."}, status=400)
        photo = str(request.data.get("photo") or "").lower() in ("1", "true")
        mime, bad = _refused(f, photo)
        if bad:
            return Response({"detail": bad}, status=400)
        have = it.files.filter(photo=photo).count() + (1 if photo and it.image else 0)
        if have >= (MAX_PHOTOS if photo else MAX_FILES):
            return Response({"detail": f"A listing holds {MAX_PHOTOS} pictures." if photo else
                             f"A listing holds {MAX_FILES} files. Put them in one .zip for more."}, status=409)
        lim = limits_for(membership_for(request.user).tier)
        if f.size > lim["upload_mb"] * MB:
            return Response({"detail": f"That file is over your plan's {lim['upload_mb']} MB for one file. Nothing was kept."}, status=413)
        if storage_used_bytes(request.user) + f.size > lim["storage_mb"] * MB:
            return Response({"detail": f"There isn't room for it: your plan keeps {lim['storage_mb']} MB. Nothing was kept."}, status=409)
        try:
            row = MerchFile(item=it, user=request.user, photo=photo, mime=mime, size_bytes=f.size,
                            name=" ".join(f.name.replace("/", " ").replace("\\", " ").split())[-160:])
            with transaction.atomic():
                row.file.save("x", f, save=False)
                if row.file.storage.size(row.file.name) != f.size:
                    raise OSError("short write")
                row.save()
        except Exception:                     # a bucket raises its own errors, not OSError
            log.exception("merchz: storage refused a file of %s bytes", f.size)
            return Response({"detail": "That file didn't save on our side, so nothing changed. Please try again."}, status=503)
        return Response({"item": one(it.pk, request)}, status=201)


class MerchFileView(APIView):
    """DELETE merch/files/<id>/"""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        from apps.accounts.erasure import purge_files

        from .merch import needs, one
        f = MerchFile.objects.select_related("item").filter(pk=pk, user=request.user).first()
        if not f:
            return Response({"detail": "Not yours, or not here."}, status=404)
        it = f.item
        if not f.photo and it.purchases.exists():
            return Response({"detail": "People already bought this, so its files stay. You can add a newer one beside it."}, status=409)
        stored = [(f.file.storage, f.file.name)]
        f.delete()
        if it.active and needs(it):
            MerchItem.objects.filter(pk=it.pk).update(active=False)       # nothing left to sell
        purge_files(stored)
        return Response({"item": one(it.pk, request)})


def _send(request, stored, mime, saves_as):
    from .narrator import ranged
    try:
        r = ranged(request, stored.storage.open(stored.name), stored.storage.size(stored.name), mime)
    except OSError:
        return Response({"detail": "That file isn't here."}, status=404)
    r["X-Content-Type-Options"] = "nosniff"
    r["Content-Disposition"] = saves_as
    return r


class MerchPhotoView(APIView):
    """A listing's picture. The address never changes, so a browser may keep it; an id without the stored name opens nothing."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, ref, name):
        pk = int(ref[1:]) if ref[1:].isdigit() and len(ref) < 13 else 0
        stored, mime = None, "image/jpeg"
        if ref[0] == "i":
            it = MerchItem.objects.filter(pk=pk).first()
            stored = it.image if it and it.image else None
            mime = {"png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(name.rsplit(".", 1)[-1].lower(), mime)
        elif ref[0] == "f":
            f = MerchFile.objects.filter(pk=pk, photo=True).first()
            stored, mime = (f.file, f.mime) if f else (None, mime)
        if not stored or stored.name.rsplit("/", 1)[-1] != name:
            return Response({"detail": "That picture isn't here."}, status=404)
        r = _send(request, stored, mime, "inline")
        if r.status_code < 400:
            r["Cache-Control"] = "public, max-age=604800"
        return r


class MerchTakeView(APIView):
    """A bought file, by a link signed for it."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        try:
            f = MerchFile.objects.get(pk=signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600), photo=False)
        except signing.BadSignature:
            return Response({"detail": "That link has run out. Open MerchZ, Orders, and press the file again."}, status=403)
        except MerchFile.DoesNotExist:
            return Response({"detail": "That file isn't here."}, status=404)
        name = "".join(c if c.isascii() and (c.isalnum() or c in " -_.()") else "_" for c in f.name).strip(" .") or "file"
        saves_as = f'attachment; filename="{name}"'
        # In a bucket, the bucket sends it: a big file would otherwise hold one of our few threads the whole time.
        if getattr(f.file.storage, "bucket_name", None):
            return HttpResponseRedirect(f.file.storage.url(f.file.name, parameters={"ResponseContentDisposition": saves_as}, expire=600))
        r = _send(request, f.file, "application/octet-stream", saves_as)
        r["Cache-Control"] = "private, no-store"
        return r
