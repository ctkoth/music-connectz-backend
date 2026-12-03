"""Parcel Primate wave 3 — sequences: a short series that goes to each NEW follower by itself.

Mailchimp's automations ("send a welcome when somebody joins, then a follow-up three days later") are the
gap this closes. Six rules hold it, and each is here because dropping it turns the feature into a problem:

* **It acts for its owner, so it is StatZ's** (Corey's rule: anything that acts for a member). A sequence made
  during the free sample is kept and RESTS when the sample ends — listed, saying it is resting and why, and
  running again when StatZ is back. Pausing and deleting are free at every tier.
* **It reaches only people who follow AFTER it was turned on.** Following is the consent a campaign rests on,
  and a welcome sent to somebody who followed a year ago is not a welcome. `enabled_at` is the line; turning it
  off and on again moves the line, so nobody who followed while it was off gets a stale welcome later.
* **Once per person, for life.** `ParcelSequenceRun` is unique on (sequence, person): following again does not
  start the welcome over.
* **Every step is rechecked when it goes, not when it was planned.** They must still follow you, neither of you
  has blocked the other, and the age wall (`may_contact`) still holds — otherwise the run stops, with its reason.
  A step more than `STALE_HOURS` late (the owner lost StatZ for a week, say) is not sent: a welcome two weeks
  late is not a welcome, and the run ends as `lapsed`.
* **Every message can be stopped by the person who got it.** A DM carries a signed one-click stop link
  (GET shows a button and changes nothing, POST stops it: mail and chat scanners open links). An email carries
  the same unsubscribe link every campaign email does, and goes only to people who turned campaign email on.
* **At most once.** A step is claimed (the run moves on) BEFORE it is sent, so a crash or a second sweep can
  never send one twice; the cost is that a step whose send then failed is lost, not repeated. The send stores
  which steps actually went, and the screen counts those, never the ones planned.

The numbers on screen are counts. Never a name: who is on a sequence, who stopped it and why are not shown, for
the reason Parcel's results already say "numbers, never who". Links in a sequence are left as typed and not
counted (campaign clicks live on the campaign row; counting these would be a second table). Nothing here spends
or earns ⚡ 🍥 🏷️ and a sequence does not use the weekly campaign count: it can only ever go to somebody who
just chose to follow, and at most `MAX_STEPS` messages each, once.
"""
from datetime import timedelta

from django.core import signing
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import escape
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import over_char_limit
from .models import (
    Follow, Message, Notification, ParcelSequence, ParcelSequenceRun, blocked_user_ids, membership_for, may_contact,
)
from .parcel import (
    MAX_BODY, _PAGE, _base, _email_ready, _send_emails, _wants_email, dm_text, email_text, merge,
    merge_problem, unsubscribe_url,
)

MAX_SEQUENCES = 12          # the engine's bound, not a tier number
MAX_STEPS = 3
MAX_DAY = 60                # a step may go up to this many days after the follow
STALE_HOURS = 48            # a step later than this is not sent
SWEEP_BATCH = 500           # runs handled per sequence per sweep
ENROLL_BATCH = 500
CHANNELS = ("message", "email")
_STOP_SALT = "parcel-sequence-stop"

TRIGGERS = [
    {"key": "new_follower", "label": "Somebody starts following you",
     "what": "Each person who follows you after you turn it on."},
]
_TRIGGER_KEYS = {t["key"] for t in TRIGGERS}

NOTE = ("A sequence acts for you, so it is StatZ's — or the free sample's. Without StatZ it rests: it stays and "
        "does not run until StatZ is back. It reaches only people who follow you AFTER you turn it on, once each "
        "for life, and every step is checked again when it goes: they still follow you, nobody has blocked anybody, "
        f"and it is no more than {STALE_HOURS} hours late. Anyone can stop it from the message. It checks every hour "
        "and when you open Parcel Primate, so a step goes up to an hour after its time. Free: it spends nothing and "
        "doesn't use your weekly campaigns. Links in it are not counted. You see counts, never who.")
