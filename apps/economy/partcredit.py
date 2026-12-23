"""Who made which part of a piece of work, said by the owner and confirmed (or not) by the member named. Any app's work: the DAWs are the first to ask, and CollabZ, BattleZ,
the coach and Lilith's call-to-action routines read the same credits, so none of them is confined to a DAW session.

The labels themselves ride with the work (a DAW session keeps them on the device). What lives here is the other half: the NAMED member's answer.
Naming a member costs them nothing and proves nothing (the same rule as a collab: "naming is not consent"), so a credit is `pending` until they accept,
and anything that decides who did what, such as CollabZ, BattleZ or the coach, reads only `accepted` ones.

Rules, each one a thing the screens say before a button is pressed:
* Free, spends and earns nothing, and moves no rating, royalty, price or rank. It is a statement of who made a part.
* A closed list of roles, so a label is never free text another member has to read.
* The age wall holds (`may_contact`) and blocks either way refuse, with ONE sentence for both, so a credit cannot be used to learn who is under 18 or who blocked whom.
* Bounded so it cannot be a way to spam a member: a few credits on a part, a few waiting at a time, a daily ceiling (engine bounds, not tier numbers).
* The credited member can decline, or take back an acceptance, whenever they like; the owner can remove a credit whenever they like.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PartCredit, blocked_user_ids, may_contact, notify

User = get_user_model()

APPS = {"dawz": "DAW session", "videoz": "Video project", "imagez": "Picture", "mangaz": "Manga page", "post": "Post",
        "collabz": "Collab", "battlez": "Battle entry", "songz": "SongZ song", "other": "Other work"}
ROLES = {"made": "made it", "played": "played it", "wrote": "wrote it", "produced": "produced it", "mixed": "mixed it", "sang": "sang it",
         "rapped": "rapped it"}
MAX_PER_PART = 8
MAX_WAITING = 40          # credits one member has out that nobody has answered
MAX_PER_DAY = 40
NOTE = ("Naming somebody says who made a part; it is their answer that confirms it. A credit changes no rating, royalty or price. "
        "Collabs and battles use only the confirmed ones.")
SONG_NOTE = " Confirm it and that part's score shows on your ProfileZ."
CANT = "That member can't be credited on this part."


def _clean(text, n):
    return " ".join(str(text or "").split())[:n]


def accepted_for(app, work):
    """The credits a work's named members CONFIRMED: the only ones another app may treat as "who made this"."""
    return list(PartCredit.objects.filter(app=app, work=str(work)[:60], status="accepted").select_related("owner", "credited"))


def credit_dict(c, viewer):
    return {
        "id": c.id, "app": c.app, "app_label": APPS.get(c.app, c.app), "work": c.work, "part": c.part, "part_name": c.part_name, "role": c.role, "role_label": ROLES.get(c.role, c.role),
        "status": c.status, "owner": c.owner.username, "credited": c.credited.username, "created_at": c.created_at.isoformat(),
        "decided_at": c.decided_at.isoformat() if c.decided_at else None, "mine": c.credited_id == viewer.id,
    }


