"""Shared storage inside a collab: one copy of what two people are working on.

A deal already had "The work" (`collab_files.py`): v1, v2, v3, the lasting record of what was handed over. This is the other half,
where the work happens. It exists because a member on a big plan who hires somebody on a small one got stuck: the smaller plan
could not send back a file the size of the bigger one's.

**Whose plan.** One member COVERS the collab. Their plan sets how big one file may be, and everything kept here counts against
their storage, whoever sent it. They choose to, they set how much of it may be used, and nobody can choose it for them. Only
members who ACCEPTED the collab can see or touch anything here; being named on a deal is not consent.

**Taking turns.** One member has the turn; the others can listen. A turn lapses after `TURN_MINUTES` without a word from the
screen that has it, so a closed laptop never locks anybody out (three days for a plain file, which is worked on elsewhere). A save without the turn, or on top of something newer (somebody
worked offline), never overwrites: it becomes a file of its own beside the first one.

**Versions.** A session's sounds are kept once and named by every version that uses them, so an earlier version costs only what
was recorded since. Saves within `SAME_VERSION_MINUTES` by the same member go into one version. The oldest past `KEEP` rolls off.

**The end.** When the collab ends, or the member covering it stops, nothing new goes in and everything stays for `END_DAYS` so each
person can keep their own copy. Everybody is told when it starts and again three days before. Then it is removed.
"""
import logging
from datetime import timedelta

from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.signals import post_delete
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import limits_for
from .collab_files import on_deal
from .dawsessions import MAX_JSON_BYTES, SID_OK
from .models import (_DEAL_OVER, MB, CollabDeal, SharedBlob, SharedFile, SharedSpace, SharedVersion, _deal_accepted, membership_for,
                     notify, storage_used_bytes)

log = logging.getLogger(__name__)
SALT = "collab.shared"
LINK_HOURS = 6
TURN_MINUTES = 10
FILE_TURN_DAYS = 3          # a plain file is worked on somewhere else, with no screen here to say "still at it"
SAME_VERSION_MINUTES = 20
KEEP = {"session": 20, "file": 10}
END_DAYS = 30
WARN_DAYS = 3
MAX_FILES = 40
CHOICES_MB = (1024, 2048, 5120, 10240, 25600, 51200, 102400)
PLAN = {"free": "Free", "premium": "Premium", "statz": "StatZ", "debug": "owner"}
RANK = {"free": 0, "premium": 1, "statz": 2, "debug": 3}
NOTE = (f"One copy for everybody on the collab. One person works on it at a time and the others can listen. Earlier versions are kept, "
        f"and after the collab ends everything stays {END_DAYS} days so each of you can keep your own copy.")


def day(d):
    return f"{d:%b} {d.day}, {d.year}"


def people(deal):
    """Everybody who accepted, as users."""
    from django.contrib.auth import get_user_model
    names = {p.get("username") for p in deal.participants or [] if isinstance(p, dict)} | {deal.initiator.username}
    return [u for u in get_user_model().objects.filter(username__in=names) if _deal_accepted(deal, u)]


def tell(deal, text, actor=None, only=None):
    for u in ([only] if only else people(deal)):
        try:
            notify(u, "system", text, actor=actor, item_id=f"collab:{deal.pk}")
        except Exception:  # noqa: BLE001 - a notice never undoes what it is about
            log.exception("collab space notice")


# ---- how much, and against whom ----

def used_here(space):
    return space.blobs.aggregate(t=Sum("size_bytes"))["t"] or 0


def room(space):
    """Bytes that still fit: the covering member's own limit for this collab, or what is left of their storage if that is less."""
    lim = limits_for(membership_for(space.cover).tier)
    return max(0, min(space.limit_mb * MB - used_here(space), lim["storage_mb"] * MB - storage_used_bytes(space.cover)))


def choices(tier):
    """How much a member may set aside: round numbers up to half of what their plan keeps."""
    half = limits_for(tier)["storage_mb"] // 2
    return [c for c in CHOICES_MB if c <= half] or [half]


