"""Sonday wave 4: a board's own fields, and notes that can @mention the people on it.

**Fields.** A board may add columns of its own to every card — text, a number, a pick-one, a
person, yes/no or a date. Three rules hold it:

* **A closed list of kinds, checked against THIS board.** A pick-one value is one of its
  options; a person is somebody on the board; a number is finite; nothing is parsed out of
  free text. The kind is fixed once the field is made, because changing it would
  reinterpret every value already stored.
* **How many is the board OWNER's plan** (`FIELDS`: Free 3, Premium 6, StatZ 12 — Corey's
  numbers, never typed into a screen). It says how MANY, never whether. A board over the
  count keeps every field and is only refused a new one.
* **A value the field no longer accepts is not shown, never remapped.** A person who left
  the board, an option that was renamed away: the card serves nothing for it rather than a
  stale name or a guess. The stored value stays until somebody edits it.

The summary per field (a number's total, a pick-one's counts, how many are ticked) is the
server's arithmetic over the values the cards hold, and says how many cards it covered —
"12 of 30 cards have one" — so a total of three numbers is not read as a total of the board.

**Mentions.** `@username` in a note reaches that person only when they are ON THIS BOARD,
and everybody who cannot be reached is answered with the SAME sentence: not on the board
and blocked read identically, so a note cannot be used to find out who has blocked you or
who is a member. Nothing is stored about the people who were not told. At most
`MAX_MENTIONS` people are told per note, so one note cannot be turned into a notification
storm, and a mention never notifies the author. Notes belong to their author and go with
them when the account is deleted. Free; nothing is spent or earned.
"""
import math
import re

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.utils.dateparse import parse_date
from rest_framework import status as _st
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.economy.catalog import limits_for, over_char_limit
from apps.economy.models import (
    TIER_FREE,
    TIER_PREMIUM,
    TIER_STATZ,
    SondayCard,
    SondayComment,
    SondayField,
    blocked_user_ids,
    membership_for,
    notify,
)

FIELDS = {TIER_FREE: 3, TIER_PREMIUM: 6, TIER_STATZ: 12}      # unlisted tiers are unlimited
MAX_OPTIONS = 12
OPTION_MAX = 30
LABEL_MAX = 60
TEXT_MAX = 200
NUMBER_MAX = 10 ** 12
MAX_MENTIONS = 10
COMMENT_BOUND = 4000        # the engine's bound; the member's own limit is their plan's character limit
COMMENTS_SHOWN = 200

KINDS = [
    {"key": "text", "label": "Text", "needs": ""},
    {"key": "number", "label": "Number", "needs": ""},
    {"key": "select", "label": "Pick one", "needs": "options"},
    {"key": "person", "label": "Person on the board", "needs": ""},
    {"key": "checkbox", "label": "Yes / no", "needs": ""},
    {"key": "date", "label": "Date", "needs": ""},
]
_KIND_KEYS = {k["key"] for k in KINDS}

NOTE = ("These are this board's own columns. A field can't change kind once it is made, and taking an option or a "
        "person away hides their value on the cards instead of guessing a new one. Free: nothing is spent or earned.")
MENTION_NOTE = ("@name tells that person if they are on this board. Anybody who can't be reached is answered the same way, "
                "whatever the reason, so a note can't be used to find out who is a member or who has blocked you.")
NOT_TOLD = "{} isn't on this board, or can't be reached, so they weren't told."

_MENTION = re.compile(r"(?<![\w.])@([A-Za-z0-9_]{3,20})\b")


# ---- the plan's number -----------------------------------------------------

def field_quota(board):
    tier = membership_for(board.user).tier
    used = board.custom_fields.count()
    cap = FIELDS.get(tier)
    nxt = {TIER_FREE: TIER_PREMIUM, TIER_PREMIUM: TIER_STATZ}.get(tier)
    return {"tier": tier, "per_tier": cap, "used": used, "left": None if cap is None else max(0, cap - used),
            "next_tier": nxt, "next_per_tier": FIELDS.get(nxt) if nxt else None}


# ---- the board's context, built once --------------------------------------

def members(board):
    from .sonday_auto import members_of
    ids = members_of(board)
    names = dict(get_user_model().objects.filter(id__in=ids).values_list("id", "username"))
    return names            # {user id: username} of everybody on the board