class PartCreditsView(APIView):
    """GET: the credits waiting on me, and the ones I accepted. POST: credit a member on a part."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        base = PartCredit.objects.filter(credited=request.user).select_related("owner", "credited")
        from .songcredits import with_scores
        return Response({
            "waiting": with_scores(credit_dict(c, request.user) for c in base.filter(status="pending")[:50]),
            "accepted": with_scores(credit_dict(c, request.user) for c in base.filter(status="accepted")[:50]),
            "roles": ROLES, "apps": APPS, "note": NOTE, "max_per_part": MAX_PER_PART,
        })

    def post(self, request):
        return make_credit(request.user, request.data)


def make_credit(owner, d):
    """Name a member on a part of the owner's work. Returns the Response, so a screen and the song report say the same things."""
    app = str(d.get("app") or "dawz")
    work, part = _clean(d.get("work") or d.get("session"), 60), _clean(d.get("part"), 60)
    role = str(d.get("role") or "made")
    who = _clean(d.get("username"), 150).lstrip("@")
    if app not in APPS:
        return Response({"detail": "That kind of work can't carry credits."}, status=status.HTTP_400_BAD_REQUEST)
    if not work or not part:
        return Response({"detail": "Say which work and part."}, status=status.HTTP_400_BAD_REQUEST)
    if app == "songz":
        # A song's parts are ours, not the client's string, and a confirmed one shows a score: it must be a real part of the owner's own song.
        from .songcredits import ROLE, name_me, part_of
        found = part_of(owner, work, part)
        if found is None:
            return Response({"detail": "That part isn't on one of your songs."}, status=status.HTTP_404_NOT_FOUND)
        role, d = ROLE.get(found[1]["app_key"], "played"), {**d, "part_name": found[1]["job"]}
        if who.lower() == owner.username.lower():
            return Response({"credit": None, "me": name_me(owner, *found)})      # your own part needs nobody's answer
    if role not in ROLES:
        return Response({"detail": "Pick what they did from the list."}, status=status.HTTP_400_BAD_REQUEST)
    target = User.objects.filter(username__iexact=who).first() if who else None
    if not target:
        return Response({"detail": "No member has that username."}, status=status.HTTP_404_NOT_FOUND)
    if target.id == owner.id:
        return Response({"detail": "You made it, so there is nothing to confirm. Label it with somebody else's name."}, status=status.HTTP_400_BAD_REQUEST)
    if target.id in blocked_user_ids(owner) or not may_contact(owner, target):
        return Response({"detail": CANT}, status=status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        mine = PartCredit.objects.filter(owner=owner)
        existing = mine.filter(app=app, work=work, part=part, credited=target).first()
        if existing:
            if existing.role != role or existing.part_name != _clean(d.get("part_name"), 80):
                existing.role, existing.part_name = role, _clean(d.get("part_name"), 80) or existing.part_name
                existing.save(update_fields=["role", "part_name"])
            return Response({"credit": credit_dict(existing, owner), "created": False})
        if mine.filter(app=app, work=work, part=part).count() >= MAX_PER_PART:
            return Response({"detail": f"A part can name at most {MAX_PER_PART} members."}, status=status.HTTP_400_BAD_REQUEST)
        if mine.filter(status="pending").count() >= MAX_WAITING:
            return Response({"detail": f"{MAX_WAITING} credits are still waiting on an answer. Remove some, or wait for them."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if mine.filter(created_at__gte=timezone.now() - timedelta(hours=24)).count() >= MAX_PER_DAY:
            return Response({"detail": "That's the most credits to send in a day. It opens up again tomorrow."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        c = PartCredit.objects.create(owner=owner, credited=target, app=app, work=work, part=part, part_name=_clean(d.get("part_name"), 80), role=role)
    try:
        label = c.part_name or "a part"
        notify(target, "system", f"@{owner.username} says you {ROLES[role].replace(' it', '')} \"{label}\" ({APPS[app].lower()}). Confirm or decline it in Music ConnectZ.{SONG_NOTE if app == 'songz' else ''}", actor=owner)
    except Exception:
        pass     # a notification must never undo a credit
    return Response({"credit": credit_dict(c, owner), "created": True}, status=status.HTTP_201_CREATED)


class PartCreditWorkView(APIView):
    """GET /partcredit/work/<app>/<id>/ — the credits I made on one work, with each answer."""
    permission_classes = [IsAuthenticated]

    def get(self, request, app, work):
        rows = PartCredit.objects.filter(owner=request.user, app=app[:12], work=work[:60]).select_related("owner", "credited")
        return Response({"credits": [credit_dict(c, request.user) for c in rows], "note": NOTE})


def credits_for_items(app, works, viewer=None):
    """{work: [{username, part_name, role_label}]} for many works in ONE query: only confirmed credits, and never a member the viewer has
    blocked or may not contact (so a credit cannot show a minor to an adult). Used by screens that SHOW who made something (BattleZ entries)."""
    works = [str(w)[:60] for w in works]
    if not works:
        return {}
    skip = blocked_user_ids(viewer) if viewer is not None and getattr(viewer, "is_authenticated", False) else set()
    out, ok = {}, {}
    signed = viewer is not None and getattr(viewer, "is_authenticated", False)
    for c in PartCredit.objects.filter(app=app, work__in=works, status="accepted").select_related("credited").order_by("created_at"):
        u = c.credited
        if u.id in skip:
            continue
        if signed and u.id != viewer.id:
            if u.id not in ok:
                ok[u.id] = may_contact(viewer, u)       # once per person, however many entries they appear on
            if not ok[u.id]:
                continue
        out.setdefault(c.work, []).append({"username": u.username, "part_name": c.part_name, "role": c.role, "role_label": ROLES.get(c.role, c.role)})
    return out


CREW_NOTE = ("These are the people who CONFIRMED a credit on your work. Adding one to a collab only puts them in the room: they still accept the deal, "
             "and no credit sets what anyone is paid. Amounts are yours to agree.")


def crew_for(owner, app=None, work=None):
    """The members who confirmed a credit on this owner's work (one work, or every work when none is named), one row each with the parts, minus
    anybody the owner may not contact. Read-only. Newest first and bounded, so a long history cannot make this a big read."""
    blocked = blocked_user_ids(owner)
    rows = PartCredit.objects.filter(owner=owner, status="accepted")
    if app:
        rows = rows.filter(app=app[:12], work=str(work or "")[:60])
    rows = rows.select_related("credited").order_by("-decided_at", "-created_at")[:200]
    people = {}
    for c in rows:
        u = c.credited
        if u.id in blocked or not may_contact(owner, u):
            continue
        people.setdefault(u.username, {"username": u.username, "parts": []})["parts"].append(
            {"part": c.part, "part_name": c.part_name, "role": c.role, "role_label": ROLES.get(c.role, c.role), "app": c.app, "app_label": APPS.get(c.app, c.app)})
    return list(people.values())


class PartCreditCrewView(APIView):
    """GET /partcredit/crew/<app>/<work>/ — who confirmed a credit on MY work, for starting a collab from it. Own work only: a work id is the
    client's own string, so reading anyone else's credits by guessing one would be a way to learn who made what."""
    permission_classes = [IsAuthenticated]

    def get(self, request, app=None, work=None):
        if app is not None and app not in APPS:
            return Response({"detail": "That kind of work can't carry credits."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"crew": crew_for(request.user, app, work), "note": CREW_NOTE})


class PartCreditDetailView(APIView):
    """POST {accept: bool}: the credited member answers (and may change their mind). DELETE: the owner takes the credit off."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        accept = request.data.get("accept", True) not in (False, "false", "0", 0, "no")
        c = PartCredit.objects.select_related("owner", "credited").filter(pk=pk, credited=request.user).first()
        if not c:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        first = c.status == "pending"
        c.status = "accepted" if accept else "declined"
        c.decided_at = timezone.now()
        c.save(update_fields=["status", "decided_at"])
        if first:
            try:
                notify(c.owner, "system", f"@{request.user.username} {'confirmed' if accept else 'declined'} the credit on \"{c.part_name or 'a part'}\".", actor=request.user)
            except Exception:
                pass
        return Response({"credit": credit_dict(c, request.user)})

    def delete(self, request, pk):
        n, _ = PartCredit.objects.filter(pk=pk, owner=request.user).delete()
        if not n:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)
