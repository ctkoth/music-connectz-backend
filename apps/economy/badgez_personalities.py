"""BadgeZ: PersonalitieZ — one badge per declared four-letter type (sixteen).

Corey's art, one figure per type. The rule this file answers to is PersonalitieZ's own
(`personalityz.py`): **a declaration is allowed here precisely because it is not a score.**
Read the badge against the substance rule's test — "could a member get a good one without
getting good?" — and it never has to answer, because there is no good one. Sixteen sides of
four axes; none is better. So four lines hold it, and none may be crossed for convenience:

- **It is held while the member's own four letters read this type, and for nothing else.**
  Nothing is inferred (not from posts, takes or messages), so there is no way to "earn" a type
  by behaving; a member only says it. A badge for an inferred type would be
  `directz_ai_rating` wearing a costume.
- **It needs all four letters.** A member who has answered two axes has given a complete answer
  to two questions (`personalityz`), which is not a type. "IN--" holds nothing.
- **It pays nothing and moves nothing.** `effects` is `{"achievement": True}` and
  `test_badgez_personalities` fails if it ever carries more. No rating, median, skill level,
  royalty, price, Energy or SpinaZ reads it. A badge that paid for saying a letter would be
  worth faking, and a member could hold sixteen accounts' worth of it by retyping.
- **It is exactly as private as the field.** A badge is a worn chip on a card, and a chip that
  says "Architect INTJ" beside a personality the member set to Private is the setting doing
  nothing. So every reader that serves a badge to somebody else asks the PERSONALITY field's
  visibility first (`shown_to`): the member card (through `visibility.redact`), the logged-out
  profile, somebody else's BadgeZ page and the holders list. The badge's own show/hide switch
  still works on top of that.

Four more decisions, each with what it traded away:

- **No title.** `title` is "" on purpose. A title is the one thing a member can wear NEXT TO
  THEIR NAME, and `badge_title` is public by default — so the title would publish the type
  even with the field private. Traded away: you cannot wear "Architect" as a name tag.
- **Not temporary, but it does come down.** A window badge is `temporary` so the hourly cron
  revisits its holders; this one only changes when the member changes their answer, and putting
  every member who has declared a type into that cron would re-run every badge check for all of
  them every hour. It carries `declared: True` instead: `recheck_badges` takes it back when the
  check fails (quietly — the member did it, it did not lapse), and `sync` does the same the
  moment the profile is saved.
- **One at a time.** They share a `ladder`, so moving from one type to another is not announced
  as the first lapsing.
- **The names are on Corey's art** (Architect, Logician, Commander…), so the badges carry them.
  `personalityz.py` deliberately ships no type nicknames and says why (somebody else's
  trademark), and it still ships none: this is the one place they appear, in one table, so
  changing them is one edit.
"""

from .personalityz import AXES, UNSET, clean_code

# code -> (name, emoji, what the art shows). The emoji are placeholders that ride in the
# badge until the art is shown; the art is Corey's. Order is the order the screens list them.
TYPES = {
    "INTJ": ("Architect", "♟️", "a fist raised, thinking it through"),
    "INTP": ("Logician", "🧪", "a flask held up to the light"),
    "ENTJ": ("Commander", "🎯", "a pointer, running the room"),
    "ENTP": ("Debater", "🗣️", "a lectern and a microphone"),
    "INFJ": ("Advocate", "🪄", "a quiet wand raised"),
    "INFP": ("Mediator", "🌼", "a flower, with butterflies"),
    "ENFJ": ("Protagonist", "🛡️", "a sword planted, standing guard"),
    "ENFP": ("Campaigner", "🎒", "a wave hello, pack on"),
    "ISTJ": ("Logistician", "📋", "a clipboard and a pencil"),
    "ISFJ": ("Defender", "🩺", "a nurse's cap, arms folded"),
    "ESTJ": ("Executive", "📐", "a ruler, measuring"),
    "ESFJ": ("Consul", "🎂", "a birthday cake, in a hurry"),
    "ISTP": ("Virtuoso", "🔧", "a drill, a hammer and a wrench"),
    "ISFP": ("Adventurer", "🎨", "a palette and a brush"),
    "ESTP": ("Entrepreneur", "💼", "a sport bag and a pointing finger"),
    "ESFP": ("Entertainer", "💃", "maracas, mid-dance"),
}

# The middle two letters pick the art's colour. Said as a colour and nothing else: the four
# groups have names somebody else owns and `personalityz` ships none.
_COLOR = {"NT": "purple", "NF": "green", "SJ": "cyan", "SP": "gold"}

LADDER = "personalitiez"
PREFIX = "personality_"


def key_of(code):
    return PREFIX + code.lower()


KEYS = frozenset(key_of(c) for c in TYPES)
_CODE_OF = {key_of(c): c for c in TYPES}


