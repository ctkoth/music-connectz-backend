"""Direct messages — persistent cross-user DMs.

Respects blocks, enforces the sender's tier character limit, and notifies the
recipient. GET lists conversations (or a thread with ?with=username, older ones
with &before=<id>). Files and cards are msgparts.py; group chats are chatz.py.

`refusal` is the one answer to "may I write to this member". Anything that makes
a Message has to ask it.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Case, Count, F, IntegerField, Max, Q, When
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datetime import timedelta

from django.utils import timezone

from .catalog import DM_COLD_ENERGY, DM_PIN_MAX, dm_edit_window_for, limits_for
from .models import (
    Message, MessageReaction, Notification, Profile, blocked_user_ids, membership_for, notify, spend_energy, wallet_for,
)
from . import moods, msgparts

User = get_user_model()
logger = logging.getLogger(__name__)


PAGE_MAX = 200


def refusal(me, other):
    """Why `me` may not write to `other`, as {"detail": ...}, or None."""
    if other.id in blocked_user_ids(me):
        return {"detail": "You've blocked this user (or they blocked you)."}
    from .models import NO_CROSS_AGE_MESSAGE, may_message
    if not may_message(me, other):
        return {"detail": NO_CROSS_AGE_MESSAGE, "age_group": True}
    from .gates import reach_block
    return reach_block(me, other)


def _int(raw):
    return int(raw) if str(raw or "").isdigit() and len(str(raw)) < 18 else None


def page_size(request):
    return min(PAGE_MAX, max(20, _int(request.query_params.get("limit")) or PAGE_MAX))


def _receipts_on(user):
    return bool(Profile.objects.filter(user=user).values_list("dm_read_receipts", flat=True).first() is not False)


def _status(m, me, receipts):
    """What the SENDER sees under their own message: "sent", or "seen" with when. Seen is shown only when both people
    have receipts on, so turning them off hides your reading AND your view of theirs. `receipts` is {user_id: bool}."""
    if m.sender_id != me.id:
        return None
    if m.read and m.read_at and receipts.get(me.id, True) and receipts.get(m.recipient_id, True):
        return {"state": "seen", "at": m.read_at.isoformat()}
    return {"state": "sent", "at": m.created_at.isoformat()}


def _msg(m, me, extra=None):
    """One message as the screen draws it. `extra` carries the batched lookups for a whole thread (reactions, receipts)
    so a thread costs the same number of queries at any length."""
    extra = extra or {}
    mine_edit_left = None
    if m.sender_id == me.id:
        window = dm_edit_window_for(membership_for(me).tier) if "window" not in extra else extra["window"]
        left = int((m.created_at + timedelta(seconds=window) - timezone.now()).total_seconds())
        mine_edit_left = max(0, left)
    q = m.reply_to if m.reply_to_id else None
    rx = extra.get("reactions", {}).get(m.id, {})
    return {
        "id": m.id,
        "from": m.sender.username,
        "to": m.recipient.username,
        "mine": m.sender_id == me.id,
        "body": "" if m.deleted_at else m.body,
        "deleted": bool(m.deleted_at),
        **(msgparts.parts(m, extra["parts"]) if "parts" in extra else {"items": [], "about": None}),
        "media_url": m.media_url,
        "media_type": m.media_type,
        "read": m.read,
        "at": m.created_at.isoformat(),
        "edited_at": m.edited_at.isoformat() if m.edited_at else None,
        "edit_history": m.edit_history or [] if m.sender_id == me.id and not m.deleted_at else [],
        "edited_by_owner": bool(m.edit_history and (m.edit_history[-1] or {}).get("by") == "owner"),
        # Seconds left to edit it (0 = closed), so the screen says "edit for 12 more minutes" BEFORE the member tries.
        "edit_seconds_left": mine_edit_left,
        "status": _status(m, me, extra.get("receipts", {})),
        "pinned": bool(m.pinned_at),
        "reply_to": ({"id": q.id, "from": q.sender.username, "body": msgparts.summary(q)[:140], "media": bool(q.media_url or q.items)} if q else None),
        "reactions": {"counts": rx.get("counts", {}), "mine": rx.get("mine", "")},
    }


def _thread_extra(messages, me, other, request):
    """Reactions and receipt settings for a whole thread in two queries."""
    ids = [m.id for m in messages]
    counts, mine = {}, {}
    for r in MessageReaction.objects.filter(message_id__in=ids).values("message_id", "user_id", "mood"):
        d = counts.setdefault(r["message_id"], {})
        d[r["mood"]] = d.get(r["mood"], 0) + 1
        if r["user_id"] == me.id:
            mine[r["message_id"]] = r["mood"]
    reactions = {i: {"counts": counts.get(i, {}), "mine": mine.get(i, "")} for i in ids}
    receipts = {p["user_id"]: p["dm_read_receipts"] for p in
                Profile.objects.filter(user_id__in=[me.id, other.id]).values("user_id", "dm_read_receipts")}
    return {"reactions": reactions, "receipts": receipts, "window": dm_edit_window_for(membership_for(me).tier),
            "parts": msgparts.lookup(messages, me, request)}


def _email_new_message(recipient, sender, body):
    """Tell them by email as well as in-app — once, and never at the message's
    expense.

    `notify()` writes a Notification row and stops there, which is only any use
    to somebody who happens to open the app. A direct message is the one thing
    here that is *waiting on a person*, so it is worth reaching them where they
    are.

    Three refusals, in the order they actually come up:

      * **No address.** Every account made through a provider that hands one
        over has `''` — Twitter gives none at all. Nothing to send to.
      * **Opted out.** A member who turned notifications off meant it.
      * **Already told and not read.** Ten messages in a row is ONE email. A
        second is worth nothing to somebody who has not opened the first, and
        it is exactly how a product teaches people to filter it to spam.

    Wrapped whole and never re-raised: the message is already saved and the
    notification already written. A mail server having a bad day must not turn
    a delivered message into a 500.
    """
    to = (getattr(recipient, "email", "") or "").strip()
    if not to:
        return False
    try:
        prefs = getattr(recipient, "onboarding_preferences", None)
        if prefs is not None and not prefs.notifications_enabled:
            return False
        # Counted BEFORE this message's own notification is written, so the row
        # we just made can never be the one that suppresses its own email.
        if Notification.objects.filter(
            user=recipient, actor=sender, kind="message", read=False
        ).exists():
            return False

        preview = (body or "").strip().replace("\r", "")
        if len(preview) > 300:
            preview = preview[:297] + "..."

        send_mail(
            subject=f"@{sender.username} messaged you on Music ConnectZ",
            message=(
                f"Hi {recipient.username},\n\n"
                f"@{sender.username} sent you a message:\n\n"
                f"{preview}\n\n"
                f"Reply here: {getattr(settings, 'FRONTEND_URL', '').rstrip('/')}/message?with={sender.username}\n\n"
                "You're getting this because someone messaged you directly. "
                "Turn these off in your preferences any time.\n\n"
                "— Music ConnectZ"
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
            recipient_list=[to],
            fail_silently=False,
        )
        return True
    except Exception:
        logger.exception("Could not email @%s about a message", recipient.username)
        return False


def is_cold(me, other):
    """True when `me` writing to `other` opens a conversation with nobody's say-so.

    Free: any earlier message in either direction (a reply, a follow-up), someone
    who follows `me` (they asked to hear from them), and a live accepted collab, a lesson booked between them,
    an OpportunitieZ answer (the poster's way; the answerer's once shortlisted), a MerchZ order between them.
    What is left is a stranger, which is the only case spam needs a price for.
    Read BEFORE the message exists — afterwards every conversation has history.
    """
    from .models import Follow, collab_link
    if Message.objects.filter(Q(sender=me, recipient=other) | Q(sender=other, recipient=me)).exists():
        return False
    if Follow.objects.filter(follower=other, following=me).exists():
        return False
    from apps.lessonz.models import lesson_link         # a booked lesson: they have to be able to find each other
    from .merch_orders import order_link
    from .opportunitiez import answer_link
    return not (collab_link(me, other) or lesson_link(me, other) or answer_link(me, other) or order_link(me, other))


class MessagesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        quote = (request.query_params.get("cost_for") or "").strip()
        if quote:
            # The price for THIS recipient, asked for before the button is pressed.
            other = User.objects.filter(username=quote).first()
            cold = bool(other and other.id != me.id and is_cold(me, other))
            return Response({"to": quote, "cold": cold,
                             "cost_energy": DM_COLD_ENERGY if cold else 0,
                             "energy": max(0, wallet_for(me).energy or 0)})
        peer = (request.query_params.get("with") or "").strip()
        if peer:
            other = User.objects.filter(username=peer).first()
            if not other:
                return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
            thread = Message.objects.filter(
                Q(sender=me, recipient=other) | Q(sender=other, recipient=me)
            ).select_related("sender", "recipient", "reply_to", "reply_to__sender").order_by("-created_at", "-id")
            # The NEWEST ones, drawn oldest first. Slicing the default order kept the first 200 ever, so a long chat
            # stopped showing anything new. `before` reads back from there.
            before, n = _int(request.query_params.get("before")), page_size(request)
            if before:
                thread = thread.filter(id__lt=before)
            thread = list(thread[:n + 1])
            more, thread = len(thread) > n, thread[:n][::-1]
            pinned = []
            if not before:
                # Mark their messages to me as read, with when (shown to them only if both have receipts on).
                if Message.objects.filter(sender=other, recipient=me, read=False).update(read=True, read_at=timezone.now()):
                    from .chatpulse import bump
                    bump((other.id, me.id))
                Notification.objects.filter(user=me, item_id=f"dm:{other.username}", read=False).update(read=True)
                # Asked for on their own: something pinned last month is not in the newest page.
                pinned = list(Message.objects.filter(Q(sender=me, recipient=other) | Q(sender=other, recipient=me), pinned_at__isnull=False)
                              .select_related("sender", "recipient", "reply_to", "reply_to__sender").order_by("id")[:DM_PIN_MAX])
            extra = _thread_extra(list({m.id: m for m in thread + pinned}.values()), me, other, request)
            return Response({"with": other.username, "messages": [_msg(m, me, extra) for m in thread], "more": more,
                             "pinned": [_msg(m, me, extra) for m in pinned],
                             "pin_max": DM_PIN_MAX, "read_receipts": extra["receipts"].get(me.id, True), "files": msgparts.RULES,
                             "moods": moods.catalog(), "quick_moods": list(moods.QUICK)})

        # One row a person, read off every message rather than the newest 500: the count of old messages used to decide
        # whether a chat was still on the list.
        mine = Message.objects.filter(Q(sender=me) | Q(recipient=me))
        rows = list(mine.order_by().annotate(peer=Case(When(sender=me, then=F("recipient_id")), default=F("sender_id"), output_field=IntegerField()))
                    .values("peer").annotate(last=Max("id"), unread=Count("id", filter=Q(recipient=me, read=False, deleted_at__isnull=True)))
                    .order_by("-last")[:300])
        last = {m.id: m for m in Message.objects.filter(pk__in=[r["last"] for r in rows]).select_related("sender", "recipient")}
        convos = []
        for r in rows:
            m = last[r["last"]]
            convos.append({"user": (m.recipient if m.sender_id == me.id else m.sender).username, "last": msgparts.summary(m)[:80],
                           "at": m.created_at.isoformat(), "unread": r["unread"], "last_mine": m.sender_id == me.id})

        # The flat split an older screen renders. Newest 50 is plenty for it.
        flat = list(mine.select_related("sender", "recipient", "reply_to", "reply_to__sender").order_by("-id")[:50])
        extra = {"window": dm_edit_window_for(membership_for(me).tier)}
        inbox = [_msg(m, me, extra) for m in flat if m.recipient_id == me.id]
        sent = [_msg(m, me, extra) for m in flat if m.sender_id == me.id]
        from .chatz import list_for
        return Response({
            "conversations": convos,
            **list_for(me),
            "inbox": inbox,
            "sent": sent,
            # What opening a conversation with a stranger costs; replies and
            # follow-ups are free. `?cost_for=<username>` quotes one recipient.
            "dm_cost_energy": DM_COLD_ENERGY,
        })

    def post(self, request):
        me = request.user
        body = str((request.data or {}).get("body", "")).strip()
        # Edit an existing message (sender only, within the tier's edit window).
        edit_id = (request.data or {}).get("edit_id")
        if edit_id is not None:
            m = Message.objects.filter(pk=_int(edit_id), sender=me, deleted_at__isnull=True).first()
            if not m:
                return Response({"detail": "message not found"}, status=status.HTTP_404_NOT_FOUND)
            window = dm_edit_window_for(membership_for(me).tier)
            if timezone.now() > m.created_at + timedelta(seconds=window):
                return Response({"detail": "edit_window_passed", "window_seconds": window,
                                 "message": f"Messages can be edited for {window // 3600} hours after sending on your plan." if window >= 7200 else f"Messages can be edited for {window // 60} minutes after sending on your plan."},
                                status=status.HTTP_403_FORBIDDEN)
            if not body and not (m.items or m.about):
                return Response({"detail": "body required"}, status=status.HTTP_400_BAD_REQUEST)
            # Record the prior version, then apply the edit.
            m.edit_history = (m.edit_history or []) + [{"body": m.body, "at": timezone.now().isoformat()}]
            m.body = body[: limits_for(membership_for(me).tier)["char_limit"]]
            m.edited_at = timezone.now()
            m.save(update_fields=["body", "edit_history", "edited_at"])
            return Response(_msg(m, me, {"parts": msgparts.lookup([m], me, request)}))

        to = str((request.data or {}).get("to", "")).strip()
        d = request.data or {}
        if not to or not (body or d.get("items") or d.get("about")):
            return Response({"detail": "to and body (or media) required"}, status=status.HTTP_400_BAD_REQUEST)
        other = User.objects.filter(username=to).first()
        if not other:
            return Response({"detail": "unknown user"}, status=status.HTTP_404_NOT_FOUND)
        if other.id == me.id:
            return Response({"detail": "can't message yourself"}, status=status.HTTP_400_BAD_REQUEST)
        no = refusal(me, other)
        if no:
            return Response(no, status=status.HTTP_403_FORBIDDEN)
        items, about, bad = msgparts.clean(me, d)
        if bad:
            return Response({"detail": bad}, status=status.HTTP_400_BAD_REQUEST)
        # Quoting: only a message from THIS conversation, so a quote can never carry words out of somebody else's.
        quoted = None
        if (request.data or {}).get("reply_to") not in (None, ""):
            quoted = Message.objects.filter(
                Q(sender=me, recipient=other) | Q(sender=other, recipient=me),
                pk=_int((request.data or {}).get("reply_to")), deleted_at__isnull=True).select_related("sender").first()
            if not quoted:
                return Response({"detail": "That message isn't in this conversation."}, status=status.HTTP_400_BAD_REQUEST)
        cap = limits_for(membership_for(me).tier)["char_limit"]
        if len(body) > cap:
            return Response({"detail": f"Message exceeds your {cap}-character limit — upgrade for more."}, status=status.HTTP_400_BAD_REQUEST)
        # ZodiacZ — the Rooster speaks first. Both facts have to be read
        # BEFORE the row exists: afterwards this conversation is never new and
        # the distinct-recipient count is always one higher than the truth.
        first_to_them = not Message.objects.filter(sender=me, recipient=other).exists()
        spoken_to = (Message.objects.filter(sender=me)
                     .values_list("recipient_id", flat=True).distinct().count())

        # Answering somebody who messaged you first, when you never have.
        # Read BEFORE the row exists, like `first_to_them` above and for the
        # same reason: afterwards we have always spoken to them and the shape
        # that pays is unrecognisable.
        from . import karmaz
        cold = karmaz.cold_reply(me, other) if first_to_them else None

        # The charge and the message are one unit: a send that fails after the
        # spend rolls the spend back, so a failed attempt is never charged.
        price = DM_COLD_ENERGY if is_cold(me, other) else 0
        with transaction.atomic():
            if price and spend_energy(me, price, f"Message to @{other.username}",
                                      app_key="messagez", target="messagez:compose") is None:
                have = max(0, wallet_for(me).energy or 0)
                return Response({
                    "detail": f"Starting a conversation with someone new costs {price} ⚡ and you have {have}. "
                              "Nothing was sent or charged. Replies are free.",
                    "insufficient": True, "resource": "energy",
                    "cost": {"resource": "energy", "amount": price},
                    "energy_needed": price, "energy_available": have, "energy_short": price - have,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)
            m = Message.objects.create(sender=me, recipient=other, body=body, items=items, about=about,
                                       reply_to=quoted)
        if first_to_them:
            from .signbonus import try_award
            try_award(me, "first_message", stretch=spoken_to + 1 >= 3)
        # Email BEFORE the notification is written: the "already told them"
        # check reads unread notifications, and this message's own row would
        # otherwise suppress its own email.
        try:
            from .welcome_reward import on_reply
            on_reply(me, other)
        except Exception:
            pass
        _email_new_message(other, me, msgparts.summary(m))
        notify(other, "message", f"@{me.username} messaged you 💬", actor=me, item_id=f"dm:{me.username}")
        # What it actually paid, on the reply that earned it. The gain half of
        # the cost/gain rule: a reward the member never sees is a coincidence,
        # and a coincidence changes nobody's behaviour.
        body_out = _msg(m, me, {"parts": msgparts.lookup([m], me, request)})
        body_out["cost_energy"] = price
        if cold and (cold.get("reply") or cold.get("capped")):
            body_out["earned"] = cold
        return Response(body_out, status=status.HTTP_201_CREATED)


def _mine_to_act_on(request, pk):
    """A message the caller is a party to, or None. One answer for 'not yours' and 'not found', so a message id cannot
    be used to find out whether somebody else's conversation exists."""
    me = request.user
    return Message.objects.filter(Q(sender=me) | Q(recipient=me), pk=pk, deleted_at__isnull=True).select_related("sender", "recipient").first()


