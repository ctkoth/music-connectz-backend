"""CalendarZ wave 4: bring an .ics file in (Google Calendar's and Apple's "import"), preview first.

The export (`calendarz_mine.to_ics`) has existed since wave 1; a calendar you can take out of and not bring into is half a calendar.
Rules, each with what it traded away:

* **Preview first, and the default is the preview.** `dry` is true unless the body says `dry: false`, exactly as BudgetZ's CSV import:
  the member sees how many events were read, how many are new, how many are already here, a sample of them and everything that
  could not be carried, BEFORE a row is written.
* **It never doubles.** Each event keeps a fingerprint of its UID (`CalendarEvent.ext_id`), so the same file twice adds nothing. A file
  this app made itself (UID ending `@musicconnectz.net`) is recognised and left out rather than copied back as "mine": its events are
  already on the calendar or came from another app, and re-filing them as own events would be a second copy. Cost: a member who deleted
  an own event cannot restore it by importing their own old export; they add it again.
* **Only what the calendar can hold is carried, and the rest is counted, never silently dropped.** The calendar keeps a title, a day,
  optional start and end times, a note and ONE repeat (every day / week / month / year, with an end day and days taken out). So:
  a repeat with an interval above one, several weekdays, or anything else is imported as a single event on its first day and counted
  under `repeats_dropped` with the reason; `COUNT=n` becomes an end day worked out by the calendar's own rule; `EXDATE` becomes a day
  taken out; a multi-day event, or a timed one that crosses midnight, keeps its first day / its start and is counted under `trimmed`;
  reminders (VALARM) are not carried (a reminder has its own plan count, so it is the member's to add); an edited single occurrence
  of a series (RECURRENCE-ID) is not carried (`changed_day`) and the series keeps its normal day; a cancelled one is left out.
* **Times land on the member's own clock.** A UTC time (`...Z`) and a time with a zone the server knows are converted to the member's
  zone (`push.tz_of`, else US Eastern, like every reminder); a time with no zone is taken as typed. A zone the server does not know is
  taken as typed and counted (`unknown_zone`).
* **Bounded, and the bounds are the engine's, not a tier's.** `MAX_BYTES` (1 MB) of text, `MAX_READ` (2000) events read, and the
  calendar's own 500-event ceiling: events past the room are `no_room`, left out, and nothing already kept is touched.
* Free, spends and earns nothing (a test fails if the module names a spend primitive), the file is not kept (only each event's
  fingerprint), and nobody is told or invited: every imported event is private to the member, as any own event is.
"""
import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .calendarz_mine import (LOCATION_MAX, MAX_EVENTS_PER_MEMBER, MAX_OCCURRENCES, NOTE_MAX, TITLE_MAX, is_occurrence, occurrences)
from .models import CalendarEvent

MAX_BYTES = 1_000_000
MAX_READ = 2000
SAMPLE = 8
OWN_SUFFIX = "@musicconnectz.net"
FREQS = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "monthly", "YEARLY": "yearly"}

NOTE = ("Importing reads the file and shows you what it holds first; nothing is added until you press Import. Events already here are not added "
        "twice, and a file made by this calendar is not copied back. What a calendar here cannot hold (a repeat every two weeks, reminders, "
        "events that last several days) is counted for you, not silently dropped. Free; imported events are private to you.")


# ---- reading the file -------------------------------------------------------------------------------------------------------

def _unfold(text):
    """RFC 5545: a line that starts with a space or tab continues the one before."""
    out = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and out:
            out[-1] += raw[1:]
        else:
            out.append(raw)
    return [x for x in out if x.strip()]


def _unesc(v):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _prop(line):
    """'DTSTART;TZID=X:2026...' -> ('DTSTART', {'TZID': 'X'}, '2026...')."""
    head, _, value = line.partition(":")
    name, *params = head.split(";")
    ps = {}
    for p in params:
        k, _, v = p.partition("=")
        ps[k.upper()] = v.strip('"')
    return name.upper(), ps, value