def bigger(tier):
    """What each plan above this one covers for everybody on a collab, for the screen to say beside this one's."""
    return [{"plan": PLAN[t], "upload_mb": limits_for(t)["upload_mb"], "most_mb": choices(t)[-1]}
            for t in ("premium", "statz") if RANK[t] > RANK.get(tier, 0)]


def default_mb(tier):
    c = [x for x in choices(tier) if x <= 10240]
    return c[-1] if c else choices(tier)[0]


def refuse_size(space, size):
    """Why a file of this size can't go in, as a response, or None."""
    tier = membership_for(space.cover).tier
    one, who = limits_for(tier)["upload_mb"], f"@{space.cover.username}'s {PLAN.get(tier, tier)} plan"
    if size > one * MB:
        return Response({"detail": f"That file is over {one} MB, the most one file can be here ({who} covers this collab). Nothing was kept."},
                        status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    left = room(space)
    if size > left:
        return Response({"detail": f"There isn't room: {round(left / MB)} MB is left for this collab and that needs {round(size / MB) or 1}. "
                                   f"{who} covers it, and @{space.cover.username} can raise the limit. Nothing was kept."},
                        status=status.HTTP_409_CONFLICT)
    return None


# ---- the end ----

def settle(space):
    """Bring a space up to date with its collab: start the 30 days, call them off, or let the files go. Returns what it did."""
    deal, now = space.deal, timezone.now()
    if space.cover_id and not space.stopped_at and not _deal_accepted(deal, space.cover):
        space.stopped_at = now                       # the member covering it left the collab
        space.save(update_fields=["stopped_at"])
    over = deal.status in _DEAL_OVER or bool(space.stopped_at) or not space.cover_id
    if not over:
        if space.closes_at:
            space.closes_at, space.warned = None, False
            space.save(update_fields=["closes_at", "warned"])
        return ""
    if not space.closes_at:
        if not space.files.exists():
            return ""
        space.closes_at = now + timedelta(days=END_DAYS)
        if SharedSpace.objects.filter(pk=space.pk, closes_at=None).update(closes_at=space.closes_at, warned=False):
            why = "The collab ended" if deal.status in _DEAL_OVER else "Nobody's storage covers it any more"
            tell(deal, f"🤝 Shared files on “{deal.title or 'your collab'}” stay until {day(space.closes_at)}. {why}, so keep your own copy of what you need.")
        return "closing"
    if space.closes_at <= now:
        space.files.all().delete()
        space.blobs.all().delete()
        space.closes_at, space.warned = None, False
        space.save(update_fields=["closes_at", "warned"])
        return "freed"
    if not space.warned and space.closes_at - now <= timedelta(days=WARN_DAYS):
        if SharedSpace.objects.filter(pk=space.pk, warned=False).update(warned=True):
            space.warned = True
            tell(deal, f"⏳ Shared files on “{deal.title or 'your collab'}” go on {day(space.closes_at)}. Keep your own copy of what you need.")
        return "warned"
    return ""


def sweep():
    out = {"closing": 0, "warned": 0, "freed": 0}
    for space in SharedSpace.objects.filter(files__isnull=False).select_related("deal__initiator").distinct().iterator(chunk_size=200):
        try:
            did = settle(space)
            if did:
                out[did] += 1
            prune(space)
        except Exception:  # noqa: BLE001 - one bad row never stops the rest
            log.exception("collab space sweep")
    return out


def prune(space):
    """Stored files no version names any more. A day's grace, because a session's sounds arrive before the session does."""
    names = set()
    for v in SharedVersion.objects.filter(file__space=space).only("sounds", "blob_id"):
        names |= {int(x) for x in (v.sounds or {}).values()}
        if v.blob_id:
            names.add(v.blob_id)
    space.blobs.exclude(pk__in=names).filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()


def _bytes_go(sender, instance, **kw):
    """The stored bytes go with the row, whatever deleted it, once that is certain."""
    storage, name = instance.file.storage, instance.file.name
    if not name:
        return

    def gone():
        try:
            storage.delete(name)
        except Exception:  # noqa: BLE001
            log.exception("collab space: could not remove %r", name)
    transaction.on_commit(gone)


post_delete.connect(_bytes_go, sender=SharedBlob, dispatch_uid="mcz_shared_blob_delete")


# ---- turns ----

def holder_of(f):
    """Who has the turn right now, or None: a turn nobody has spoken for in a while is free."""
    lasts = timedelta(minutes=TURN_MINUTES) if f.kind == "session" else timedelta(days=FILE_TURN_DAYS)
    if not f.holder_id or not f.holder_seen or f.holder_seen < timezone.now() - lasts:
        return None
    return f.holder


def take(f, user):
    """Give `user` the turn if it is free or already theirs. The row must be locked."""
    now, who = timezone.now(), holder_of(f)
    if who and who.id != user.id:
        return False
    if not who:
        f.held_from = f.rev
    f.holder, f.holder_seen = user, now
    if f.wanted_by_id == user.id:
        f.wanted_by = f.wanted_at = None
    f.save(update_fields=["holder", "holder_seen", "held_from", "wanted_by", "wanted_at"])
    return True


# ---- what a screen is given ----

def link(blob, request):
    return request.build_absolute_uri(reverse("economy-collab-shared-take", args=[signing.dumps(blob.pk, salt=SALT)]))


def media_of(blob):
    kind = (blob.content_type or "").split("/")[0] if blob else ""
    return kind if kind in ("audio", "video", "image") and "svg" not in blob.content_type else ""


def version_dict(v, sizes):
    size = sizes.get(v.blob_id, 0) if v.blob_id else sum(sizes.get(int(x), 0) for x in (v.sounds or {}).values())
    return {"n": v.n, "by": v.by.username if v.by else "", "note": v.note, "at": v.saved_at.isoformat(), "size_mb": round(size / MB, 1)}


def file_dict(f, me, request, blobs, full=True):
    versions = sorted(f.versions.all(), key=lambda v: -v.n)
    latest, who = versions[0] if versions else None, holder_of(f)
    blob = blobs.get(latest.blob_id) if latest else None
    sizes = {k: b.size_bytes for k, b in blobs.items()}
    out = {
        "id": f.pk, "kind": f.kind, "app": f.app, "name": f.name, "by": f.by.username if f.by else "", "rev": f.rev,
        "holder": {"username": who.username, "mine": who.id == me.id, "since": f.holder_seen.isoformat()} if who else None,
        "wanted_by": f.wanted_by.username if f.wanted_by and who and who.id == me.id else "",
        "asked": bool(f.wanted_by_id == me.id),
        "latest": version_dict(latest, sizes) if latest else None,
        "can_delete": can_delete(f, me, versions),
        "url": link(blob, request) if blob else "", "media": media_of(blob) if blob else "",
    }
    if full:
        out["versions"] = [version_dict(v, sizes) for v in versions]
    return out


def can_delete(f, me, versions):
    """Its maker, while nobody else has put work into it."""
    return f.by_id == me.id and all(v.by_id == me.id for v in versions)


def state(deal, me, request):
    ok = _deal_accepted(deal, me)
    space = SharedSpace.objects.select_related("cover").filter(deal=deal).first()
    live = deal.status not in _DEAL_OVER
    out = {"can_use": ok, "why": "" if ok else "Accept this collab first. Then you can use what everybody on it shares.", "note": NOTE,
           "cover": None, "offer": None, "best": "", "files": [], "closes_at": None, "open": False,
           "turn_minutes": TURN_MINUTES, "live": live}
    if not ok:
        return out
    if space:
        space.deal = deal
        settle(space)
    tiers = {u.username: membership_for(u).tier for u in people(deal)}
    top = max((RANK.get(t, 0) for t in tiers.values()), default=0)
    # The bigger plan is the one that helps. Named only when it is bigger than somebody else's.
    out["best"] = next((n for n, t in sorted(tiers.items()) if RANK.get(t, 0) == top), "") if len({RANK.get(t, 0) for t in tiers.values()}) > 1 else ""
    mine = tiers.get(me.username) or membership_for(me).tier
    lim = limits_for(mine)
    covering = bool(space and space.cover_id and not space.stopped_at)
    if live:
        out["offer"] = {"plan": PLAN.get(mine, mine), "upload_mb": lim["upload_mb"], "choices_mb": choices(mine), "default_mb": default_mb(mine), "bigger": bigger(mine),
                        "free_mb": round(max(0, lim["storage_mb"] * MB - storage_used_bytes(me)) / MB)}
    if covering:
        tier = membership_for(space.cover).tier
        out["cover"] = {"username": space.cover.username, "mine": space.cover_id == me.id, "plan": PLAN.get(tier, tier),
                        "upload_mb": limits_for(tier)["upload_mb"], "limit_mb": space.limit_mb,
                        "used_mb": round(used_here(space) / MB, 1), "room_mb": round(room(space) / MB)}
        out["open"] = live
    if space:
        out["closes_at"] = space.closes_at.isoformat() if space.closes_at else None
        blobs = {b.pk: b for b in space.blobs.all()}
        rows = (space.files.select_related("by", "holder", "wanted_by").prefetch_related("versions__by").order_by("-saved_at", "-pk"))
        out["files"] = [file_dict(f, me, request, blobs) for f in rows]
    return out


# ---- the doors ----

def _no(detail, code=status.HTTP_400_BAD_REQUEST, **more):
    return Response({"detail": detail, **more}, status=code)


NOT_HERE = ("That collab isn't here, or you aren't on it.", status.HTTP_404_NOT_FOUND)


class SpaceDoor(APIView):
    """Every door here: on the deal, and accepted. `writing` also needs it covered and the collab still going."""
    permission_classes = [IsAuthenticated]

    def enter(self, request, pk, writing=False):
        deal = CollabDeal.objects.select_related("initiator").filter(pk=pk).first()
        if not deal or not on_deal(request.user, deal):
            return None, None, _no(*NOT_HERE)
        if not _deal_accepted(deal, request.user):
            return deal, None, _no("Accept this collab first.", status.HTTP_403_FORBIDDEN)
        space = SharedSpace.objects.select_related("cover").filter(deal=deal).first()
        if space:
            space.deal = deal
            settle(space)
        if writing:
            if deal.status in _DEAL_OVER:
                return deal, space, _no("This collab has ended, so nothing new goes in. You can still keep your own copy.", status.HTTP_409_CONFLICT)
            if not space or not space.cover_id or space.stopped_at:
                return deal, space, _no("Nobody's storage covers this collab yet. One of you turns on “My plan covers this collab's files” first.",
                                        status.HTTP_409_CONFLICT)
        return deal, space, None

    def file(self, space, fid, lock=False):
        if not space:
            return None
        q = SharedFile.objects.select_for_update() if lock else SharedFile.objects
        return q.filter(space=space, pk=fid).first()

    def all(self, deal, request, code=status.HTTP_200_OK, **more):
        return Response({**state(deal, request.user, request), **more}, status=code)


def start_cover(deal, user, limit_mb=None):
    """`user`'s plan covers this collab from now on. Returns the refusal, or None when it is done."""
    tier = membership_for(user).tier
    allowed = choices(tier)
    try:
        limit = int(limit_mb) if limit_mb not in (None, "") else default_mb(tier)
    except (TypeError, ValueError):
        return "How much of your storage? Pick one of the sizes."
    if limit not in allowed:
        return "Pick one of the sizes your plan can set aside."
    with transaction.atomic():
        space, _ = SharedSpace.objects.select_for_update().get_or_create(deal=deal)
        have = used_here(space)
        if space.cover_id and space.cover_id != user.id and not space.stopped_at:
            return f"@{username_of(space.cover_id)} already covers this collab. They stop first, then you can."
        if have > limit * MB:
            return f"There's already {round(have / MB)} MB here, so the limit has to be more than that."
        if space.cover_id != user.id and storage_used_bytes(user) + have > limits_for(tier)["storage_mb"] * MB:
            return f"The {round(have / MB)} MB already here wouldn't fit in your storage."
        space.cover, space.limit_mb, space.stopped_at = user, limit, None
        space.save(update_fields=["cover", "limit_mb", "stopped_at"])
    return None


def username_of(uid):
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(pk=uid).values_list("username", flat=True).first() or "somebody"


class CollabSpaceView(SpaceDoor):
    """GET the shared storage of a collab. POST {cover, limit_mb} turns "my plan covers it" on, changes its limit, or stops it."""

    def get(self, request, pk):
        deal = CollabDeal.objects.select_related("initiator").filter(pk=pk).first()
        if not deal or not on_deal(request.user, deal):
            return _no(*NOT_HERE)
        return self.all(deal, request)

    def post(self, request, pk):
        deal, space, no = self.enter(request, pk)
        if no:
            return no
        want = request.data.get("cover")
        if not isinstance(want, bool):
            return _no("cover must be true or false.")
        if want:
            if deal.status in _DEAL_OVER:
                return _no("This collab has ended.", status.HTTP_409_CONFLICT)
            was = bool(space and space.cover_id == request.user.id and not space.stopped_at)
            why = start_cover(deal, request.user, request.data.get("limit_mb"))
            if why:
                return _no(why, status.HTTP_409_CONFLICT)
            if not was:
                tell(deal, f"🤝 @{request.user.username}'s plan covers the shared files on “{deal.title or 'your collab'}” now.", actor=request.user)
        else:
            if not space or space.cover_id != request.user.id:
                return _no("Your plan isn't covering this collab.", status.HTTP_409_CONFLICT)
            if not space.stopped_at:
                space.stopped_at = timezone.now()
                space.save(update_fields=["stopped_at"])
        return self.all(deal, request)


class CollabSpaceFilesView(SpaceDoor):
    """POST a file (multipart): a new one, or with `file_id` and `rev` the next version of one."""
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        deal, space, no = self.enter(request, pk, writing=True)
        if no:
            return no
        f, fid = request.FILES.get("file"), str(request.data.get("file_id") or "")
        if not f:
            return _no("Send a file.")
        row = None
        if fid:
            row = self.file(space, fid) if fid.isdigit() else None
            if not row or row.kind != "file":
                return _no("That file isn't here any more.", status.HTTP_404_NOT_FOUND)
        elif space.files.count() >= MAX_FILES:
            return _no(f"There are {MAX_FILES} shared files here already. Take one away first.", status.HTTP_409_CONFLICT)
        no = refuse_size(space, f.size)
        if no:
            return no
        blob, no = keep(space, f, request.user)
        if no:
            return no
        name = " ".join(str(request.data.get("name") or f.name or "File").split())[:120]
        file, own = save_version(space, row, request.user, base=request.data.get("rev"), name=name, kind="file", blob=blob,
                                 note=request.data.get("note"))
        return self.all(deal, request, status.HTTP_201_CREATED, saved=file.pk, own=own)


class CollabSpaceSoundView(SpaceDoor):
    """The sounds of a session, sent before it. GET says which are here; POST {src, file} adds one, once."""
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, pk):
        _, space, no = self.enter(request, pk)
        return no or Response({"have": sorted(space.blobs.exclude(src="").values_list("src", flat=True)) if space else []})

    def post(self, request, pk):
        _, space, no = self.enter(request, pk, writing=True)
        if no:
            return no
        src, f = str(request.data.get("src") or ""), request.FILES.get("file")
        if not f or not 0 < len(src) <= 60 or not set(src) <= SID_OK:
            return _no("Send a sound and the id the session gives it.")
        have = space.blobs.filter(src=src).first()
        if have:                                          # sent before, by either of you: one copy
            return Response({"src": src, "id": have.pk})
        no = refuse_size(space, f.size)
        if no:
            return no
        blob, no = keep(space, f, request.user, src=src)
        return no or Response({"src": src, "id": blob.pk}, status=status.HTTP_201_CREATED)


