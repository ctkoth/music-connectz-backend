"""The files behind a beat, and who may have them.

Until December 2026 the player on every listing WAS the product: one address, the whole untagged file, open to anybody signed
in, under a Buy button. A beat has two kinds of file now, and they leave by different doors:

- **The preview** is an MP3 with the producer's tag laid over it, made on the producer's own device. Anybody may hear it.
- **The MP3, WAV and stems** are what people pay for. No screen is given an address for them. The producer and the artists who
  licensed them get a link that is signed for that one file and stops working after a few hours.

They are not `Upload` rows on purpose: the stable media address (`media.py`) opens any upload to whoever holds its name, which
is right for a post and wrong for something on sale. They count toward the producer's storage like every other file.
"""
import logging
import os

from django.core import signing
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .beatz_terms import FILE_LABEL, OPTIONS
from .catalog import limits_for
from .models import MB, BeatFile, BeatPurchase, BeatZ, membership_for, storage_used_bytes

log = logging.getLogger(__name__)
SALT = "beatz.file"
LINK_HOURS = 6
TYPE = {"preview": "audio/mpeg", "mp3": "audio/mpeg", "wav": "audio/wav", "stems": "application/zip"}
EXT = {"preview": "mp3", "mp3": "mp3", "wav": "wav", "stems": "zip"}


def looks_like(kind, head):
    """Is this the kind of file it was sent as? Read from its first bytes, never from its name."""
    if kind == "wav":
        return head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE"
    if kind == "stems":
        return head[:4] == b"PK\x03\x04"
    return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)


def hear_url(f, request=None):
    """The preview's address. It names the stored file, so an id alone opens nothing, and it stays the same between requests."""
    path = reverse("economy-beatz-hear", args=[f.pk, os.path.basename(f.file.name)])
    return request.build_absolute_uri(path) if request is not None else path


def take_url(f, request):
    """A link to a paid file, for somebody already shown to be allowed it."""
    return request.build_absolute_uri(reverse("economy-beatz-take", args=[signing.dumps(f.pk, salt=SALT)]))


def audio_of(beat):
    """The single file a listing made before previews existed. It is an ordinary upload, open to everybody."""
    u = beat.audio_upload if beat.audio_upload_id else None
    return u if u and u.missing_since is None else None


def given(option, files, beat):
    """[(kind, file or upload)] an option hands over, from the files that are there."""
    have = {f.kind: f for f in files}
    out = [(k, have[k]) for k in OPTIONS.get(option, OPTIONS["mp3"])["gives"] if k in have]
    if option != "free" and not any(k in ("mp3", "wav") for k, _ in out) and audio_of(beat):
        out.append(("audio", audio_of(beat)))
    return out


def held(beat, kind):
    """How many artists licensed an option that gives this file."""
    opts = [k for k, o in OPTIONS.items() if kind in o["gives"] and k != "free"]
    return BeatPurchase.objects.filter(beat=beat, option__in=opts).count()


def purge(files):
    for storage, name in files:
        try:
            storage.delete(name)
        except Exception:  # noqa: BLE001 - the row is gone; a storage hiccup is not the member's problem
            pass


