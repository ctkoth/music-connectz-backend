"""Sonday automations: WHEN something happens to a card, DO one thing.

Monday's automations are the wave-3 gap. Four rules hold this version, and each one
is here because dropping it turns the feature into a problem:

* **Closed lists, never typed rules.** A trigger is one of `TRIGGERS`, an action one of
  `ACTIONS`, and every value is checked against the board it is on: a column of THIS
  board, a person ON this board, a colour from `sonday.COLORS`, a day count in range.
  A member-typed rule would be a second language to parse and a second place to inject.
* **An automation never triggers an automation.** What a rule does is logged with the
  rule's id and does not fire other rules. A "moved to Review → move to Done" beside a
  "moved to Done → move to Review" would otherwise run forever, and one bad pair should
  not be able to do that to a board.
* **It acts for its AUTHOR, and only while the author has StatZ (or the sample).**
  Anything that acts for a member is StatZ's (Corey's rule). A rule made during the
  sample is kept and RESTS when it ends: it is listed, says it is resting and why, and
  starts again when the author has StatZ. Its author leaving the board rests it too.
  Deleting or pausing a rule is free at every tier.
* **A notification goes only to people on the board**, checked when the rule is made
  AND when it fires, so removing somebody from the board also stops the rule reaching them.

Date rules ("due today", "overdue") are swept by the hourly cron
(`run_sonday_automations`) and whenever somebody opens the board, and fire once per card
per due date (`SondayAutomationRun`). Dates are the server's calendar day (UTC), and the
screen says so. Nothing here moves a resource: no ⚡ 🍥 🏷️ is spent or earned.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.economy.models import (
    SondayActivity,
    SondayAutomation,
    SondayAutomationRun,
    SondayCard,
    SondayColumn,
    SondayPermission,
    notify,
)

MAX_PER_BOARD = 25          # the engine's bound, not a tier number
DUE_IN_MAX = 365

TRIGGERS = [
    {"key": "moved_to", "label": "A card moves into a column", "needs": "column"},
    {"key": "created", "label": "A card is added", "needs": "column_optional"},
    {"key": "due_today", "label": "A card's due date is today", "needs": ""},
    {"key": "overdue", "label": "A card's due date has passed", "needs": ""},
]
ACTIONS = [
    {"key": "notify", "label": "Tell someone on the board", "needs": "person_optional"},
    {"key": "move_to", "label": "Move the card to a column", "needs": "column"},
    {"key": "set_color", "label": "Colour the card", "needs": "color"},
    {"key": "due_in", "label": "Set the due date N days from now", "needs": "days"},
]
_TRIGGER_KEYS = {t["key"] for t in TRIGGERS}
_ACTION_KEYS = {a["key"] for a in ACTIONS}
DATE_TRIGGERS = ("due_today", "overdue")

NOTE = ("A rule acts for whoever made it, while they have StatZ or the free sample. Without it the rule rests "
        "(it stays, it just doesn't run) until StatZ is back. What a rule does never sets off another rule. "
        "Date rules check once an hour and when the board is opened, by the server's calendar day (UTC). "
        "Free: nothing is spent or earned.")
LOCKED = ("Automations are StatZ's — rules that move cards and send reminders for you. Try them in the free "
          "StatZ sample; a rule you make then is kept and rests when the sample ends.")


def _allowed(user):
    from .statz_trial import has_statz
    return bool(user) and has_statz(user)


def members_of(board):
    """Everyone on the board: the owner and every invited member."""
    ids = {board.user_id}
    ids.update(SondayPermission.objects.filter(board=board).values_list("user_id", flat=True))
    return ids


def resting_reason(rule, members=None):
    """None when the rule runs; otherwise the sentence saying why it does not."""
    if not rule.enabled:
        return "Paused."
    author = rule.created_by
    if author is None:
        return "Its author's account is gone, so it no longer runs. Delete it or make it again."
    if author.id not in (members if members is not None else members_of(rule.board)):
        return f"@{author.username} is no longer on this board, so it rests."
    if not _allowed(author):
        return f"Resting: @{author.username} doesn't have StatZ right now. It runs again when they do."
    return None


def sentence(rule, colnames=None, usernames=None):
    """The rule in words, built from the closed lists — never from text anybody typed."""
    colnames = colnames or {}
    usernames = usernames or {}
    col = lambda cid: f"“{colnames.get(cid, 'a column')}”"
    when = {
        "moved_to": f"When a card moves into {col(rule.trigger_column_id)}",
        "created": f"When a card is added to {col(rule.trigger_column_id)}" if rule.trigger_column_id
                   else "When a card is added",
        "due_today": "When a card's due date is today",
        "overdue": "When a card's due date has passed",
    }.get(rule.trigger, "When something happens")
    if rule.action == "notify":
        who = f"@{usernames[rule.action_user_id]}" if rule.action_user_id in usernames else "everyone on the board"
        do = f"tell {who}"
    elif rule.action == "move_to":
        do = f"move it to {col(rule.action_column_id)}"
    elif rule.action == "set_color":
        do = f"colour it {rule.action_value or 'plain'}"
    else:
        do = f"set its due date {rule.action_value} day{'s' if rule.action_value != '1' else ''} from then"
    return f"{when}, {do}."


def rule_dict(rule, colnames, usernames, members):
    why = resting_reason(rule, members)
    return {
        "id": rule.id, "trigger": rule.trigger, "trigger_column": rule.trigger_column_id,
        "action": rule.action, "action_column": rule.action_column_id,
        "action_user": usernames.get(rule.action_user_id), "action_value": rule.action_value,
        "enabled": rule.enabled, "runs": rule.runs, "last_run_at": rule.last_run_at,
        "author": rule.created_by.username if rule.created_by_id else None,
        "sentence": sentence(rule, colnames, usernames),
        "resting": bool(why) and rule.enabled, "resting_why": why if rule.enabled else None,
    }


def clean_rule(board, data):
    """(fields, None) or (None, the sentence saying what is wrong). Everything is checked
    against THIS board, so a rule can never name another board's column or a stranger."""
    from .sonday import COLORS
    trig, act = str(data.get("trigger") or ""), str(data.get("action") or "")
    if trig not in _TRIGGER_KEYS:
        return None, "Pick when the rule runs."
    if act not in _ACTION_KEYS:
        return None, "Pick what the rule does."
    cols = {c.id: c for c in SondayColumn.objects.filter(board=board)}

    def col(raw):
        try:
            return cols.get(int(raw))
        except (TypeError, ValueError):
            return None

    out = {"trigger": trig, "action": act, "trigger_column": None, "action_column": None,
           "action_user": None, "action_value": ""}
    tc = data.get("trigger_column")
    if trig == "moved_to" or (trig == "created" and tc not in (None, "")):
        out["trigger_column"] = col(tc)
        if out["trigger_column"] is None:
            return None, "Pick a column on this board for when the rule runs."
    if act == "move_to":
        out["action_column"] = col(data.get("action_column"))
        if out["action_column"] is None:
            return None, "Pick a column on this board to move the card to."
        if trig == "moved_to" and out["action_column"].id == out["trigger_column"].id:
            return None, "That would move a card into the column it just arrived in."
    elif act == "notify":
        who = str(data.get("action_user") or "").strip().lstrip("@")
        if who:
            from django.contrib.auth import get_user_model
            u = get_user_model().objects.filter(username__iexact=who).first()
            if u is None or u.id not in members_of(board):
                return None, "You can only tell somebody who is on this board."
            out["action_user"] = u
    elif act == "set_color":
        c = str(data.get("action_value") or "").strip().lower()
        if c not in COLORS:
            return None, f"Colour must be one of: {', '.join(sorted(x for x in COLORS if x))}, or plain."
        out["action_value"] = c
    elif act == "due_in":
        try:
            n = int(data.get("action_value"))
        except (TypeError, ValueError):
            n = -1
        if not 0 <= n <= DUE_IN_MAX:
            return None, f"Days must be a whole number from 0 to {DUE_IN_MAX}."
        out["action_value"] = str(n)
    return out, None


