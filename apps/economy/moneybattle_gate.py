"""Where real-money battles may run: nowhere, until a lawyer names the states.

Nothing here switches real money on. Real-money battles are not built; this is the gate they would have to pass,
written first so that when they are built they are OFF EVERYWHERE by default.

* ``ALLOWED_STATES`` is EMPTY on purpose. A state goes in only on written advice from a gaming / promotions
  attorney for this exact format (paid entry, winner decided by member ratings). Research notes are not advice:
  see docs/moneybattle_states_research.md, which is a list of questions for that attorney, not a green light.
* Default-deny both ways: a state not on the list is refused, and a member whose state we do not KNOW is refused.
  ``member_state`` returns None today because the profile only holds free text ("location"), which a member can
  type anything into. The one source worth trusting is the address on the government ID that Stripe Identity
  already checked; wiring that in is the step after the attorney answers, and until then everybody is "unknown".
"""

ALLOWED_STATES = frozenset()  # two-letter codes; edit ONLY on a lawyer's written list

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA "
    "RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)


def member_state(user):
    """The member's US state code from a source we trust, or None. There is no such source yet (see module docstring)."""
    return None


def check(user, allowed=None):
    """{allowed: bool, state: str|None, reason: str}. Never raises; anything doubtful is a refusal."""
    allowed = ALLOWED_STATES if allowed is None else allowed
    if not allowed:
        return {"allowed": False, "state": None,
                "reason": "Real-money battles are not available anywhere yet. They need legal clearance state by state."}
    state = member_state(user)
    if state not in US_STATES:
        return {"allowed": False, "state": None,
                "reason": "We can't confirm your state, so real-money battles stay off for you."}
    if state not in allowed:
        return {"allowed": False, "state": state,
                "reason": f"Real-money battles are not available in {state}."}
    return {"allowed": True, "state": state, "reason": ""}
