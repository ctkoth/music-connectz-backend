"""Longer than a loop: 16 bars, 32 bars and a complete song for Instrumental ConnectZ.

One answer from the composer holds about eight bars before it gets slow and loses the thread, so a long piece is
WRITTEN in sections and ARRANGED here. The verse is written first; every other section is written with the verse in
front of it (so the key, sounds and groove carry over), all at once, inside one deadline. A complete song
PROGRESSES: verse 2 develops verse 1 and the final hook is its own, bigger section. A section the form plays twice is
the same notes again, as it is on a record, and the screen says so.

The price is per section WRITTEN, because that is what costs: `SECTION_PROMPTZ` each, and the run's ⚡ once per
section. It is above DAILY_PROMPT_MAX_CENTS, so a free daily prompt never covers one. All or nothing: a piece with a
section missing is not a song, so it is refused and nothing is charged.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

SECTION_BARS = 8
# 🏷️ per section written. A section is ~6k tokens out of the composer (very roughly 1.5-2.5¢); 3 keeps a long piece
# at about its cost. A recommendation, Corey's to move: this is the one number.
SECTION_PROMPTZ = int(os.environ.get("INSTRUMENTAL_SECTION_PROMPTZ", "3"))
SONG_BUDGET_SECONDS = 110
SEED_CAP_SECONDS = 60
RETRY_NEEDS_SECONDS = 20

# key: (label, the sections in playing order). The verse is always written: it is the seed.
FORMS = {
    "16": ("16 bars", ["verse", "hook"]),
    "32": ("32 bars", ["verse", "hook", "bridge", "hook"]),
    "song": ("Complete song", ["intro", "verse", "verse", "hook", "verse2", "verse2", "hook", "bridge", "final", "final", "outro"]),
}
NAMES = {"intro": "Intro", "verse": "Verse", "hook": "Hook", "verse2": "Verse 2", "bridge": "Bridge", "final": "Final hook",
         "outro": "Outro"}
SEED = "verse"
ROLE = {
    "verse": "This is the VERSE. Set up a clear chord progression that moves (not one chord held), a steady groove, and room in "
             "the middle for a voice.",
    "hook": "This is the HOOK. Lift it above the verse: fuller drums, a wider arrangement and the most memorable melody of the song.",
    "verse2": "This is the SECOND VERSE. Keep the verse's chord progression and develop it: a new drum variation, a busier bass "
              "or an added counter-melody, so the song has moved on since the first verse.",
    "final": "This is the FINAL HOOK, the peak of the song. Fuller than anything before it: every part playing, bigger drums and "
             "fills, and the melody lifted higher.",
    "bridge": "This is the BRIDGE. Contrast the verse and hook: move to different chords in the same key, thin the drums out, "
              "then build back up over the last two bars.",
    "intro": "This is the INTRO. Start sparse with a hint of the main idea and add parts as it goes, leading into the verse. "
             "A part may stay silent (an empty notes list).",
    "outro": "This is the OUTRO. Wind the song down: drop parts out one by one and end on the home chord in the last bar.",
}


def written(form):
    """The distinct sections the composer has to write, the seed first."""
    return [SEED] + [k for k in dict.fromkeys(FORMS[form][1]) if k != SEED]


def bars_of(form):
    return len(FORMS[form][1]) * SECTION_BARS


def cost_of(form):
    return SECTION_PROMPTZ * len(written(form))


def sections_of(form):
    """[{name, start, bars}] in playing order, a section played twice in a row as one row."""
    out = []
    for i, k in enumerate(FORMS[form][1]):
        if out and out[-1]["name"] == NAMES[k]:
            out[-1]["bars"] += SECTION_BARS
        else:
            out.append({"name": NAMES[k], "start": i * SECTION_BARS, "bars": SECTION_BARS})
    return out


def section_prompt(base, key, seed_tracks=None):
    """`base` is the ordinary 8-bar prompt; this says which part of the song it is, and what the verse was."""
    text = base + "\nIt is one section of a longer piece. " + ROLE[key]
    if seed_tracks:
        verse = json.dumps([{"instrument": t["instrument"], "notes": t["notes"]} for t in seed_tracks], separators=(",", ":"))
        text += ("\nThe verse of the same song is below, as data in the same note format. Keep its feel, drum sounds and "
                 "harmony so the two belong together, but write new notes for this section; do not copy it back.\n"
                 f"<<<VERSE\n{verse}\nVERSE>>>")
    return text


def write_sections(form, ask, deadline):
    """{section key: tracks}, or None when any section could not be written.

    `ask(key, seed_tracks, timeout)` is one composer call returning cleaned tracks ([] when unusable). It may raise
    requests.RequestException. The threads make HTTP calls only; nothing in them touches the database."""
    def one(key, seed_tracks, cap):
        tracks = ask(key, seed_tracks, deadline.remaining(cap=cap))
        if not tracks and deadline.remaining(cap=cap) > RETRY_NEEDS_SECONDS:
            tracks = ask(key, seed_tracks, deadline.remaining(cap=cap))
        return tracks

    seed = one(SEED, None, SEED_CAP_SECONDS)
    if not seed:
        return None
    deadline.check("the first section took the whole wait")
    rest = written(form)[1:]
    with ThreadPoolExecutor(max_workers=len(rest)) as pool:
        got = list(pool.map(lambda k: one(k, seed, 90), rest))
    return {SEED: seed, **dict(zip(rest, got))} if all(got) else None


def arrange(form, parts, instruments):
    """One track per instrument for the whole piece. The mix is the verse's (or the first section that has the part),
    so a sound does not jump level between sections."""
    out = []
    for inst in instruments:
        mix, notes = None, []
        by_key = {k: next((t for t in ts if t["instrument"] == inst), None) for k, ts in parts.items()}
        for i, k in enumerate(FORMS[form][1]):
            t = by_key.get(k)
            if t:
                at = i * SECTION_BARS * 4
                notes += [[p, round(s + at, 3), ln, v] for p, s, ln, v in t["notes"]]
        first = by_key.get(SEED) or next((t for t in by_key.values() if t), None)
        if notes:
            mix = {k: v for k, v in first.items() if k != "notes"}
            out.append({**mix, "notes": notes})
    return out
