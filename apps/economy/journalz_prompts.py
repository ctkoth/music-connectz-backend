"""JournalZ wave 3 — something to write when the page is blank: prompts, and templates.

Day One's prompts and templates, built so neither one can turn a diary into a task list.

PROMPTS ARE A LIST SOMEBODY WROTE, NOT A MODEL'S GUESS
------------------------------------------------------
`PROMPTS` is closed and in code: every one is a question a person can read and argue with, grouped by what it
is for. **Nothing generates one and nothing is inferred about the member to choose one** — a prompt picked from
what somebody wrote (their mood, a tag, a word) would be a diary being read to sell it something, and a diary's
whole promise is that it is private. "Today's prompt" is derived from the date alone, so it is the same for
everybody and needs no storage.

A prompt is text the member copies into their own entry. It is not stored on the entry, not counted and not
scored: there is no "prompts answered" figure, no streak of them, and no badge. Answering one is the same
act as writing anything else, and an entry that began as a prompt is a journal entry like any other
(`journalz_insight` counts it the same way and cannot tell).

TEMPLATES ARE A SKELETON
------------------------
A **starter** is code (built in, free, never counted). A member's own template is a row (`JournalTemplate`),
counted against `journal_templates` (Free 3 / Premium 6 / StatZ 12). It holds a name, a title, a body and tags
and nothing else — no people, no place, no attachments, no visibility — so an entry started from one is private
like every entry and a template can never widen what is shared.

- **A tier says how many, never whether.** Every starter and every prompt is open at every tier; the plan
  limits only how many of your OWN templates you keep. Over the count every template stays, stays editable and
  can be deleted; only a NEW one is refused, and the refusal says what the tiers above keep.
- **The body answers to the tier's character limit** like an entry's (`over_char_limit`), because a template
  becomes an entry's body, so a template that could not be used would be a trap.
- **Saving over a name is always allowed** (it updates), the same as Parcel Primate's templates.
- **Free, and the screens say it**: nothing here spends or earns anything.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import TIER_LIMITS, higher_tiers_keep, over_char_limit
from .journalz import clean_tags, journal_limits_for
from .models import JournalTemplate, membership_for

NAME_MAX = 40
TITLE_MAX = 160

CATEGORIES = (
    ("reflect", "Look back"),
    ("gratitude", "Gratitude"),
    ("ahead", "Look ahead"),
    ("music", "Your music"),
    ("body", "Body and mind"),
    ("people", "People"),
)
_CATEGORY_KEYS = {k for k, _ in CATEGORIES}

# (key, category, text). Keys are stable: a client may remember one. Add to the end of a category, never reword a
# prompt into a different question under the same key.
PROMPTS = (
    ("reflect-1", "reflect", "What happened today that you want to remember in a year?"),
    ("reflect-2", "reflect", "What took more energy than you expected, and what gave you some back?"),
    ("reflect-3", "reflect", "What did you change your mind about recently?"),
    ("reflect-4", "reflect", "Describe an ordinary moment from today as if you were seeing it for the first time."),
    ("reflect-5", "reflect", "What are you still carrying from this week that you could put down?"),
    ("reflect-6", "reflect", "What did you do today that the person you were a year ago would not have done?"),
    ("gratitude-1", "gratitude", "Name three small things that went right today."),
    ("gratitude-2", "gratitude", "Who made your day easier, and did they know it?"),
    ("gratitude-3", "gratitude", "What is something you have now that you once wished for?"),
    ("gratitude-4", "gratitude", "What is a part of your routine you would miss if it were gone?"),
    ("gratitude-5", "gratitude", "What was the best thing you heard today?"),
    ("ahead-1", "ahead", "What is one thing you want to be true by the end of the month?"),
    ("ahead-2", "ahead", "What is the smallest first step on something you keep putting off?"),
    ("ahead-3", "ahead", "What would you do this week if you knew it would work?"),
    ("ahead-4", "ahead", "What do you want more of next month, and what do you want less of?"),
    ("ahead-5", "ahead", "Write a note to yourself to open in six months."),
    ("music-1", "music", "What did you practise today, and what was the hardest minute of it?"),
    ("music-2", "music", "Which song or sound has been stuck with you this week, and why do you think it stuck?"),
    ("music-3", "music", "Describe the last time something you made surprised you."),
    ("music-4", "music", "What would you like to be able to play, sing or make in a year that you can't yet?"),
    ("music-5", "music", "Write down a line, a riff or an image you don't want to lose."),
    ("music-6", "music", "What did you learn from the last thing you performed or shared?"),
    ("music-7", "music", "Whose work have you been learning from lately, and what exactly are you taking?"),
    ("body-1", "body", "How is your body asking you to treat it today?"),
    ("body-2", "body", "What helped you sleep, or kept you up?"),
    ("body-3", "body", "Name what you are feeling right now, then say where you feel it."),
    ("body-4", "body", "What is one thing you could do in ten minutes that would make tomorrow easier?"),
    ("body-5", "body", "When did you last feel completely at ease, and what was around you?"),
    ("people-1", "people", "Who do you owe a message to?"),
    ("people-2", "people", "What is a conversation from this week you keep replaying?"),
    ("people-3", "people", "Who are you better around, and what do you do differently with them?"),
    ("people-4", "people", "Write down something kind somebody said to you that you didn't take in at the time."),
)
assert len({k for k, _, _ in PROMPTS}) == len(PROMPTS), "prompt keys must be unique"
assert all(c in _CATEGORY_KEYS for _, c, _ in PROMPTS), "every prompt needs a declared category"

PROMPTS_NOTE = (
    "These are written by people, chosen by the date and never by what you have written. Nothing counts how many you "
    "answer, and an entry that starts from one is an ordinary entry."
)

# (key, name, title, body, tags). The body is a skeleton with the headings the member fills in under.
STARTERS = (
    ("checkin", "Daily check-in", "Check-in",
     "How I'm feeling:\n\nWhat happened today:\n\nOne thing I'm glad about:\n\nTomorrow:\n", ["checkin"]),
    ("gratitude", "Three good things", "Three good things",
     "1.\n2.\n3.\n\nWhy the first one mattered:\n", ["gratitude"]),
    ("weekly", "Weekly review", "Week in review",
     "What went well:\n\nWhat didn't:\n\nWhat I learned:\n\nNext week I want to:\n", ["review"]),
    ("practice", "Practice log", "Practice",
     "What I worked on:\n\nHow long:\n\nWhat was hard:\n\nWhat I'll try next time:\n", ["practice"]),
    ("gig", "Gig debrief", "Gig debrief",
     "Where and who with:\n\nWhat worked:\n\nWhat I'd change:\n\nPeople I want to thank or follow up with:\n", ["gig"]),
    ("lyrics", "Songwriting scratchpad", "Song idea",
     "Hook or line:\n\nImagery:\n\nWhat it's about:\n\nWhere I want to take it:\n", ["songwriting"]),
    ("dream", "Dream log", "Dream",
     "What I remember:\n\nHow it felt:\n\nAnything from the day that might have fed it:\n", ["dream"]),
)
assert len({s[0] for s in STARTERS}) == len(STARTERS)

TEMPLATES_NOTE = (
    "A template holds a title, a body and tags to start an entry from. It carries no people, place, attachments or "
    "visibility, so an entry started from one is private like any other. The starters are free and don't count against your plan."
)


def prompt_of_day(day=None):
    """The same prompt for everybody on a date. Derived from the date alone, never from anything a member wrote."""
    day = day or timezone.localdate()
    key, cat, text = PROMPTS[day.toordinal() % len(PROMPTS)]
    return {"key": key, "category": cat, "text": text}


def _row(p):
    return {"key": p[0], "category": p[1], "text": p[2]}


def template_cap(user, tier=None):
    tier = tier or membership_for(user).tier
    return TIER_LIMITS.get(tier, TIER_LIMITS["free"]).get("journal_templates")


def template_dict(t):
    return {"id": t.id, "name": t.name, "title": t.title, "body": t.body, "tags": list(t.tags or [])}


def templates_payload(user):
    tier = membership_for(user).tier
    rows = list(JournalTemplate.objects.filter(owner=user))
    cap = template_cap(user, tier)
    return {
        "starters": [{"key": k, "name": n, "title": t, "body": b, "tags": tg} for k, n, t, b, tg in STARTERS],
        "mine": [template_dict(t) for t in rows],
        "limit": cap, "used": len(rows),
        "next_tiers": higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("journal_templates"), tier, "keeps",
                                        " templates"),
        "note": TEMPLATES_NOTE,
    }


class JournalPromptsView(APIView):
    """GET /api/economy/journalz/prompts/[?category=] — today's prompt, the categories and the list.

    A junk `category` is a 400 rather than "everything". Reads nothing the member wrote.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        cat = (request.query_params.get("category") or "").strip().lower()
        if cat and cat not in _CATEGORY_KEYS:
            return Response({"detail": "category must be one of: " + ", ".join(sorted(_CATEGORY_KEYS)) + "."},
                            status=status.HTTP_400_BAD_REQUEST)
        rows = [_row(p) for p in PROMPTS if not cat or p[1] == cat]
        return Response({
            "today": prompt_of_day(),
            "categories": [{"key": k, "label": label, "count": sum(1 for p in PROMPTS if p[1] == k)} for k, label in CATEGORIES],
            "prompts": rows,
            "note": PROMPTS_NOTE,
        })


