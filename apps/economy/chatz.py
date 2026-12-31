"""Group chats, inside MessageZ.

- **Being asked is not being in.** Everybody is invited and reads nothing, and is told nothing more, until they join. A "no" is
  kept, so the same chat can't ask twice. Traded away: a chat starts slower than one that just adds people.
- **Only people who already know you can be asked**: they follow you, you have talked, or you are on a collab together
  (`messages_view.is_cold`), and their own rules about who may write to them hold. Otherwise a group would be the free way round
  what a first message to a stranger costs.
- **One age group a chat, no exceptions.** The collab door that lets an adult and a teen write to each other is for two people
  who both agreed to it; a room of twenty is not that. Somebody whose age group changes is out of the chat.
- **Two people who have blocked each other never read each other**, here either, and neither can be asked into the other's chat.
- **You read from when you joined.** What was said before is not shown to somebody new, and the invitation says so.
- Whoever runs it renames it, removes people and can hand it on. When they leave, the longest-standing member runs it. A chat with
  nobody in it is deleted.
- **One notice a chat until you open it**, none if you muted it, and no email. Free; it pays nothing and feeds no rating, reward or
  Lilith task.
- How many you may RUN is the plan's (`group_chats`); being in one is never counted.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Max, Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog, moods, msgparts
from .models import (Block, GroupChat, GroupChatMember, GroupMessage, GroupMessageReaction, Message, Notification, Profile, Report,
                     blocked_user_ids, is_minor, minor_user_ids, membership_for, notify)

User = get_user_model()
M = GroupChatMember
MAX_PEOPLE = 50          # joined and asked together: the screen's bound, not a plan's number
MAX_ASKS_A_DAY = 60      # an abuse guard
NAME_MAX = 60
NOTE = ("Free. People you ask join only if they say yes, and they read from when they joined. You can ask people in your age group who "
        "follow you, have talked with you, or are on a collab with you.")
GONE = "That chat isn't here."
CANT = "@{} can't be asked into this chat. " + NOTE.split(". ", 2)[2]


def _no(detail, code=status.HTTP_400_BAD_REQUEST, **more):
    return Response({"detail": detail, **more}, status=code)


def _group(user):
    return not is_minor(user)


def _name(raw):
    return " ".join(str(raw or "").split())[:NAME_MAX]


def leave(member, state=M.LEFT):
    """Out, and the chat stays in somebody's hands. With nobody left in it, it goes."""
    member.state, member.joined_at = state, None
    member.save(update_fields=["state", "joined_at"])
    settle(member.chat)


def settle(chat):
    first = chat.members.filter(state=M.JOINED).order_by("joined_at", "id").first()
    if first is None:
        GroupChat.objects.filter(pk=chat.pk).delete()
    elif not chat.members.filter(state=M.JOINED, user_id=chat.owner_id).exists():
        chat.owner_id = first.user_id
        chat.save(update_fields=["owner"])


@receiver(post_delete, sender=GroupChatMember, dispatch_uid="chatz_member_gone")
def _member_gone(sender, instance, **kw):
    """An account was deleted: the same as leaving."""
    def after():
        chat = GroupChat.objects.filter(pk=instance.chat_id).first()
        if chat:
            settle(chat)
    transaction.on_commit(after)


def enter(user, pk, states=(M.JOINED,)):
    """My place in this chat, or None: one answer for not mine, not there and the other age group."""
    m = M.objects.filter(chat_id=pk, user=user, state__in=states).select_related("chat").first()
    return m if m and m.chat.adult_group == _group(user) else None


def tidy(chat):
    """Take out anybody whose age group is no longer this chat's (a birthday, or one corrected)."""
    people = list(chat.members.filter(state__in=(M.JOINED, M.INVITED)))
    minors = minor_user_ids([p.user_id for p in people])
    for p in people:
        if (p.user_id in minors) == chat.adult_group:
            leave(p)


def seen_by(member, blocked):
    return GroupMessage.objects.filter(chat_id=member.chat_id, id__gt=member.from_id).exclude(sender_id__in=blocked)


# ---- the list ----