class BeatFilesView(APIView):
    """POST beatz/<id>/files/ {kind, file} adds or replaces one file. DELETE beatz/<id>/files/<kind>/ takes it off."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def _beat(self, request, beat_id):
        return BeatZ.objects.filter(pk=beat_id, producer=request.user).first()

    def post(self, request, beat_id):
        from .beatz import beat_dict
        beat = self._beat(request, beat_id)
        if not beat:
            return Response({"detail": "That isn't one of your beats."}, status=status.HTTP_404_NOT_FOUND)
        kind, f = str(request.data.get("kind") or ""), request.FILES.get("file")
        if kind not in TYPE or not f:
            return Response({"detail": "Send a file and say which it is: preview, mp3, wav or stems."}, status=status.HTTP_400_BAD_REQUEST)
        head = f.read(16)
        f.seek(0)
        if not looks_like(kind, head):
            return Response({"detail": f"That isn't {'a zip of stems' if kind == 'stems' else 'a WAV' if kind == 'wav' else 'an MP3'}. "
                                       "Nothing was kept."}, status=status.HTTP_400_BAD_REQUEST)
        old = BeatFile.objects.filter(beat=beat, kind=kind).first()
        no = self._locked(beat, kind) if old else None
        if no:
            return no
        lim = limits_for(membership_for(request.user).tier)
        if f.size > lim["upload_mb"] * MB:
            return Response({"detail": f"That file is over your plan's {lim['upload_mb']} MB for one file."},
                            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        if storage_used_bytes(request.user) - (old.size_bytes if old else 0) + f.size > lim["storage_mb"] * MB:
            return Response({"detail": f"There isn't room for it: your plan keeps {lim['storage_mb']} MB. Nothing was kept."},
                            status=status.HTTP_409_CONFLICT)
        gone = [(old.file.storage, old.file.name)] if old else []
        try:
            with transaction.atomic():
                if old:
                    old.delete()
                row = BeatFile(beat=beat, user=request.user, kind=kind, size_bytes=f.size)
                row.file.save(f"beat.{EXT[kind]}", f, save=False)
                if row.file.storage.size(row.file.name) != f.size:
                    raise OSError("short write")
                row.save()
        except Exception:                     # a bucket raises its own errors, not OSError
            log.exception("beatz: storage refused a %s of %s bytes", kind, f.size)
            return Response({"detail": "That file didn't save on our side, so nothing changed. Please try again."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        purge(gone)
        return Response(beat_dict(BeatZ.objects.get(pk=beat.pk), request), status=status.HTTP_201_CREATED)

    def _locked(self, beat, kind):
        n = held(beat, kind) if kind != "preview" else 0
        if not n:
            return None
        return Response({"detail": f"{n} artist{'' if n == 1 else 's'} already licensed the {FILE_LABEL[kind]}, so it stays as they bought "
                                   "it. List the new version as its own beat."}, status=status.HTTP_409_CONFLICT)

    def delete(self, request, beat_id, kind):
        from .beatz import beat_dict
        beat = self._beat(request, beat_id)
        f = BeatFile.objects.filter(beat=beat, kind=kind).first() if beat else None
        if not f:
            return Response({"detail": "That file isn't there."}, status=status.HTTP_404_NOT_FOUND)
        no = self._locked(beat, kind)
        if no:
            return no
        gone = [(f.file.storage, f.file.name)]
        f.delete()
        purge(gone)
        return Response(beat_dict(BeatZ.objects.get(pk=beat.pk), request))


class BeatHearView(APIView):
    """A preview. Open to everybody, because an <audio> tag sends no sign-in and a shared beat is heard by strangers."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk, filename):
        f = BeatFile.objects.filter(pk=pk, kind="preview").first()
        if not f or os.path.basename(f.file.name) != filename:
            return Response({"detail": "That preview isn't here."}, status=status.HTTP_404_NOT_FOUND)
        return _send(request, f)


class BeatTakeView(APIView):
    """A paid file, by a link signed for it."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        try:
            f = BeatFile.objects.select_related("beat").get(pk=signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600))
        except signing.BadSignature:
            return Response({"detail": "That link has run out. Open BeatZ, Licensed, and press the file again."}, status=status.HTTP_403_FORBIDDEN)
        except BeatFile.DoesNotExist:
            return Response({"detail": "That file isn't here."}, status=status.HTTP_404_NOT_FOUND)
        name = "".join(c if c.isascii() and (c.isalnum() or c in " -_") else "" for c in f.beat.title).strip()[:60] or "beat"
        saves_as = f'attachment; filename="{name}{" stems" if f.kind == "stems" else ""}.{EXT[f.kind]}"'
        # Pressed as a download and kept in a bucket: the bucket hands it over, on an address signed for ten minutes. Stems run to
        # hundreds of MB, and passing them through here would hold one of the few threads for the whole transfer. A screen that
        # READS the file (Ride the beat) still gets it from us, because the bucket may not answer another site's script.
        if request.query_params.get("dl") and getattr(f.file.storage, "bucket_name", None):
            return HttpResponseRedirect(f.file.storage.url(f.file.name, parameters={"ResponseContentDisposition": saves_as}, expire=600))
        r = _send(request, f)
        if r.status_code < 400:
            r["Content-Disposition"] = saves_as
            r["Cache-Control"] = "private, no-store"
        return r


def _send(request, f):
    from .narrator import ranged
    try:
        return ranged(request, f.file.storage.open(f.file.name), f.file.storage.size(f.file.name), TYPE[f.kind])
    except OSError:
        return Response({"detail": "That file isn't here."}, status=status.HTTP_404_NOT_FOUND)
