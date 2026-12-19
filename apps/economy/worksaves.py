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
# Pin / folder / tags are for these. Pinned is free; how many folders is the plan's (`note_folders`); tags are a label
# on one note (TAGS_PER_NOTE of TAG_MAX characters, the engine's bound, not a tier: it is volume inside one note).
META_APPS = ("sentencez",)
TAGS_PER_NOTE = 6
TAG_MAX = 24
FOLDER_MAX = 40
SNIPPET = 90
MAX_JSON_BYTES = 1_000_000
NAME_MAX = 120
_WID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
WHO = "Kept on your account so it is still there if this device is lost. It is saved as you work, on every plan."


def _now():
    return int(time.time() * 1000)


def _summary(r):
    out = {"app": r.app, "wid": r.wid, "name": r.name, "updated": r.updated_ms,
           "pinned": bool(r.pinned), "folder": r.folder or "", "tags": list(r.tags or [])}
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


def _norm(v):
    return " ".join(str(v or "").lower().split())


def _body(r):
    d = r.data if isinstance(r.data, dict) else {}
    return " ".join(str(d.get("text") or "").split())


def _snippet(r, q):
    """A short run of the note's own words around the first hit in its body, or "" (a title or tag hit has none)."""
    body = _body(r)
    i = body.lower().find(q)
    if i < 0:
        return ""
    a = max(0, i - 30)
    return ("…" if a else "") + body[a:a + SNIPPET] + ("…" if a + SNIPPET < len(body) else "")


def _hit(r, q):
    return q in _norm(r.name) or q in _body(r).lower() or any(q in str(t).lower() for t in (r.tags or []))


def _filtered(rows, qp):
    """Search the title, tags and body words (every word must be somewhere), then folder / tag / pinned. Plain text, never a
    pattern. There are at most MAX_WORKS_PER_APP rows, so this is done here and not in the database."""
    words = [w for w in _norm(qp.get("q")).split() if w]
    folder, tag, pinned = qp.get("folder"), _norm(qp.get("tag")), qp.get("pinned") in ("1", "true")
    out = []
    for r in rows:
        if words and not all(_hit(r, w) for w in words):
            continue
        if folder is not None and folder != "all":
            if (r.folder or "") != ("" if folder == "none" else folder):
                continue
        if tag and tag not in [str(t).lower() for t in (r.tags or [])]:
            continue
        if pinned and not r.pinned:
            continue
        out.append(r)
    return out


LINK_RE = re.compile(r"\[\[([^\[\]\n]{1,%d})\]\]" % NAME_MAX)


def links_in(r):
    """The titles a note's own text points at with [[Title]], once each, in order."""
    seen, out = set(), []
    for m in LINK_RE.findall(_body_raw(r)):
        t = " ".join(m.split())
        if t and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return out


def _body_raw(r):
    d = r.data if isinstance(r.data, dict) else {}
    return str(d.get("text") or "")


def rewrite_links(user, app, old, new, skip_wid):
    """A note was renamed: every [[old]] in the member's other live notes becomes [[new]], so a link follows its note.
    Plain string work over at most MAX_WORKS_PER_APP rows; the note's own text is left alone."""
    if not old or not new or old.lower() == new.lower():
        return 0
    pat = re.compile(r"\[\[\s*" + re.escape(old) + r"\s*\]\]", re.I)
    n = 0
    for r in _live(user, app).exclude(wid=skip_wid):
        d = r.data if isinstance(r.data, dict) else {}
        changed = False
        for k in ("text", "html"):
            v = d.get(k)
            if isinstance(v, str) and pat.search(v):
                d[k] = pat.sub("[[" + new.replace("\\", "\\\\") + "]]", v); changed = True
        if changed:
            r.data = d; r.updated_ms = (r.updated_ms or 0) + 1
            r.save(update_fields=["data", "updated_ms"]); n += 1
    return n


def folder_cap(user):
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("note_folders")


def _shelves(user, rows):
    folders, tags = {}, {}
    for r in rows:
        if r.folder:
            folders[r.folder] = folders.get(r.folder, 0) + 1
        for t in r.tags or []:
            tags[t] = tags.get(t, 0) + 1
    cap = folder_cap(user)
    return {
        "folders": [{"name": k, "count": v} for k, v in sorted(folders.items(), key=lambda kv: kv[0].lower())],
        "tags": [{"name": k, "count": v} for k, v in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0].lower()))],
        "folder_limit": cap,
        "folder_note": ("A folder is a label on a note, not a lock and not a copy. " + _folders_tiers(user).rstrip(".") + "."
                        + " Nothing you already have is taken away when a number moves; only a NEW folder is held."),
        "tags_per_note": TAGS_PER_NOTE,
    }


