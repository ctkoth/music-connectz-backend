"""PoliticZ — a declared political stance, one filter, and PRIVATE until the member chooses otherwise.

Built on ReligionZ's shape, and the substance rule's licence is the same: this is a DECLARATION, never a measurement, and there is no
good answer to rank. No stance on this list is above another, the order is a picker's convenience, and picking one never moves a
rating, a median, a skill level, a price or a leaderboard position. Nothing is inferred from posts, likes, follows or a name.
`""` is "hasn't said" — a third state, never a default and never folded into any stance's count.

Two things differ from ReligionZ, and both are about how sensitive this field is:

- **Private by default** (`visibility.DEFAULTS["politics"]`). A political opinion is among the most sensitive things a member can
  state, and a default that publishes it would be a disclosure by accident. Choosing to show it is the member's own act, and the
  screen says who can see it before anything is declared.
- **The member search cannot be used to read it.** `MembersView` only matches a stance for a member whose setting lets THIS viewer
  see it (`can_see`), so a hidden stance is never a filter oracle: filtering cannot reveal what a card would not.

The list is closed and served from here, never typed into a screen twice. What is stored and matched on is always the leaf key.
"""
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

# Three families, a picker convenience and not a ranking. "Position" is the familiar left-to-right line, for the many people who
# describe themselves that way; "Tradition" is the named outlooks; "Other" is the honest rest.
POLITICS_GROUPS = (
    ("position", "Where I sit", (
        ("far_left", "Far left"),
        ("left", "Left"),
        ("center_left", "Center-left"),
        ("center", "Center / moderate"),
        ("center_right", "Center-right"),
        ("right", "Right"),
        ("far_right", "Far right"),
    )),
    ("tradition", "My outlook", (
        ("progressive", "Progressive"),
        ("liberal", "Liberal"),
        ("classical_liberal", "Classical liberal"),
        ("libertarian", "Libertarian"),
        ("conservative", "Conservative"),
        ("traditionalist", "Traditionalist"),
        ("christian_democrat", "Christian democrat"),
        ("social_democrat", "Social democrat"),
        ("democratic_socialist", "Democratic socialist"),
        ("socialist", "Socialist"),
        ("communist", "Communist"),
        ("anarchist", "Anarchist"),
        ("green", "Green / environmentalist"),
        ("nationalist", "Nationalist"),
        ("populist", "Populist"),
        ("monarchist", "Monarchist"),
    )),
    ("other", "Something else", (
        ("independent", "Independent"),
        ("apolitical", "Apolitical — not interested"),
        ("undecided", "Undecided / still working it out"),
        ("other", "Something not on this list"),
    )),
)
POLITICS = tuple((k, label) for _, _, leaves in POLITICS_GROUPS for k, label in leaves)
_KEYS = {k for k, _ in POLITICS}
assert len(_KEYS) == len(POLITICS), "a duplicated leaf key would make two rows the same filter"
assert len({g for g, _, _ in POLITICS_GROUPS}) == len(POLITICS_GROUPS), "a duplicated group key"
assert all(len(k) <= 24 for k in _KEYS), "Profile.politics is varchar(24)"


def clean_politics(value):
    """A valid LEAF key, or "" for nothing said. An unrecognised value clears rather than refuses: a profile write must not 400 over
    one bad value, and a wrong value silently kept is worse than a blank one."""
    key = str(value or "").strip().lower()
    return key if key in _KEYS else ""


NOTE = ("A declaration, never a score — no stance on this list is ranked above another, and picking one never moves a rating, a skill "
        "level or a leaderboard position. It is private until you choose who may see it, and a member search cannot reveal it for "
        "anybody who has not shown it. Leave it blank and it stays \"hasn't said\", not a default.")


class PoliticsView(APIView):
    """GET /api/economy/politicz/ — the closed list, grouped. Open logged-out, like religionz and personalityz."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            "groups": [{"key": g, "label": label, "options": [{"key": k, "label": l} for k, l in leaves]}
                       for g, label, leaves in POLITICS_GROUPS],
            "note": NOTE,
        })