class CollabSpaceSessionView(SpaceDoor):
    """PUT {session, app, name, file_id?, rev?, note?}: a DAW session goes in, or a save of one that is here."""

    def put(self, request, pk):
        import json
        deal, space, no = self.enter(request, pk, writing=True)
        if no:
            return no
        d = request.data or {}
        session, fid = d.get("session"), d.get("file_id")
        if not isinstance(session, dict) or not isinstance(session.get("sources", {}), dict):
            return _no("session (an object) required.")
        if len(json.dumps(session)) > MAX_JSON_BYTES:
            return _no("That session's arrangement is too large to share.", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        row = None
        if fid:
            row = self.file(space, fid) if str(fid).isdigit() else None
            if not row or row.kind != "session":
                return _no("That session isn't here any more. Your own copy is still on this device.", status.HTTP_404_NOT_FOUND)
        elif space.files.count() >= MAX_FILES:
            return _no(f"There are {MAX_FILES} shared files here already. Take one away first.", status.HTTP_409_CONFLICT)
        srcs = [str(k) for k in session.get("sources", {})]
        sounds = dict(space.blobs.filter(src__in=srcs).values_list("src", "pk")) if srcs else {}
        name = " ".join(str(d.get("name") or session.get("name") or "Session").split())[:120]
        file, own = save_version(space, row, request.user, base=d.get("rev"), name=name, kind="session", app=str(d.get("app") or "")[:30],
                                 data=session, sounds=sounds, note=d.get("note"))
        return Response({"id": file.pk, "rev": file.rev, "name": file.name, "own": own, "missing": len(set(srcs) - set(sounds)),
                         "mine": bool(holder_of(file) and file.holder_id == request.user.id)})


def keep(space, f, user, src=""):
    """Store one file. (blob, None), or (None, the refusal)."""
    from music_connectz.mediastorage import why

    from .views import is_owner
    try:
        with transaction.atomic():
            row = SharedBlob(space=space, src=src, name=(f.name or "file")[:160], size_bytes=f.size, by=user,
                             content_type=str(getattr(f, "content_type", "") or "")[:120])
            row.file.save(f.name or "file", f, save=False)
            if row.file.storage.size(row.file.name) != f.size:
                raise OSError("short write")
            row.save()
        return row, None
    except IntegrityError:                               # the same sound, sent twice at once: the first one is it
        try:
            row.file.storage.delete(row.file.name)
        except Exception:  # noqa: BLE001
            pass
        return space.blobs.get(src=src), None
    except Exception as exc:  # noqa: BLE001 - a bucket raises its own errors
        log.exception("collab space: storage refused %s bytes", f.size)
        return None, _no("That didn't save on our side, so nothing changed. Please try again."
                         + (f" (Owner: the storage said {why(exc)})" if is_owner(user) else ""), status.HTTP_503_SERVICE_UNAVAILABLE)


def save_version(space, row, user, *, base=None, name, kind, app="", data=None, sounds=None, blob=None, note=""):
    """Save into `row`, or make a new file. (file, own): `own` is true when it had to become a file of its own.

    A save goes on top only with the turn, and only on top of what the saver last saw."""
    now, note = timezone.now(), " ".join(str(note or "").split())[:200]
    with transaction.atomic():
        own = False
        if row:
            row = SharedFile.objects.select_for_update().get(pk=row.pk)
            who = holder_of(row)
            if (who and who.id != user.id) or str(base) != str(row.rev):
                own, name, app, row = True, f"{row.name[:120 - len(user.username) - 13]} (@{user.username}'s own)", app or row.app, None
        if not row:
            row = SharedFile.objects.create(space=space, kind=kind, app=app, name=name, by=user)
        if kind == "session" or holder_of(row):          # sending a plain file is not a turn at it
            take(row, user)
        last = row.versions.order_by("-n").first()
        into = (last and kind == "session" and last.by_id == user.id and not last.note and not note
                and last.started_at > now - timedelta(minutes=SAME_VERSION_MINUTES))
        if into:
            last.data, last.sounds, last.saved_at = data, sounds or {}, now
            last.save(update_fields=["data", "sounds", "saved_at"])
        else:
            SharedVersion.objects.create(file=row, n=(last.n if last else 0) + 1, by=user, note=note, data=data, sounds=sounds or {},
                                         blob=blob, started_at=now, saved_at=now)
            old = list(row.versions.order_by("-n").values_list("pk", flat=True)[KEEP[kind]:])
            if old:
                SharedVersion.objects.filter(pk__in=old).delete()
        row.rev, row.saved_at = row.rev + 1, now
        if kind == "session" and app:
            row.app = app
        row.save(update_fields=["rev", "saved_at", "app"])
    return row, own


class CollabSpaceFileView(SpaceDoor):
    """GET one (a session comes with its arrangement and where each sound is). PATCH {name}. DELETE takes your own away."""

    def get(self, request, pk, fid):
        _, space, no = self.enter(request, pk)
        if no:
            return no
        f = self.file(space, fid)
        if not f:
            return _no("That isn't here any more.", status.HTTP_404_NOT_FOUND)
        n = str(request.query_params.get("v") or "")
        v = f.versions.filter(n=n).first() if n.isdigit() else f.versions.order_by("-n").first()
        if not v:
            return _no("That version isn't here any more.", status.HTTP_404_NOT_FOUND)
        blobs = {b.pk: b for b in space.blobs.all()}
        sounds = {src: {"url": link(blobs[int(b)], request), "size_bytes": blobs[int(b)].size_bytes}
                  for src, b in (v.sounds or {}).items() if int(b) in blobs}
        return Response({**file_dict(f, request.user, request, blobs, full=False), "n": v.n, "session": v.data, "sounds": sounds})

    def patch(self, request, pk, fid):
        deal, space, no = self.enter(request, pk, writing=True)
        if no:
            return no
        f, name = self.file(space, fid), " ".join(str(request.data.get("name") or "").split())[:120]
        if not f:
            return _no("That isn't here any more.", status.HTTP_404_NOT_FOUND)
        if not name:
            return _no("Give it a name.")
        f.name = name
        f.save(update_fields=["name"])
        return self.all(deal, request)

    def delete(self, request, pk, fid):
        deal, space, no = self.enter(request, pk)
        if no:
            return no
        f = self.file(space, fid)
        if not f:
            return _no("That isn't here any more.", status.HTTP_404_NOT_FOUND)
        if not can_delete(f, request.user, list(f.versions.all())):
            return _no("Only the person who put it here can take it away, and only while nobody else has worked on it.", status.HTTP_403_FORBIDDEN)
        ids = {int(x) for v in f.versions.all() for x in [*(v.sounds or {}).values(), *([v.blob_id] if v.blob_id else [])]}
        f.delete()
        drop_unused(space, ids)
        return self.all(deal, request)


def drop_unused(space, ids):
    """Of these stored files, the ones no version names any more go now, so the room is back at once."""
    still = set()
    for v in SharedVersion.objects.filter(file__space=space).only("sounds", "blob_id"):
        still |= {int(x) for x in (v.sounds or {}).values()} | ({v.blob_id} if v.blob_id else set())
    space.blobs.filter(pk__in=ids - still).delete()


class CollabSpaceTurnView(SpaceDoor):
    """POST {do}: take, keep (still here), give, or ask."""

    def post(self, request, pk, fid):
        me, do = request.user, str(request.data.get("do") or "")
        if do not in ("take", "keep", "give", "ask"):
            return _no("do must be take, keep, give or ask.")
        deal, space, no = self.enter(request, pk, writing=do in ("take", "ask"))
        if no:
            return no
        after = None
        with transaction.atomic():
            f = self.file(space, fid, lock=True)
            if not f:
                return _no("That isn't here any more.", status.HTTP_404_NOT_FOUND)
            who = holder_of(f)
            if do == "take" and not take(f, me):
                return _no(f"@{who.username} is working on it. Ask for a turn, or listen for now.", status.HTTP_409_CONFLICT,
                           holder={"username": who.username, "mine": False})
            if do == "keep" and f.holder_id == me.id:
                f.holder_seen = timezone.now()
                f.save(update_fields=["holder_seen"])
            if do == "give" and f.holder_id == me.id:
                changed, wanted = f.rev != f.held_from, f.wanted_by
                f.holder = f.holder_seen = f.wanted_by = f.wanted_at = None
                f.save(update_fields=["holder", "holder_seen", "wanted_by", "wanted_at"])
                after = (changed, wanted)
            if do == "ask" and who and who.id != me.id:
                again = f.wanted_by_id == me.id and f.wanted_at and f.wanted_at > timezone.now() - timedelta(minutes=TURN_MINUTES)
                if not again:
                    f.wanted_by, f.wanted_at = me, timezone.now()
                    f.save(update_fields=["wanted_by", "wanted_at"])
                    tell(deal, f"🙋 @{me.username} would like a turn on “{f.name[:80]}”.", actor=me, only=who)
        if after:
            changed, wanted = after
            if wanted:
                tell(deal, f"🎛️ It's your turn: @{me.username} is done with “{f.name[:80]}”.", actor=me, only=wanted)
            if changed:
                for u in people(deal):
                    if u.id not in (me.id, wanted.id if wanted else 0):
                        tell(deal, f"🎛️ @{me.username} worked on “{f.name[:80]}”. It's free if you want a turn.", actor=me, only=u)
        blobs = {b.pk: b for b in space.blobs.all()}
        return Response(file_dict(f, me, request, blobs, full=False))


class CollabSpaceVersionView(SpaceDoor):
    """POST brings an earlier version back, as a new one on top. DELETE removes an earlier one and frees what only it used."""

    def _find(self, request, pk, fid, n, writing):
        deal, space, no = self.enter(request, pk, writing=writing)
        if no:
            return deal, space, None, None, no
        f = self.file(space, fid)
        v = f.versions.filter(n=n).first() if f else None
        return deal, space, f, v, None if v else _no("That version isn't here any more.", status.HTTP_404_NOT_FOUND)

    def post(self, request, pk, fid, n):
        deal, space, f, v, no = self._find(request, pk, fid, n, True)
        if no:
            return no
        who = holder_of(f)
        if who and who.id != request.user.id:
            return _no(f"@{who.username} is working on it. Ask for a turn first.", status.HTTP_409_CONFLICT)
        save_version(space, f, request.user, base=f.rev, name=f.name, kind=f.kind, app=f.app, data=v.data, sounds=v.sounds, blob=v.blob,
                     note=f"Back to version {v.n}")
        return self.all(deal, request)

    def delete(self, request, pk, fid, n):
        deal, space, f, v, no = self._find(request, pk, fid, n, False)
        if no:
            return no
        if v.n == f.versions.order_by("-n").values_list("n", flat=True).first():
            return _no("That's the newest version, so it stays.", status.HTTP_409_CONFLICT)
        if request.user.id not in (v.by_id, space.cover_id):
            return _no("Only the person who saved it, or the one whose storage it uses, can remove it.", status.HTTP_403_FORBIDDEN)
        ids = {int(x) for x in (v.sounds or {}).values()} | ({v.blob_id} if v.blob_id else set())
        v.delete()
        drop_unused(space, ids)
        return self.all(deal, request)


class SharedTakeView(APIView):
    """One stored file, by a link signed for it. Links are only ever handed to somebody on the collab."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        from .narrator import ranged
        try:
            b = SharedBlob.objects.get(pk=signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600))
        except signing.BadSignature:
            return _no("That link has run out. Open the collab again.", status.HTTP_403_FORBIDDEN)
        except SharedBlob.DoesNotExist:
            return _no("That file isn't here.", status.HTTP_404_NOT_FOUND)
        kind = b.content_type if media_of(b) else "application/octet-stream"      # nothing a member sent is ever run as a page of ours
        name = "".join(c if c.isascii() and (c.isalnum() or c in " -_.") else "_" for c in b.name).strip()[:120] or "file"
        saves_as = f'attachment; filename="{name}"' if request.query_params.get("dl") or not media_of(b) else "inline"
        # From a bucket the browser fetches it there, unless a script is reading it (`via`), which a bucket may not allow.
        if getattr(b.file.storage, "bucket_name", None) and not request.query_params.get("via"):
            return HttpResponseRedirect(b.file.storage.url(b.file.name, expire=3600, parameters={
                "ResponseContentDisposition": saves_as, "ResponseContentType": kind}))
        try:
            r = ranged(request, b.file.storage.open(b.file.name), b.size_bytes, kind)
        except Exception:  # noqa: BLE001
            return _no("That file isn't here.", status.HTTP_404_NOT_FOUND)
        if r.status_code < 400:
            r["Content-Disposition"], r["Cache-Control"], r["X-Content-Type-Options"] = saves_as, "private, no-store", "nosniff"
        return r