def _when(value, params, tz, flags):
    """-> (date, time | None). A date-only value is all-day; a zoned or UTC time is moved to the member's clock."""
    v = value.strip()
    if params.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", v):
        return date(int(v[0:4]), int(v[4:6]), int(v[6:8])), None
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?(Z?)", v)
    if not m:
        raise ValueError("date")
    y, mo, d, h, mi, s, z = m.groups()
    naive = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    if z:
        aware = naive.replace(tzinfo=dt_timezone.utc)
    elif params.get("TZID"):
        try:
            aware = naive.replace(tzinfo=ZoneInfo(params["TZID"]))
        except Exception:
            flags["unknown_zone"] = True
            return naive.date(), naive.time().replace(second=0, microsecond=0)
    else:
        return naive.date(), naive.time().replace(second=0, microsecond=0)
    local = aware.astimezone(tz)
    flags["converted"] = True
    return local.date(), local.time().replace(second=0, microsecond=0)


def _rrule(raw):
    return {k.upper(): v.upper() for k, _, v in (p.partition("=") for p in raw.split(";") if "=" in p)}


def _fingerprint(uid, title, day, start):
    """The UID alone when the file has one (an event edited in the other calendar keeps its UID, so a re-import does not add it again);
    without one, what the event is: its title, day and start."""
    key = f"uid:{uid}" if uid else f"anon:{title}|{day.isoformat()}|{start}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:40]


def _repeat_from(rule, first_day, flags):
    """-> (repeat, until, reason). `reason` is set when a repeat existed and could not be carried."""
    freq = FREQS.get(rule.get("FREQ", ""))
    if not freq:
        return "", None, "a repeat this calendar does not have"
    if rule.get("INTERVAL", "1") != "1":
        return "", None, "a repeat every few days, weeks, months or years"
    extra = set(rule) - {"FREQ", "INTERVAL", "UNTIL", "COUNT", "BYDAY", "BYMONTHDAY", "BYMONTH", "WKST"}
    if extra:
        return "", None, "a repeat rule with extra conditions"
    byday = rule.get("BYDAY", "")
    if byday:
        days = [x[-2:] for x in byday.split(",")]
        if freq != "weekly" or len(days) != 1 or "MO TU WE TH FR SA SU".split()[first_day.weekday()] != days[0] or byday[:-2] not in ("", "+1"):
            return "", None, "a repeat on several weekdays or on a 'first Monday'-style day"
    if rule.get("BYMONTHDAY") and (freq != "monthly" or rule["BYMONTHDAY"] != str(first_day.day)):
        return "", None, "a repeat on a different day of the month"
    if rule.get("BYMONTH") and (freq != "yearly" or rule["BYMONTH"] != str(first_day.month)):
        return "", None, "a repeat in other months"
    until = None
    if rule.get("UNTIL"):
        try:
            until = datetime.strptime(rule["UNTIL"][:8], "%Y%m%d").date()
        except ValueError:
            return "", None, "an end day it could not read"
    elif rule.get("COUNT"):
        try:
            n = int(rule["COUNT"])
        except ValueError:
            return "", None, "a count it could not read"
        if not 1 <= n <= MAX_OCCURRENCES:
            return "", None, f"a repeat of more than {MAX_OCCURRENCES} times"
        probe = CalendarEvent(day=first_day, repeat=freq)
        days = occurrences(probe, first_day, date(2100, 12, 31))
        until = days[n - 1] if len(days) >= n else None
        if until is None:
            return "", None, "a count that runs past the calendar"
    if until and until < first_day:
        until = first_day
    if until and until.year > 2100:
        until = None                       # the calendar ends in 2100; a repeat with no end runs to it
    return freq, until, ""


def parse(text, tz):
    """-> (rows, counts). Every VEVENT is either a row or counted under the reason it was left out."""
    c = {k: 0 for k in ("read", "cancelled", "changed_day", "out_of_range", "unreadable", "own_export", "repeats_dropped_n",
                        "trimmed", "shortened", "unknown_zone", "alarms_not_carried", "zoned_repeats")}
    reasons = {}
    rows = []
    lines = _unfold(text)
    block = None
    for line in lines:
        up = line.upper()
        if up == "BEGIN:VEVENT":
            block = []
        elif up == "END:VEVENT" and block is not None:
            c["read"] += 1
            r = _event(block, tz, c, reasons)
            if r:
                rows.append(r)
            block = None
            if c["read"] >= MAX_READ:
                break
        elif block is not None:
            block.append(line)
    return rows, c, reasons