def list_for(user):
    """What the chat list adds for groups: {"chats", "invites", "groups"}. A fixed number of queries."""
    rows = list(M.objects.filter(user=user, state__in=(M.JOINED, M.INVITED), chat__adult_group=_group(user))
                .select_related("chat", "invited_by"))
    blocked = blocked_user_ids(user)
    ids = [m.chat_id for m in rows]
    people = {r["chat_id"]: r["n"] for r in M.objects.filter(chat_id__in=ids, state=M.JOINED).order_by().values("chat_id").annotate(n=Count("id"))}
    mine = (GroupMessage.objects.filter(chat__members__user=user, chat__members__state=M.JOINED, id__gt=F("chat__members__from_id"))
            .exclude(sender_id__in=blocked).order_by())
    last = {r["chat_id"]: r["n"] for r in mine.values("chat_id").annotate(n=Max("id"))}
    unread = {r["chat_id"]: r["n"] for r in GroupMessage.objects.filter(
        chat__members__user=user, chat__members__state=M.JOINED, id__gt=F("chat__members__from_id"), chat__members__read_id__lt=F("id"), deleted_at__isnull=True)
        .exclude(sender_id__in=blocked).exclude(sender=user)
        .order_by().values("chat_id").annotate(n=Count("id"))}
    msgs = {m.id: m for m in GroupMessage.objects.filter(pk__in=last.values()).select_related("sender")}
    chats, invites = [], []
    for m in rows:
        if m.state == M.INVITED:
            if m.invited_by_id not in blocked:
                invites.append({"id": m.chat_id, "name": m.chat.name, "by": m.invited_by.username if m.invited_by else "", "people": people.get(m.chat_id, 0)})
            continue
        x = msgs.get(last.get(m.chat_id))
        chats.append({"id": m.chat_id, "name": m.chat.name, "people": people.get(m.chat_id, 0), "muted": m.muted,
                      "unread": unread.get(m.chat_id, 0), "last_mine": bool(x and x.sender_id == user.id),
                      "last": f"{'You' if x.sender_id == user.id else '@' + x.sender.username}: {msgparts.summary(x)}"[:90] if x else "No messages yet",
                      "at": (x.created_at if x else m.joined_at or m.chat.created_at).isoformat()})
    tier = membership_for(user).tier
    return {"chats": chats, "invites": invites,
            "groups": {"running": GroupChat.objects.filter(owner=user).count(), "limit": catalog.limits_for(tier)["group_chats"],
                       "next": catalog.higher_tiers_keep(lambda t: catalog.limits_for(t)["group_chats"], tier, "runs", " chats"),
                       "people_max": MAX_PEOPLE, "note": NOTE}}


# ---- one chat ----

def rows(messages, user, request, seen=None, blocked=None):
    """The same shape as a direct message (`messages_view._msg`), so one screen draws both."""
    ids = [m.id for m in messages]
    counts, mine = {}, {}
    for r in GroupMessageReaction.objects.filter(message_id__in=ids).values("message_id", "user_id", "mood"):
        c = counts.setdefault(r["message_id"], {})
        c[r["mood"]] = c.get(r["mood"], 0) + 1
        if r["user_id"] == user.id:
            mine[r["message_id"]] = r["mood"]
    found = msgparts.lookup(messages, user, request, blocked)
    window = catalog.dm_edit_window_for(membership_for(user).tier)
    out = []
    for m in messages:
        own, q = m.sender_id == user.id, m.reply_to if m.reply_to_id else None
        if q is not None and blocked and q.sender_id in blocked:
            q = None
        out.append({
            "id": m.id, "from": m.sender.username, "mine": own, "body": "" if m.deleted_at else m.body, "deleted": bool(m.deleted_at),
            **msgparts.parts(m, found), "media_url": "", "media_type": "", "at": m.created_at.isoformat(),
            "edited_at": m.edited_at.isoformat() if m.edited_at else None,
            "edited_by_owner": bool(m.edit_history and (m.edit_history[-1] or {}).get("by") == "owner"),
            "edit_seconds_left": max(0, int((m.created_at + timedelta(seconds=window) - timezone.now()).total_seconds())) if own else None,
            "status": {"state": "sent", "seen": sum(1 for r in seen if r >= m.id)} if own and seen is not None else None,
            "pinned": bool(m.pinned_at),
            "reply_to": {"id": q.id, "from": q.sender.username, "body": msgparts.summary(q)[:140]} if q else None,
            "reactions": {"counts": counts.get(m.id, {}), "mine": mine.get(m.id, "")}})
    return out


