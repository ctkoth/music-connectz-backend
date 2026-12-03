"""Sonday wave 5: forms that put a card on a board, and a dashboard that counts what is on it.

**Forms.** A form is a link. Anybody signed in who has it answers a few questions and a card
lands in the column the board's owner chose. Monday's WorkForms, with these rules:

* **The questions are a closed list of targets on the card** — its title, its details, its due
  date, or one of the board's own fields — never anything a member types into the server. A
  person-field cannot be a question: it would be a way to ask who is on the board.
* **The title is always asked and always required.** A card with no title is not a card.
* **The token is the address.** Rotating it kills the old link; turning the form off answers
  the same as a link that never existed. An unknown, switched-off, blocked or age-gated form all
  give ONE sentence, so a link cannot be used to learn which boards exist, who has blocked
  whom, or which members are under 18 (`may_contact`: no adult-to-minor channel).
* **A submitter's username goes with the card, and is said BEFORE they send.** The card names
  who made it, as every card does.
* **Free, and a refused answer sends nothing.** Nothing is spent or earned on either side.
* **Two ceilings, which are abuse limits and not plan numbers**: `PER_PERSON_DAILY` answers a
  person may send through one form in a rolling 24 hours, and `PER_FORM_DAILY` the form will
  take in total. The board's owner is told of the first `NOTIFY_FIRST` answers a day, not of
  every one. The count is held under a row lock so two presses at once cannot both pass.
* **How many forms a board may hold is its OWNER's plan** (`FORMS`: Free 3, Premium 6, StatZ
  12 — Corey's numbers). A board over the count keeps every form and is only refused a new one.

**Dashboard.** `GET /sonday/<id>/dashboard/` is arithmetic over the cards, nothing more: how many,
in which column, how many are due, what changed. It is never a score of a person or a team —
a "velocity" or "productivity" number would be a form-completeness metric wearing a
measurement's clothes. Every figure says how many cards it covers. The date buckets
PARTITION the cards (finished + overdue + due this week + due later + no date = all of
them), so a reader can check the sum. "Finished" is the one assumption and it is stated:
a card in the board's LAST column, when the board has two or more. Who a person-field points
at is shown only to members of the board, never to a visitor of a public one.
"""
import secrets
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status as _st
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.economy.catalog import higher_tiers_keep, over_char_limit
from apps.economy.models import (
    TIER_FREE,
    TIER_PREMIUM,
    TIER_STATZ,
    SondayActivity,
    SondayCard,
    SondayForm,
    SondayFormEntry,
    blocked_user_ids,
    may_contact,
    membership_for,
    notify,
)

FORMS = {TIER_FREE: 3, TIER_PREMIUM: 6, TIER_STATZ: 12}        # unlisted tiers are unlimited
MAX_QUESTIONS = 12
TITLE_MAX = 120
INTRO_MAX = 500
LABEL_MAX = 80
CARD_TITLE_MAX = 500
PER_PERSON_DAILY = 5
PER_FORM_DAILY = 100
NOTIFY_FIRST = 5
WINDOW = timedelta(hours=24)
DASH_DAYS = 14

CLOSED = "This form isn't taking answers."          # the ONE sentence for every way a link can fail

FIXED = [
    {"target": "title", "label": "Title", "kind": "text", "always": True},
    {"target": "description", "label": "Details", "kind": "longtext"},
    {"target": "due_date", "label": "Due date", "kind": "date"},
]
NOTE = ("A form is a link. Whoever has it, signed in, answers and a card lands in the column you pick, with their "
        "username on it. Rotate the link to switch the old one off. Free: nothing is spent or earned, and "
        "each person can send a few a day.")
FILL_COST = "Free — nothing is spent or earned. Your username goes with what you send."
FILL_FAILED = "An answer that is refused sends nothing."
DASH_NOTE = ("Counts of cards, never a score of a person or a team. Every figure says how many cards it covers, "
             "and a card with no value is left out of that figure rather than counted as zero.")


# ---- the plan's number -----------------------------------------------------

def form_quota(board):
    tier = membership_for(board.user).tier
    used = board.forms.count()
    cap = FORMS.get(tier)
    nxt = {TIER_FREE: TIER_PREMIUM, TIER_PREMIUM: TIER_STATZ}.get(tier)
    return {"tier": tier, "per_tier": cap, "used": used, "left": None if cap is None else max(0, cap - used),
            "next_tier": nxt, "next_per_tier": FORMS.get(nxt) if nxt else None}