def _event(block, tz, c, reasons):
    props = {}
    alarms = False
    depth = 0
    for line in block:
        up = line.upper()
        if up.startswith("BEGIN:"):
            depth += 1
            alarms = alarms or up == "BEGIN:VALARM"
            continue
        if up.startswith("END:"):
            depth -= 1
            continue
        if depth:
            continue                      # inside a VALARM: its own DESCRIPTION / TRIGGER are not the event's
        name, params, value = _prop(line)
        props.setdefault(name, []).append((params, value))
    one = lambda k: (props.get(k) or [({}, "")])[0]
    uid = one("UID")[1].strip()
    if "RECURRENCE-ID" in props:
        c["changed_day"] += 1
        return None
    if one("STATUS")[1].strip().upper() == "CANCELLED":
        c["cancelled"] += 1
        return None
    if uid.lower().endswith(OWN_SUFFIX):
        c["own_export"] += 1
        return None
    flags = {}
    try:
        sp, sv = one("DTSTART")
        day, st = _when(sv, sp, tz, flags)
        end_day, en = (None, None)
        if "DTEND" in props:
            ep, ev = one("DTEND")
            end_day, en = _when(ev, ep, tz, flags)
    except (ValueError, IndexError):
        c["unreadable"] += 1
        return None
    if not 2000 <= day.year <= 2100:
        c["out_of_range"] += 1
        return None
    trimmed = False
    if st is None:
        if end_day and (end_day - day).days > 1:
            trimmed = True                # an all-day event of several days keeps its first day
        en = None
    else:
        if en is not None and (end_day != day or en <= st):
            en = None
            trimmed = end_day != day
    if flags.get("unknown_zone"):
        c["unknown_zone"] += 1
    if trimmed:
        c["trimmed"] += 1
    if alarms:
        c["alarms_not_carried"] += 1
    title = " ".join(_unesc(one("SUMMARY")[1]).split()) or "(no title)"
    short = False
    if len(title) > TITLE_MAX:
        title, short = title[:TITLE_MAX].rstrip(), True
    desc = " ".join(_unesc(one("DESCRIPTION")[1]).split())
    loc = " ".join(_unesc(one("LOCATION")[1]).replace("<", " ").replace(">", " ").split())
    if len(loc) > LOCATION_MAX:
        loc, short = loc[:LOCATION_MAX].rstrip(), True
    note = desc
    if len(note) > NOTE_MAX:
        note, short = note[:NOTE_MAX].rstrip(), True
    if short:
        c["shortened"] += 1
    repeat, until, skips, why = "", None, [], ""
    if "RRULE" in props:
        repeat, until, why = _repeat_from(_rrule(one("RRULE")[1]), day, {})
        if repeat and flags.get("converted"):
            c["zoned_repeats"] += 1
        if why:
            c["repeats_dropped_n"] += 1
            reasons[why] = reasons.get(why, 0) + 1
        elif "EXDATE" in props:
            probe = CalendarEvent(day=day, repeat=repeat)
            for params, value in props["EXDATE"]:
                for piece in value.split(","):
                    try:
                        d, _t = _when(piece, params, tz, {})
                    except ValueError:
                        continue
                    if is_occurrence(probe, d) and d.isoformat() not in skips:
                        skips.append(d.isoformat())
    start_s = st.strftime("%H:%M") if st else ""
    return {"uid": uid, "title": title, "day": day, "start_time": st, "end_time": en, "note": note, "location": loc, "repeat": repeat,
            "repeat_until": until, "skips": skips[:366], "ext_id": _fingerprint(uid, title, day, start_s)}


# ---- the view -----------------------------------------------------------------------------------------------------------------

def _row_out(r):
    return {"title": r["title"], "day": r["day"].isoformat(), "start_time": r["start_time"].strftime("%H:%M") if r["start_time"] else "",
            "end_time": r["end_time"].strftime("%H:%M") if r["end_time"] else "", "repeat": r["repeat"],
            "repeat_until": r["repeat_until"].isoformat() if r["repeat_until"] else ""}