def _group(code):
    """NT, NF, SJ or SP: the middle two letters when intuitive, the last two when sensing —
    the same split the art's four colours follow."""
    return code[1] + code[2] if code[1] == "N" else "S" + code[3]


def _check_table():
    """Asserted on import, not trusted: sixteen types are exactly every full combination of the
    four axes, once each. A seventeenth, or a missing one, is a badge nobody can ever hold or a
    code nobody can ever wear."""
    combos = [""]
    for axis in AXES:
        combos = [c + side["code"] for c in combos for side in (axis["left"], axis["right"])]
    assert set(combos) == set(TYPES) and len(TYPES) == 16, "the table is not the sixteen types"
    assert all(_group(c) in _COLOR for c in TYPES), "a type with no colour"


_check_table()


def held_code(user):
    """The member's declared type, or "" when they have not said all four letters.

    One query, cached per user object for the length of a recheck (`recheck_badges` resets it),
    and a plain read: asking must never CREATE a profile row the way `profile_for` does.
    """
    got = getattr(user, "_personality_code", None)
    if got is None:
        from .models import Profile
        code = (Profile.objects.filter(user=user).values_list("personality", flat=True).first() or "")
        got = code if code in TYPES else ""
        try:
            user._personality_code = got
        except Exception:                      # pragma: no cover
            pass
    return got


def is_type(user, code):
    return held_code(user) == code


def sync(user, code=None):
    """Make the member's personality badge say what their declaration says. Idempotent.

    Called when a profile is saved (see the signal in models.py) so no call site that writes
    `Profile.personality` can forget it, and by `recheck_badges` through each badge's check.
    Takes back any other type's badge QUIETLY — the member changed their answer, nothing lapsed.
    """
    from .models import Badge, grant_badge, revoke_badge
    if code is None:
        user._personality_code = None
        code = held_code(user)
    want = key_of(code) if code in TYPES else ""
    for key in Badge.objects.filter(user=user, key__in=KEYS).exclude(key=want).values_list("key", flat=True):
        revoke_badge(user, key, quiet=True)
    if want:
        grant_badge(user, want)
    return want


def offer(code):
    """The badge a finished test is about to give, as a logged-out visitor may see it: what it is and what
    it does, never anybody's holding of it. None for a code that is not all four letters. The test result
    carries this so a visitor sees what the account would KEEP before they are asked for one."""
    spec = BADGES_LOOKUP().get(key_of(code)) if code in TYPES else None
    if not spec:
        return None
    return {"key": key_of(code), "name": spec["name"], "emoji": spec["emoji"], "icon": spec["icon"],
            "color": spec["color"], "desc": spec["desc"], "effect_note": spec["effect_note"]}


def BADGES_LOOKUP():
    from .models import BADGES
    return BADGES


def shown_to(p, viewer, audience=None):
    """May this viewer see a personality badge on profile `p`? The field's own setting decides,
    because the badge IS the field in a medal's clothes."""
    from .visibility import can_see
    return can_see(p, "personality", viewer, audience)


def drop_hidden(chips, p, viewer, audience=None, key=lambda c: c.get("key")):
    """`chips` without the personality ones this viewer may not see. The one filter every reader
    uses, so a fifth reader has something to reach for instead of forgetting the rule."""
    if not any(key(c) in KEYS for c in chips):
        return list(chips)                       # nothing to ask: no query, no audience lookup
    if shown_to(p, viewer, audience):
        return list(chips)
    return [c for c in chips if key(c) not in KEYS]


def specs():
    """The sixteen entries for `models.BADGES`. Checks import lazily: this module is read while
    models.py is still being built."""
    out = {}
    for code, (name, emoji, art) in TYPES.items():
        key = key_of(code)
        out[key] = {
            "name": f"{name} {code}", "emoji": emoji, "title": "", "gifted": False,
            "declared": True, "ladder": LADDER, "icon": f"badge_{key}.png", "app": "profilez",
            "personality": code, "color": _COLOR[_group(code)], "art": art,
            "desc": f"You say you are {code} — {name}.",
            "how": (f"Say all four sides in ProfileZ → PersonalitieZ — by the toggles or the questionnaire — "
                    f"and it reads {code}. It follows what you say: change an answer and the badge moves, "
                    f"leave one blank ({UNSET}) and you hold none. Nothing is guessed from what you do here."),
            "effects": {"achievement": True},
            "effect_note": ("Pays nothing and moves no rating, skill level or price — neither side of an axis is "
                            "better, so there is nothing to earn. It is shown only to people who may see your "
                            "personality (VisibilitieZ), and it cannot be worn as a title."),
            "check": (lambda c: (lambda u: is_type(u, c)))(code),
        }
    return out
