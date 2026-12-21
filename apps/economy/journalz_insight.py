"""JournalZ wave 2 — see the diary as a shape (calendar, stats) and keep its tags tidy.

Day One's Calendar, its Statistics and its tag manager, built from rows that already exist. No migration:
everything here is a count of entries a member wrote, or a rewrite of a word they typed.

THE LINE THIS WALKS (the substance rule, applied to a diary)
-----------------------------------------------------------
Nothing here scores a day. A calendar dot says "you wrote something", never "something good", and the
stats are tallies of things that happened: entries, days kept, the mood the member PICKED, the tags they
typed. **Words written is deliberately not counted.** It is the easiest number in a diary to produce
without writing anything worth reading — a rating built on it teaches members to pad — and a day of three
true sentences is a day kept. The longest streak is a count of days somebody turned up and says so.

THE TAG MANAGER REWRITES WORDS, SO IT IS PREVIEW-FIRST
------------------------------------------------------
Renaming or merging a tag touches every entry that carries it, shared ones included, so a POST without
`dry: false` only COUNTS. The screen shows "12 entries (3 shared) will change" before the press, and
the press is a second request. Three more things hold it:

- **A rename never grows an entry's tag list.** An entry that already has the target keeps one copy, so a
  merge can only shrink a list and the tier's tags-per-entry ceiling cannot be crossed by it.
- **It is not an edit of the entry.** `edited_at` is left alone: the author changed a label, not what
  they wrote, and an entry shared as a post must not read "edited" because of housekeeping.
- **Deleting a tag removes the word and nothing else.** The entries stay, and so does every other tag.

Own entries only, free at every tier. The calendar and stats read the same `?journal=` shelf the list does.
"""
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .journalz import MOOD_LABEL
from .models import JOURNAL_MOODS, JournalEntry

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
STATS_MONTHS = 12
TOP_TAGS = 10

CALENDAR_NOTE = (
    "A dot means you wrote something that day. It doesn't say anything about the writing, and a day with "
    "nothing on it isn't a day you did wrong."
)
STATS_NOTE = (
    "Counts of what you did: entries, days you turned up, the moods you picked and the tags you typed. "
    "Words written is not counted on purpose — it would reward padding, and nothing here scores a day."
)
TAGS_NOTE = (
    "Renaming or merging a tag changes it on every entry that has it, including ones you have shared. "
    "It doesn't count as editing the entry, and your words are untouched. Deleting a tag removes only the tag."
)


def _scope(request, qs):
    """The same `?journal=` the list reads. Junk is refused rather than ignored."""
    raw = (request.query_params.get("journal") or "").strip().lower()
    if not raw:
        return qs, None
    if raw == "main":
        return qs.filter(journal__isnull=True), None
    if raw.isdigit():
        return qs.filter(journal_id=int(raw)), None
    return qs, Response({"detail": "journal must be \"main\" or one of your journal ids."},
                        status=status.HTTP_400_BAD_REQUEST)


def _month_key(d):
    return f"{d.year:04d}-{d.month:02d}"


def _parse_month(raw):
    """YYYY-MM -> the first of that month, or None for junk (a 400, never 'this month')."""
    try:
        y, m = (int(x) for x in str(raw).split("-"))
        return date(y, m, 1)
    except (TypeError, ValueError):
        return None


def longest_run(days):
    """(length, last_day) of the longest run of consecutive days in an iterable of dates."""
    best, best_end, run, prev = 0, None, 0, None
    for d in sorted(set(days)):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        if run > best:
            best, best_end = run, d
        prev = d
    return best, best_end