# ---- firing ---------------------------------------------------------------

def _do(rule, card, why_text, today=None):
    """Carry out one rule on one card. Never raises into the caller."""
    today = today or timezone.localdate()
    author = rule.created_by
    if rule.action == "notify":
        members = members_of(rule.board)
        targets = [rule.action_user_id] if rule.action_user_id else sorted(members)
        from django.contrib.auth import get_user_model
        for u in get_user_model().objects.filter(id__in=[t for t in targets if t in members]):
            # actor=None: a reminder a member set for themselves must still reach them.
            notify(u, "system", f"Sonday · {rule.board.name}: “{card.title}” — {why_text}",
                   item_id=f"sonday:{rule.board_id}")
    elif rule.action == "move_to":
        col = rule.action_column
        if col is None or card.column_id == col.id:
            return False
        frm = card.column.key if card.column_id else None
        card.column = col
        card.save(update_fields=["column", "updated_at"])
        SondayActivity.objects.create(card=card, user=author, action=SondayActivity.ACTION_MOVED,
                                      from_column=frm, to_column=col.key, details={"automation": rule.id})
    elif rule.action == "set_color":
        new = rule.action_value or None
        if (card.color or None) == new:
            return False
        card.color = new
        card.save(update_fields=["color", "updated_at"])
        SondayActivity.objects.create(card=card, user=author, action=SondayActivity.ACTION_UPDATED,
                                      details={"automation": rule.id, "color": rule.action_value})
    elif rule.action == "due_in":
        new = today + timedelta(days=int(rule.action_value or 0))
        if card.start_date and new < card.start_date:
            return False            # a span may not end before it starts — the editor's rule, kept here
        if card.due_date == new:
            return False
        card.due_date = new
        card.save(update_fields=["due_date", "updated_at"])
        SondayActivity.objects.create(card=card, user=author, action=SondayActivity.ACTION_UPDATED,
                                      details={"automation": rule.id, "due_date": new.isoformat()})
    SondayAutomation.objects.filter(pk=rule.pk).update(runs=F("runs") + 1, last_run_at=timezone.now())
    return True


