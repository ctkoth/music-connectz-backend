"""The owner's moderation tools: edit or remove anyone's comment, post, profile text or REPORTED message, at any age.

`GET  owner/moderate/`                       the queue (open reports, with what each points at) and the action log
`GET  owner/moderate/?ref=comment:12`        one item, as it stands
`POST owner/moderate/ {ref, action, text?, fields?, reason}`   action: edit | delete | dismiss

What makes this safe to hand one person, and each of these is a decision, not an accident:

* **Owner only, on the server.** The screen hiding a button is a courtesy; `is_owner` is the lock.
* **No time limit, because a report has none.** A member's edit window protects readers from words changing under
  them; the owner is neither the author nor a reader being surprised, and a report arrives when it arrives.
* **A reason is required, and the author is told it.** A queue that somebody's words vanish into without a sentence
  is worse than no queue. The author is told what happened and why, never who reported it.
* **An edit is never silent.** A comment or message keeps the earlier text in `edit_history` with `by: "owner"` and an
  `edited_at`, so it reads "edited" and the original survives; the owner is never putting words in a member's mouth
  without a mark. Every action also writes a `ModerationAction` row that outlives the content and the member.
* **A private message is opened only once somebody has REPORTED it.** The owner can act on any public comment, post or
  profile, but a direct message is read and changed only through a report on that exact message (`message:<id>`), so this
  is a way to act on a complaint and not a way to browse private conversations.
* **Profile edits are the member's PUBLIC text, not their declarations.** Bio, name, headline and the like can be
  rewritten or cleared. What a member declared about themselves (substances, orientation, birthday, gender, personality)
  is not for the owner to rewrite; a member who breaks a rule there is dealt with by the account, not by a field.
* **Acting resolves the reports on that item**, so the queue empties as it is dealt with.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Message, ModerationAction, NoteShare, Notification, Post, Report, SocialComment, notify, profile_for

User = get_user_model()
REASON_MIN = 3
REASON_MAX = 200
TEXT_MAX = 5000
# The member's own public words. Everything declared about themselves is deliberately not here.
PROFILE_TEXT_FIELDS = ("display_name", "bio", "headline", "location", "pronouns", "label", "links", "genres",
                       "influences", "gear", "cover_url")
NOUN = {"comment": "comment", "message": "message", "chat": "message", "post": "post", "profile": "profile", "board": "board post",
        "note": "shared note", "beat": "beat listing", "job": "OpportunitieZ posting", "merch": "MerchZ listing"}


def _owner_only(request):
    from .views import is_owner
    if not is_owner(request.user):
        return Response({"detail": "Only the platform owner moderates."}, status=status.HTTP_403_FORBIDDEN)
    return None


def public_history(entries):
    """An edit history as OTHER members may read it. An owner's moderation edit keeps the original for the record
    (`ModerationAction.before` and the entry itself), but serving it would defeat the edit: the abusive text a
    comment was redacted from would be one request away. So a moderated entry says that it happened and when, and
    nothing of what it said."""
    out = []
    for h in entries or []:
        h = h or {}
        out.append({"at": h.get("at"), "by": h.get("by")} if (h.get("by") == "owner" or h.get("moderated")) else h)
    return out


def parse_ref(ref):
    """'comment:12' -> ('comment', '12'). 'user:' is another name for 'profile:'. None when it is not a kind handled here."""
    kind, _, rest = str(ref or "").strip().partition(":")
    kind = {"user": "profile"}.get(kind.lower(), kind.lower())
    if kind not in NOUN or not rest:
        return None
    return kind, rest


def _reported(ref):
    return Report.objects.filter(item_id=ref).exists()


def _load(kind, rest):
    """(object, author) or (None, None). Never the whole table: one row by id."""
    try:
        if kind == "comment":
            o = SocialComment.objects.select_related("user").filter(pk=int(rest)).first()
            return o, getattr(o, "user", None)
        if kind == "message":
            o = Message.objects.select_related("sender", "recipient").filter(pk=int(rest)).first()
            return o, getattr(o, "sender", None)
        if kind == "chat":
            from .models import GroupMessage
            o = GroupMessage.objects.select_related("sender", "chat").filter(pk=int(rest)).first()
            return o, getattr(o, "sender", None)
        if kind == "board":
            from .models import BoardPost
            o = BoardPost.objects.select_related("user").filter(pk=int(rest), deleted_at__isnull=True).first()
            return o, getattr(o, "user", None)
        if kind == "post":
            o = Post.everything.select_related("author").filter(pk=int(rest)).first()
            return o, getattr(o, "author", None)
        if kind == "note":
            # A SentenceZ note shared as a public page, addressed by its link token. Taking it down deletes the LINK, never the note.
            o = NoteShare.objects.select_related("owner").filter(token=str(rest)[:32]).first()
            return o, getattr(o, "owner", None)
        if kind == "beat":
            # A BeatZ listing is public text. Taking it down takes it OFF SALE: artists who licensed it keep their files and proof.
            from .models import BeatZ
            o = BeatZ.objects.select_related("producer").filter(pk=int(rest)).first()
            return o, getattr(o, "producer", None)
        if kind == "merch":
            # Off sale for good; what people already bought stays theirs.
            from .models import MerchItem
            o = MerchItem.objects.select_related("seller").filter(pk=int(rest)).first()
            return o, getattr(o, "seller", None)
        if kind == "job":
            # Taken down, never deleted: the people who answered keep their place on their own list.
            from .models import Opportunity
            o = Opportunity.objects.select_related("owner").filter(pk=int(rest)).first()
            return o, getattr(o, "owner", None)
    except (TypeError, ValueError):
        return None, None
    if kind == "profile":
        u = User.objects.filter(username__iexact=rest).first()
        return u, u
    return None, None


def _view(kind, o, author, ref):
    """What the owner sees of one item. A message is shown only when it has been reported."""
    if o is None:
        return {"ref": ref, "kind": kind, "gone": True}
    out = {"ref": ref, "kind": kind, "gone": False, "author": getattr(author, "username", None)}
    if kind == "comment":
        out.update(text=o.body, on=o.item_id, created_at=o.created_at.isoformat(), edited=bool(o.edited_at))
    elif kind in ("message", "chat"):
        if not _reported(ref):
            return {"ref": ref, "kind": kind, "gone": False, "locked": True, "author": out["author"],
                    "detail": "A private message can be opened only once somebody has reported it."}
        out.update(text=o.body, to=o.recipient.username if kind == "message" else o.chat.name, created_at=o.created_at.isoformat(), edited=bool(o.edited_at),
                   has_media=bool(o.items or getattr(o, "media_url", "")), files=[i.get("title") for i in (o.items or [])],
                   taken_back=bool(o.deleted_at))
    elif kind == "board":
        out.update(text=o.body, title=o.title, on=o.board, created_at=o.created_at.isoformat(), edited=bool(o.edited_at),
                   has_media=bool(o.items), media=[i.get("url") for i in (o.items or [])], poll=(o.poll or {}).get("options") or [])
    elif kind == "post":
        out.update(text=o.description, title=o.title, created_at=o.created_at.isoformat(), visibility=o.visibility,
                   edited=bool(getattr(o, "edited_at", None)))
    elif kind == "note":
        out.update(text=o.text, title=o.title, created_at=o.created_at.isoformat(), edited=False)
    elif kind in ("beat", "merch"):
        out.update(text=o.description, title=o.title, created_at=o.created_at.isoformat(), edited=False)
    elif kind == "job":
        out.update(text=o.about, title=o.title, created_at=o.created_at.isoformat(), edited=False)
    elif kind == "profile":
        p = profile_for(o)
        out.update(fields={f: getattr(p, f, "") for f in PROFILE_TEXT_FIELDS}, text=getattr(p, "bio", ""))
    return out


def _log_row(a):
    return {"id": a.id, "ref": a.ref, "kind": a.kind, "action": a.action, "reason": a.reason,
            "owner": getattr(a.owner, "username", None), "author": getattr(a.target_user, "username", None),
            "before": a.before, "after": a.after, "at": a.created_at.isoformat()}


class OwnerModerateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        no = _owner_only(request)
        if no:
            return no
        ref = request.query_params.get("ref")
        if ref:
            parsed = parse_ref(ref)
            if not parsed:
                return Response({"detail": "That is not something the owner can open here."}, status=status.HTTP_400_BAD_REQUEST)
            o, author = _load(*parsed)
            return Response({**_view(parsed[0], o, author, ref),
                             "reports": [{"reason": r.reason, "note": r.note, "reporter": r.reporter.username,
                                          "resolved": r.resolved} for r in Report.objects.filter(item_id=ref).select_related("reporter")[:20]]})
        grouped = {}
        for r in Report.objects.filter(resolved=False).select_related("reporter").order_by("-created_at")[:300]:
            g = grouped.setdefault(r.item_id, {"ref": r.item_id, "reports": [], "last": r.created_at})
            # An AI answer has no author and often no row, so what the reporter was shown IS the item.
            if r.item_id.startswith("ai:") and r.excerpt and "ai" not in g:
                g["ai"] = {"ref": r.item_id, "kind": "ai", "gone": False, "author": None, "text": r.excerpt}
            g["reports"].append({"reason": r.reason, "note": r.note, "reporter": r.reporter.username})
        queue = []
        for g in list(grouped.values())[:50]:
            parsed = parse_ref(g["ref"])
            item = g.get("ai")
            if parsed:
                o, author = _load(*parsed)
                item = _view(parsed[0], o, author, g["ref"])
            queue.append({"ref": g["ref"], "count": len(g["reports"]), "reports": g["reports"][:5],
                          "last": g["last"].isoformat(), "item": item,
                          "actionable": bool(parsed and item and not item.get("gone") and not item.get("locked"))})
        log = ModerationAction.objects.select_related("owner", "target_user")[:50]
        return Response({"queue": queue, "log": [_log_row(a) for a in log],
                         "note": ("Acting on an item tells its author what happened and why, never who reported it, and resolves "
                                  "the reports on it. An edit keeps the original and shows as edited by the owner.")})

    def post(self, request):
        no = _owner_only(request)
        if no:
            return no
        d = request.data or {}
        ref = str(d.get("ref", "")).strip()
        action = str(d.get("action", "")).lower()
        reason = " ".join(str(d.get("reason", "")).split())[:REASON_MAX]
        parsed = parse_ref(ref)
        if action not in ("edit", "delete", "dismiss"):
            return Response({"detail": "action must be edit, delete or dismiss."}, status=status.HTTP_400_BAD_REQUEST)
        if action == "dismiss":
            n = Report.objects.filter(item_id=ref, resolved=False).update(resolved=True)
            ModerationAction.objects.create(owner=request.user, ref=ref[:160], kind=(parsed or ("other",))[0][:10],
                                            action="dismiss", reason=reason)
            return Response({"dismissed": n})
        if not parsed:
            return Response({"detail": "That is not something the owner can change here."}, status=status.HTTP_400_BAD_REQUEST)
        if len(reason) < REASON_MIN:
            return Response({"detail": "Say why. The member is told what happened and the reason; one word is not a reason."},
                            status=status.HTTP_400_BAD_REQUEST)
        kind, rest = parsed
        o, author = _load(kind, rest)
        if o is None:
            return Response({"detail": "That item is already gone."}, status=status.HTTP_404_NOT_FOUND)
        if kind in ("message", "chat") and not _reported(ref):
            return Response({"detail": "A private message can be acted on only once somebody has reported it."},
                            status=status.HTTP_403_FORBIDDEN)
        if kind == "profile" and action == "delete":
            return Response({"detail": "To remove a whole account use Delete account on the profile; here you can edit or clear its text."},
                            status=status.HTTP_400_BAD_REQUEST)
        now = timezone.now()
        before = _view(kind, o, author, ref)
        before.pop("gone", None)
        with transaction.atomic():
            after = self._apply(kind, o, action, d, now, request.user)
            if isinstance(after, Response):
                return after
            ModerationAction.objects.create(owner=request.user, target_user=author, ref=ref[:160], kind=kind, action=action,
                                            reason=reason, before=before, after=after)
            Report.objects.filter(item_id=ref, resolved=False).update(resolved=True)
        verb = "removed" if action == "delete" else "edited"
        if author and author.id != request.user.id:
            notify(author, "system", f"The platform owner {verb} your {NOUN[kind]}: {reason}", actor=request.user, item_id=ref)
        return Response({"done": action, "ref": ref, "author": getattr(author, "username", None), "after": after})

    @staticmethod
    def _apply(kind, o, action, d, now, owner):
        text = str(d.get("text", ""))[:TEXT_MAX] if d.get("text") is not None else None
        if action == "delete":
            if kind == "profile":
                return Response({"detail": "Not for a profile."}, status=status.HTTP_400_BAD_REQUEST)
            if kind == "beat":
                o.listed = False
                o.save(update_fields=["listed", "updated_at"])
                return {"listed": False}
            if kind == "merch":
                o.taken_down, o.active = True, False
                o.save(update_fields=["taken_down", "active"])
                return {"up": False}
            if kind == "job":
                o.taken_down = True
                o.save(update_fields=["taken_down", "updated_at"])
                return {"up": False}
            if kind == "board":
                # Its author's replies are not the only words here: a reply others answered keeps its place, emptied.
                from .boardz import remove
                remove(o)
                return {"deleted": True}
            o.delete()
            return {"deleted": True}
        # edit
        if kind in ("beat", "merch"):
            return Response({"detail": "A listing is its seller's own offer, so it is taken off sale rather than reworded. Use delete."},
                            status=status.HTTP_400_BAD_REQUEST)
        if kind == "job":
            return Response({"detail": "People answer a posting as its owner wrote it, so it is taken down rather than reworded. Use delete."},
                            status=status.HTTP_400_BAD_REQUEST)
        if kind == "note":
            return Response({"detail": "A shared note is the member's own writing, so it is taken down rather than edited. Use delete: only the public link goes, the note stays theirs."},
                            status=status.HTTP_400_BAD_REQUEST)
        if kind in ("comment", "message", "chat", "board"):
            if not text or not text.strip():
                return Response({"detail": "Give the replacement text, or use delete."}, status=status.HTTP_400_BAD_REQUEST)
            o.edit_history = (o.edit_history or []) + [{"body": o.body, "at": now.isoformat(), "by": "owner"}]
            o.body, o.edited_at = text.strip(), now
            o.save(update_fields=["body", "edit_history", "edited_at"])
            return {"text": o.body}
        if kind == "post":
            title = d.get("title")
            if text is None and title is None:
                return Response({"detail": "Give the new text or title."}, status=status.HTTP_400_BAD_REQUEST)
            fields = []
            earlier = {"title": o.title, "description": o.description, "at": now.isoformat(), "by": owner.username, "moderated": True}
            if text is not None:
                o.description = text.strip()
                fields.append("description")
            if title is not None:
                o.title = str(title).strip()[:160]
                fields.append("title")
            if hasattr(o, "edited_at"):
                o.edited_at = now
                fields.append("edited_at")
            o.edit_history = (o.edit_history or []) + [earlier]
            fields.append("edit_history")
            o.save(update_fields=list(dict.fromkeys(fields)))
            return {"title": o.title, "text": o.description}
        if kind == "profile":
            from .social import clean_profile_field
            given = d.get("fields")
            if not isinstance(given, dict) or not given:
                return Response({"detail": "Give the fields to change, e.g. {\"bio\": \"\"} to clear one."}, status=status.HTTP_400_BAD_REQUEST)
            bad = [f for f in given if f not in PROFILE_TEXT_FIELDS]
            if bad:
                return Response({"detail": f"{', '.join(bad)} is what the member declared about themselves, not public text, so it is not edited here.",
                                 "editable": list(PROFILE_TEXT_FIELDS)}, status=status.HTTP_400_BAD_REQUEST)
            p = profile_for(o)
            changed = {}
            for f, v in given.items():
                setattr(p, f, clean_profile_field(f, v))
                changed[f] = getattr(p, f)
            p.save(update_fields=list(changed))
            return {"fields": changed}
        return Response({"detail": "Not supported."}, status=status.HTTP_400_BAD_REQUEST)
