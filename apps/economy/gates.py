"""Range gates — one spec, one evaluation, every surface.

Eight ranges decide who can see or join a thing: skill experience, skill rating, overall rating, skill price,
attractiveness, age, distance and RankZ. They were written inline in MembersView and
nowhere else, so a CollabZ or VenueZ post could not require any of them.

On a post, a deal, a room, a battle or a lesson the set is what the POSTER asks of whoever joins, and the screens
call it REQUIREMENTZ (Corey's name). Beside the six ranges it carries three CHOICES from a closed list — gender,
PersonalitieZ letters and a skill type — see "Choice requirements" below. A searcher's own standards are the same
spec under another name (`MembersView` reads the ranges from the query string); only a poster's reaches these three.

Gates are EXCLUSIVE by design: when a min or max is set, a member with no value
for that metric is out. A rating gate that lets unrated members through is not
a rating gate — it is a suggestion.

ONE EXCEPTION, and it is Corey's: attractiveness is the range a member can opt out of being rated on (the
"hide my number" switch, `Membership.attractiveness_public`), and choosing that must not cost them a door. So an
attractiveness range does not factor out a member who opted out: it simply does not apply to them (every other range
still does). Somebody nobody has rated yet did not opt out of anything, and is out like any other missing value.
What this cannot do is leak the hidden number: an opted-out member is present at EVERY threshold, so stepping the
range from 1 to 10 shows the same thing whether their number is a 2 or a 9.

RANKZ IS THE OPPOSITE CASE, AND THE REASON IS WORTH KEEPING. It is a MINIMUM only ("Decent or higher", each rung of the
ladder is a choice), read from the rung a member WEARS (`thoroughz.marks_for`: visible badges, one query for a page). A
member who hides the badge, and one who has none yet, have no value, so a rank minimum leaves them out. Attractiveness
passes its opt-outs because that number is what OTHERS think of them and hiding it must not cost a door. A rank is
what the member EARNED and chose to wear: a gated deal that asks for Legendary and let in anybody who hid a lower rung
would not be a gate (the hole the first sketch had), and reading the hidden rung to decide would leak it to anybody
stepping the minimum up. So hiding it has a stated cost, said to the member (`classz.rank_state`): rank minimums skip them.
Showing it is their choice, the same trade the Thorough class has always made.
"""
import re

GATE_KEYS = ("exp", "skill", "rating", "price", "attract", "age", "km", "rank")
# Read from a member's SKILLS: years since each start date, and what the work that used it was rated. With a skill
# type picked beside them (`skills`), only the skills it covers count, so "Producer, 5 years" is 5 years PRODUCING.
# `rating` is the older, different number: how members rated the PERSON overall (`overall_median`). It was labelled
# "skill rating" until these existed; stored gates keep the meaning they always had, under its true name.
SKILL_KEYS = ("exp", "skill")
# A CHOICE from a closed list rather than a range on a number: who a poster wants, not how much of something they have.
CHOICE_KEYS = ("gender", "personality", "skills")
NAME = "RequirementZ"
# One-tap classes (classz.py): a yes/no on a rating that enough members gave. Stored on
# a gates dict as `{"thuro": true}` beside the ranges, and exclusive like them.
CLASS_KEYS = ("thuro", "sexi", "thorough")

LABEL = {
    "exp": "skill experience", "skill": "skill rating", "rating": "overall rating", "price": "skill price", "attract": "attractiveness",
    "age": "age", "km": "distance", "rank": "RankZ",
    "gender": "gender", "personality": "PersonalitieZ", "skills": "skill type",
}


def rank_floor(v):
    """The rating floor a RankZ minimum means, from a rung's key ("decent") or a number (7.5); None when it is
    neither. A number need not be a rung's floor: the member's value is the floor of the rung they wear, so
    `floor >= 7` simply asks for Decent or above, which is what 7 means."""
    from .thoroughz import TIERS
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        word = v.strip().lower()
        for floor, key, _name, _emoji in TIERS:
            if key == word:
                return float(floor)
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return min(n, float(TIERS[0][0])) if n == n and n > 0 else None      # above the top rung means the top rung


