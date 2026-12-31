"""Who may see each profile field — private, member, or public.

Three states, set per field by the member. `name_public` was the boolean
version of this for one field; generalising it meant folding that in rather
than keeping both, because two mechanisms answering "may this person see this"
is the two-writers failure this codebase already has a section about.

WHAT THE LEVELS MEAN
  private  only you
  member   anybody signed in
  public   anybody at all, including the logged-out profile page

DEFAULTS ARE TODAY'S BEHAVIOUR, EXACTLY
Every default below is what that field already does, read off the two card
builders (`publicz.public_profile_dict` and `social`'s member card). That is
deliberate and it is the whole migration plan: nobody's exposure changes on
the day this ships. A member who never opens the control sees no difference,
and everybody can tighten from where they already are.

Defaulting anything tighter would have been the tempting choice and the wrong
one — links and bio are on the logged-out page today, and quietly pulling them
would break a member's shopfront without asking, on a deploy they never heard
about. Loosening by default would be worse.

ONLY DEVIATIONS ARE STORED
`Profile.visibility` holds just the fields a member has actually changed, so
the column stays small and an unset field follows the default forever — which
means a default can be corrected later without rewriting every row.
"""

PRIVATE = "private"
MEMBER = "member"
PUBLIC = "public"
LEVELS = (PRIVATE, MEMBER, PUBLIC)

# How far each level reaches. Comparing rank rather than strings means a check
# is "is the field's reach at least what this viewer is", and a fourth level
# could be inserted without hunting down every comparison.
_RANK = {PRIVATE: 0, MEMBER: 1, PUBLIC: 2}

DEFAULTS = {
    # On the logged-out card today.
    "display_name": PUBLIC,
    "bio": PUBLIC,
    "personas": PUBLIC,
    "links": PUBLIC,
    "badge_title": PUBLIC,

    # On the member card today, and not on the logged-out one.
    "avatar": MEMBER,
    "gender": MEMBER,
    "sign": MEMBER,
    "regions": MEMBER,
    "nationalities": MEMBER,
    "sober": MEMBER,
    "personality": MEMBER,
    "religion": MEMBER,
    "politics": PRIVATE,   # among the most sensitive things a member can state: nothing shows it until they choose
    "languages": MEMBER,
    "attracted_to": MEMBER,
    "age": MEMBER,
    # SubstanceZ is open to members by default (Corey's call): the field exists
    # to be found by people who live the same way, and a default of private
    # meant the SubstanceZ app and the avoid-filter had nobody in them until
    # each member went and found a control. It is still ADULT-ONLY in both
    # directions whatever this says (`substancez.visible_substances`), and a
    # member can narrow it to private or an audience at any time.
    #
    # Moving a default is NOT a free change, because `Profile.visibility` stores
    # only deviations — an unset field follows the default, retroactively.
    # Migration 0188 therefore pinned every member who had ALREADY declared
    # substances under the old private default to private, and 0189 opened
    # the pins that were provably still untouched (see its docstring for how a
    # pin is told apart from a member's own choice of Private — it matters,
    # because the stored value is identical).
    "substances": MEMBER,

    # Whether you appear on artists' SuperfanZ lists (superfanz.py). Members by
    # default — the list exists to be seen by the artist and their room — and
    # private takes you off every list, though you still see your own standing.
    "superfan": MEMBER,

    # The best score each AI coach has given the member (skillzhub.best_scores), shown on their profile.
    # Members by default — a score is what the profile is for, and the same number is already public on any
    # post the member chose to share the read of — and private takes it off every card but their own.
    "coach_best": MEMBER,

    # How recently the member was last here, as a coarse bucket (activity.py). Members by default; private takes it off
    # every card but their own. Never a timestamp.
    "last_active": MEMBER,

    # The one-line status the member wrote ("In the studio until late"). Members by default; private takes it off every
    # card but their own.
    "status": MEMBER,

    # What a member's gear and clothes are WORTH (InVenTorieZ). Members only by
    # default, never the logged-out page: a price list beside "kept at home" is a
    # shopping list for a burglar, and the inventory itself is already public.
    "inventory_value": MEMBER,

    # The platform owner's usage charts (owner_charts.py): app opens, downloads and purchases as totals. Offered to the owner only.
    "platform_charts": PRIVATE,

    # Served to nobody but the member today. `birthday` is the date itself —
    # `age` above is the band, and they are separate fields on purpose, because
    # "people may know roughly how old I am" and "people may know the day I was
    # born" are different answers and the second one is a security question.
    "birthday": PRIVATE,
    "location": PRIVATE,
    "first_name": PRIVATE,
    "last_name": PRIVATE,
}