def on_event(card, event):
    """A card was created or moved by a PERSON. Swallowed: the edit already happened."""
    try:
        rules = (SondayAutomation.objects.select_related("board", "created_by", "action_column")
                 .filter(board_id=card.board_id, trigger=event, enabled=True))
        if not rules:
            return 0
        members = members_of(card.board)
        fired = 0
        origin = card.column_id      # every rule answers the PERSON's move, never another rule's
        for r in rules:
            if r.trigger_column_id and r.trigger_column_id != origin:
                continue
            if resting_reason(r, members):
                continue
            what = "it was added" if event == "created" else "it moved"
            col = card.column.label if card.column_id else ""
            fired += bool(_do(r, card, f"{what}{f' to {col}' if col else ''}."))
            card.refresh_from_db()
        return fired
    except Exception:       # noqa: BLE001 — an automation must never undo the member's own edit
        import logging
        logging.getLogger(__name__).exception("sonday automation failed on card %s", card.pk)
        return 0


def sweep_dates(board=None, today=None):
    """Fire due_today / overdue rules once per card per due date. Returns how many fired."""
    today = today or timezone.localdate()
    rules = (SondayAutomation.objects.select_related("board", "created_by", "action_column")
             .filter(trigger__in=DATE_TRIGGERS, enabled=True, board__deleted_at__isnull=True))
    if board is not None:
        rules = rules.filter(board=board)
    fired = 0
    members_cache = {}
    for r in rules:
        members = members_cache.setdefault(r.board_id, members_of(r.board))
        if resting_reason(r, members):
            continue
        cards = SondayCard.objects.select_related("column").filter(board_id=r.board_id, deleted_at__isnull=True)
        cards = cards.filter(due_date=today) if r.trigger == "due_today" else cards.filter(due_date__lt=today)
        for c in cards:
            try:
                with transaction.atomic():
                    SondayAutomationRun.objects.create(automation=r, card=c, key=c.due_date.isoformat())
            except IntegrityError:
                continue            # already fired for this due date
            text = "it's due today." if r.trigger == "due_today" else f"it was due {c.due_date.isoformat()}."
            try:
                fired += bool(_do(r, c, text, today=today))
            except Exception:       # noqa: BLE001 — one card must not stop the sweep
                continue
    return fired