def info(member, blocked):
    chat = member.chat
    people = list(chat.members.filter(state__in=(M.JOINED, M.INVITED)).select_related("user").order_by("joined_at", "id"))
    runs = chat.owner_id == member.user_id
    return {"id": chat.id, "name": chat.name, "runs": runs, "muted": member.muted, "people_max": MAX_PEOPLE, "note": NOTE,
            "owner": next((p.user.username for p in people if p.user_id == chat.owner_id), ""),
            "people": [{"user": p.user.username, "asked": p.state == M.INVITED, "me": p.user_id == member.user_id} for p in people]}


def ask(user, chat, names):
    """Invite these members. -> (asked, sentences for the ones who can't be)."""
    asked, cant = [], []
    names = list(dict.fromkeys(str(n).strip().lstrip("@") for n in names if str(n).strip()))[:MAX_PEOPLE]
    q = Q(pk__in=[])
    for n in names:
        q |= Q(username__iexact=n)
    found = {u.username.lower(): u for u in User.objects.filter(q, is_active=True)}
    held = {m.user_id: m for m in chat.members.all()}
    count = sum(m.state in (M.JOINED, M.INVITED) for m in held.values())
    inside = [i for i, m in held.items() if m.state == M.JOINED]
    today = M.objects.filter(invited_by=user, asked_at__gte=timezone.now() - timedelta(hours=24)).count()
    from .messages_view import is_cold, refusal
    for n in names:
        u = found.get(n.lower())
        if u is None:
            cant.append(f"No member is called @{n}.")
            continue
        was = held.get(u.id)
        if u.id == user.id or (was and was.state in (M.JOINED, M.INVITED)):
            continue
        if count >= MAX_PEOPLE:
            cant.append(f"A chat holds {MAX_PEOPLE} people.")
            break
        if today >= MAX_ASKS_A_DAY:
            cant.append(f"That is {MAX_ASKS_A_DAY} people asked in a day. Ask the rest tomorrow.")
            break
        if (_group(u) != chat.adult_group or (was and was.state == M.DECLINED) or refusal(user, u) or is_cold(user, u)
                or Block.objects.filter(Q(blocker=u, blocked_id__in=inside) | Q(blocked=u, blocker_id__in=inside)).exists()):
            cant.append(CANT.format(u.username))
            continue
        M.objects.update_or_create(chat=chat, user=u, defaults={"state": M.INVITED, "invited_by": user, "asked_at": timezone.now(), "muted": False})
        notify(u, "message", f"@{user.username} asked you to join the chat “{chat.name}”", actor=user, item_id=f"chat:{chat.id}")
        asked.append(u.username)
        count, today = count + 1, today + 1
    return asked, cant


def tell(m, blocked):
    """One unread notice a chat. Never fails the message."""
    try:
        item = f"chat:{m.chat_id}"
        to = M.objects.filter(chat_id=m.chat_id, state=M.JOINED, muted=False).exclude(user_id__in=blocked | {m.sender_id})
        waiting = set(Notification.objects.filter(item_id=item, read=False, user_id__in=to.values("user_id")).values_list("user_id", flat=True))
        for x in to.exclude(user_id__in=waiting).select_related("user"):
            notify(x.user, "message", f"@{m.sender.username} in {m.chat.name}: {msgparts.summary(m)[:120]}", actor=m.sender, item_id=item)
    except Exception:  # noqa: BLE001
        pass