# ---- targets and cleaning --------------------------------------------------

def targets_for(board, fields=None):
    """What a question can write to on THIS board. A person field is never one of them."""
    out = [dict(t) for t in FIXED]
    for f in (fields if fields is not None else board.custom_fields.all()):
        if f.kind == "person":
            continue
        out.append({"target": f"field:{f.id}", "label": f.label, "kind": f.kind, "options": f.options or []})
    return out


def _starter():
    return [{"target": "title", "label": "Title", "required": True},
            {"target": "description", "label": "Details", "required": False}]


def clean_form(data, board, current=None):
    """(fields, None) or (None, the sentence saying what is wrong)."""
    out = {}
    if current is None or "title" in data:
        title = " ".join(str(data.get("title") or "").split())[:TITLE_MAX]
        if not title:
            return None, "A form needs a name."
        out["title"] = title
    if "intro" in data:
        out["intro"] = " ".join(str(data.get("intro") or "").split())[:INTRO_MAX]
    if "enabled" in data:
        out["enabled"] = data.get("enabled") is True or str(data.get("enabled")).lower() in ("true", "1")
    if "column_id" in data:
        cid = data.get("column_id")
        if cid in (None, ""):
            out["column"] = None
        else:
            col = board.columns.filter(pk=cid).first() if str(cid).isdigit() else None
            if not col:
                return None, "That column isn't on this board."
            out["column"] = col
    if "questions" in data or current is None:
        raw = data.get("questions") if "questions" in data else _starter()
        if not isinstance(raw, list) or not raw:
            return None, "A form needs questions."
        if len(raw) > MAX_QUESTIONS:
            return None, f"A form holds up to {MAX_QUESTIONS} questions."
        avail = {t["target"]: t for t in targets_for(board)}
        seen, qs = set(), []
        for q in raw:
            tgt = str((q or {}).get("target") or "") if isinstance(q, dict) else ""
            if tgt not in avail:
                return None, "A question can only fill the title, details, due date or one of this board's fields (not a person)."
            if tgt in seen:
                return None, "Each thing on the card can be asked once."
            seen.add(tgt)
            label = " ".join(str(q.get("label") or "").split())[:LABEL_MAX] or avail[tgt]["label"]
            qs.append({"target": tgt, "label": label, "required": bool(q.get("required")) or tgt == "title"})
        if "title" not in seen:
            return None, "A form has to ask for the card's title."
        out["questions"] = qs
    return out, None


def _live_questions(form, avail):
    """The form's questions whose target still exists on the board, and how many were dropped."""
    live = [q for q in form.questions if q["target"] in avail]
    return live, len(form.questions) - len(live)


def _question_out(q, avail):
    t = avail[q["target"]]
    return {"target": q["target"], "label": q["label"], "required": q["required"], "kind": t["kind"],
            "options": t.get("options", []), "must_tick": bool(q["required"] and t["kind"] == "checkbox")}


def form_dict(form, avail, counts):
    live, dropped = _live_questions(form, avail)
    today, total = counts
    return {"id": form.id, "title": form.title, "intro": form.intro, "enabled": form.enabled, "token": form.token,
            "column": form.column_id, "column_label": form.column.label if form.column_id else None,
            "questions": [_question_out(q, avail) for q in live], "questions_dropped": dropped,
            "answers_today": today.get(form.id, 0), "answers_total": total.get(form.id, 0),
            "created_at": form.created_at}


def _counts(board):
    since = timezone.now() - WINDOW
    q = SondayFormEntry.objects.filter(form__board=board)
    today = dict(q.filter(created_at__gte=since).values("form_id").annotate(n=Count("id")).values_list("form_id", "n"))
    total = dict(q.values("form_id").annotate(n=Count("id")).values_list("form_id", "n"))
    return today, total


def _payload(board, role):
    from .sonday import can_edit
    fields = list(board.custom_fields.all())
    avail = {t["target"]: t for t in targets_for(board, fields)}
    counts = _counts(board)
    return {"forms": [form_dict(f, avail, counts) for f in board.forms.select_related("column")],
            "targets": targets_for(board, fields), "quota": form_quota(board), "max_questions": MAX_QUESTIONS,
            "columns": [{"id": c.id, "label": c.label} for c in board.columns.all()],
            "per_person_daily": PER_PERSON_DAILY, "per_form_daily": PER_FORM_DAILY,
            "can_edit": can_edit(role), "note": NOTE}