class JournalCalendarView(APIView):
    """GET /api/economy/journalz/calendar/?month=YYYY-MM[&journal=main|<id>] — which days have an entry.

    Each day is `{day, count, starred}`. `prev` / `next` are the nearest OTHER months that have any entry, so
    a member can walk their history without paging through empty months to find it.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        today = timezone.localdate()
        raw = request.query_params.get("month")
        first = _parse_month(raw) if raw else today.replace(day=1)
        if first is None:
            return Response({"detail": "month must look like 2026-12."}, status=status.HTTP_400_BAD_REQUEST)
        qs, bad = _scope(request, JournalEntry.objects.filter(author=request.user))
        if bad:
            return bad
        end = (first.replace(day=28) + timedelta(days=4)).replace(day=1)   # first of the next month
        rows = qs.filter(day__gte=first, day__lt=end).values_list("day", "starred")
        by_day = {}
        for d, starred in rows:
            cell = by_day.setdefault(d, {"day": d.isoformat(), "count": 0, "starred": False})
            cell["count"] += 1
            cell["starred"] = cell["starred"] or bool(starred)
        before = qs.filter(day__lt=first).order_by("-day").values_list("day", flat=True).first()
        after = qs.filter(day__gte=end).order_by("day").values_list("day", flat=True).first()
        days = [by_day[k] for k in sorted(by_day)]
        return Response({
            "month": _month_key(first),
            "today": today.isoformat(),
            # Monday = 0, so the screen starts its grid on the right column without guessing the locale.
            "first_weekday": first.weekday(),
            "days_in_month": (end - first).days,
            "days": days,
            "entries": sum(c["count"] for c in days),
            "days_kept": len(days),
            "prev": _month_key(before) if before else None,
            "next": _month_key(after) if after else None,
            "note": CALENDAR_NOTE,
        })


class JournalStatsView(APIView):
    """GET /api/economy/journalz/stats/[?journal=] — the diary in counts.

    Every month of the last twelve is present (a quiet one is a visible zero), and every figure says what it
    counts. Nothing here is a score.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs, bad = _scope(request, JournalEntry.objects.filter(author=request.user))
        if bad:
            return bad
        today = timezone.localdate()
        rows = list(qs.values_list("day", "mood", "tags"))
        days = {d for d, _, _ in rows}
        longest, longest_end = longest_run(days)

        # The last twelve calendar months, oldest first, every one present.
        keys, cursor = [], today.replace(day=1)
        for _ in range(STATS_MONTHS):
            keys.append(_month_key(cursor))
            cursor = (cursor - timedelta(days=1)).replace(day=1)
        keys.reverse()
        month_entries = {k: 0 for k in keys}
        month_days = {k: set() for k in keys}
        weekday = [0] * 7
        mood = {}
        tags = {}
        for d, m, t in rows:
            k = _month_key(d)
            if k in month_entries:
                month_entries[k] += 1
                month_days[k].add(d)
            weekday[d.weekday()] += 1
            if m:
                mood[m] = mood.get(m, 0) + 1
            for x in (t or []):
                tags[x] = tags.get(x, 0) + 1

        # The current run, by the same rule as the list's streak: today not yet counting is not a break.
        cur, cursor = 0, today
        while True:
            if cursor not in days:
                if cursor == today:
                    cursor -= timedelta(days=1)
                    continue
                break
            cur += 1
            cursor -= timedelta(days=1)

        return Response({
            "entries": len(rows),
            "days_kept": len(days),
            "first_day": min(days).isoformat() if days else None,
            "streak": cur,
            "longest_streak": longest,
            "longest_streak_ends": longest_end.isoformat() if longest_end else None,
            "months": [{"month": k, "entries": month_entries[k], "days": len(month_days[k])} for k in keys],
            "weekdays": [{"weekday": WEEKDAYS[i], "entries": weekday[i]} for i in range(7)],
            # Only moods somebody chose. An entry with no mood is not "OK".
            "moods": [{"key": k, "label": label, "count": mood.get(k, 0)} for k, label in JOURNAL_MOODS
                      if mood.get(k)],
            "mood_unset": sum(1 for _, m, _ in rows if not m),
            "top_tags": [{"tag": t, "count": n} for t, n in
                         sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_TAGS]],
            "tags_used": len(tags),
            "note": STATS_NOTE,
        })


def _clean_tag(raw):
    return str(raw or "").strip().lstrip("#").lower()[:40]


def _tag_table(user):
    tally = {}
    for t in JournalEntry.objects.filter(author=user).values_list("tags", flat=True):
        for x in (t or []):
            tally[x] = tally.get(x, 0) + 1
    return [{"tag": t, "count": n} for t, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))]