def as_list(level):
    """A field's audiences, whatever shape the row holds.

    Stored values were single strings before a field could carry several, and
    there is no migration for it: a string reads as a one-item list, which is
    exactly what it meant. Rewriting every row to say the same thing in a new
    shape would be a migration whose only effect is risk.
    """
    if isinstance(level, str):
        return [level]
    if isinstance(level, (list, tuple)):
        return [x for x in level if isinstance(x, str)]
    return []


def _normalise(field, level):
    """One field's requested audiences as they would be stored, or None when
    the request is junk (an unknown field, or no valid level in it)."""
    if field not in DEFAULTS:
        return None
    wanted = [str(x or "").strip().lower() for x in as_list(level)]
    keep = [x for x in wanted if x in LEVELS or _is_audience(x)]
    if not keep:
        return None
    # `public` and `member` swallow everything narrower, so a field set to
    # "public and my friends" is just public. Storing both would be a row
    # that reads as a restriction it does not apply.
    if PUBLIC in keep:
        keep = [PUBLIC]
    elif MEMBER in keep:
        keep = [MEMBER]
    elif PRIVATE in keep and len(keep) > 1:
        # Private beside an audience is a contradiction — "only me, and
        # also my friends". The audience is the specific thing they chose,
        # so private is the half that goes.
        keep = [x for x in keep if x != PRIVATE]
    # Order-insensitive and duplicate-free, so two clients sending the same
    # choice in a different order do not look like different rows.
    return sorted(set(keep))


def clean_visibility(raw):
    """Normalise what a client sent into storable overrides.

    Junk is DROPPED, never refused: a profile write must not 400 over one bad
    key, which is the rule `clean_code` already follows for a personality
    letter. An unknown field or an unknown level is silently not an override,
    so the default applies — which is the safe direction, because the default
    is the member's current exposure.

    A value equal to the default is dropped too, so the row records choices
    rather than restating the defaults back at us. NOTE what that means for a
    WRITE: "choose the default" must REMOVE an override that is already stored,
    not be ignored — `merge_visibility` is the writer that does that.
    """
    if not isinstance(raw, dict):
        return {}
    out = {}
    for field, level in raw.items():
        keep = _normalise(str(field), level)
        if keep is None or keep == [DEFAULTS[str(field)]]:
            continue
        out[str(field)] = keep
    return out


def merge_visibility(stored, raw):
    """`stored` overrides with the client's requested changes applied.

    Merged, not replaced (a whole-map write would reset every control a
    client one version behind does not know about) — and choosing a field's
    DEFAULT deletes its stored override. Dropping a default-equal value and
    merging left the old override standing, so a member who had ever moved a
    field off its default could never put it back: with SubstanceZ now open to
    members by default and every earlier declarer pinned to private, the
    "Members" button would have been a silent no-op for exactly those members.
    Junk (unknown field, no valid level) changes nothing.
    """
    out = dict(stored) if isinstance(stored, dict) else {}
    if not isinstance(raw, dict):
        return out
    for field, level in raw.items():
        field = str(field)
        keep = _normalise(field, level)
        if keep is None:
            continue
        if keep == [DEFAULTS[field]]:
            out.pop(field, None)
        else:
            out[field] = keep
    return out


def _is_audience(token):
    from .audience import RELATIONS, is_group
    return token in RELATIONS or is_group(token)