def clean_gates(raw):
    """Normalize {key: [min, max]} from a client. Absent or null = no gate.

    `km` is a max only — "within N km" has no floor worth expressing — and `rank` is a minimum only: a RankZ
    "at most" is not a standard anybody sets, and offering it would invite excluding people for training well.
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for key in CLASS_KEYS:
        if raw.get(key) in (True, 1, "1", "true", "on"):
            out[key] = True
    for key in GATE_KEYS:
        v = raw.get(key)
        if v is None:
            continue
        if key == "km":
            try:
                out[key] = [None, max(0.0, float(v[1] if isinstance(v, (list, tuple)) else v))]
            except (TypeError, ValueError):
                pass
            continue
        if key == "rank":
            lo = rank_floor(v[0] if isinstance(v, (list, tuple)) and v else v)
            if lo is not None:
                out[key] = [lo, None]
            continue
        if not isinstance(v, (list, tuple)) or len(v) != 2:
            continue
        pair = []
        for x in v:
            try:
                pair.append(None if x is None or x == "" else float(x))
            except (TypeError, ValueError):
                pair.append(None)
        if pair[0] is not None or pair[1] is not None:
            out[key] = pair
    for key, clean in (("gender", clean_genders), ("personality", clean_mixes), ("skills", clean_selectors)):
        picked = clean(raw.get(key))
        if picked:
            out[key] = picked
    return out


# ---------------------------------------------------------------------------------- Choice requirements
#
# The ranges above ask for a number somebody earned or measured. These three ask for a CHOICE somebody declared, and
# each is met by ANY of the options the poster picked (OR within a requirement, AND across requirements, like every
# other gate):
#
#   gender       "man", "woman", "nonbinary".
#   personality  PersonalitieZ letters, built as MIXES. A mix is {axis: letter}, AND across its axes, so "E and J" is one
#                mix and "E and J, or I and P" is two. One letter is "all Extraverts"; four are a whole type. Both
#                letters of one axis are no constraint on it and are dropped, and an empty mix is no requirement.
#   skills       a skill type, as wide as a persona ("any skill of a Producer"), a skill group ("Rapping"), or one skill.
#
# THE SAME RULE AS EVERY RANGE, AND IT IS THE SAFE ONE: no value is out. A member who has not said, and a member who
# hides the field from members (VisibilitieZ), cannot meet the requirement. A hidden field is never read to let somebody
# in, or the requirement could be stepped through its values to read what was hidden: set "woman", then "man", and see
# who is refused. Said to the member before they hide anything (`requirementz.stand`). A field shown only to a named
# audience (friends, PartnerZ) counts as hidden here: the poster is not known at the door, and guessing would leak it.
#
# Declared, never inferred: nothing is read from takes, posts, ratings or messages, only what a member put on their
# profile. PersonalitieZ stays a declaration and never touches a measurement (personalityz.py).

GENDERS = (("man", "Man"), ("woman", "Woman"), ("nonbinary", "Non-binary"))
_GENDER_WORDS = {"man": "man", "male": "man", "m": "man", "woman": "woman", "female": "woman", "f": "woman",
                 "nonbinary": "nonbinary", "nb": "nonbinary", "enby": "nonbinary"}
MAX_MIXES = 8
MAX_SELECTORS = 12
MAX_GROUP_KEYS = 80


def gender_key(value):
    """A stored gender as one of GENDERS' keys, or None. Members have written it three ways over the years ("Male",
    "man", "Non-Binary"), so it is read as letters only. Anything else (a word of their own, "prefer not to say") is
    no value: it can meet no gender requirement, and the screen says so before they set one."""
    return _GENDER_WORDS.get(re.sub(r"[^a-z]", "", str(value or "").lower()))


def clean_genders(raw):
    """The genders a poster will take, as keys in GENDERS' order, or [] for no requirement."""
    items = raw if isinstance(raw, (list, tuple, set)) else str(raw or "").split(",")
    picked = {gender_key(x) for x in items} - {None}
    return [k for k, _label in GENDERS if k in picked]


def _mix_from(raw):
    """One mix as {axis: letter} in axis order. A dict ({"ie": "E"}), a string ("EJ", "e, j") or a list of letters;
    both sides of an axis, or a letter that is on no axis, constrain nothing."""
    from .personalityz import AXES, _LETTERS
    seen = {a["key"]: set() for a in AXES}
    if isinstance(raw, dict):
        for key, v in raw.items():
            axis = str(key).strip().lower()
            if axis in seen:
                text = "".join(str(x) for x in v) if isinstance(v, (list, tuple, set)) else str(v or "")
                seen[axis] |= {c for c in text.upper() if c in _LETTERS[axis]}
    else:
        text = "".join(str(x) for x in raw) if isinstance(raw, (list, tuple, set)) else str(raw or "")
        for c in text.upper():
            for axis, pair in _LETTERS.items():
                if c in pair:
                    seen[axis].add(c)
    return {axis: next(iter(letters)) for axis, letters in seen.items() if len(letters) == 1}