def plan(user, text):
    from .models import UserPreferences
    from .push import tz_of
    tz = tz_of(UserPreferences.objects.filter(user=user).first() or UserPreferences())
    rows, c, reasons = parse(text, tz)
    have = set(CalendarEvent.objects.filter(user=user).exclude(ext_id="").values_list("ext_id", flat=True))
    new, seen, already = [], set(), 0
    for r in rows:
        if r["ext_id"] in have or r["ext_id"] in seen:
            already += 1
            continue
        seen.add(r["ext_id"])
        new.append(r)
    room = max(0, MAX_EVENTS_PER_MEMBER - CalendarEvent.objects.filter(user=user).count())
    fit = new[:room]
    kept_repeats = sum(1 for r in fit if r["repeat"])
    return fit, {
        "read": c["read"], "new": len(new), "will_add": len(fit), "no_room": len(new) - len(fit), "already_here": already,
        "own_export": c["own_export"], "cancelled": c["cancelled"], "changed_day": c["changed_day"], "out_of_range": c["out_of_range"],
        "unreadable": c["unreadable"], "trimmed": c["trimmed"], "shortened": c["shortened"], "unknown_zone": c["unknown_zone"],
        "alarms_not_carried": c["alarms_not_carried"], "zoned_repeats": c["zoned_repeats"], "repeats_kept": kept_repeats, "repeats_dropped": c["repeats_dropped_n"],
        "repeats_dropped_why": [{"why": k, "count": v} for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])],
        "room": room, "limit": MAX_EVENTS_PER_MEMBER, "capped_read": c["read"] >= MAX_READ, "max_read": MAX_READ,
    }


class CalendarImportView(APIView):
    """POST calendarz/import/ {text, dry?} -> the plan; with `dry: false` it adds what the plan said it would."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        text = request.data.get("text")
        if not isinstance(text, str) or not text.strip():
            return Response({"detail": "Choose an .ics file first."}, status=status.HTTP_400_BAD_REQUEST)
        if len(text.encode("utf-8", "ignore")) > MAX_BYTES:
            return Response({"detail": f"That file is over {MAX_BYTES // 1_000_000} MB, which is more than one import takes. "
                                       "Export a shorter range from the other calendar and try again."},
                            status=status.HTTP_400_BAD_REQUEST)
        if "BEGIN:VCALENDAR" not in text.upper():
            return Response({"detail": "That does not look like a calendar file (.ics)."}, status=status.HTTP_400_BAD_REQUEST)
        dry = request.data.get("dry", True) is not False
        fit, summary = plan(request.user, text)
        summary["dry"] = dry
        summary["note"] = NOTE
        summary["sample"] = [_row_out(r) for r in fit[:SAMPLE]]
        if dry:
            return Response(summary)
        if not fit:
            if summary["no_room"]:
                return Response({**summary, "detail": f"You already keep {MAX_EVENTS_PER_MEMBER} events, which is as many as one calendar holds. "
                                 "Every one of them stays; delete some to bring these in."}, status=status.HTTP_402_PAYMENT_REQUIRED)
            return Response({**summary, "added": 0})
        with transaction.atomic():
            # Re-count under the transaction: two presses at once must not both pass the ceiling or both add the same events.
            have = set(CalendarEvent.objects.select_for_update().filter(user=request.user).exclude(ext_id="").values_list("ext_id", flat=True))
            room = max(0, MAX_EVENTS_PER_MEMBER - CalendarEvent.objects.filter(user=request.user).count())
            made = 0
            for r in fit:
                if made >= room or r["ext_id"] in have:
                    continue
                CalendarEvent.objects.create(
                    user=request.user, title=r["title"], day=r["day"], start_time=r["start_time"], end_time=r["end_time"], note=r["note"], location=r["location"],
                    repeat=r["repeat"], repeat_until=r["repeat_until"], skips=r["skips"], ext_id=r["ext_id"])
                made += 1
        return Response({**summary, "added": made})
