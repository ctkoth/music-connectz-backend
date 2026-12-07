"""How a thing made you FEEL, apart from whether you rated it well.

Karma is the up/down vote and it decides what a comment earns. A mood is the
other half of what people mean by a reaction: ❤️ love, 😂 funny, 😲 shocked,
🤔 curious, 😢 sad, 😡 hate, and forty-four more. "Like" is not on this list on purpose — it is the
karma up-vote, and two likes would be two answers to "how many people liked
this", which this codebase keeps writing notes about.

The substance rule, said where it can be broken: **a mood is a reaction and never
a measurement.** It moves no rating, median, royalty factor, skill level, price or
search rank, and pays nothing — to the reactor or the maker — so there is nothing
to farm and nothing that ever teaches a member to chase one. `test_moods` fails
if another module reads a mood.

The list is the server's, in one place, and is served with every item
(`social/` → `moods`). The client never retypes it, so adding a mood is a line
here and every screen has it.
"""
MOODS = (
    ("love", "❤️", "Love"),
    ("laugh", "😂", "Funny"),
    ("shocked", "😲", "Shocked"),
    ("curious", "🤔", "Curious"),
    ("sad", "😢", "Sad"),
    ("hate", "😡", "Hate"),
    ("fire", "🔥", "Fire"),
    ("inspired", "✨", "Inspired"),
    ("hyped", "🤩", "Hyped"),
    ("excited", "🤗", "Excited"),
    ("obsessed", "😍", "Obsessed"),
    ("happy", "😊", "Happy"),
    ("amused", "😄", "Amused"),
    ("party", "🥳", "Party"),
    ("proud", "🦁", "Proud"),
    ("moved", "🥹", "Moved"),
    ("grateful", "🙏", "Grateful"),
    ("wholesome", "🥰", "Wholesome"),
    ("chills", "🥶", "Chills"),
    ("motivated", "💪", "Motivated"),
    ("hopeful", "🤞", "Hopeful"),
    ("empowered", "👑", "Empowered"),
    ("confident", "😎", "Confident"),
    ("playful", "😜", "Playful"),
    ("silly", "🤪", "Silly"),
    ("peaceful", "😌", "Peaceful"),
    ("cozy", "☕", "Cozy"),
    ("relieved", "😮\u200d💨", "Relieved"),
    ("nostalgic", "🕰️", "Nostalgic"),
    ("focused", "🎯", "Focused"),
    ("amazed", "😮", "Amazed"),
    ("mindblown", "🤯", "Mind blown"),
    ("confused", "😵\u200d💫", "Confused"),
    ("skeptical", "🤨", "Skeptical"),
    ("nervous", "😬", "Nervous"),
    ("anxious", "😰", "Anxious"),
    ("bored", "🥱", "Bored"),
    ("tired", "😴", "Tired"),
    ("lonely", "🥀", "Lonely"),
    ("heartbroken", "💔", "Heartbroken"),
    ("letdown", "😞", "Let down"),
    ("guilty", "😔", "Guilty"),
    ("embarrassed", "😳", "Embarrassed"),
    ("scared", "😱", "Scared"),
    ("jealous", "😒", "Jealous"),
    ("annoyed", "🙄", "Annoyed"),
    ("frustrated", "😤", "Frustrated"),
    ("angry", "😠", "Angry"),
    ("disgusted", "🤢", "Disgusted"),
    ("cringe", "😖", "Cringe"),
)
KEYS = tuple(k for k, _e, _l in MOODS)

# Asserted on import, not trusted. `MoodReaction.mood` is varchar(12): SQLite ignores that and Postgres refuses, so a
# thirteenth character would pass every local test and fail for a member. The first six keys are what older screens
# already stored and must never be renamed or reordered out of the list.
assert len(MOODS) == 50, "the list is fifty moods"
assert len(set(KEYS)) == len(KEYS) and len({e for _k, e, _l in MOODS}) == len(MOODS), "a duplicate key or emoji"
assert all(len(k) <= 12 and k == k.lower() and k.isalpha() for k in KEYS), "a key the column cannot hold"
assert KEYS[:6] == ("love", "laugh", "shocked", "curious", "sad", "hate")


# The quick row a reaction bar shows first, the way successful apps do: a handful of the commonest, the rest behind "more".
# Served, so no screen retypes it. These are the ones a MUSIC platform reaches for.
QUICK = ("love", "fire", "laugh", "chills", "shocked", "sad")
assert all(k in KEYS for k in QUICK)

# Groups for the full picker, so fifty are findable instead of a wall. Covers every key exactly once (asserted).
GROUPS = (
    ("Good", ("love", "fire", "hyped", "excited", "obsessed", "happy", "amused", "party", "proud", "moved", "grateful",
              "wholesome", "chills", "motivated", "hopeful", "empowered", "confident", "playful", "silly")),
    ("Calm", ("peaceful", "cozy", "relieved", "nostalgic", "focused", "amazed", "mindblown", "inspired")),
    ("Unsure", ("laugh", "shocked", "curious", "confused", "skeptical", "nervous", "anxious", "bored", "tired")),
    ("Low", ("sad", "lonely", "heartbroken", "letdown", "guilty", "embarrassed", "scared", "jealous")),
    ("Sharp", ("hate", "annoyed", "frustrated", "angry", "disgusted", "cringe")),
)
assert sorted(k for _g, ks in GROUPS for k in ks) == sorted(KEYS), "every mood is in exactly one group"
_GROUP_OF = {k: g for g, ks in GROUPS for k in ks}


def catalog():
    return [{"key": k, "emoji": e, "label": l, "group": _GROUP_OF[k]} for k, e, l in MOODS]


def clean(value):
    """A mood key, or "" (clear). Anything unknown is refused by the caller, never guessed."""
    v = str(value or "").strip().lower()
    return v if v in KEYS or v == "" else None


def summary(item_id, user):
    """({mood: count}, my mood) for one item — two queries, however many reactions."""
    from django.db.models import Count
    from .models import MoodReaction
    counts = {m: 0 for m in KEYS}
    for row in MoodReaction.objects.filter(item_id=item_id).values("mood").annotate(n=Count("id")):
        if row["mood"] in counts:
            counts[row["mood"]] = row["n"]
    mine = MoodReaction.objects.filter(item_id=item_id, user=user).values_list("mood", flat=True).first() or ""
    return counts, mine