class MessageDetailView(APIView):
    """DELETE messages/<id>/ — take your own message back, for both people, at any time. Free."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        m = _mine_to_act_on(request, pk)
        if not m or m.sender_id != request.user.id:
            return Response({"detail": "message not found"}, status=status.HTTP_404_NOT_FOUND)
        msgparts.wipe(m, f"message:{m.id}")
        return Response({"id": m.id, "deleted": True})


class MessageReactView(APIView):
    """POST messages/<id>/react/ {mood} — one of the fifty moods, or "" to clear. The same mood again clears it too.

    The other person is told on the FIRST reaction only (changing your mind is not a second notification), and never
    when you react to your own message. Pays nothing and moves nothing."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        m = _mine_to_act_on(request, pk)
        if not m:
            return Response({"detail": "message not found"}, status=status.HTTP_404_NOT_FOUND)
        mood = moods.clean((request.data or {}).get("mood"))
        if mood is None:
            return Response({"detail": "That isn't one of the moods."}, status=status.HTTP_400_BAD_REQUEST)
        me = request.user
        mine = MessageReaction.objects.filter(message=m, user=me).first()
        first = mine is None
        if mood == "" or (mine and mine.mood == mood):
            MessageReaction.objects.filter(message=m, user=me).delete()
        else:
            MessageReaction.objects.update_or_create(message=m, user=me, defaults={"mood": mood})
            # Told only when somebody reacts to THEIR message, never when you react to your own.
            other = m.sender
            if first and other.id != me.id:
                emoji = next((e for k, e, _l in moods.MOODS if k == mood), "")
                notify(other, "message", f"@{me.username} reacted {emoji} to your message", actor=me,
                       item_id=f"dm:{me.username}")
        counts, mine_now = {}, ""
        for r in MessageReaction.objects.filter(message=m).values("user_id", "mood"):
            counts[r["mood"]] = counts.get(r["mood"], 0) + 1
            if r["user_id"] == me.id:
                mine_now = r["mood"]
        return Response({"id": m.id, "reactions": {"counts": counts, "mine": mine_now}})


