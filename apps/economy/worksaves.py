"""Work autosave: a screen's unsaved work, kept on the member's account by itself, on every plan.

A row is one document of one app: the JSON that screen needs to put its work back (a draft, an episode's arrangement, a
set of settings). Pictures and sound are not in here. A screen that has them keeps those as ordinary uploads and names
them inside `data`, so a row stays small and the storage stays where a member can see it.

Every member keeps their own work this way. It is their work, so a lapse never turns into a loss, and nothing here
depends on the sample or on a tier. The number kept per app is capped (MAX_WORKS_PER_APP), so the table cannot grow
without bound.

A write is stamped like a DAW session: a copy older than the one on the account is refused, so a device that was offline
cannot overwrite newer work it never saw. Its own copy stays on the device, and the member decides what to do with it.
"""
import json
import re
import time

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import TIER_LIMITS, higher_tiers_keep
from .models import WorkSave, WorkVersion, membership_for

# A closed list: an app opts in by name, so this table cannot become general storage.
APPS = ("animez", "sentenceconnectz", "sentencez", "journalz", "mixconnectz", "postz")
MAX_WORKS_PER_APP = 50
# Delete is a TRASH for these (30 days, restorable); every other app keeps its old hard delete.
TRASH_APPS = ("sentencez",)
TRASH_DAYS = 30
MAX_TRASHED = 100
# Earlier versions are kept for these. The server makes one at most every VERSION_EVERY_MS from the work's own saves,
# and the member can save one by hand; how many are kept is the plan's (`note_versions`).
VERSION_APPS = ("sentencez",)
VERSION_EVERY_MS = 20 * 60 * 1000
MAX_JSON_BYTES = 1_000_000
NAME_MAX = 120
_WID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
WHO = "Kept on your account so it is still there if this device is lost. It is saved as you work, on every plan."


def _now():
    return int(time.time() * 1000)


def _summary(r):
    out = {"app": r.app, "wid": r.wid, "name": r.name, "updated": r.updated_ms}
    if r.trashed_ms:
        out["trashed"] = r.trashed_ms
        out["purge_at"] = r.trashed_ms + TRASH_DAYS * 86_400_000
    return out


def _purge(user, app):
    """Trash past its 30 days is removed when the member next looks (there is no cron for it)."""
    cutoff = _now() - TRASH_DAYS * 86_400_000
    WorkSave.objects.filter(owner=user, app=app, trashed_ms__isnull=False, trashed_ms__lt=cutoff).delete()


def _live(user, app):
    return WorkSave.objects.filter(owner=user, app=app, trashed_ms__isnull=True)


def version_cap(user):
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("note_versions")


def _tiers_note(user, verb="keeps"):
    return higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("note_versions"), membership_for(user).tier, verb, " versions")


def _make_version(row, *, auto, label="", stamped=None):
    """Make a version of the row's CURRENT state under the plan's number. An automatic one never pushes out a
    version the member saved by hand; a hand-made one rolls off an automatic one first. Returns the version or None."""
    cap = version_cap(row.owner)
    vs = list(row.versions.order_by("stamped_ms", "id"))
    if cap is not None and len(vs) >= cap:
        old_auto = [v for v in vs if v.auto]
        if not old_auto:
            return None
        old_auto[0].delete()
    return WorkVersion.objects.create(work=row, stamped_ms=stamped or _now(), name=row.name, label=label[:60], data=row.data, auto=auto)


def _vdict(v, with_data=False):
    d = {"id": v.id, "at": v.stamped_ms, "label": v.label, "name": v.name, "auto": v.auto, "bytes": len(json.dumps(v.data))}
    if with_data:
        d["data"] = v.data
    return d