LOCKED = ("Sequences are StatZ's — messages that go to each new follower for you. Try them in the free StatZ "
          "sample; one you make then is kept and rests when the sample ends.")
STOP_REASONS = {
    "unfollowed": "They stopped following you.",
    "blocked": "One of you blocked the other.",
    "age": "The age-group rule: adults and under-18s don't message each other.",
    "lapsed": f"A step was more than {STALE_HOURS} hours late, so it was not sent.",
    "asked": "They pressed stop.",
}


def _allowed(user):
    from .statz_trial import has_statz
    return bool(user) and has_statz(user)


# ---- Cleaning what a member sends ------------------------------------------------------------------------------

def clean_steps(raw, tier):
    """(steps, error). Days strictly increase from 0..MAX_DAY, a step needs a subject, the body answers to the
    tier's character limit like every member-authored field."""
    if not isinstance(raw, (list, tuple)) or not raw:
        return None, "Add at least one step."
    if len(raw) > MAX_STEPS:
        return None, f"A sequence has up to {MAX_STEPS} steps."
    out, last = [], -1
    for i, s in enumerate(raw, 1):
        if not isinstance(s, dict):
            return None, f"Step {i} isn't readable."
        try:
            day = int(s.get("day", 0))
        except (TypeError, ValueError):
            return None, f"Step {i}: pick how many days after they follow."
        if not 0 <= day <= MAX_DAY:
            return None, f"Step {i}: days after they follow must be 0 to {MAX_DAY}."
        if day <= last:
            return None, f"Step {i} has to come later than step {i - 1}."
        subject = str(s.get("subject", "")).strip()[:160]
        body = str(s.get("body", "")).strip()[:MAX_BODY]
        if not subject:
            return None, f"Step {i} needs a subject."
        problem = merge_problem(subject, "", body, [])
        if problem:
            return None, f"Step {i}: {problem}"
        cap = over_char_limit(body, tier)
        if cap:
            return None, f"Step {i} is over your {cap:,}-character limit — upgrade in MembershipZ for more room."
        out.append({"day": day, "subject": subject, "body": body})
        last = day
    return out, ""


def _channels(raw):
    ch = raw if isinstance(raw, (list, tuple)) else [raw]
    return [c for c in CHANNELS if c in ch]


# ---- Running them ----------------------------------------------------------------------------------------------

def _due_at(run_joined, steps, idx):
    return run_joined + timedelta(days=steps[idx]["day"]) if 0 <= idx < len(steps) else None


def enroll(seq, now=None):
    """Put every follower who joined after the sequence was turned on onto it, once. Derived from the follow table,
    so no place that makes a follow can forget to."""
    now = now or timezone.now()
    if not seq.enabled or not seq.enabled_at or not seq.steps or seq.trigger not in _TRIGGER_KEYS:
        return 0
    have = set(ParcelSequenceRun.objects.filter(sequence=seq).values_list("recipient_id", flat=True))
    drop = blocked_user_ids(seq.user) | {seq.user_id} | have
    rows = [(f, at) for f, at in Follow.objects.filter(following=seq.user, created_at__gte=seq.enabled_at)
            .order_by("created_at").values_list("follower_id", "created_at")[:ENROLL_BATCH + len(have)]
            if f not in drop][:ENROLL_BATCH]
    made = ParcelSequenceRun.objects.bulk_create([
        ParcelSequenceRun(sequence=seq, recipient_id=f, joined_at=at, step=0, next_at=_due_at(at, seq.steps, 0))
        for f, at in rows], ignore_conflicts=True)
    return len(made)


def _stop(run, reason):
    ParcelSequenceRun.objects.filter(id=run.id, state="active").update(state="stopped", stop_reason=reason, next_at=None)


def stop_url(request, run):
    return f"{_base(request)}/api/economy/parcel/sequences/stop/?t={signing.dumps({'r': run.id}, salt=_STOP_SALT)}"