def is_member(board, user, role=None):
    """Owner, editor or somebody the board invited. A visitor to a PUBLIC board is a viewer and not a member."""
    if board.user_id == user.id or role in ("owner", "editor"):
        return True
    from apps.economy.models import SondayPermission
    return SondayPermission.objects.filter(board=board, user=user).exists()


class Ctx:
    """Fields + people for one board, read once so a list of cards costs no query per card.

    `names` is who can be NAMED on it. A stranger reading a public board is given none, so a
    person field and the people list never tell them who is on the board."""

    @classmethod
    def for_user(cls, board, user, role=None):
        return cls(board, names=members(board) if is_member(board, user, role) else {})

    def __init__(self, board, fields=None, names=None):
        self.fields = list(fields if fields is not None else board.custom_fields.all())
        self.by_id = {str(f.id): f for f in self.fields}
        self.names = names if names is not None else members(board)


def field_dict(f):
    return {"id": f.id, "label": f.label, "kind": f.kind, "options": f.options or [], "position": f.position}


# ---- cleaning --------------------------------------------------------------

def clean_field(data, current=None):
    """(fields, None) or (None, the sentence saying what is wrong). `kind` is read only on create."""
    out = {}
    if current is None or "label" in data:
        label = " ".join(str(data.get("label") or "").split())[:LABEL_MAX]
        if not label:
            return None, "A field needs a name."
        out["label"] = label
    kind = current.kind if current else str(data.get("kind") or "")
    if current is None:
        if kind not in _KIND_KEYS:
            return None, "Pick what kind of field it is."
        out["kind"] = kind
    if kind == "select" and (current is None or "options" in data):
        raw = data.get("options")
        if not isinstance(raw, list):
            return None, "A pick-one needs its options."
        seen, opts = set(), []
        for o in raw:
            o = " ".join(str(o or "").split())[:OPTION_MAX]
            if o and o.lower() not in seen:
                seen.add(o.lower())
                opts.append(o)
        if not opts:
            return None, "A pick-one needs at least one option."
        if len(opts) > MAX_OPTIONS:
            return None, f"A pick-one holds up to {MAX_OPTIONS} options."
        out["options"] = opts
    return out, None


def _clean_value(f, v, names):
    """(stored, None) / (_DROP, None) to clear / (None, error)."""
    if v is None or v == "":
        return _DROP, None
    if f.kind == "text":
        t = " ".join(str(v).split())
        if len(t) > TEXT_MAX:
            return None, f"“{f.label}” holds up to {TEXT_MAX} characters."
        return t, None
    if f.kind == "number":
        if isinstance(v, bool):
            return None, f"“{f.label}” needs a number."
        try:
            n = float(v)
        except (TypeError, ValueError):
            return None, f"“{f.label}” needs a number."
        if not math.isfinite(n) or abs(n) > NUMBER_MAX:
            return None, f"“{f.label}” needs a number under {NUMBER_MAX:,}."
        return (int(n) if n.is_integer() else round(n, 6)), None
    if f.kind == "select":
        hit = next((o for o in (f.options or []) if o.lower() == str(v).strip().lower()), None)
        if hit is None:
            return None, f"“{v}” isn't one of the options for “{f.label}”."
        return hit, None
    if f.kind == "person":
        uid = next((i for i, n in names.items() if n.lower() == str(v).strip().lstrip("@").lower()), None)
        if uid is None:
            return None, f"{v} isn't on this board, so they can't be set on “{f.label}”."
        return uid, None
    if f.kind == "checkbox":
        if not isinstance(v, bool):
            return None, f"“{f.label}” is yes or no."
        return v, None
    if f.kind == "date":
        try:
            d = parse_date(str(v))
        except ValueError:
            d = None
        if not d:
            return None, f"“{f.label}” must be YYYY-MM-DD."
        return d.isoformat(), None
    return None, "Unknown field."


_DROP = object()


def clean_values(ctx, raw, current):
    """Merge the request's {field id: value} over what the card holds. (new dict, None) or (None, error)."""
    if not isinstance(raw, dict):
        return None, "values must be an object of field id → value."
    new = dict(current or {})
    for key, v in raw.items():
        f = ctx.by_id.get(str(key))
        if f is None:
            return None, "That field isn't on this board."
        val, err = _clean_value(f, v, ctx.names)
        if err:
            return None, err
        if val is _DROP:
            new.pop(str(f.id), None)
        else:
            new[str(f.id)] = val
    return new, None