# ---- managing forms (owner and editors) -----------------------------------

class SondayFormsView(APIView):
    """GET/POST /api/economy/sonday/<id>/forms/ — the board's forms, and a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id=None):
        from .sonday import _board, _deny, can_edit
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        if not can_edit(role):
            return _deny("Only the owner and editors manage forms.", _st.HTTP_403_FORBIDDEN)
        return Response(_payload(board, role))

    def post(self, request, id=None):
        from .sonday import _board, _deny, can_edit
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        if not can_edit(role):
            return _deny("Only the owner and editors manage forms.", _st.HTTP_403_FORBIDDEN)
        q = form_quota(board)
        if q["left"] is not None and q["left"] <= 0:
            words = higher_tiers_keep(FORMS.get, q["tier"], unit=" forms")
            return Response({"detail": (f"This board's plan holds {q['per_tier']} forms"
                                        + (f" — {words}." if words else ".") + " Every form it has stays."),
                             "quota": q}, status=_st.HTTP_403_FORBIDDEN)
        fields, err = clean_form(request.data, board)
        if err:
            return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
        SondayForm.objects.create(board=board, created_by=request.user, token=secrets.token_urlsafe(16), **fields)
        return Response(_payload(board, role), status=_st.HTTP_201_CREATED)


class SondayFormDetailView(APIView):
    """PATCH edits a form, switches it on or off or rotates its link; DELETE removes it."""
    permission_classes = [IsAuthenticated]

    def _get(self, request, id, fid):
        from .sonday import _board
        board, role = _board(id, request.user)
        f = SondayForm.objects.filter(pk=fid, board=board).first() if role else None
        return board, role, f

    def patch(self, request, id=None, fid=None):
        from .sonday import _deny, can_edit
        board, role, f = self._get(request, id, fid)
        if not f:
            return _deny("Form not found")
        if not can_edit(role):
            return _deny("Only the owner and editors manage forms.", _st.HTTP_403_FORBIDDEN)
        fields, err = clean_form(request.data, board, current=f)
        if err:
            return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
        if request.data.get("rotate") is True:
            fields["token"] = secrets.token_urlsafe(16)
        for k, v in fields.items():
            setattr(f, k, v)
        if fields:
            f.save(update_fields=list(fields))
        return Response(_payload(board, role))

    def delete(self, request, id=None, fid=None):
        from .sonday import _deny, can_edit
        board, role, f = self._get(request, id, fid)
        if not f:
            return _deny("Form not found")
        if not can_edit(role):
            return _deny("Only the owner and editors manage forms.", _st.HTTP_403_FORBIDDEN)
        f.delete()
        return Response(_payload(board, role))


# ---- filling one in (any signed-in member with the link) -------------------

def _open_form(token, user):
    """The form, or None for EVERY way it can be unreachable — one answer, so nothing leaks."""
    token = str(token or "")
    if not 8 <= len(token) <= 32:
        return None
    f = SondayForm.objects.select_related("board", "board__user", "column").filter(token=token).first()
    if not f or not f.enabled or f.board.deleted_at is not None:
        return None
    owner = f.board.user
    if owner.id != user.id and (owner.id in blocked_user_ids(user) or not may_contact(owner, user)):
        return None
    return f


def _landing_column(form):
    return form.column or form.board.columns.order_by("position").first()


def _left(form, user, now=None):
    since = (now or timezone.now()) - WINDOW
    mine = form.entries.filter(user=user, created_at__gte=since).count()
    total = form.entries.filter(created_at__gte=since).count()
    return mine, total


def _fill_payload(form, user):
    avail = {t["target"]: t for t in targets_for(form.board)}
    live, _ = _live_questions(form, avail)
    mine, total = _left(form, user)
    col = _landing_column(form)
    return {"title": form.title, "intro": form.intro, "board": form.board.name, "owner": form.board.user.username,
            "questions": [_question_out(q, avail) for q in live], "lands_in": col.label if col else None,
            "per_person_daily": PER_PERSON_DAILY, "left_today": max(0, PER_PERSON_DAILY - mine),
            "full_today": total >= PER_FORM_DAILY, "cost": FILL_COST, "failed": FILL_FAILED}


def _empty(v):
    return v is None or (isinstance(v, str) and not v.strip())


class SondayFormFillView(APIView):
    """GET/POST /api/economy/sonday/forms/<token>/ — read a form, and answer it."""
    permission_classes = [IsAuthenticated]

    def get(self, request, token=None):
        f = _open_form(token, request.user)
        if not f:
            return Response({"detail": CLOSED}, status=_st.HTTP_404_NOT_FOUND)
        return Response(_fill_payload(f, request.user))

    def post(self, request, token=None):
        from . import sonday_fields as sf
        from .sonday import _log
        f = _open_form(token, request.user)
        if not f:
            return Response({"detail": CLOSED}, status=_st.HTTP_404_NOT_FOUND)
        answers = request.data.get("answers")
        if not isinstance(answers, dict):
            return Response({"detail": "Send your answers as an object."}, status=_st.HTTP_400_BAD_REQUEST)
        fields = list(f.board.custom_fields.all())
        avail = {t["target"]: t for t in targets_for(f.board, fields)}
        live, _dropped = _live_questions(f, avail)
        asked = {q["target"] for q in live}
        if any(k not in asked for k in answers):
            return Response({"detail": "That question isn't on this form."}, status=_st.HTTP_400_BAD_REQUEST)

        card_fields, values = {}, {}
        tier = membership_for(request.user).tier
        for q in live:
            tgt, raw = q["target"], answers.get(q["target"])
            kind = avail[tgt]["kind"]
            if kind == "checkbox":
                if q["required"] and raw is not True:
                    return Response({"detail": f"“{q['label']}” needs to be ticked."}, status=_st.HTTP_400_BAD_REQUEST)
            elif _empty(raw):
                if q["required"]:
                    return Response({"detail": f"“{q['label']}” is needed."}, status=_st.HTTP_400_BAD_REQUEST)
                continue
            if tgt == "title":
                t = " ".join(str(raw).split())
                if len(t) > CARD_TITLE_MAX:
                    return Response({"detail": f"“{q['label']}” holds up to {CARD_TITLE_MAX} characters."},
                                    status=_st.HTTP_400_BAD_REQUEST)
                card_fields["title"] = t
            elif tgt == "description":
                d = str(raw)
                cap = over_char_limit(d, tier)
                if cap:
                    return Response({"detail": f"That's over your {cap:,}-character limit."}, status=_st.HTTP_400_BAD_REQUEST)
                card_fields["description"] = d
            elif tgt == "due_date":
                try:
                    dd = parse_date(str(raw))
                except ValueError:
                    dd = None
                if not dd:
                    return Response({"detail": f"“{q['label']}” must be YYYY-MM-DD."}, status=_st.HTTP_400_BAD_REQUEST)
                card_fields["due_date"] = dd
            else:
                values[tgt.split(":", 1)[1]] = raw
        if values:
            ctx = sf.Ctx(f.board, fields=fields, names={})
            clean, err = sf.clean_values(ctx, values, {})
            if err:
                return Response({"detail": err}, status=_st.HTTP_400_BAD_REQUEST)
            card_fields["field_values"] = clean

        with transaction.atomic():
            locked = SondayForm.objects.select_for_update().get(pk=f.pk)
            now = timezone.now()
            mine, total = _left(locked, request.user, now)
            if mine >= PER_PERSON_DAILY:
                return Response({"detail": f"You've sent {PER_PERSON_DAILY} through this form in the last 24 hours. "
                                           "Nothing was sent this time — try again later.", "left_today": 0},
                                status=_st.HTTP_429_TOO_MANY_REQUESTS)
            if total >= PER_FORM_DAILY:
                return Response({"detail": "This form has taken everything it can today. Nothing was sent — try again later."},
                                status=_st.HTTP_429_TOO_MANY_REQUESTS)
            col = _landing_column(f)
            card = SondayCard.objects.create(board=f.board, column=col, created_by=request.user, **card_fields)
            SondayFormEntry.objects.create(form=locked, user=request.user, card=card)
            _log(card, request.user, SondayActivity.ACTION_CREATED, to=col.key if col else None,
                 details={"via": "form", "form": f.id})
        from .sonday_auto import on_event
        on_event(card, "created")
        if total + 1 <= NOTIFY_FIRST:
            notify(f.board.user, "sonday_form",
                   f"@{request.user.username} sent “{card.title[:80]}” through {f.title} to {f.board.name}.",
                   actor=request.user, item_id=f"sonday:{f.board_id}")
        return Response({"sent": True, "lands_in": col.label if col else None,
                         "left_today": max(0, PER_PERSON_DAILY - mine - 1),
                         "note": f"Sent. @{f.board.user.username} will see it as a card from you."},
                        status=_st.HTTP_201_CREATED)


# ---- the dashboard ---------------------------------------------------------

class SondayDashboardView(APIView):
    """GET /api/economy/sonday/<id>/dashboard/ — counts over the board's cards, for anyone who can see it."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id=None):
        from . import sonday_fields as sf
        from .sonday import _board, _deny
        board, role = _board(id, request.user)
        if not role:
            return _deny()
        member = sf.is_member(board, request.user, role)
        cards = list(board.cards.filter(deleted_at__isnull=True))
        columns = list(board.columns.all())
        total = len(cards)
        last = columns[-1] if len(columns) >= 2 else None
        today = timezone.now().date()
        week = today + timedelta(days=7)

        by_col = Counter(c.column_id for c in cards)
        col_rows = [{"id": c.id, "label": c.label, "cards": by_col.get(c.id, 0)} for c in columns]
        if by_col.get(None):
            col_rows.append({"id": None, "label": "No column", "cards": by_col[None]})

        dates = {"finished": 0, "overdue": 0, "due_week": 0, "due_later": 0, "no_date": 0}
        for c in cards:
            if last is not None and c.column_id == last.id:
                dates["finished"] += 1
            elif not c.due_date:
                dates["no_date"] += 1
            elif c.due_date < today:
                dates["overdue"] += 1
            elif c.due_date <= week:
                dates["due_week"] += 1
            else:
                dates["due_later"] += 1
        rule = ("Counted by the server's date (UTC). "
                + (f"A card in the last column (“{last.label}”) counts as finished, so it is never overdue."
                   if last else "This board has one column, so no card is counted as finished.")
                + " Due this week means today up to 7 days out.")

        colours = Counter(c.color or "" for c in cards)
        made = Counter(c.created_at.date() for c in cards)
        per_day = [{"day": (today - timedelta(days=i)).isoformat(), "n": made.get(today - timedelta(days=i), 0)}
                   for i in range(DASH_DAYS - 1, -1, -1)]
        since7 = timezone.now() - timedelta(days=7)
        since30 = timezone.now() - timedelta(days=30)
        moved = SondayActivity.objects.filter(card__board=board, card__deleted_at__isnull=True,
                                              action=SondayActivity.ACTION_MOVED, created_at__gte=since7).count()

        ctx = sf.Ctx(board, names=sf.members(board) if member else {})
        summ = sf.summary(ctx, cards)
        field_rows = []
        for f in ctx.fields:
            row = {"id": f.id, "label": f.label, "kind": f.kind, **summ[str(f.id)]}
            if f.kind == "person":
                if not member:
                    continue            # who is on a board is for its members
                named = Counter(v for s in (sf.values_out(c.field_values, ctx) for c in cards)
                                for k, v in s.items() if k == str(f.id))
                row["by_person"] = dict(sorted(named.items(), key=lambda kv: (-kv[1], kv[0].lower())))
            field_rows.append(row)

        return Response({
            "board": {"id": board.id, "name": board.name}, "member": member, "total": total,
            "columns": col_rows, "last_column": {"id": last.id, "label": last.label} if last else None,
            "dates": {**dates, "rule": rule}, "partition_total": sum(dates.values()),
            "colors": [{"color": k or "none", "cards": n} for k, n in sorted(colours.items(), key=lambda kv: (-kv[1], kv[0]))],
            "created": {"last_7": sum(1 for c in cards if c.created_at >= since7),
                        "last_30": sum(1 for c in cards if c.created_at >= since30), "per_day": per_day},
            "moved_last_7": moved,
            "from_forms_last_30": (SondayFormEntry.objects.filter(form__board=board, created_at__gte=since30).count()
                                   if member else None),
            "fields": field_rows, "note": DASH_NOTE,
        })
