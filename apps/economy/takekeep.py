"""Keep this take — opt-in, per take, never by default.

A take recorded in the coach is scored and NOT stored, and the privacy policy says so.
That keeps a member's performance out of our storage, and it also means the history
has a score with nothing to play. So a member who wants the recording kept can say so
for THAT take, and the file is then a normal Upload: it counts against their storage
quota, they can delete it like any other, it goes when their account does, and LogZ and
the history can open it.

Opt-in per take rather than a standing setting on purpose: what is kept is somebody's
voice, and "yes, keep this one" is a clearer consent than a switch flipped months ago.
It never changes what the coach does, never costs credits, and a take that does not fit
the quota is still scored — it is just not kept, and the member is told why.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import limits_for
from .models import MB, TakeScore, Upload, membership_for, storage_used_bytes


def wants_keep(value):
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def keep_take(user, f):
    """(Upload, "") when the take was stored; (None, reason) when it was not.

    Never raises: the take has been scored and paid for by now, and a storage problem
    must not turn that into an error."""
    try:
        lim = limits_for(membership_for(user).tier)
        if f.size > lim["upload_mb"] * MB:
            return None, f"Not kept — it is over your {lim['upload_mb']}MB per-file limit. It was still scored."
        if storage_used_bytes(user) + f.size > lim["storage_mb"] * MB:
            return None, (f"Not kept — it would take you past your {lim['storage_mb']}MB of storage. "
                          "Delete something in your uploads to make room. It was still scored.")
        try:
            f.seek(0)                       # scoring read it; the copy starts at the beginning
        except Exception:                   # pragma: no cover
            pass
        up = Upload.objects.create(user=user, file=f, name=str(getattr(f, "name", "take"))[:255],
                                   size_bytes=f.size,
                                   content_type=str(getattr(f, "content_type", "") or "")[:120])
        return up, ""
    except Exception:                       # pragma: no cover
        return None, "Not kept — the file could not be saved. It was still scored."


LATER_MINUTES = 60


class TakeKeepView(APIView):
    """POST /api/<key>/take/<id>/keep/ (multipart `take`): save the original of a take that was just scored.

    The coach is sent a small copy so the score comes back quickly; the member's full-quality original follows here, after
    it. Only their own fresh recording, once, within the hour, through the same `keep_take` the coach's own post uses, so
    the size limits, the storage count and the words are the same either way. Nothing is charged and no score moves."""
    permission_classes = [IsAuthenticated]
    app_key = "singz"

    def post(self, request, pk):
        row = TakeScore.everything.filter(pk=pk, user=request.user, app_key=self.app_key).first()
        if row is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        if row.upload_id or row.source != "upload":
            return Response({"detail": "This take's recording is already saved."}, status=status.HTTP_409_CONFLICT)
        if row.created_at < timezone.now() - timedelta(minutes=LATER_MINUTES):
            return Response({"detail": "It's been too long since this take was scored to add its recording."},
                            status=status.HTTP_409_CONFLICT)
        f = request.FILES.get("take")
        kind = str(getattr(f, "content_type", "") or "").split("/")[0]
        if f is None or not f.size or kind not in ("audio", "video"):
            return Response({"detail": "Send the recording itself."}, status=status.HTTP_400_BAD_REQUEST)
        up, why = keep_take(request.user, f)
        if up is None:
            return Response({"kept": False, "kept_note": why})
        # Two presses at once must not leave a second file counting against their storage with nothing pointing at it.
        if not TakeScore.everything.filter(pk=row.pk, upload__isnull=True).update(upload=up):
            up.file.delete(save=False)
            up.delete()
            return Response({"detail": "This take's recording is already saved."}, status=status.HTTP_409_CONFLICT)
        from .media import stable_media_url
        return Response({"kept": True, "kept_note": "", "kept_upload_id": up.pk, "kept_url": stable_media_url(up, request) or ""},
                        status=status.HTTP_201_CREATED)
