"""JournalZ wave 9 — every picture, video and recording in the diary, on one page (Day One's Media view).

Built from the attachments entries already hold, so there is nothing to keep in step and no migration.

- **Own entries only**, and through `JournalEntry.objects`, so what is in the Trash is not here.
- **One row per attachment**, newest day first, in the order the member put them on the entry. Scripts are words, not
  media, and are left out; the entry list's own filter finds them.
- **`missing` is read, never guessed.** It is the upload's own `missing_since`, which only something that went and looked
  may set, and it is read for the whole page in one query. Storage is never asked here.
- **The counts are the whole diary's** (or the shelf's), whatever page or kind is being looked at. They are tallies.
- Junk in `kind`, `offset` or `journal` is refused: "all my holograms" answered with everything would read as an answer.

Reading is free at every tier and writes nothing.
"""
import re

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .journalz_insight import _scope
from .models import JournalEntry, Upload

KINDS = ("image", "video", "audio")
KIND_LABELS = {"image": "Pictures", "video": "Videos", "audio": "Recordings"}
MEDIA_PAGE = 36
MEDIA_NOTE = ("Everything you have attached to your entries, newest day first. Only you see this page. "
              "Taking something off an entry leaves the file in FileZ.")

_UPLOAD_ID = re.compile(r"/media/(\d+)/[^/]+$")


def has_several(items):
    """Whether these attachments hold more than one of a kind, which is what a post calls an album."""
    seen = set()
    for it in (items or []):
        kind = str((it or {}).get("type") or "").lower() if isinstance(it, dict) else ""
        if kind in seen:
            return True
        seen.add(kind)
    return False


def _bad(detail):
    return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)


class JournalMediaView(APIView):
    """GET journalz/media/?kind=image|video|audio&journal=&offset="""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        q = request.query_params
        kind = (q.get("kind") or "image").strip().lower()
        if kind not in KINDS:
            return _bad("kind must be one of: " + ", ".join(KINDS) + ".")
        raw = q.get("offset") or "0"
        if not (raw.isascii() and raw.isdigit()):
            return _bad("offset must be a whole number, 0 or more.")
        offset = int(raw)
        qs, bad = _scope(request, JournalEntry.objects.filter(author=request.user))
        if bad:
            return bad

        counts = dict.fromkeys(KINDS, 0)
        rows = []
        cells = (qs.exclude(items=[]).order_by("-day", "-created_at", "-id")
                 .values_list("id", "day", "title", "starred", "items"))
        for pk, day, title, starred, items in cells.iterator(chunk_size=500):
            for i, it in enumerate(items or []):
                if not isinstance(it, dict) or not it.get("url") or it.get("type") not in counts:
                    continue
                k = it["type"]
                counts[k] += 1
                if k != kind or not offset < counts[k] <= offset + MEDIA_PAGE:
                    continue
                rows.append({"key": f"{pk}:{i}", "entry_id": pk, "day": str(day), "entry_title": title,
                             "starred": starred, "type": k, "url": it["url"], "title": it.get("title") or ""})

        ids = {}
        for r in rows:
            m = _UPLOAD_ID.search(r["url"])
            if m:
                ids[r["key"]] = int(m.group(1))
        lost = set(Upload.objects.filter(user=request.user, id__in=set(ids.values()), missing_since__isnull=False)
                   .values_list("id", flat=True)) if ids else set()
        for r in rows:
            r["missing"] = ids.get(r["key"]) in lost

        more = counts[kind] > offset + len(rows) and bool(rows)
        return Response({
            "kind": kind, "items": rows, "offset": offset, "more": more,
            "next_offset": offset + len(rows) if more else None,
            "kinds": [{"key": k, "label": KIND_LABELS[k], "count": counts[k]} for k in KINDS],
            "note": MEDIA_NOTE,
        })