class JournalTagsView(APIView):
    """GET every tag with its count; POST renames, merges or deletes one across all the member's entries.

    POST body `{action: "rename"|"delete", tag, to?, dry?}`. `dry` defaults to TRUE: a request that does not
    say `dry: false` only counts what would change.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        table = _tag_table(request.user)
        return Response({"tags": table, "total": len(table), "note": TAGS_NOTE})

    def post(self, request):
        d = request.data
        action = str(d.get("action") or "").lower()
        if action not in ("rename", "delete"):
            return Response({"detail": "action must be \"rename\" or \"delete\"."}, status=status.HTTP_400_BAD_REQUEST)
        tag = _clean_tag(d.get("tag"))
        if not tag:
            return Response({"detail": "Name the tag."}, status=status.HTTP_400_BAD_REQUEST)
        to = ""
        if action == "rename":
            to = _clean_tag(d.get("to"))
            if not to:
                return Response({"detail": "Say what to rename it to."}, status=status.HTTP_400_BAD_REQUEST)
            if to == tag:
                return Response({"detail": "That is the tag's name already."}, status=status.HTTP_400_BAD_REQUEST)
        raw_dry = d.get("dry", True)
        if isinstance(raw_dry, str):
            raw_dry = raw_dry.strip().lower() not in ("0", "false", "no")
        dry = bool(raw_dry)

        mine = JournalEntry.objects.filter(author=request.user).only("id", "tags", "visibility")
        hit = [e for e in mine.iterator(chunk_size=200) if tag in (e.tags or [])]
        if not hit:
            return Response({"detail": f"None of your entries use #{tag}."}, status=status.HTTP_400_BAD_REQUEST)
        merged = sum(1 for e in hit if to and to in (e.tags or []))
        shared = sum(1 for e in hit if e.visibility != JournalEntry.VIS_PRIVATE)
        out = {
            "action": action, "tag": tag, "to": to or None, "dry": dry,
            "entries": len(hit), "shared": shared, "merged": merged,
        }
        if action == "rename":
            out["summary"] = (f"#{tag} becomes #{to} on {len(hit)} entr{'y' if len(hit) == 1 else 'ies'}"
                              + (f" ({merged} already had #{to}, so they keep one)" if merged else "")
                              + (f", {shared} of them shared" if shared else "") + ".")
        else:
            out["summary"] = (f"#{tag} comes off {len(hit)} entr{'y' if len(hit) == 1 else 'ies'}"
                              + (f", {shared} of them shared" if shared else "")
                              + ". The entries and their other tags stay.")
        if dry:
            return Response(out)
        with transaction.atomic():
            for e in hit:
                kept, seen = [], set()
                for x in (e.tags or []):
                    x = to if (x == tag and to) else x
                    if x == tag and not to:
                        continue
                    if x not in seen:
                        seen.add(x)
                        kept.append(x)
                e.tags = kept
                # Not an edit of the words: edited_at stays as it was.
                e.save(update_fields=["tags"])
        return Response({**out, "tags": _tag_table(request.user)})


class JournalOnThisDayView(APIView):
    """GET /api/economy/journalz/onthisday/[?day=YYYY-MM-DD][&journal=…] — what the member wrote on this date in earlier years.

    Day One's "On This Day". Own entries only, dated by the day they were FOR, grouped newest year first. A
    day with nothing from an earlier year answers an empty list and says so; nothing is invented to fill it.
    A 29 February is matched on 29 February only, so it shows up in leap years rather than being moved.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        raw = (request.query_params.get("day") or "").strip()
        try:
            today = date.fromisoformat(raw) if raw else timezone.localdate()
        except ValueError:
            return Response({"detail": "day must look like 2026-12-20."}, status=status.HTTP_400_BAD_REQUEST)
        qs, bad = _scope(request, JournalEntry.objects.filter(author=request.user))
        if bad:
            return bad
        rows = (qs.filter(day__month=today.month, day__day=today.day, day__year__lt=today.year)
                .order_by("-day", "-id")[:50])
        out = []
        for e in rows:
            snippet = " ".join((e.body or "").split())[:160]
            out.append({"id": e.id, "day": e.day.isoformat(), "year": e.day.year,
                        "years_ago": today.year - e.day.year, "title": e.title or "",
                        "snippet": snippet, "starred": bool(e.starred), "mood": e.mood or ""})
        return Response({"day": today.isoformat(), "entries": out, "note": ON_THIS_DAY_NOTE})


ON_THIS_DAY_NOTE = ("Entries you wrote for this date in earlier years — only yours, newest year first. "
                    "Free; nothing is scored or counted.")


# ---------------------------------------------------------------------------------------------------------------------
# JournalZ wave 6: where you wrote from, and who you wrote about (Day One's Map and People, as lists).
# ---------------------------------------------------------------------------------------------------------------------
WHERE_NOTE = ("The places you typed on entries and the people you tagged, with how many entries each is on and the "
              "last day. Counts of what you wrote, never a ranking of people or places. Only your own entries; "
              "coordinates are never shown here, only the place name you typed.")
WHERE_MAX = 100


class JournalWhereView(APIView):
    """GET journalz/where/[?journal=] — every place name and every person tag across the member's entries.

    Places are matched case-insensitively and shown as typed on the newest entry that has them; people are the lower-cased
    handles the entries store. Newest first within a count tie. Capped at `WHERE_MAX` each, with the true total.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs, bad = _scope(request, JournalEntry.objects.filter(author=request.user))
        if bad:
            return bad
        places, people = {}, {}
        for place, ppl, day in qs.values_list("place_name", "people", "day").order_by("-day"):
            name = (place or "").strip()
            if name:
                g = places.setdefault(name.lower(), {"name": name, "count": 0, "last": day})
                g["count"] += 1
            for who in (ppl or []):
                w = str(who).strip().lstrip("@").lower()
                if w:
                    g = people.setdefault(w, {"name": w, "count": 0, "last": day})
                    g["count"] += 1

        def table(d):
            rows = sorted(d.values(), key=lambda r: (-r["count"], -r["last"].toordinal(), r["name"]))
            return [{**r, "last": r["last"].isoformat()} for r in rows[:WHERE_MAX]], len(rows)
        p, pn = table(places)
        q, qn = table(people)
        return Response({"places": p, "places_total": pn, "people": q, "people_total": qn, "note": WHERE_NOTE})
