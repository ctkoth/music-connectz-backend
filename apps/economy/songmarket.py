"""SongZ's marketing plan: how to put THIS song in front of people, read off what the coach heard.

It comes from the same listen as the score, so it costs nothing more and every tier gets all of it. It is a plan and
never a forecast: the prompt forbids numbers and promises, and nothing here is scored. It only suggests. Posting,
releasing and battling keep their own doors, prices and checks, and nothing is sent anywhere by this module.

Private to whoever sent the song: a share card never carries it (`models._share_payload`).
"""
import re

MAX_POSTS = 3
CAPTION_MAX = 220
NOTE = ("A plan made from what the coach heard in this song. It is ideas, not a forecast: nobody can promise plays. "
        "Included with your score, and nothing is posted until you post it.")

ASK = """THE MARKETING PLAN: how this artist could put THIS song in front of listeners themselves, with a phone and no \
budget. Build it only from what you heard. "pitch" is one sentence that would make a stranger press play. "listeners" is \
who it is for, by taste and by when they would play it, never by race, looks or income. "clip" is the 10-20 seconds to \
post. Give three "posts", each a different idea filmed or written around a real moment in the song, with a caption the \
artist could use as it is. "first" is the one thing to do before promoting it, or null if it is ready. Never predict \
streams, followers or virality, never name a real artist, playlist, label or company, never suggest buying plays, bots or \
followers, and never invent a fact about the artist. Where a name belongs in a caption, leave it out."""


def json_field():
    return ('\n  "marketing": {"pitch": "<one sentence>", "listeners": "<one or two sentences>", '
            '"clip": {"start": "<m:ss>", "why": "<one sentence>"}, '
            '"posts": [{"idea": "<what to film or write, one or two sentences>", '
            '"caption": "<ready to use, under 200 characters>"}, ...], '
            '"first": "<one sentence, or null>"},')


def _text(v, n):
    if not isinstance(v, str):
        return ""
    v = " ".join(v.split())
    if len(v) <= n:
        return "" if v.lower() in ("null", "none", "n/a") else v
    return v[:n].rsplit(" ", 1)[0] + "…"        # a cut never lands inside a word


def clean(raw):
    """What is served and stored: whitelisted and bounded. {} when there is no plan worth showing."""
    if not isinstance(raw, dict):
        return {}
    posts = []
    for p in raw.get("posts") if isinstance(raw.get("posts"), list) else []:
        if isinstance(p, dict) and (idea := _text(p.get("idea"), 300)):
            posts.append({"idea": idea, "caption": _text(p.get("caption"), CAPTION_MAX)})
    clip = raw.get("clip") if isinstance(raw.get("clip"), dict) else {}
    start = clip.get("start") if isinstance(clip.get("start"), str) else ""
    out = {"pitch": _text(raw.get("pitch"), 240), "listeners": _text(raw.get("listeners"), 300),
           "clip": ({"start": start.strip(), "why": _text(clip.get("why"), 240)}
                    if re.fullmatch(r"\d{1,2}:[0-5]\d", start.strip()) else None),
           "posts": posts[:MAX_POSTS], "first": _text(raw.get("first"), 300)}
    if not (out["pitch"] or out["posts"]):
        return {}
    return {**out, "note": NOTE}