def dm_for(step, stop, owner=None, reader=None, since=None):
    """The DM text. With an owner and a reader the step's fields are filled in for that person."""
    subject, body = step["subject"], step["body"]
    if owner is not None:
        subject, body = merge(subject, owner, reader, since), merge(body, owner, reader, since)
    return f"{dm_text(subject, body)}\n\n— Stop these messages: {stop}"


def _send_step(seq, run, step):
    """Send one step through the sequence's doors. Returns True when something actually went."""
    owner, r = seq.user, run.recipient
    went = False
    if "message" in seq.channels:
        Message.objects.create(sender=owner, recipient=r,
                               body=dm_for(step, stop_url(None, run), owner, r, run.joined_at))
        Notification.objects.create(user=r, actor=owner, kind="message",
                                    text=f"📣 {merge(step['subject'], owner, r, run.joined_at)}"[:280])
        went = True
    if "email" in seq.channels and _email_ready():
        if _wants_email(r):
            went = bool(_send_emails(None, owner, step["subject"], step["body"], [r], base=_base(None),
                                     since={r.id: run.joined_at})) or went
    return went


def process(seq, now=None):
    """Send every step of this sequence whose time has come, rechecking each person first."""
    now = now or timezone.now()
    steps = seq.steps or []
    drop = blocked_user_ids(seq.user)
    sent = 0
    qs = (ParcelSequenceRun.objects.filter(sequence=seq, state="active", next_at__lte=now)
          .select_related("recipient", "recipient__onboarding_preferences").order_by("next_at")[:SWEEP_BATCH])
    for run in list(qs):
        idx = run.step
        if idx >= len(steps):                       # the steps were shortened since: nothing left to send
            ParcelSequenceRun.objects.filter(id=run.id, state="active").update(state="done", next_at=None)
            continue
        if run.next_at < now - timedelta(hours=STALE_HOURS):
            _stop(run, "lapsed"); continue
        if run.recipient_id in drop:
            _stop(run, "blocked"); continue
        if not Follow.objects.filter(follower_id=run.recipient_id, following=seq.user).exists():
            _stop(run, "unfollowed"); continue
        if not may_contact(seq.user, run.recipient):
            _stop(run, "age"); continue
        nxt = _due_at(run.joined_at, steps, idx + 1)
        # Claim the step BEFORE sending it: a second sweep, or a crash after this, can never send it twice.
        if not ParcelSequenceRun.objects.filter(id=run.id, state="active", step=idx).update(
                step=idx + 1, next_at=nxt, state="active" if nxt else "done"):
            continue
        try:
            if _send_step(seq, run, steps[idx]):
                ParcelSequenceRun.objects.filter(id=run.id).update(sent=[*run.sent, idx])
                sent += 1
        except Exception:  # noqa: BLE001 — one bad send must not stop the others; the step is not retried
            continue
    return sent


def sweep(user=None, now=None):
    """The hourly check, and whatever the owner's own page load asks for. Sequences of somebody without StatZ rest."""
    now = now or timezone.now()
    qs = ParcelSequence.objects.filter(enabled=True).select_related("user")
    if user is not None:
        qs = qs.filter(user=user)
    sent = 0
    for seq in qs:
        if not _allowed(seq.user):
            continue
        enroll(seq, now)
        sent += process(seq, now)
    return sent


# ---- What a sequence looks like on screen ----------------------------------------------------------------------

def stats_for(seqs):
    """{sequence id: counts}, in one query however many. Counts of people, never names."""
    ids = [s.id for s in seqs]
    out = {i: {"enrolled": 0, "active": 0, "done": 0, "stopped": {}, "sent": {}} for i in ids}
    if not ids:
        return out
    for sid, state, reason, sent in ParcelSequenceRun.objects.filter(sequence_id__in=ids).values_list(
            "sequence_id", "state", "stop_reason", "sent"):
        o = out[sid]
        o["enrolled"] += 1
        if state == "stopped":
            o["stopped"][reason] = o["stopped"].get(reason, 0) + 1
        else:
            o[state] += 1
        for i in sent or []:
            o["sent"][str(i)] = o["sent"].get(str(i), 0) + 1
    return out