def clean_mixes(raw):
    """The PersonalitieZ mixes a poster will take, [{axis: letter}], or [] for no requirement. Identical mixes fold, and
    a mix with nothing in it is dropped rather than read as "anybody": a blank second mix must never widen "E and J"
    into everyone."""
    if isinstance(raw, dict):
        raw = [raw]
    elif isinstance(raw, str):
        raw = re.split(r"[,;\n]", raw)
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for m in raw[:MAX_MIXES * 2]:
        mix = _mix_from(m)
        if mix and mix not in out:
            out.append(mix)
    return out[:MAX_MIXES]


def mix_text(mix):
    """A mix as a member reads it, in axis order: "E and J", "all E", or the whole type ("INFP")."""
    letters = list(mix.values())
    return "".join(letters) if len(letters) == 4 else " and ".join(letters)


def _persona_tokens(*names):
    return {t for t in (re.sub(r"[^a-z]", "", str(n or "").lower()) for n in names) if t}


def _clean_selector(raw):
    """One skill-type choice: a persona (any skill of it), a skill group (any skill in `keys`), or one skill. The
    label is the poster's own text for the persona or skill, kept so a refusal can name it. The tree itself lives in
    the client (PersonaZ's catalogue), so a group arrives with the skills it covers and the server judges those."""
    if not isinstance(raw, dict):
        return None
    label = " ".join(str(raw.get("label") or "").split())[:60]
    if raw.get("persona"):
        key = str(raw["persona"]).strip()[:60]
        return {"persona": key, **({"label": label} if label else {})} if key else None
    if raw.get("group"):
        name = " ".join(str(raw["group"]).split())[:60]
        keys = []
        for k in (raw.get("keys") or [])[:MAX_GROUP_KEYS] if isinstance(raw.get("keys"), (list, tuple)) else []:
            k = str(k or "").strip()[:60]
            if k and k not in keys:
                keys.append(k)
        return {"group": name, "keys": keys} if name and keys else None
    if raw.get("skill"):
        key = str(raw["skill"]).strip()[:60]
        return {"skill": key, **({"label": label} if label else {})} if key else None
    return None


def selector_id(sel):
    return ("persona", sel["persona"]) if "persona" in sel else ("group", sel["group"]) if "group" in sel else ("skill", sel["skill"])


def clean_selectors(raw):
    """The skill types a poster will take, or [] for no requirement. A choice that names nothing is dropped, repeats
    fold, and there is a ceiling (`MAX_SELECTORS`) that bounds the row, not a plan number."""
    if not isinstance(raw, (list, tuple)):
        return []
    out, seen = [], set()
    for x in raw[:MAX_SELECTORS * 2]:
        sel = _clean_selector(x)
        if sel and selector_id(sel) not in seen:
            seen.add(selector_id(sel))
            out.append(sel)
    return out[:MAX_SELECTORS]


def holdings(profile):
    """What a member holds for a skill-type requirement, as comparable tokens: {"personas": {...}, "skills": {...}}.

    A skill is stored under its key ("acoustic_guitar") or its label ("Acoustic Guitar 🎸"), and a persona under its
    key or its name, so both sides are reduced the way `personaz.role_pairs` reduces them before they are compared."""
    from .personaz import _skill_token, personas_of
    personas, skills = set(), set()
    for persona in personas_of(profile):
        personas |= _persona_tokens(persona.get("key"), persona.get("name"))
        for s in persona.get("skills") or []:
            token = _skill_token(s.get("name") if isinstance(s, dict) else s)
            if token:
                skills.add(token)
    return {"personas": personas, "skills": skills}


def _selector_met(sel, held):
    from .personaz import _skill_token
    if "persona" in sel:
        return bool(_persona_tokens(sel["persona"], sel.get("label")) & held["personas"])
    if "group" in sel:
        return any(_skill_token(k) in held["skills"] for k in sel["keys"])
    return bool({t for t in (_skill_token(sel["skill"]), _skill_token(sel.get("label"))) if t} & held["skills"])