class MessagePinView(APIView):
    """POST messages/<id>/pin/ {pinned: bool}. Either person can pin or unpin; it shows for both. At most DM_PIN_MAX
    per conversation, and the refusal says which to unpin first. The other person is told when you pin."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        m = _mine_to_act_on(request, pk)
        if not m:
            return Response({"detail": "message not found"}, status=status.HTTP_404_NOT_FOUND)
        me = request.user
        want = bool((request.data or {}).get("pinned", True))
        if want and not m.pinned_at:
            n = Message.objects.filter(
                Q(sender=m.sender, recipient=m.recipient) | Q(sender=m.recipient, recipient=m.sender),
                pinned_at__isnull=False).count()
            if n >= DM_PIN_MAX:
                return Response({"detail": f"A conversation can hold {DM_PIN_MAX} pinned messages. Unpin one first.",
                                 "pin_max": DM_PIN_MAX}, status=status.HTTP_409_CONFLICT)
            m.pinned_at, m.pinned_by = timezone.now(), me
            m.save(update_fields=["pinned_at", "pinned_by"])
            other = m.recipient if m.sender_id == me.id else m.sender
            notify(other, "message", f"@{me.username} pinned a message 📌", actor=me, item_id=f"dm:{me.username}")
        elif not want and m.pinned_at:
            m.pinned_at, m.pinned_by = None, None
            m.save(update_fields=["pinned_at", "pinned_by"])
        return Response({"id": m.id, "pinned": bool(m.pinned_at)})


class MessageReportView(APIView):
    """POST messages/<id>/report/ {reason, note} — report a message in a conversation you are in.

    Goes to the same owner-only queue as every report (`message:<id>`). Three deliberate choices: only the OTHER person's
    message can be reported (you cannot report your own words); the reported person is NOT told (a report that announces
    itself invites retaliation); and the evidence cannot be erased by editing, because every edit keeps the earlier text in
    `edit_history`. Reporting does not block anyone or hide the message — that is the member's separate choice."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from .models import Report
        m = _mine_to_act_on(request, pk)
        if not m:
            return Response({"detail": "message not found"}, status=status.HTTP_404_NOT_FOUND)
        me = request.user
        if m.sender_id == me.id:
            return Response({"detail": "You can only report a message somebody sent you."}, status=status.HTTP_400_BAD_REQUEST)
        reason = str((request.data or {}).get("reason") or "other")
        if reason not in dict(Report.REASONS):
            reason = "other"
        note = str((request.data or {}).get("note") or "")[:280]
        item = f"message:{m.id}"
        Report.objects.get_or_create(reporter=me, item_id=item, defaults={"reason": reason, "note": note})
        return Response({"reported": True, "item": item,
                         "note": "Reported. They are not told, and nothing was blocked — you can block them separately."})


class MessageReceiptsView(APIView):
    """GET/POST messages/receipts/ {on} — read receipts, reciprocal: off means you neither show 'Seen' nor see it."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"on": _receipts_on(request.user),
                         "note": "When this is off, people can't see when you read their messages or that you're typing, and you can't see when "
                                 "they read yours."})

    def post(self, request):
        from .models import profile_for
        p = profile_for(request.user)
        p.dm_read_receipts = bool((request.data or {}).get("on", True))
        p.save(update_fields=["dm_read_receipts"])
        return self.get(request)