# ---- the endpoint ----------------------------------------------------------

from rest_framework import status as _st                          # noqa: E402
from rest_framework.permissions import IsAuthenticated            # noqa: E402
from rest_framework.response import Response                      # noqa: E402
from rest_framework.views import APIView                          # noqa: E402


def _payload(board, user, role):
    from django.contrib.auth import get_user_model
    from .sonday import can_edit
    rules = list(SondayAutomation.objects.select_related("created_by", "board").filter(board=board))
    colnames = dict(SondayColumn.objects.filter(board=board).values_list("id", "label"))
    members = members_of(board)
    uids = members | {r.action_user_id for r in rules if r.action_user_id}
    usernames = dict(get_user_model().objects.filter(id__in=uids).values_list("id", "username"))
    allowed = _allowed(user)
    return {
        "rules": [rule_dict(r, colnames, usernames, members) for r in rules],
        "triggers": TRIGGERS, "actions": ACTIONS,
        "people": sorted(usernames[i] for i in members if i in usernames),
        "max": MAX_PER_BOARD, "count": len(rules),
        "can_edit": can_edit(role), "allowed": allowed,
        "locked": None if allowed else LOCKED, "note": NOTE,
    }


class SondayAutomationsView(APIView):
    """GET/POST /api/economy/sonday/<id>/automations/ — the board's rules, and a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id=None):
        from .sonday import _board, _deny
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        sweep_dates(board)
        return Response(_payload(board, request.user, role))

    def post(self, request, id=None):
        from .sonday import _board, _deny, can_edit
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        if not can_edit(role):
            return _deny("Only the owner and editors can add rules.", _st.HTTP_403_FORBIDDEN)
        if not _allowed(request.user):
            return Response({"detail": LOCKED, "locked": True}, status=_st.HTTP_403_FORBIDDEN)
        if SondayAutomation.objects.filter(board=board).count() >= MAX_PER_BOARD:
            return Response({"detail": f"A board holds up to {MAX_PER_BOARD} rules. Delete one to add another."},
                            status=_st.HTTP_400_BAD_REQUEST)
        fields, err = clean_rule(board, request.data)
        if err:
            return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
        SondayAutomation.objects.create(board=board, created_by=request.user, **fields)
        sweep_dates(board)
        return Response(_payload(board, request.user, role), status=_st.HTTP_201_CREATED)


class SondayAutomationDetailView(APIView):
    """PATCH {enabled} pauses or restarts a rule; DELETE removes it. Pausing and deleting are free at
    every tier; restarting needs StatZ, because a running rule acts for the member."""
    permission_classes = [IsAuthenticated]

    def _get(self, request, id, rid):
        from .sonday import _board
        board, role = _board(id, request.user)
        rule = SondayAutomation.objects.filter(pk=rid, board=board).first() if role else None
        return board, role, rule

    def patch(self, request, id=None, rid=None):
        from .sonday import _deny, can_edit
        board, role, rule = self._get(request, id, rid)
        if not rule:
            return _deny("Rule not found")
        if not can_edit(role):
            return _deny("Only the owner and editors can change rules.", _st.HTTP_403_FORBIDDEN)
        on = bool(request.data.get("enabled"))
        if on and not rule.enabled and not _allowed(request.user):
            return Response({"detail": LOCKED, "locked": True}, status=_st.HTTP_403_FORBIDDEN)
        rule.enabled = on
        if on:
            rule.created_by = request.user      # whoever restarts it is who it now acts for
        rule.save(update_fields=["enabled", "created_by"])
        return Response(_payload(board, request.user, role))

    def delete(self, request, id=None, rid=None):
        from .sonday import _deny, can_edit
        board, role, rule = self._get(request, id, rid)
        if not rule:
            return _deny("Rule not found")
        if not can_edit(role):
            return _deny("Only the owner and editors can delete rules.", _st.HTTP_403_FORBIDDEN)
        rule.delete()
        return Response(_payload(board, request.user, role))