def _clean_name(raw):
    return " ".join(str(raw or "").split())[:NAME_MAX]


class JournalTemplatesView(APIView):
    """GET the starters and the member's own templates; POST saves one ({name, title?, body?, tags?}).

    Saving under a name the member already has updates it, at any count. A NEW name past the plan's count is
    refused with what the tiers above keep; nothing the member already holds is ever removed.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(templates_payload(request.user))

    def post(self, request):
        user, d = request.user, request.data
        tier = membership_for(user).tier
        name = _clean_name(d.get("name"))
        if not name:
            return Response({"detail": "A template needs a name."}, status=status.HTTP_400_BAD_REQUEST)
        starter_names = {s[1].lower() for s in STARTERS}
        if name.lower() in starter_names:
            return Response({"detail": f"“{name}” is one of the starters — pick another name for yours."},
                            status=status.HTTP_400_BAD_REQUEST)
        title = str(d.get("title") or "").strip()[:TITLE_MAX]
        body = str(d.get("body") or "")
        cap = over_char_limit(body, tier)
        if cap is not None:
            return Response({"detail": f"That's longer than your plan's {cap:,}-character limit for an entry, and an entry "
                                       "started from this template couldn't hold it.",
                             "char_limit": cap, "length": len(body), "required_tier": "premium"},
                            status=status.HTTP_400_BAD_REQUEST)
        if not (title or body.strip()):
            return Response({"detail": "Put a title or some body in the template — an empty one starts nothing."},
                            status=status.HTTP_400_BAD_REQUEST)
        tags, _dropped = clean_tags(d.get("tags"), journal_limits_for(tier)["tags"])
        existing = JournalTemplate.objects.filter(owner=user, name__iexact=name).first()
        if existing is None:
            limit = template_cap(user, tier)
            have = JournalTemplate.objects.filter(owner=user).count()
            if limit is not None and have >= limit:
                more = higher_tiers_keep(lambda t: TIER_LIMITS.get(t, {}).get("journal_templates"), tier, "keeps",
                                         " templates")
                return Response({
                    "detail": f"Your plan keeps {limit} templates of your own" + (f". {more}." if more else ".")
                              + " Every template you have stays and you can save over one by name; this only stops a new one.",
                    "limit": limit, "used": have, "required_tier": "premium",
                }, status=status.HTTP_400_BAD_REQUEST)
            try:
                with transaction.atomic():
                    t = JournalTemplate.objects.create(owner=user, name=name, title=title, body=body, tags=tags)
            except IntegrityError:
                return Response({"detail": f"You already have a template called “{name}”."}, status=status.HTTP_400_BAD_REQUEST)
            return Response({**templates_payload(user), "template": template_dict(t), "created": True},
                            status=status.HTTP_201_CREATED)
        existing.title, existing.body, existing.tags = title, body, tags
        existing.save(update_fields=["title", "body", "tags", "updated_at"])
        return Response({**templates_payload(user), "template": template_dict(existing), "created": False})


class JournalTemplateDetailView(APIView):
    """DELETE one of the member's own templates. Entries made from it are untouched (nothing links them)."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        t = JournalTemplate.objects.filter(pk=pk, owner=request.user).first()
        if not t:
            return Response({"detail": "That template isn't one of yours."}, status=status.HTTP_404_NOT_FOUND)
        name = t.name
        t.delete()
        return Response({**templates_payload(request.user), "deleted": True, "note": f"“{name}” is gone. Entries you made from it are untouched."})