def _folders_tiers(user):
    return higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("note_folders"), membership_for(user).tier, "keeps", " folders")


def clean_tags(v):
    """Short, lower-case-insensitive-unique labels; junk is dropped, never refused."""
    out, seen = [], set()
    for t in (v if isinstance(v, list) else []):
        t = " ".join(str(t or "").replace("#", " ").split())[:TAG_MAX]
        if t and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return out[:TAGS_PER_NOTE]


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
        all_rows = list(_live(request.user, app).order_by("-pinned", "-updated_ms"))
        rows = _filtered(all_rows, request.query_params)
        out = {"works": [_summary(r) for r in rows], "who": WHO, "limit": MAX_WORKS_PER_APP}
        if app in META_APPS:
            out.update(_shelves(request.user, all_rows))
            q = _norm(request.query_params.get("q"))
            if q:
                out["matches"] = {r.wid: _snippet(r, q) for r in rows if _snippet(r, q)}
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
        was = row.name if row.pk else ""
        row.name, row.data, row.updated_ms = name, data, stamp
        row.save()
        if app in META_APPS and was and was != name:
            rewrite_links(request.user, app, was, name, wid)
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


class WorkMetaView(APIView):
    """PATCH a note's pin, folder and tags. Kept apart from the autosave (PUT) so a keystroke can never overwrite a folder and a
    folder change never needs the note's text or stamp. Only the fields sent change."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, app, wid):
        if app not in META_APPS:
            return Response({"detail": "That app doesn't organise notes this way."}, status=status.HTTP_400_BAD_REQUEST)
        row = _live(request.user, app).filter(wid=wid).first()
        if row is None:
            return Response({"detail": "That work isn't on your account."}, status=status.HTTP_404_NOT_FOUND)
        d = request.data or {}
        if "folder" in d:
            f = " ".join(str(d.get("folder") or "").split())[:FOLDER_MAX]
            if f and f.lower() != (row.folder or "").lower():
                names = {n for n in _live(request.user, app).exclude(folder="").values_list("folder", flat=True)}
                same = next((n for n in names if n.lower() == f.lower()), None)
                if same:
                    f = same
                else:
                    cap = folder_cap(request.user)
                    if cap is not None and len(names) >= cap:
                        return Response({"detail": f"You have {len(names)} folders, which is what your plan keeps. They all stay; "
                                                   f"a new one is held. {_folders_tiers(request.user)}", "folder_limit": cap},
                                        status=status.HTTP_402_PAYMENT_REQUIRED)
            row.folder = f
        if "pinned" in d:
            if not isinstance(d["pinned"], bool):
                return Response({"detail": "pinned is true or false."}, status=status.HTTP_400_BAD_REQUEST)
            row.pinned = d["pinned"]
        if "tags" in d:
            row.tags = clean_tags(d["tags"])
        row.save(update_fields=["folder", "pinned", "tags"])
        return Response(_summary(row))


class WorkLinksView(APIView):
    """What a note links to with [[Title]] (resolved to the member's own notes by title) and which notes link to it."""

    permission_classes = [IsAuthenticated]

    def get(self, request, app, wid):
        if app not in META_APPS:
            return Response({"detail": "That app doesn't link notes."}, status=status.HTTP_400_BAD_REQUEST)
        rows = list(_live(request.user, app))
        me = next((r for r in rows if r.wid == wid), None)
        if me is None:
            return Response({"detail": "That work isn't on your account."}, status=status.HTTP_404_NOT_FOUND)
        by = {}
        for r in rows:
            if r.name and r.wid != wid:
                by.setdefault(_norm(r.name), r)
        out = [{"title": t, "wid": by[_norm(t)].wid if _norm(t) in by else None} for t in links_in(me)]
        mine = _norm(me.name)
        back = []
        if mine:
            for r in rows:
                if r.wid != wid and any(_norm(t) == mine for t in links_in(r)):
                    back.append({"wid": r.wid, "name": r.name})
        return Response({"out": out, "back": back, "note": "A link is [[Another note's title]]. It follows the note if you rename it. Nothing is created until you press Create."})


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