def values_out(card_values, ctx):
    """What a card serves: only values its field still accepts, a person as their username."""
    out = {}
    for key, v in (card_values or {}).items():
        f = ctx.by_id.get(key)
        if f is None:
            continue
        if f.kind == "person":
            name = ctx.names.get(v)
            if name:
                out[key] = name
        elif f.kind == "select":
            if v in (f.options or []):
                out[key] = v
        else:
            out[key] = v
    return out


def summary(ctx, cards):
    """Per field, the server's arithmetic over the values cards hold, with how many cards it covers."""
    total = len(cards)
    rows = {}
    served = [values_out(c.field_values, ctx) for c in cards]
    for f in ctx.fields:
        k = str(f.id)
        vals = [s[k] for s in served if k in s]
        row = {"cards": len(vals), "of": total}
        if f.kind == "number":
            row["sum"] = sum(vals) if vals else None
        elif f.kind == "select":
            row["counts"] = {o: sum(1 for v in vals if v == o) for o in (f.options or [])}
        elif f.kind == "checkbox":
            row["checked"] = sum(1 for v in vals if v is True)
        rows[k] = row
    return rows


def prune(board, field_id):
    """A deleted field's values leave the cards, so an old id can never be read as a new field's."""
    key = str(field_id)
    cards = [c for c in SondayCard.objects.filter(board=board) if key in (c.field_values or {})]
    for c in cards:
        c.field_values = {k: v for k, v in c.field_values.items() if k != key}
    if cards:
        SondayCard.objects.bulk_update(cards, ["field_values"])


# ---- field views -----------------------------------------------------------

def _payload(board, role):
    from .sonday import can_edit
    return {"fields": [field_dict(f) for f in board.custom_fields.all()], "kinds": KINDS, "quota": field_quota(board),
            "max_options": MAX_OPTIONS, "can_edit": can_edit(role), "note": NOTE}


