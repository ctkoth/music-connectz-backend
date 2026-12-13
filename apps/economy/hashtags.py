"""The platforms a post or caption can be hashtagged for, and what the writer is asked for on each.

The numbers are the server's. A screen gets them from `hashtag_platform_list()` (on the writer's GET, on a
coach's progress and on a BodieZ workout's writer) and never types one.

Where they come from, and how far to trust them: guides and news from December 2025 to January 2026 (Instagram's
change and its disputed figures, YouTube's 15 rule, the X and TikTok ranges). They are about a year old as this is
written, they disagree in places, and the platforms' own help pages were not reachable when they were checked. So
a `limit` holds the writer only where a platform is reported to enforce one, and every number here is a claim to
check against that platform's own help page before it is changed.
"""

# `default`: the count a blank box means on that platform. `limit`: the most the writer is asked for, set only
# where a platform is reported to enforce a number (None: the advice is the guidance, and the member's count is
# theirs). `advice`: what the screen says beside the choice, attributed to the guides it comes from.
HASHTAG_PLATFORMS = {
    "x": {"label": "X", "default": 2, "limit": None,
          "advice": "Guides suggest two or fewer. More is widely reported to read as spam."},
    "ig": {"label": "Instagram", "default": 3, "limit": 5,
           "advice": "Reported as 5 a post, though some accounts were tested at 3 and older guides say 30. "
                     "Three is the safe default."},
    "tt": {"label": "TikTok", "default": 3, "limit": None,
           "advice": "Three to five relevant tags is the usual advice."},
    "fb": {"label": "Facebook", "default": 2, "limit": None,
           "advice": "Guides suggest one or two. Some report single tags doing best."},
    "yt": {"label": "YouTube", "default": 3, "limit": 15,
           "advice": "Guides report the first three show above the title, and that going past 15 makes "
                     "YouTube ignore all of them."},
}


def clean_platform(value):
    """The platform a post is for, or None when none was chosen. Junk is "none", never a refusal."""
    key = str(value or "").strip().lower()
    return key if key in HASHTAG_PLATFORMS else None


def platform_count(count, platform):
    """(count, note): the count the writer is asked for. A blank count on a platform is that platform's default,
    and a count past the platform's own limit is held to it, with the reason in the note. With no platform the
    count is the member's own, as given."""
    spec = HASHTAG_PLATFORMS.get(platform)
    if spec is None:
        return count, ""
    n = spec["default"] if count is None else count
    limit = spec["limit"]
    if limit is not None and n > limit:
        return limit, f"{spec['label']} takes up to {limit} here."
    return n, ""


def hashtag_platform_list():
    """The platforms as a screen lists them, in the order they are offered."""
    return [{"key": k, "label": v["label"], "default": v["default"], "limit": v["limit"], "advice": v["advice"]}
            for k, v in HASHTAG_PLATFORMS.items()]