def _dict(seq, stats, allowed):
    st = stats.get(seq.id) or {"enrolled": 0, "active": 0, "done": 0, "stopped": {}, "sent": {}}
    resting = seq.enabled and not allowed
    if resting:
        state, why = "resting", "Resting — it runs again when you have StatZ."
    elif seq.enabled:
        state, why = "on", ""
    else:
        state, why = "off", ""
    return {
        "id": seq.id, "name": seq.name, "trigger": seq.trigger, "steps": seq.steps, "channels": seq.channels,
        "enabled": seq.enabled, "enabled_at": seq.enabled_at, "state": state, "resting_why": why,
        "stats": {**st, "stopped_total": sum(st["stopped"].values()),
                  "stopped_why": [{"key": k, "label": STOP_REASONS.get(k, k), "people": n}
                                  for k, n in sorted(st["stopped"].items())]},
        "created_at": seq.created_at,
    }


def payload(user):
    seqs = list(ParcelSequence.objects.filter(user=user))
    allowed = _allowed(user)
    stats = stats_for(seqs)
    return {
        "sequences": [_dict(s, stats, allowed) for s in seqs], "count": len(seqs), "max": MAX_SEQUENCES,
        "max_steps": MAX_STEPS, "max_day": MAX_DAY, "stale_hours": STALE_HOURS, "triggers": TRIGGERS,
        "channels": [{"key": "message", "label": "DM", "what": "a direct message to each person"},
                     {"key": "email", "label": "Email", "what": "only to people who turned campaign email on"}],
        "email_ready": _email_ready(), "allowed": allowed, "locked": "" if allowed else LOCKED, "note": NOTE,
        "cost": "Free — spends nothing and doesn't use your weekly campaigns.",
    }


def _bad(msg, **extra):
    return Response({"detail": msg, **extra}, status=status.HTTP_400_BAD_REQUEST)