class ChatsView(APIView):
    """POST messages/chats/ {name, people: [username]} starts one."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, name, people = request.user, _name(request.data.get("name")), request.data.get("people")
        if not name:
            return _no("Give the chat a name.")
        if not isinstance(people, list) or not people:
            return _no("Pick somebody to ask.")
        tier = membership_for(me).tier
        cap = catalog.limits_for(tier)["group_chats"]
        if cap is not None and GroupChat.objects.filter(owner=me).count() >= cap:
            more = catalog.higher_tiers_keep(lambda t: catalog.limits_for(t)["group_chats"], tier, "runs", " chats")
            return _no(f"You run {cap} group chats, which is your plan's number. Every one of them stays. {more}.".replace(" .", ""),
                       status.HTTP_402_PAYMENT_REQUIRED, at_limit=True)
        with transaction.atomic():
            chat = GroupChat.objects.create(name=name, owner=me, adult_group=_group(me))
            M.objects.create(chat=chat, user=me, state=M.JOINED, joined_at=timezone.now())
            asked, cant = ask(me, chat, people)
            if not asked:
                transaction.set_rollback(True)
        if not asked:
            return _no(" ".join(cant) or "Pick somebody other than yourself.")
        return Response({"id": chat.id, "name": chat.name, "asked": asked, "cant": cant}, status=status.HTTP_201_CREATED)


class ChatView(APIView):
    """GET one (?before=<id> reads back). POST {body, items, about, reply_to} or {edit_id, body}. PATCH {name, muted, owner}. DELETE leaves."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from .messages_view import _int, page_size
        me = enter(request.user, pk)
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        tidy(me.chat)
        blocked = blocked_user_ids(request.user)
        full = seen_by(me, blocked).select_related("sender", "reply_to", "reply_to__sender").order_by("-id")
        before, n = _int(request.query_params.get("before")), page_size(request)
        got = list((full.filter(id__lt=before) if before else full)[:n + 1])
        more, got = len(got) > n, got[:n][::-1]
        # Receipts are the member's one setting, and they go both ways here as they do between two people.
        on = {p["user_id"]: p["dm_read_receipts"] for p in Profile.objects.filter(user__chat_memberships__chat_id=pk).values("user_id", "dm_read_receipts")}
        seen = [r["read_id"] for r in M.objects.filter(chat_id=pk, state=M.JOINED).exclude(user=request.user).values("user_id", "read_id")
                if on.get(r["user_id"], True)] if on.get(request.user.id, True) else None
        if before:
            return Response({"messages": rows(got, request.user, request, seen, blocked), "more": more})
        if got and got[-1].id > me.read_id:
            M.objects.filter(pk=me.pk).update(read_id=got[-1].id)
        Notification.objects.filter(user=request.user, item_id=f"chat:{pk}", read=False).update(read=True)
        pinned = list(full.filter(pinned_at__isnull=False)[:catalog.DM_PIN_MAX])
        return Response({"chat": info(me, blocked), "messages": rows(got, request.user, request, seen, blocked), "more": more,
                         "pinned": rows(pinned, request.user, request, None, blocked), "pin_max": catalog.DM_PIN_MAX, "files": msgparts.RULES,
                         "moods": moods.catalog(), "quick_moods": list(moods.QUICK)})

    def post(self, request, pk):
        from .messages_view import _int
        me, d = enter(request.user, pk), request.data
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        body, tier = str(d.get("body") or "").strip(), membership_for(request.user).tier
        cap = catalog.over_char_limit(body, tier)
        if cap:
            return _no(f"Messages on your plan are up to {cap:,} characters. Nothing was sent.")
        blocked = blocked_user_ids(request.user)
        if d.get("edit_id") is not None:
            m = GroupMessage.objects.filter(pk=_int(d["edit_id"]), chat_id=pk, sender=request.user, deleted_at__isnull=True).select_related("sender", "reply_to", "reply_to__sender").first()
            if not m:
                return _no("That message isn't here any more.", status.HTTP_404_NOT_FOUND)
            if timezone.now() > m.created_at + timedelta(seconds=catalog.dm_edit_window_for(tier)):
                return _no("It's too late to edit that one on your plan. You can still delete it.", status.HTTP_403_FORBIDDEN)
            if not body and not (m.items or m.about):
                return _no("Write something, or delete the message.")
            m.edit_history = (m.edit_history or []) + [{"body": m.body, "at": timezone.now().isoformat()}]
            m.body, m.edited_at = body, timezone.now()
            m.save(update_fields=["body", "edit_history", "edited_at"])
            return Response(rows([m], request.user, request, None, blocked)[0])
        items, about, bad = msgparts.clean(request.user, d)
        if bad:
            return _no(bad)
        if not (body or items or about):
            return _no("Write something first.")
        quoted = None
        if d.get("reply_to") not in (None, ""):
            quoted = seen_by(me, blocked).filter(pk=_int(d["reply_to"]), deleted_at__isnull=True).first()
            if not quoted:
                return _no("The message you're answering is gone. Nothing was sent.")
        tidy(me.chat)
        m = GroupMessage.objects.create(chat_id=pk, sender=request.user, body=body, items=items, about=about, reply_to=quoted)
        m.chat = me.chat
        tell(m, blocked)
        return Response(rows([m], request.user, request, [], blocked)[0], status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        me, d = enter(request.user, pk), request.data
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        chat = me.chat
        if "muted" in d:
            if not isinstance(d["muted"], bool):
                return _no("muted is true or false.")
            me.muted = d["muted"]
            me.save(update_fields=["muted"])
        if "name" in d or "owner" in d:
            if chat.owner_id != request.user.id:
                return _no("Only the person running this chat can change that.", status.HTTP_403_FORBIDDEN)
            if "name" in d:
                chat.name = _name(d["name"])
                if not chat.name:
                    return _no("Give the chat a name.")
            if "owner" in d:
                to = chat.members.filter(state=M.JOINED, user__username__iexact=str(d["owner"])).select_related("user").first()
                if not to:
                    return _no("Pick somebody who is in the chat.")
                chat.owner = to.user
                notify(to.user, "message", f"You run the chat “{chat.name}” now", actor=request.user, item_id=f"chat:{chat.id}")
            chat.save(update_fields=["name", "owner"])
        return Response(info(me, blocked_user_ids(request.user)))

    def delete(self, request, pk):
        me = enter(request.user, pk)
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        leave(me)
        return Response({"left": True})


class ChatAnswerView(APIView):
    """POST messages/chats/<id>/answer/ {join: bool} — the invited member's own answer."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, yes = enter(request.user, pk, (M.INVITED,)), request.data.get("join")
        if not me:
            return _no("That invitation isn't open any more.", status.HTTP_404_NOT_FOUND)
        if not isinstance(yes, bool):
            return _no("join is true or false.")
        Notification.objects.filter(user=request.user, item_id=f"chat:{pk}", read=False).update(read=True)
        if not yes:
            me.state = M.DECLINED
            me.save(update_fields=["state"])
            return Response({"joined": False})
        last = GroupMessage.objects.filter(chat_id=pk).aggregate(n=Max("id"))["n"] or 0
        me.state, me.joined_at, me.from_id, me.read_id = M.JOINED, timezone.now(), last, last
        me.save(update_fields=["state", "joined_at", "from_id", "read_id"])
        return Response({"joined": True, "id": pk})


class ChatPeopleView(APIView):
    """POST {people: [...]} asks more in (anybody in the chat may). DELETE {user} takes somebody out (whoever runs it)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, people = enter(request.user, pk), request.data.get("people")
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        if not isinstance(people, list) or not people:
            return _no("Pick somebody to ask.")
        asked, cant = ask(request.user, me.chat, people)
        return Response({**info(me, blocked_user_ids(request.user)), "asked": asked, "cant": cant})

    def delete(self, request, pk):
        me = enter(request.user, pk)
        if not me:
            return _no(GONE, status.HTTP_404_NOT_FOUND)
        if me.chat.owner_id != request.user.id:
            return _no("Only the person running this chat can take somebody out.", status.HTTP_403_FORBIDDEN)
        who = me.chat.members.filter(user__username__iexact=str(request.data.get("user") or ""), state__in=(M.JOINED, M.INVITED)).exclude(user=request.user).first()
        if not who:
            return _no("They aren't in this chat.", status.HTTP_404_NOT_FOUND)
        leave(who)
        return Response(info(me, blocked_user_ids(request.user)))


class ChatMessageView(APIView):
    """POST messages/chats/<id>/m/<mid>/ {react: mood} | {pinned: bool} | {report: reason}. DELETE takes your own back, for everybody."""
    permission_classes = [IsAuthenticated]

    def _find(self, request, pk, mid):
        me = enter(request.user, pk)
        return seen_by(me, blocked_user_ids(request.user)).filter(pk=mid, deleted_at__isnull=True).select_related("sender", "chat").first() if me else None

    def post(self, request, pk, mid):
        m, me, d = self._find(request, pk, mid), request.user, request.data
        if not m:
            return _no("That message isn't here any more.", status.HTTP_404_NOT_FOUND)
        if "react" in d:
            mood = moods.clean(d["react"])
            if mood is None:
                return _no("That isn't one of the moods.")
            had = GroupMessageReaction.objects.filter(message=m, user=me).first()
            if mood == "" or (had and had.mood == mood):
                GroupMessageReaction.objects.filter(message=m, user=me).delete()
            else:
                GroupMessageReaction.objects.update_or_create(message=m, user=me, defaults={"mood": mood})
        elif isinstance(d.get("pinned"), bool):
            if d["pinned"] and not m.pinned_at and GroupMessage.objects.filter(chat_id=pk, pinned_at__isnull=False).count() >= catalog.DM_PIN_MAX:
                return _no(f"A chat can hold {catalog.DM_PIN_MAX} pinned messages. Unpin one first.", status.HTTP_409_CONFLICT)
            m.pinned_at = timezone.now() if d["pinned"] else None
            m.save(update_fields=["pinned_at"])
        elif "report" in d:
            if m.sender_id == me.id:
                return _no("You can only report a message somebody else sent.")
            reason = d["report"] if d["report"] in dict(Report.REASONS) else "other"
            Report.objects.get_or_create(reporter=me, item_id=f"chat:{m.id}", defaults={"reason": reason, "note": str(d.get("note") or "")[:280]})
            return Response({"reported": True, "note": "Reported. They are not told. You can block them separately, and leave the chat."})
        else:
            return _no("Say what to do with it.")
        return Response(rows([m], me, request)[0])

    def delete(self, request, pk, mid):
        m = self._find(request, pk, mid)
        if not m or m.sender_id != request.user.id:
            return _no("That message isn't here any more.", status.HTTP_404_NOT_FOUND)
        msgparts.wipe(m, f"chat:{m.id}")
        return Response({"id": m.id, "deleted": True})


class MessageSearchView(APIView):
    """GET messages/search/?q= — words in anything you can still read, in both kinds of chat, newest first."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .boardz import _snippet
        me, words = request.user, str(request.query_params.get("q") or "").lower().split()[:6]
        if len("".join(words)) < 2:
            return Response({"results": []})
        q = Q()
        for w in words:
            q &= Q(body__icontains=w)
        out = [{"user": (m.recipient if m.sender_id == me.id else m.sender).username, "id": m.id, "from": m.sender.username, "at": m.created_at.isoformat(),
                "text": _snippet(m.body, words)}
               for m in Message.objects.filter(q, Q(sender=me) | Q(recipient=me), deleted_at__isnull=True).select_related("sender", "recipient").order_by("-id")[:30]]
        out += [{"chat": m.chat_id, "name": m.chat.name, "id": m.id, "from": m.sender.username, "at": m.created_at.isoformat(), "text": _snippet(m.body, words)}
                for m in GroupMessage.objects.filter(q, chat__members__user=me, chat__members__state=M.JOINED, id__gt=F("chat__members__from_id"),
                                                     chat__adult_group=_group(me), deleted_at__isnull=True)
                .exclude(sender_id__in=blocked_user_ids(me)).select_related("sender", "chat").order_by("-id")[:30]]
        return Response({"results": sorted(out, key=lambda r: r["at"], reverse=True)[:40]})