def _choice_met(key, wanted, mine):
    """Does a member's value for `key` meet what the poster picked? `mine` None is no value, which is out."""
    if mine is None:
        return False
    if key == "gender":
        return mine in wanted
    if key == "personality":
        from .personalityz import matches
        return bool(mine) and any(matches(mine, mix) for mix in wanted)
    return any(_selector_met(sel, mine) for sel in wanted)


def _members_can_see(p, field):
    """May any signed-in member read this field of `p`? A level narrower than members (private, or a named audience)
    says no: see the note above on why a hidden field is never read to let somebody in."""
    from .visibility import MEMBER, PUBLIC, level_for
    return any(t in (MEMBER, PUBLIC) for t in level_for(p, field))


class MemberMetrics:
    """The numbers a gate is checked against, computed on first ask.

    Lazy on purpose: `rating` and `attract` are a query each, and member search
    walks up to 500 profiles. Computing all five for everybody would put a
    thousand queries behind a search that set no gates at all.

    None means "no value", which an active gate excludes.
    """

    def __init__(self, profile, origin=(None, None)):
        self.profile = profile
        self.origin = origin
        self._cache = {}
        self.has_skill_ratings = None      # a page of members sets this from one query; None means "ask"

    def get(self, key, default=None):
        if key not in self._cache:
            self._cache[key] = self._compute(key)
        value = self._cache[key]
        return default if value is None else value

    __getitem__ = get

    def scoped(self, key, wanted=None):
        """The member's best years ("exp") or best rating ("skill") across the skills `wanted` covers, or all of
        them. None when there is none, or when the member hides their personas: never read to let somebody in."""
        from .personaz import _skill_token, personas_of
        from .social import _skill_years
        p = self.profile
        if not _members_can_see(p, "personas"):
            return None
        rated = {}
        if key == "skill":
            if self.has_skill_ratings is False:
                return None
            if "_rated" not in self._cache:
                from .ratez import skills_of
                self._cache["_rated"] = {_skill_token(r["skill"]): r["rating"] for r in skills_of(p.user)}
            rated = self._cache["_rated"]
        best = None
        for persona in personas_of(p):
            who = _persona_tokens(persona.get("key"), persona.get("name"))
            for s in persona.get("skills") or []:
                token = _skill_token(s.get("name") if isinstance(s, dict) else s)
                if not token or (wanted and not any(_selector_met(w, {"personas": who, "skills": {token}}) for w in wanted)):
                    continue
                v = rated.get(token) if key == "skill" else _skill_years(s)
                if v is not None and (best is None or v > best):
                    best = v
        return best

    def _compute(self, key):
        from .models import (attractiveness_shown_medians, haversine_km,
                             overall_median, profile_age)
        from .social import profile_skill_rate
        p = self.profile
        if key in CLASS_KEYS:
            from .classz import classes_for
            return key in classes_for([p]).get(p.user_id, ())
        if key == "rating":
            return overall_median(p.user)
        if key == "price":
            return profile_skill_rate(p)
        if key == "attract":
            # One member's number, with the member's own switch honoured.
            return attractiveness_shown_medians([p.user_id]).get(p.user_id)
        if key == "attract_opted_out":
            # They switched their attractiveness number off. A fact about their choice, never about the number.
            from .models import Membership
            return Membership.objects.filter(user_id=p.user_id, attractiveness_public=False).exists()
        if key == "age":
            return profile_age(p)
        if key in SKILL_KEYS:
            return self.scoped(key)
        if key == "km":
            if self.origin[0] is None or not p.share_location or p.lat is None:
                return None
            return haversine_km(self.origin[0], self.origin[1], p.lat, p.lng)
        if key == "rank":
            # The floor of the rung they WEAR (a hidden badge is not worn, so it is no value: see the module note).
            from .thoroughz import marks_for
            mark = marks_for([p.user_id]).get(p.user_id)
            return float(mark["rating"]) if mark else None
        # The three choices: what they DECLARED, and only while members may read it (see "Choice requirements").
        if key == "gender":
            return gender_key(p.gender) if _members_can_see(p, "gender") else None
        if key == "personality":
            return (p.personality or None) if _members_can_see(p, "personality") else None
        if key == "skills":
            return holdings(p) if _members_can_see(p, "personas") else None
        return None


def member_metrics(profile, origin=(None, None)):
    return MemberMetrics(profile, origin)


