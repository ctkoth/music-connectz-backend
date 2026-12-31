"""JournalZ wave 7 — a Trash for entries (Day One's "recently deleted"), free at every tier.

Deleting an entry used to be a hard delete: one mis-tap on the one screen that holds a member's own words and they were gone, with nothing to
say so beyond the confirm. SentenceZ's notes already had a Trash; the diary did not. Now DELETE moves an entry to the Trash and says when it
goes for good, and a member can bring it back or delete it for good themselves.

* **It fails closed.** A trashed entry is not in `JournalEntry.objects` (see `VisibleEntryManager`), so the diary, calendar, stats, export,
  streaks, On this day, the coach, tagged-in readers and Lilith's verified actions simply cannot see it. The places that must opt in with
  `JournalEntry.everything` are this module, the account's own data export and the duplicate preview (a delete destroys trashed rows too).
* **Nothing about sharing changes.** A trashed entry is unreadable to people it was shared with (they read through `objects`); the POST it
  was published as stays up, exactly as when an entry is hard deleted, and the answer says so.
* **The window is `TRASH_DAYS` (30), swept when the owner next looks** (no cron), and the Trash holds at most `MAX_TRASHED` (100): the 101st
  moves the OLDEST out for good and the answer says so. Cost, said plainly: an unbounded Trash would be a loop of create-and-trash.
* **Restoring is never refused.** A tier says how many entries a day a member may WRITE, and restoring writes nothing, so a member who put
  something in the Trash is never told they cannot have their own words back. Cost: trash and restore can carry a day past its number.
* Spends and earns nothing (a test fails if the module names a spend primitive).
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import JournalEntry

TRASH_DAYS = 30
MAX_TRASHED = 100
SNIPPET = 160

NOTE = (f"Deleting an entry moves it to the Trash for {TRASH_DAYS} days. Nobody it was shared with can read it meanwhile, a post you "
        "published from it stays up, and restoring is free. After that it is gone for good.")


def purge_at(entry):
    return entry.trashed_at + timedelta(days=TRASH_DAYS)


def sweep(user):
    """Remove this member's entries that have been in the Trash longer than the window. Returns how many went for good.

    Called when the owner reads or changes their Trash, so there is nothing to schedule.
    """
    gone = JournalEntry.everything.filter(author=user, trashed_at__lt=timezone.now() - timedelta(days=TRASH_DAYS))
    n = gone.count()
    if n:
        gone.delete()
    return n


def move_to_trash(entry):
    """Put one entry in the Trash. Returns how many OLDER ones had to leave for good to make room."""
    JournalEntry.everything.filter(pk=entry.pk, trashed_at__isnull=True).update(trashed_at=timezone.now())
    entry.refresh_from_db()
    ids = list(JournalEntry.everything.filter(author=entry.author, trashed_at__isnull=False)
               .order_by("trashed_at", "id").values_list("id", flat=True))
    pushed = 0
    if len(ids) > MAX_TRASHED:
        drop = ids[:len(ids) - MAX_TRASHED]
        JournalEntry.everything.filter(pk__in=drop).delete()
        pushed = len(drop)
    return pushed


def row(e):
    body = " ".join((e.body or "").split())
    return {
        "id": e.id, "day": str(e.day), "title": e.title, "snippet": body[:SNIPPET],
        "journal": e.journal.name if e.journal_id else "",
        "trashed_at": e.trashed_at.isoformat(), "purge_at": purge_at(e).isoformat(),
        "starred": e.starred,
        "open_in": {"tab": "journalz", "target": "journalz"},
    }


def trash_payload(user):
    sweep(user)
    rows = list(JournalEntry.everything.filter(author=user, trashed_at__isnull=False)
                .select_related("journal").order_by("-trashed_at"))
    return {"entries": [row(e) for e in rows], "count": len(rows), "days": TRASH_DAYS, "max": MAX_TRASHED, "note": NOTE}


class JournalTrashView(APIView):
    """GET the Trash; DELETE empties it for good."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(trash_payload(request.user))

    def delete(self, request):
        n, _ = JournalEntry.everything.filter(author=request.user, trashed_at__isnull=False).delete()
        return Response({"emptied": True, "removed": n, **trash_payload(request.user)})


class JournalTrashEntryView(APIView):
    """POST restores an entry; DELETE removes one for good. Own entries only, and only ones that are in the Trash."""

    permission_classes = [IsAuthenticated]

    def _mine(self, request, pk):
        return (JournalEntry.everything.filter(pk=pk, author=request.user, trashed_at__isnull=False)
                .select_related("journal").first())

    def post(self, request, pk):
        e = self._mine(request, pk)
        if not e:
            return Response({"detail": "That entry is not in your Trash."}, status=status.HTTP_404_NOT_FOUND)
        JournalEntry.everything.filter(pk=e.pk).update(trashed_at=None)
        return Response({"restored": True, "id": e.id, "day": str(e.day), "title": e.title,
                         "note": "Back in your diary, exactly as it was. Anyone it was shared with can read it again."})

    def delete(self, request, pk):
        e = self._mine(request, pk)
        if not e:
            return Response({"detail": "That entry is not in your Trash."}, status=status.HTTP_404_NOT_FOUND)
        e.delete()
        return Response({"deleted": True, "id": pk})
