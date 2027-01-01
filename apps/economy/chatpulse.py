"""Messages that arrive at once, without a socket server.

A chat used to be read whole every 8 seconds, so an answer could take 8 seconds to show. We run two workers of four threads, and a
connection held open per reader would use them all up. So a screen asks one small question about once a second instead: has my number
moved? Only when it has is the chat read.

- **One row a member** (`ChatPulse.n`), moved by every write that changes what somebody sees: a message, an edit, one taken back, a
  reaction, a pin, a direct message being read, an invitation. Asking costs a query by primary key.
- **Moved after the write is saved, and swallowed.** A number that failed to move costs a few seconds (the screens still read the chat
  on a slow clock); it must never cost the message.
- **Reading a group moves nobody's number**: fifty people reading one message would be 2,500 reloads.
- **Typing** is sent with the question, lasts `TYPING_SECONDS`, and is shown only while read receipts are on for that person: both say
  what somebody is doing right now, so one switch covers both.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    ChatPulse, GroupChatMember, GroupMessage, GroupMessageReaction, Message, MessageReaction, Profile, blocked_user_ids,
)

log = logging.getLogger(__name__)
TYPING_SECONDS = 6


def bump(user_ids):
    """Something these members can see has changed."""
    ids = sorted({i for i in user_ids if i})

    def move():
        try:
            have = set(ChatPulse.objects.filter(pk__in=ids).values_list("pk", flat=True))
            ChatPulse.objects.bulk_create([ChatPulse(user_id=i) for i in ids if i not in have], ignore_conflicts=True)
            ChatPulse.objects.filter(pk__in=ids).update(n=F("n") + 1)
        except Exception:   # noqa: BLE001 - see the module's second rule
            log.exception("chatpulse: couldn't move")
    if ids:
        transaction.on_commit(move)


def bump_chat(chat_id):
    bump(GroupChatMember.objects.filter(chat_id=chat_id, state=GroupChatMember.JOINED).values_list("user_id", flat=True))


@receiver(post_save, sender=Message, dispatch_uid="pulse_dm")
def _dm(sender, instance, **kw):
    bump((instance.sender_id, instance.recipient_id))


@receiver([post_save, post_delete], sender=MessageReaction, dispatch_uid="pulse_dm_react")
def _dm_react(sender, instance, **kw):
    who = Message.objects.filter(pk=instance.message_id).values_list("sender_id", "recipient_id").first()
    bump(who or ())


@receiver(post_save, sender=GroupMessage, dispatch_uid="pulse_group")
def _group(sender, instance, **kw):
    bump_chat(instance.chat_id)


@receiver([post_save, post_delete], sender=GroupMessageReaction, dispatch_uid="pulse_group_react")
def _group_react(sender, instance, **kw):
    chat = GroupMessage.objects.filter(pk=instance.message_id).values_list("chat_id", flat=True).first()
    if chat:
        bump_chat(chat)


@receiver(post_save, sender=GroupChatMember, dispatch_uid="pulse_member")
def _member(sender, instance, **kw):
    bump((instance.user_id,))


def _typing(me, place):
    """Who is typing to me here right now, by username."""
    rows = list(ChatPulse.objects.filter(typing_in=place, typing_at__gte=timezone.now() - timedelta(seconds=TYPING_SECONDS))
                .exclude(pk=me.id).values_list("pk", "user__username")[:10])
    if not rows:
        return []
    quiet = set(Profile.objects.filter(user_id__in=[r[0] for r in rows], dm_read_receipts=False).values_list("user_id", flat=True))
    quiet |= blocked_user_ids(me)
    return [name for uid, name in rows if uid not in quiet]


class ChatPulseView(APIView):
    """POST messages/pulse/ {with? | chat?, typing?} → {n, typing: [usernames]}"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django.contrib.auth import get_user_model

        from .chatz import enter
        me, d = request.user, request.data if isinstance(request.data, dict) else {}
        row = ChatPulse.objects.filter(pk=me.id).first()
        place, here = "", ""                   # where I would be typing, and where somebody typing to me would be
        if d.get("chat"):
            pk = str(d["chat"])
            if pk.isdigit() and len(pk) < 12 and enter(me, int(pk)):
                place = here = f"chat:{int(pk)}"
        elif d.get("with"):
            other = get_user_model().objects.filter(username=str(d["with"])[:150]).values_list("pk", flat=True).first()
            if other:
                place, here = f"dm:{other}", f"dm:{me.id}"
        if d.get("typing") is True and place:
            ChatPulse.objects.update_or_create(user=me, defaults={"typing_in": place, "typing_at": timezone.now()})
        elif d.get("typing") is False and row and row.typing_in:
            ChatPulse.objects.filter(pk=me.id).update(typing_in="", typing_at=None)
        names = _typing(me, here) if here else []
        if here.startswith("dm:"):             # somebody else typing to me is not news in this chat
            names = [n for n in names if n == d.get("with")]
        return Response({"n": row.n if row else 0, "typing": names})
