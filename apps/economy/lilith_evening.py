"""Lilith wave 13: This Evening — Things' second half of Today.

A task in Today may be marked for the evening, and the board draws those under their own heading after the rest of
the day. It is a flag and nothing else: it pays nothing, ticks nothing, sends nothing (a reminder is a separate,
explicit thing) and never moves a task between lists.

  * **Only a task in Today can be for the evening.** Asking for it on any other list is refused with the reason, and a
    task that leaves Today stops being one, so coming back to Today next week is not quietly "this evening".
  * **It is served only while it is true** (`shown`): even if a path forgot to clear it, a task outside Today never
    reads as evening.
  * Free at every tier, and not a count of things a member makes, so it has no rung.
"""
NOT_TODAY = "Only a task in Today can be for this evening."


def shown(t):
    return bool(t.evening and t.bucket == "today" and not t.done_at)


def settle(t):
    """Call after a task's list may have changed. Returns True when the flag was cleared (the caller saves it)."""
    if t.evening and t.bucket != "today":
        t.evening = False
        return True
    return False


def apply(t, d):
    """Read `evening` from a request. Returns an error sentence, or None."""
    if "evening" not in d:
        return None
    want = d["evening"] is True or str(d["evening"]).lower() in ("1", "true", "yes", "on")
    if want and t.bucket != "today":
        return NOT_TODAY
    t.evening = want
    return None