def level_for(p, field):
    """This member's audiences for one field, as a LIST.

    Always a list, even for one audience: a caller that had to handle both a
    string and a list would get it right in the place it was written and wrong
    in the next place somebody copies it to.
    """
    stored = p.visibility if isinstance(getattr(p, "visibility", None), dict) else {}
    got = [x for x in as_list(stored.get(field)) if x in LEVELS or _is_audience(x)]
    return got or [DEFAULTS.get(field, PRIVATE)]


def can_see(p, field, viewer, audience=None):
    """May `viewer` see `field` on profile `p`?

    A field carries as many audiences as its owner wants, and ANY of them
    letting the viewer in is enough — "my PartnerZ and my friends" is the
    obvious real request, and forcing one choice makes people pick the looser
    option, which is the opposite of what a privacy control is for.

    `audience` is a prebuilt `Audience` when a caller is rendering many members
    at once; without one, a relationship audience resolves on the spot. That
    fallback is correct but costs queries, so anything rendering a list passes
    one in — see `audience.Audience`'s note on the fifty-card search.
    """
    if viewer is not None and getattr(viewer, "is_authenticated", False):
        if viewer.pk == p.user_id:
            return True
    for token in level_for(p, field):
        if token == PUBLIC:
            return True
        if token == PRIVATE:
            continue
        if token == MEMBER:
            if viewer is not None and getattr(viewer, "is_authenticated", False):
                return True
            continue
        # A relationship audience. Anonymous viewers are in none of them.
        if viewer is None or not getattr(viewer, "is_authenticated", False):
            continue
        from .audience import for_one
        res = audience or for_one(viewer, p.user_id)
        if res.allows(p.user_id, token):
            return True
    return False


def settings_for(p, owner=False):
    """Every field with its current level — for the screen that sets them.

    All of them, always, including the ones left at their default: a member can
    only check what they are exposing by seeing the whole list, which is the
    same reason the ZodiacZ panel publishes all twenty-four bonuses.

    `owner` adds the platform owner's own field. The caller says so, because it already holds the user and this must not query.
    """
    return [{"field": f, "level": level_for(p, f), "default": [DEFAULTS[f]]}
            for f in sorted(DEFAULTS) if owner or f != "platform_charts"]


# Card keys that are DERIVED from a field rather than being it. `sign_cn` is
# the animal read off the same birthday as `sign`; `personality_axes` is the
# per-axis form of `personality`. Hiding the source and serving the derivative
# would be the setting doing nothing — the exact failure mode of a control that
# looks like it worked.
_DERIVED = {
    "sign_cn": "sign",
    "personality_axes": "personality",
    "real_name": "first_name",
    "song_credits": "coach_best",
    "skill_ratings": "personas",
}


def _blank_like(value):
    """The empty form of whatever was there.

    Blanked rather than removed, so a client that expects the key keeps
    working — and blanked to the same TYPE, because a screen that does
    `card.regions.map(...)` breaks on None.

    A hidden bool becomes None rather than False: `sober: False` is a claim
    ("they said no"), and answering a question nobody is entitled to ask with
    a lie is worse than not answering it.
    """
    if isinstance(value, str):
        return ""
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {}
    return None


def redact(card, p, viewer, audience=None):
    """Blank every field on this card that `viewer` may not see.

    One pass over the finished dict rather than a check at each key, so a field
    added to a card builder is covered the moment it is named in DEFAULTS, and
    a builder cannot quietly forget one. That is the same reason `public_name`
    is a single reader.
    """
    for key in list(card):
        field = _DERIVED.get(key, key)
        if field in DEFAULTS and not can_see(p, field, viewer, audience):
            card[key] = _blank_like(card[key])
    # A PersonalitieZ badge IS the personality field in a medal's clothes: worn on a card whose
    # personality is hidden it would say what the field was set not to. `badges` is not a field
    # of its own, so it is filtered here, in the one pass every card goes through.
    if isinstance(card.get("badges"), list):
        from .badgez_personalities import drop_hidden
        card["badges"] = drop_hidden(card["badges"], p, viewer, audience)
    return card