def failing_gate(metrics, gates):
    """The first gate this member fails, or None. Named rather than boolean so
    a refusal can say which range excluded them instead of just "no"."""
    for key, pair in (gates or {}).items():
        if key in CLASS_KEYS:
            if pair and not metrics.get(key):
                return key                  # exclusive: not in the class, no entry
            continue
        if key in CHOICE_KEYS:
            if pair and not _choice_met(key, pair, metrics.get(key)):
                return key                  # exclusive: nothing declared, or hidden, or not what was asked
            continue
        if key not in GATE_KEYS:
            continue
        lo, hi = (pair + [None, None])[:2] if isinstance(pair, list) else (None, None)
        if lo is None and hi is None:
            continue
        if key in SKILL_KEYS and gates.get("skills") and hasattr(metrics, "scoped"):
            value = metrics.scoped(key, gates["skills"])
        else:
            value = metrics.get(key)
        if value is None:
            # Exclusive: no value, no entry. Except a member who opted out of being rated on attractiveness: the range
            # does not apply to them (see the module note), and their other gates are still checked.
            if key == "attract" and metrics.get("attract_opted_out"):
                continue
            return key
        if lo is not None and value < lo:
            return key
        if hi is not None and value > hi:
            return key
    return None


def describe(key, gates):
    if key in CLASS_KEYS:
        from .classz import CLASSES
        return f"{CLASSES[key]['label']} only ({CLASSES[key]['rule']})"
    if key in CHOICE_KEYS:
        return _describe_choice(key, gates.get(key) or [])
    lo, hi = (gates.get(key) or [None, None])[:2]
    label = LABEL.get(key, key)
    if key == "km":
        return f"within {hi:g} km ({hi / 1.609344:.0f} mi)"
    if key == "rank":
        # Named by the rung the minimum lands on ("Decent 🥈 or higher"), never by its number.
        from .thoroughz import TIERS
        rung = next(((n, e) for f, _k, n, e in reversed(TIERS) if f >= lo), None)
        return f"RankZ {rung[0]} {rung[1]} or higher" if rung else f"RankZ {lo:g} or higher"
    def say(v):
        # A price is stored in cents and was read out in them.
        return f"${v / 100:.2f}".replace(".00", "") if key == "price" else f"{v:g}"

    unit = " years" if key == "exp" else ""
    if lo is not None and hi is not None:
        return f"{label} {say(lo)}–{say(hi)}{unit}"
    return f"{label} {'at least' if lo is not None else 'at most'} {say(lo if lo is not None else hi)}{unit}"


def _describe_choice(key, wanted):
    if key == "gender":
        names = dict(GENDERS)
        return "gender: " + " or ".join(names.get(k, k).lower() for k in wanted)
    if key == "personality":
        return "PersonalitieZ: " + ", or ".join(mix_text(m) for m in wanted)
    parts = []
    for sel in wanted:
        if "persona" in sel:
            parts.append(f"{sel.get('label') or sel['persona']} (any skill)")
        elif "group" in sel:
            parts.append(f"{sel['group']} (any skill in it)")
        else:
            parts.append(sel.get("label") or sel["skill"])
    return "skill type: " + " or ".join(parts)


def refusal(key, gates):
    """What a joiner is told when they are outside a poster's RequirementZ. It names the requirement, because a member
    who reads only "no" has nothing to act on, and it is free: a refusal at the door costs nothing."""
    return {"detail": f"You're outside this one's {NAME} — {describe(key, gates)}.",
            "gate": key, "gates": gates}


def reach_block(sender, recipient):
    """Why `sender` may not message or call `recipient`, or None.

    Open unless the recipient set gates. Someone the recipient FOLLOWS always
    gets through: a filter is for strangers, not for people they chose.
    Distance is measured from the recipient's shared location.
    """
    from .models import Follow, profile_for
    rp = profile_for(recipient)
    gates = rp.contact_gates or {}
    if not gates or Follow.objects.filter(follower=recipient, following=sender).exists():
        return None
    origin = (rp.lat, rp.lng) if (rp.share_location and rp.lat is not None) else (None, None)
    failed = failing_gate(member_metrics(profile_for(sender), origin), gates)
    if not failed:
        return None
    return {"detail": f"@{recipient.username} only takes messages and calls from members with "
                      f"{describe(failed, gates)}, and you're outside it.",
            "gate": failed, "gates": gates, "reach": True}