class ParcelSequencesView(APIView):
    """GET your sequences, with counts. POST makes one (StatZ or the sample)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            sweep(user=request.user)
        except Exception:  # noqa: BLE001 — opening the screen must never fail because a sweep did
            pass
        return Response(payload(request.user))

    def post(self, request):
        me, d = request.user, request.data or {}
        if not _allowed(me):
            return Response({"detail": LOCKED, **payload(me)}, status=status.HTTP_403_FORBIDDEN)
        if ParcelSequence.objects.filter(user=me).count() >= MAX_SEQUENCES:
            return _bad(f"You have {MAX_SEQUENCES} sequences. Delete one to make another.")
        name = str(d.get("name", "")).strip()[:60]
        if not name:
            return _bad("Give the sequence a name.")
        trigger = str(d.get("trigger", "new_follower"))
        if trigger not in _TRIGGER_KEYS:
            return _bad("That trigger isn't one of the choices.")
        steps, err = clean_steps(d.get("steps"), membership_for(me).tier)
        if err:
            return _bad(err)
        channels = _channels(d.get("channels") or ["message"])
        if not channels:
            return _bad("Pick DM, email or both.")
        ParcelSequence.objects.create(user=me, name=name, trigger=trigger, steps=steps, channels=channels)
        return Response(payload(me), status=status.HTTP_201_CREATED)


class ParcelSequenceDetailView(APIView):
    """PATCH edits one (name, steps, channels) or turns it on/off; DELETE removes it and its runs."""
    permission_classes = [IsAuthenticated]

    def _row(self, request, pk):
        return ParcelSequence.objects.filter(id=pk, user=request.user).first()

    def delete(self, request, pk):
        row = self._row(request, pk)
        if row is None:
            return Response({"detail": "That sequence isn't yours."}, status=status.HTTP_404_NOT_FOUND)
        row.delete()
        return Response(payload(request.user))

    def patch(self, request, pk):
        me, d = request.user, request.data or {}
        row = self._row(request, pk)
        if row is None:
            return Response({"detail": "That sequence isn't yours."}, status=status.HTTP_404_NOT_FOUND)
        if "name" in d:
            name = str(d.get("name", "")).strip()[:60]
            if not name:
                return _bad("Give the sequence a name.")
            row.name = name
        steps_changed = False
        if "steps" in d:
            steps, err = clean_steps(d.get("steps"), membership_for(me).tier)
            if err:
                return _bad(err)
            steps_changed, row.steps = steps != row.steps, steps
        if "channels" in d:
            channels = _channels(d.get("channels"))
            if not channels:
                return _bad("Pick DM, email or both.")
            row.channels = channels
        if "enabled" in d:
            want = bool(d.get("enabled"))
            if want and not row.enabled:
                if not _allowed(me):
                    return Response({"detail": LOCKED, **payload(me)}, status=status.HTTP_403_FORBIDDEN)
                row.enabled, row.enabled_at = True, timezone.now()
            elif not want:
                row.enabled = False
        row.save()
        if steps_changed:
            _retime(row)
        return Response(payload(me))


def _retime(seq):
    """Steps moved, so everyone still waiting is due at the new time (never earlier than their joined time)."""
    runs = list(ParcelSequenceRun.objects.filter(sequence=seq, state="active"))
    for r in runs:
        if r.step >= len(seq.steps):
            r.state, r.next_at = "done", None
        else:
            r.next_at = _due_at(r.joined_at, seq.steps, r.step)
    ParcelSequenceRun.objects.bulk_update(runs, ["state", "next_at"], batch_size=500)


class ParcelSequencePreviewView(APIView):
    """POST {steps, channels}: exactly what each step would send, built by the functions the send uses. Free."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, d = request.user, request.data or {}
        steps, err = clean_steps(d.get("steps"), membership_for(me).tier)
        if err:
            return _bad(err)
        channels = _channels(d.get("channels") or ["message"])
        # Whoever follows next is not here yet, so the fields are shown filled in for a stand-in, and it says so.
        from types import SimpleNamespace
        reader, since = SimpleNamespace(username="sam"), timezone.now()
        out = []
        for i, s in enumerate(steps):
            row = {"step": i + 1, "day": s["day"]}
            subject, body = merge(s["subject"], me, reader, since), merge(s["body"], me, reader, since)
            if "message" in channels:
                row["message"] = dm_for(s, "(a one-click stop link, unique to each reader)", me, reader, since)
            if "email" in channels:
                row["email"] = {"subject": subject,
                                "text": email_text(me, subject, body, "(a one-click stop link, unique to each reader)")}
            out.append(row)
        return Response({"steps": out, "reader": {"username": reader.username, "example": True}})


class ParcelSequenceStopView(APIView):
    """The link in every sequence DM. No sign-in. GET shows a button and changes nothing; POST stops it for this
    person on this sequence only."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def _run(self, request):
        t = request.query_params.get("t") or (request.data or {}).get("t") or ""
        try:
            rid = signing.loads(t, salt=_STOP_SALT)["r"]
        except (signing.BadSignature, KeyError, TypeError):
            return None
        return ParcelSequenceRun.objects.select_related("sequence__user").filter(pk=rid).first()

    def get(self, request):
        run = self._run(request)
        if not run:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        t = escape(request.query_params.get("t", ""))
        return HttpResponse(_PAGE.format(body=(
            f"<p>Stop the messages from @{escape(run.sequence.user.username)}?</p>"
            f'<form method="post"><input type="hidden" name="t" value="{t}"><button type="submit">Stop these messages</button></form>'
            "<p style='opacity:.6;font-size:13px'>This stops only this series. Following them isn't affected.</p>")))

    def post(self, request):
        run = self._run(request)
        if not run:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        _stop(run, "asked")
        return HttpResponse(_PAGE.format(body="<p>Done — you won't get any more of these.</p>"))