class WorkSavesView(APIView):
    """GET the member's kept work for one app (summaries only)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        app = str(request.query_params.get("app") or "")
        if app not in APPS:
            return Response({"detail": "That app doesn't keep work on your account."}, status=status.HTTP_400_BAD_REQUEST)
        _purge(request.user, app)
        if request.query_params.get("trash") in ("1", "true"):
            rows = WorkSave.objects.filter(owner=request.user, app=app, trashed_ms__isnull=False).order_by("-trashed_ms")
            return Response({"works": [_summary(r) for r in rows], "trash_days": TRASH_DAYS, "who": WHO})
        rows = _live(request.user, app).order_by("-updated_ms")
        out = {"works": [_summary(r) for r in rows], "who": WHO, "limit": MAX_WORKS_PER_APP}
        if app in TRASH_APPS:
            out["trashed"] = WorkSave.objects.filter(owner=request.user, app=app, trashed_ms__isnull=False).count()
            out["trash_days"] = TRASH_DAYS
        return Response(out)


class WorkSaveDetailView(APIView):
    """GET one kept work in full; PUT saves it; DELETE removes the copy on the account."""

    permission_classes = [IsAuthenticated]

    def get(self, request, app, wid):
        r = WorkSave.objects.filter(owner=request.user, app=app, wid=wid).first()
        if r is None:
            return Response({"detail": "That work isn't on your account."}, status=status.HTTP_404_NOT_FOUND)
        return Response({**_summary(r), "data": r.data})

    def put(self, request, app, wid):
        if app not in APPS:
            return Response({"detail": "That app doesn't keep work on your account."}, status=status.HTTP_400_BAD_REQUEST)
        if not _WID.match(wid):
            return Response({"detail": "That id isn't valid."}, status=status.HTTP_400_BAD_REQUEST)
        d = request.data or {}
        data = d.get("data")
        if not isinstance(data, dict):
            return Response({"detail": "data (an object) required."}, status=status.HTTP_400_BAD_REQUEST)
        if len(json.dumps(data)) > MAX_JSON_BYTES:
            return Response({"detail": "That is too much to keep on your account."},
                            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        try:
            stamp = int(d.get("updated"))
        except (TypeError, ValueError):
            return Response({"detail": "updated (ms) required."}, status=status.HTTP_400_BAD_REQUEST)
        name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
        row = WorkSave.objects.filter(owner=request.user, app=app, wid=wid).first()
        if row is None:
            held = _live(request.user, app).count()
            if held >= MAX_WORKS_PER_APP:
                return Response({"detail": f"You're keeping {held} of these on your account — remove one first."},
                                status=status.HTTP_409_CONFLICT)
            row = WorkSave(owner=request.user, app=app, wid=wid)
        elif stamp < row.updated_ms:
            return Response({"detail": "A newer copy of this is on your account.", "stored_updated": row.updated_ms},
                            status=status.HTTP_409_CONFLICT)
        if app in VERSION_APPS and row.pk and row.data != data:
            last = row.versions.order_by("-stamped_ms").first()
            if last is None or _now() - last.stamped_ms >= VERSION_EVERY_MS:
                _make_version(row, auto=True, stamped=row.updated_ms or _now())
        row.name, row.data, row.updated_ms = name, data, stamp
        row.save()
        return Response(_summary(row))

    def delete(self, request, app, wid):
        """For a TRASH app this moves the work to the Trash (restorable for 30 days); `?forever=1` removes it for good.
        Every other app deletes outright, as before."""
        qs = WorkSave.objects.filter(owner=request.user, app=app, wid=wid)
        forever = request.query_params.get("forever") in ("1", "true")
        row = qs.first()
        if app not in TRASH_APPS or forever or row is None or row.trashed_ms:
            qs.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        held = WorkSave.objects.filter(owner=request.user, app=app, trashed_ms__isnull=False)
        purged = 0
        if held.count() >= MAX_TRASHED:
            oldest = held.order_by("trashed_ms").first()
            oldest.delete()
            purged = 1
        row.trashed_ms = _now()
        row.save(update_fields=["trashed_ms"])
        return Response({**_summary(row), "purged_oldest": purged,
                         "note": f"In the Trash for {TRASH_DAYS} days, then gone. Restore it any time before that."})


class WorkRestoreView(APIView):
    """POST: take a work out of the Trash."""

    permission_classes = [IsAuthenticated]

    def post(self, request, app, wid):
        row = WorkSave.objects.filter(owner=request.user, app=app, wid=wid, trashed_ms__isnull=False).first()
        if row is None:
            return Response({"detail": "That isn't in your Trash."}, status=status.HTTP_404_NOT_FOUND)
        if _live(request.user, app).count() >= MAX_WORKS_PER_APP:
            return Response({"detail": f"You're keeping {MAX_WORKS_PER_APP} of these already — move one to the Trash first."},
                            status=status.HTTP_409_CONFLICT)
        row.trashed_ms = None
        row.save(update_fields=["trashed_ms"])
        return Response(_summary(row))


class WorkVersionsView(APIView):
    """GET the earlier versions of one work; POST saves one now."""

    permission_classes = [IsAuthenticated]

    def _row(self, request, app, wid):
        if app not in VERSION_APPS:
            return None
        return WorkSave.objects.filter(owner=request.user, app=app, wid=wid).first()

    def get(self, request, app, wid):
        row = self._row(request, app, wid)
        if row is None:
            return Response({"detail": "That work has no earlier versions."}, status=status.HTTP_404_NOT_FOUND)
        cap = version_cap(request.user)
        return Response({"versions": [_vdict(v) for v in row.versions.all()], "limit": cap,
                         "every_minutes": VERSION_EVERY_MS // 60000, "next": _tiers_note(request.user),
                         "note": ("A version is made by itself at most every "
                                  f"{VERSION_EVERY_MS // 60000} minutes while you write, or when you press Save a version. "
                                  "Your plan keeps the newest ones; older automatic ones roll off, and one you saved yourself "
                                  "never rolls off to make room for an automatic one.")})

    def post(self, request, app, wid):
        row = self._row(request, app, wid)
        if row is None:
            return Response({"detail": "That work has no earlier versions."}, status=status.HTTP_404_NOT_FOUND)
        label = " ".join(str((request.data or {}).get("label") or "").split())[:60]
        last = row.versions.order_by("-stamped_ms", "-id").first()
        if last is not None and last.data == row.data:
            return Response({"saved": False, "detail": "That is already the newest version.", "version": _vdict(last)})
        v = _make_version(row, auto=False, label=label)
        if v is None:
            return Response({"detail": f"You're keeping {version_cap(request.user)} versions you saved yourself — delete one first. {_tiers_note(request.user)}".strip()},
                            status=status.HTTP_409_CONFLICT)
        return Response({"saved": True, "version": _vdict(v)}, status=status.HTTP_201_CREATED)


class WorkVersionDetailView(APIView):
    """GET one version in full; DELETE removes it; POST on /restore/ puts it back (see WorkVersionRestoreView)."""

    permission_classes = [IsAuthenticated]

    def _v(self, request, app, wid, vid):
        return WorkVersion.objects.filter(pk=vid, work__owner=request.user, work__app=app, work__wid=wid).first()

    def get(self, request, app, wid, vid):
        v = self._v(request, app, wid, vid)
        if v is None:
            return Response({"detail": "That version isn't there."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_vdict(v, with_data=True))

    def delete(self, request, app, wid, vid):
        v = self._v(request, app, wid, vid)
        if v is not None:
            v.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkVersionRestoreView(APIView):
    """POST: put an earlier version back. What is there now is kept as a version first, so a restore can be undone."""

    permission_classes = [IsAuthenticated]

    def post(self, request, app, wid, vid):
        v = WorkVersion.objects.filter(pk=vid, work__owner=request.user, work__app=app, work__wid=wid).select_related("work").first()
        if v is None:
            return Response({"detail": "That version isn't there."}, status=status.HTTP_404_NOT_FOUND)
        row = v.work
        kept = False
        if row.data != v.data:
            # a restore must be undoable: keep what is there now (rolls off the oldest automatic one if the plan is full)
            kept = _make_version(row, auto=True, label="Before restoring") is not None
        row.data, row.name = v.data, v.name or row.name
        # one tick past the work's own stamp, which is on the CLIENT's clock: a device whose clock is behind ours must not
        # have its next autosave refused as older than this restore
        row.updated_ms = row.updated_ms + 1
        row.save()
        return Response({**_summary(row), "data": row.data, "kept_before": kept})
