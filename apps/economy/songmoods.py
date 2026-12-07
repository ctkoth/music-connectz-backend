"""The mood a SONG is in — declared by whoever made it, filterable, and nothing else.

Not the same thing as `moods.py`. That is how a LISTENER felt (a reaction, one per member per item). This is what
the artist says the piece IS: happy, sad, cozy, fire. Up to `LIMIT` of the same fifty moods, so the two vocabularies
cannot drift, but the two are kept apart on purpose: the artist's word is a declaration, a listener's reaction is a
reaction, and a screen that blended them would be showing a number nobody made.

The substance rule, where it can be broken: **a song's mood is a tag, not a measurement.** Nothing is inferred from the
audio or from what listeners felt (a model that "detected" a happy song would be `directz_ai_rating` in a party hat),
it moves no rating, ranking, royalty or price, it pays nothing, and the feed's order is unchanged by it. The filter
narrows what is SHOWN; it never changes what anything is called or earns. `test_songmoods` pins all of that.

Stored as "|cozy|fire|" in one short text column, not a JSON list: the suite runs on SQLite and production is Postgres,
and a JSON containment lookup is Postgres-only. A `|key|` substring match works the same on both, and the pipes stop
"sad" matching inside another key.
"""
from . import moods

LIMIT = 3
_VALID = set(moods.KEYS)
_BY_KEY = {k: (e, l) for k, e, l in moods.MOODS}
# 3 keys of at most 12 characters, with a pipe each side of every one: 3 * 12 + 4 = 40. Widened for room, and asserted.
COLUMN = 48
assert LIMIT * max(len(k) for k in moods.KEYS) + LIMIT + 1 <= COLUMN, "the column cannot hold three of the longest key"


def clean_list(value):
    """Valid mood keys from whatever arrived, in order, no repeats, at most LIMIT. Junk is dropped, never refused: a
    post must not fail over a tag, and a wrong tag silently kept would be worse than none."""
    if isinstance(value, str):
        value = [value]
    out = []
    for v in (value if isinstance(value, (list, tuple)) else []):
        k = str(v or "").strip().lower()
        if k in _VALID and k not in out:
            out.append(k)
        if len(out) == LIMIT:
            break
    return out


def pack(keys):
    return ("|" + "|".join(keys) + "|") if keys else ""


def unpack(text):
    return [k for k in (text or "").split("|") if k in _VALID]


def describe(text):
    """The declared moods as the screen draws them: key, emoji, label. Empty list when none."""
    return [{"key": k, "emoji": _BY_KEY[k][0], "label": _BY_KEY[k][1]} for k in unpack(text)]


def wanted(value):
    """The one mood a feed filter asks for, or "" (no filter). An unknown key filters nothing rather than everything."""
    k = str(value or "").strip().lower()
    return k if k in _VALID else ""


def needle(key):
    return f"|{key}|"


from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class MoodCatalogView(APIView):
    """The fifty moods, the quick row and how many a song may declare. One list, so no screen retypes it."""
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"list": moods.catalog(), "quick": list(moods.QUICK), "song_max": LIMIT})