class SondayFieldsView(APIView):
    """GET/POST /api/economy/sonday/<id>/fields/ — the board's own columns, and a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id=None):
        from .sonday import _board, _deny
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        return Response(_payload(board, role))

    def post(self, request, id=None):
        from .sonday import _board, _deny, can_edit
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        if not can_edit(role):
            return _deny("Only the owner and editors can add fields.", _st.HTTP_403_FORBIDDEN)
        q = field_quota(board)
        if q["left"] is not None and q["left"] <= 0:
            from apps.economy.catalog import higher_tiers_keep
            words = higher_tiers_keep(FIELDS.get, q["tier"], unit=" fields")
            return Response({"detail": (f"This board's plan holds {q['per_tier']} fields"
                                        + (f" — {words}." if words else ".") + " Every field it has stays."),
                             "quota": q}, status=_st.HTTP_403_FORBIDDEN)
        fields, err = clean_field(request.data)
        if err:
            return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
        last = board.custom_fields.order_by("-position").values_list("position", flat=True).first()
        SondayField.objects.create(board=board, position=(last or 0) + 1, **fields)
        return Response(_payload(board, role), status=_st.HTTP_201_CREATED)


class SondayFieldDetailView(APIView):
    """PATCH renames a field (or edits a pick-one's options); DELETE removes it and its values."""
    permission_classes = [IsAuthenticated]

    def _get(self, request, id, fid):
        from .sonday import _board
        board, role = _board(id, request.user)
        f = SondayField.objects.filter(pk=fid, board=board).first() if role else None
        return board, role, f

    def patch(self, request, id=None, fid=None):
        from .sonday import _deny, can_edit
        board, role, f = self._get(request, id, fid)
        if not f:
            return _deny("Field not found")
        if not can_edit(role):
            return _deny("Only the owner and editors can change fields.", _st.HTTP_403_FORBIDDEN)
        fields, err = clean_field(request.data, current=f)
        if err:
            return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
        for k, v in fields.items():
            setattr(f, k, v)
        if fields:
            f.save(update_fields=list(fields))
        return Response(_payload(board, role))

    def delete(self, request, id=None, fid=None):
        from .sonday import _deny, can_edit
        board, role, f = self._get(request, id, fid)
        if not f:
            return _deny("Field not found")
        if not can_edit(role):
            return _deny("Only the owner and editors can delete fields.", _st.HTTP_403_FORBIDDEN)
        fid_ = f.id
        f.delete()
        prune(board, fid_)
        return Response(_payload(board, role))


# ---- notes and mentions ----------------------------------------------------

def parse_mentions(text, names, author):
    """(people to tell [{id, username}], sentences for those who cannot be reached).

    `names` is {id: username} of the board. Anyone not on it, blocked either way with the
    author, or past MAX_MENTIONS gets the one same sentence."""
    by_lower = {n.lower(): (i, n) for i, n in names.items()}
    blocked = blocked_user_ids(author)
    told, not_told, seen = [], [], set()
    for m in _MENTION.finditer(text or ""):
        word = m.group(1)
        if word.lower() in seen:
            continue
        seen.add(word.lower())
        hit = by_lower.get(word.lower())
        if hit is None or hit[0] in blocked or len(told) >= MAX_MENTIONS:
            not_told.append(NOT_TOLD.format(f"@{word}"))
        elif hit[0] != author.id:
            told.append({"id": hit[0], "username": hit[1]})
    return told, not_told


def comment_dict(c, names, me):
    return {"id": c.id, "user_display": names.get(c.user_id) or (c.user.username if c.user_id else None),
            "text": c.text, "mentions": [names[i] for i in (c.mentions or []) if i in names],
            "created_at": c.created_at, "mine": c.user_id == me.id}


def _limit_for(tier):
    cap = limits_for(tier)["char_limit"]
    return cap if isinstance(cap, int) and cap < 10 ** 6 else None


class SondayCommentsView(APIView):
    """GET/POST /api/economy/sonday/cards/<id>/comments/ — the card's notes, and a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id=None):
        from .sonday import OWNER, _card, _deny, can_edit
        card, role = _card(id, request.user)
        if not role:
            return _deny("Card not found")
        member = is_member(card.board, request.user, role)
        names = members(card.board) if member else {}
        rows = list(card.comments.select_related("user")[:COMMENTS_SHOWN])
        # an author who has left the board still has their name on what they wrote
        gone = {c.user_id: c.user.username for c in rows if c.user_id not in names}
        names = {**names, **gone}
        return Response({
            "comments": [comment_dict(c, names, request.user) for c in rows],
            "people": sorted(names.values(), key=str.lower) if member else [],
            "can_write": can_edit(role), "can_delete_all": role == OWNER,
            "char_limit": _limit_for(membership_for(request.user).tier),
            "note": MENTION_NOTE,
        })

    def post(self, request, id=None):
        from .sonday import _card, _deny, can_edit
        card, role = _card(id, request.user)
        if not role:
            return _deny("Card not found")
        if not can_edit(role):
            return _deny("Only the owner and editors can write on a card.", _st.HTTP_403_FORBIDDEN)
        text = str(request.data.get("text") or "").strip()
        if not text:
            return Response({"detail": "Write something first."}, status=_st.HTTP_400_BAD_REQUEST)
        cap = over_char_limit(text, membership_for(request.user).tier)
        if cap or len(text) > COMMENT_BOUND:
            return Response({"detail": f"That note is over your {(cap or COMMENT_BOUND):,}-character limit."},
                            status=_st.HTTP_400_BAD_REQUEST)
        names = members(card.board)
        told, not_told = parse_mentions(text, names, request.user)
        c = SondayComment.objects.create(card=card, user=request.user, text=text, mentions=[t["id"] for t in told])
        User = get_user_model()
        for t in told:
            notify(User.objects.filter(pk=t["id"]).first(), "sonday_mention",
                   f"@{request.user.username} mentioned you on “{card.title}” in {card.board.name}: {text[:120]}",
                   actor=request.user, item_id=f"sonday:{card.board_id}")
        return Response({"comment": comment_dict(c, names, request.user),
                         "told": [t["username"] for t in told], "not_told": not_told},
                        status=_st.HTTP_201_CREATED)


class SondayCommentDetailView(APIView):
    """DELETE a note: its author, or the board's owner."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, id=None, cid=None):
        from .sonday import OWNER, _card, _deny
        card, role = _card(id, request.user)
        if not role:
            return _deny("Card not found")
        c = SondayComment.objects.filter(pk=cid, card=card).first()
        if not c:
            return _deny("Note not found")
        if c.user_id != request.user.id and role != OWNER:
            return _deny("Only its author or the board's owner can delete a note.", _st.HTTP_403_FORBIDDEN)
        c.delete()
        return Response(status=_st.HTTP_204_NO_CONTENT)


def comment_counts(card_ids):
    return dict(SondayComment.objects.filter(card_id__in=card_ids).values("card_id")
                .annotate(n=Count("id")).values_list("card_id", "n"))
