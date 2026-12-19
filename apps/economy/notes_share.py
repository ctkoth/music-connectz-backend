"""SentenceZ: share a note as a link, or post it to PostZ. (A note is coached by the writing coach already on the screen.)

Both doors read the note from the member's own account row. NOTHING in a request body reaches the shared words: a request that
named a title or text would be a way to publish words the member never wrote under their handle.

- **A link is a snapshot.** Pressing Share copies the note's title and PLAIN text into `NoteShare`; the public page shows that
  copy, so editing the note never changes what strangers read until the member presses Update. Pictures and tables are not in it
  (they are the member's uploads and layout; a public page of them would need its own safe renderer), and the screen says so.
- **How many live links is the plan's** (`note_links`: Free 3, Premium 6, StatZ 12, owner unlimited). Only a NEW link is refused;
  updating and taking one down are always allowed and a member over the number keeps every link.
- **A link only works while its note does.** A trashed note's page answers the same 404 as an unknown token, and deleting the note
  for good cascades the link. The token is random, never the note's id.
- **Open to anyone with the address, said before the press** (logged out too), and it carries the author's handle: that is
  the credit, and the member is told it before pressing.
- **Posting is the ordinary post path** (`postz.create_post`): the note's title, its words as the description (4,000 characters,
  the post's own bound, and never more than the plan's character limit), visibility the member's choice. It is refused BEFORE
  anything is made when the words do not fit, with the number, so a post is never silently cut.
"""
import secrets

from django.db.models import F
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import TIER_LIMITS, higher_tiers_keep, limits_for, over_char_limit
from .models import NoteShare, WorkSave, membership_for

APP = "sentencez"
SNAPSHOT_MAX = 100_000
POST_MAX = 4000
VIS = ("public", "restricted", "private")


def link_cap(user):
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("note_links")


def _note(user, wid):
    """The member's own live note, or None. Same 404 for somebody else's and for one in the Trash."""
    return WorkSave.objects.filter(owner=user, app=APP, wid=wid, trashed_ms__isnull=True).first()


def words_of(row):
    """(title, plain text) from the stored note. The title is the note's own title, else its name."""
    d = row.data if isinstance(row.data, dict) else {}
    title = str(d.get("title") or row.name or "").strip()[:160]
    text = str(d.get("text") or "").replace("\r\n", "\n").strip()
    return title, text


def _used(user):
    return NoteShare.objects.filter(owner=user, work__trashed_ms__isnull=True).count()


def _link(share, request):
    return {"token": share.token, "path": f"/n/{share.token}",
            "views": share.views, "shared_at": share.created_at.isoformat(), "updated_at": share.updated_at.isoformat(),
            "title": share.title, "chars": len(share.text)}


def _state(request, row):
    user = request.user
    title, text = words_of(row)
    share = NoteShare.objects.filter(work=row).first()
    cap = link_cap(user)
    used = _used(user)
    char_cap = limits_for(membership_for(user).tier)["char_limit"]
    fits_post = bool(title and text) and len(text) <= POST_MAX and len(text) <= char_cap
    why = ""
    if not title:
        why = "Give the note a title first: a post needs one."
    elif not text:
        why = "There are no words in this note yet."
    elif len(text) > POST_MAX:
        why = f"A post holds {POST_MAX:,} characters and this note has {len(text):,}. Share it as a link instead, or post part of it."
    elif len(text) > char_cap:
        why = f"Your plan's limit is {char_cap:,} characters and this note has {len(text):,}."
    return {
        "link": _link(share, request) if share else None,
        "stale": bool(share and (share.title != title or share.text != text[:SNAPSHOT_MAX])),
        "limit": cap, "used": used, "left": None if cap is None else max(0, cap - used),
        "next": higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("note_links"), membership_for(user).tier, "keeps", " links"),
        "chars": len(text), "has_words": bool(text),
        "post": {"ok": fits_post, "why": why, "max": POST_MAX, "chars": len(text), "free": True},
        "note": ("Anyone with the address can read this, signed in or not, and it shows your handle. It is a copy of the words as they are "
                 "now (plain text: pictures and tables are not in it), so editing the note changes nothing until you press Update. "
                 "Taking the link down, trashing or deleting the note ends it. Free."),
    }


def _token():
    return secrets.token_urlsafe(16)


class NoteShareView(APIView):
    permission_classes = [IsAuthenticated]

    def _row(self, request, app, wid):
        return _note(request.user, wid) if app == APP else None

    def get(self, request, app, wid):
        row = self._row(request, app, wid)
        if row is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_state(request, row))

    def post(self, request, app, wid):
        """Make the link, or update its copy. A new link at the plan's number is refused (402); an update never is."""
        row = self._row(request, app, wid)
        if row is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        title, text = words_of(row)
        if not text:
            return Response({"detail": "There are no words in this note yet, so there is nothing to share."}, status=status.HTTP_400_BAD_REQUEST)
        share = NoteShare.objects.filter(work=row).first()
        if share is None:
            cap = link_cap(request.user)
            if cap is not None and _used(request.user) >= cap:
                nxt = higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("note_links"), membership_for(request.user).tier, "keeps", " links")
                return Response({"detail": f"You have {cap} notes shared as links, which is what your plan holds. Every one of them stays up; "
                                           f"take one down to share another. {nxt}".strip(), "limit": cap, "used": _used(request.user)},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            share = NoteShare.objects.create(work=row, owner=request.user, token=_token(), title=title, text=text[:SNAPSHOT_MAX])
        else:
            share.title, share.text = title, text[:SNAPSHOT_MAX]
            share.save(update_fields=["title", "text", "updated_at"])
        return Response(_state(request, row), status=status.HTTP_200_OK)

    def delete(self, request, app, wid):
        if app == APP:
            NoteShare.objects.filter(owner=request.user, work__wid=wid, work__app=APP).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PublicNoteView(APIView):
    """GET the shared copy. Open to anyone. An unknown token, a trashed note and a taken-down link all answer the same 404."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        share = NoteShare.objects.filter(token=str(token)[:32], work__trashed_ms__isnull=True).select_related("owner").first()
        if share is None:
            return Response({"detail": "This note isn't shared any more."}, status=status.HTTP_404_NOT_FOUND)
        NoteShare.objects.filter(pk=share.pk).update(views=F("views") + 1)
        return Response({"title": share.title, "text": share.text, "by": share.owner.username,
                         "shared_at": share.created_at.isoformat(), "updated_at": share.updated_at.isoformat()})


class NotePostView(APIView):
    """POST: post the note to PostZ through the ordinary path. Free. The words come from the stored note, never the request."""
    permission_classes = [IsAuthenticated]

    def post(self, request, app, wid):
        row = _note(request.user, wid) if app == APP else None
        if row is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        title, text = words_of(row)
        st = _state(request, row)["post"]
        if not st["ok"]:
            return Response({"detail": st["why"]}, status=status.HTTP_400_BAD_REQUEST)
        if over_char_limit(text, membership_for(request.user).tier):
            return Response({"detail": "That is over your plan's character limit."}, status=status.HTTP_400_BAD_REQUEST)
        vis = str(request.data.get("visibility") or "public").lower()
        if vis not in VIS:
            vis = "public"
        from .postz import create_post
        post, _info, err = create_post(request.user, {"title": title, "description": text, "visibility": vis})
        if err:
            payload, code = err
            return Response(payload, status=code)
        return Response({"id": post.id, "visibility": vis, "title": post.title, "open_in": {"tab": "postz", "target": f"post:{post.id}"}},
                        status=status.HTTP_201_CREATED)
