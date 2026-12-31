"""SongZ, part by part: every voice and instrument on one song, each scored by its own coach's rubric.

A song is several people doing different jobs, and one number hides all of them. So the same listen that scores the
song also names the parts it can hear, and scores each on the dimensions that part's own coach uses: a rapper on RapZ's
five, a singer on SingZ's, the beat on ProduceZ's. Two singers are two parts, because "the vocals" is nobody.

* **The overall of a part is `strength_weighted_exact` on that coach's own dimensions**, the formula every coach uses.
  The model is asked for the dimensions and never for the overall.
* **Everybody gets every part's score and its best quality. Premium opens the detail**: every dimension, the reason and
  tip for each, the exercises and the What if. That is a tier saying how MUCH. The part's own coach is one tap away at
  every tier and scores all of it, so nobody is told they can't have it.
* **The locked half never leaves the server.** `view` is the only thing that serves a line-up, and `public` the only
  thing that goes on a share card. `TakeScore.lineup` is its own column because `read` and `upgrades` are both served whole.
* **An artist's name is never sent to the model.** The member types who is on the song; the prompt gets "A1, rapper,
  Verse 2" and the name is put back here. The model never names or guesses anybody either: an unnamed part is labelled
  by its job ("Rapper 2"), from our words, not the model's.
"""
import json

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .instruments import INSTRUMENTS, profile_for_app
from .scorecard import build as build_card, tier_of
from .scorehelp import DESCRIBE

# Every coach but the one that hears the whole song, and the one that has to see a dancer.
PART_APPS = [k for k, p in INSTRUMENTS.items() if not p.get("whole_song") and not p.get("visual")]
MAX_PARTS = 12          # a live band with singers is past eight
MAX_ARTISTS = 12
# Played by a person but with no coach of its own here: scored on the dimensions any instrument shares, under its own name.
OTHER = "other"
OTHERS = ("Cello", "Viola", "Double bass", "Harp", "Banjo", "Mandolin", "Ukulele", "Organ", "Accordion", "Harmonica", "Trombone",
          "Tuba", "French horn", "Horn section", "String section", "Oboe", "Bassoon", "Congas", "Bongos", "Tabla", "Djembe",
          "Steel pan", "Xylophone", "Vibraphone", "Marimba", "Sitar", "Turntables")
_OTHER_BY = {o.lower(): o for o in OTHERS}
NAME_MAX = 40
# Fewer than this many dimensions heard and the part was too buried to judge: it is left out rather than scored on one.
MIN_DIMS = 3
PAID = ("premium", "statz", "debug")
NOTE = ("One listen scores every voice and instrument it can hear apart, each on its own coach's scale. A part it can't "
        "hear clearly is left out, never guessed at.")
LOCKED_NOTE = ("Premium opens the detailed report: every coach score for every part, why it got it, the drill for it "
               "and the What if. Once it's open you keep it, even if the plan ends. The preview is yours to download now, "
               "and on any tier you can send a part to its own coach.")


def other_named(text):
    """The instrument in our list that this is, or "". Skill keys ("french_horn") read the same as words."""
    return _OTHER_BY.get(str(text or "").replace("_", " ").strip().lower(), "")


def _icons():
    from .skillzhub import COACHES
    return {k: (emoji, icon) for k, emoji, icon in COACHES}


def clean_artists(raw):
    """[{id, name, app_key, where}] from what the member typed. Junk is dropped, never a refused song."""
    from .vocalcoach import PART_CHOICES
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except ValueError:
            return []
    out = []
    for a in raw if isinstance(raw, list) else []:
        played = other_named(a.get("instrument")) if isinstance(a, dict) and a.get("app_key") == OTHER else ""
        if not isinstance(a, dict) or (a.get("app_key") not in PART_APPS and not played):
            continue
        name = " ".join(str(a.get("name") or "").split())[:NAME_MAX]
        if not name:
            continue
        where = a.get("where") if isinstance(a.get("where"), list) else [a.get("where")]
        out.append({"id": f"A{len(out) + 1}", "name": name, "app_key": a["app_key"], **({"instrument": played} if played else {}),
                    "where": [w for w in PART_CHOICES if w in where]})
        if len(out) == MAX_ARTISTS:
            break
    return out


def prompt_block(artists=()):
    """The ask added to a whole-song listen. Goes before the JSON contract and names its own field."""
    rubric = "\n".join(
        f'- "{k}" ({INSTRUMENTS[k]["performer"]}): {", ".join(INSTRUMENTS[k]["scores"])}' for k in PART_APPS)
    rubric += (f'\n- "{OTHER}" (any other instrument, with "instrument" set to one of: {", ".join(OTHERS)}): '
               f'{", ".join(profile_for_app(OTHER)["scores"])}')
    known = ""
    if artists:
        rows = "\n".join(f'- {a["id"]}: {a.get("instrument") or profile_for_app(a["app_key"])["performer"]}'
                         + (f', on {", ".join(a["where"])}' if a["where"] else "") for a in artists)
        known = ("\nThe member says these people are on the song. When a part is clearly one of them, put that id in "
                 f'"artist"; otherwise null. Do not add a part just because it is listed here.\n{rows}\n')
    return f"""THE LINE-UP - also score every part you can hear apart, in "lineup", up to {MAX_PARTS}.
A part is one performer or one instrument. Two different voices are two entries, never one; the same voice coming back \
later is the same entry; stacked backing vocals are one. Score each on ITS coach's dimensions, with the same 1-10 \
scale, judged on that part alone and not on the song around it:
{rubric}
A LIVE BAND is one entry for every player: the drummer, the bassist, each guitar, the keys, each horn, never "the band" as one. \
Use an instrument's key only for a part that is PLAYED on it. Programmed drums, samples and a beat as a whole are one \
"producez" entry, and an instrumental always gets its entry. Only parts you can really hear: no guesses, no instrument you assume must be there, and null for a \
dimension the mix hides. An instrument that is in no list above is left out. Never name or guess who anybody is.
{known}"""


def json_field():
    return ('\n  "lineup": [{"app_key": "<one key from THE LINE-UP>", "artist": "<A1, A2, ... or null>", '
            '"instrument": "<only for the other key, else leave it out>", '
            '"where": "<where it is heard, e.g. hook and verse 2>", '
            '"scores": {"<every dimension of that key>": <1-10, or null if you cannot hear it>}, '
            '"notes": {"<each dimension you scored>": {"why": "<what you heard, naming the moment, under 25 words>", '
            '"tip": "<one change that would raise it, under 25 words>"}}, '
            '"strength": "<the best thing about this part, one sentence>", '
            '"fix": "<the one change that would lift this part most>"}, ...],')


def clean_lineup(raw, artists=()):
    """What is stored: whitelisted, scored by our formula, and labelled by us."""
    from .vocalcoach import _clamp, clean_score_notes, strength_weighted_exact
    by_id = {a["id"]: a for a in artists}
    out, used = [], set()
    for n, p in enumerate(raw if isinstance(raw, list) else [], 1):
        played = other_named(p.get("instrument")) if isinstance(p, dict) and p.get("app_key") == OTHER else ""
        if not isinstance(p, dict) or (p.get("app_key") not in PART_APPS and not played):
            continue
        key = p["app_key"]
        given = p.get("scores") if isinstance(p.get("scores"), dict) else {}
        scores = {d: v for d in profile_for_app(key)["scores"] if (v := _clamp(given.get(d))) is not None}
        if len(scores) < MIN_DIMS:
            continue
        # A name only lands on a part of the job the member gave that person, and only once.
        a = by_id.get(str(p.get("artist") or ""))
        a = a if a and a["app_key"] == key and a.get("instrument", "") == played and a["id"] not in used else None
        if a:
            used.add(a["id"])
        out.append({"n": n, "app_key": key, **({"instrument": played} if played else {}), "name": a["name"] if a else "",
                    "where": str(p.get("where") or "").strip()[:80],
                    "scores": scores, "exact": strength_weighted_exact(scores),
                    "notes": clean_score_notes(p.get("notes"), set(scores)),
                    "strength": str(p.get("strength") or "").strip()[:300],
                    "fix": str(p.get("fix") or "").strip()[:300]})
        if len(out) == MAX_PARTS:
            break
    total, seen = {}, {}
    for p in out:
        k = p.get("instrument") or p["app_key"]
        total[k] = total.get(k, 0) + 1
    for i, p in enumerate(out):
        k = p.get("instrument") or p["app_key"]
        seen[k] = seen.get(k, 0) + 1
        job = "Beat & production" if k == "producez" else p.get("instrument") or INSTRUMENTS[k]["performer"].capitalize()
        p["id"] = f"p{i + 1}"
        p["job"] = f"{job} {seen[k]}" if total[k] > 1 else job
    return out


def is_open(tier):
    return tier in PAID


def view(lineup, tier):
    """A line-up as this tier sees it, or None when the song has none. The only door out for the detail."""
    if not lineup:
        return None
    open_, icons, parts = is_open(tier), _icons(), []
    for p in lineup:
        prof = profile_for_app(p["app_key"])
        emoji, icon = icons.get(p["app_key"], ("🎵", ""))
        row = {"id": p["id"], "app_key": p["app_key"], "label": p.get("instrument") or prof["label"],
               "coach": f"{p['instrument'].lower()} coach" if p.get("instrument") else prof["coach"],
               "emoji": emoji, "icon": icon, "who": p["name"] or p["job"], "job": p["job"], "where": p["where"],
               "exact": p["exact"], "tier": tier_of(p["exact"]), "strength": p["strength"],
               # No app of its own to open, so the screen draws no door.
               "open_in": {"tab": "", "target": ""} if p["app_key"] == OTHER else {"tab": p["app_key"], "target": f"{p['app_key']}:coach"}}
        if open_:
            row["card"] = build_card(p["scores"], exact=p["exact"], app_key=p["app_key"], what_ifs=True,
                                     strengths=[p["strength"]] if p["strength"] else [],
                                     fixes=[p["fix"]] if p["fix"] else [])
            row["dims"] = [{"key": d, "label": prof["scores"][d], "value": v, "means": DESCRIBE.get(d, ""),
                            **(p["notes"].get(d) or {"why": "", "tip": ""})} for d, v in p["scores"].items()]
        else:
            row["locked"] = [prof["scores"][d] for d in p["scores"]]
        parts.append(row)
    return {"open": open_, "needs": None if open_ else "premium", "note": NOTE,
            "locked_note": "" if open_ else LOCKED_NOTE, "parts": parts}


def public(lineup):
    """What a share card may carry: the coach and its number. No names (they are other people) and no detail."""
    icons = _icons()
    return [{"app_key": p["app_key"], "label": p.get("instrument") or profile_for_app(p["app_key"])["label"], "job": p["job"],
             "icon": icons.get(p["app_key"], ("", ""))[1], "exact": p["exact"]} for p in lineup or []]


def offer(app_key, tier=None):
    """What a screen needs before a song is sent: who can be named, and what each tier sees. None for other coaches."""
    if not profile_for_app(app_key).get("whole_song"):
        return None
    from .vocalcoach import PART_CHOICES
    icons = _icons()
    return {"apps": [{"key": k, "label": INSTRUMENTS[k]["label"], "performer": INSTRUMENTS[k]["performer"],
                      "icon": icons.get(k, ("", ""))[1], "scores": len(INSTRUMENTS[k]["scores"])} for k in PART_APPS],
            "where": list(PART_CHOICES), "max_artists": MAX_ARTISTS, "name_max": NAME_MAX, "note": NOTE,
            "open": is_open(tier), "locked_note": "" if is_open(tier) else LOCKED_NOTE,
            "names_note": ("Names stay with us. The AI is told the job and the section, never who it is. Start with @ to tag a "
                           "member: they're asked first, and if they say yes that part's score shows on their ProfileZ.")}


def report_for(user, take):
    """One of a member's own songs, as they may see it now, with who is credited on each part.

    Judged by the plan the member is really on, not the StatZ sample, whose list doesn't include it. Opening it on a paid
    plan keeps it (`report_kept`). A Free member who meets something locked is given the one-time offer (`songoffer`)."""
    from . import songoffer
    from .models import TakeScore, membership_for
    from .songcredits import credits_on
    tier = membership_for(user).tier
    if not take.report_kept and is_open(tier):
        TakeScore.objects.filter(pk=take.pk).update(report_kept=True)
        take.report_kept = True
    out = view(take.lineup, "premium" if take.report_kept else tier)
    if not out:
        return None
    credits = credits_on(user, take.pk)
    for p in out["parts"]:
        p["credits"] = credits.get(p["id"], [])
    return {**out, "take_id": take.pk, "kept": take.report_kept, "me": user.username,
            "exact": (take.read or {}).get("exact"), "genre": take.genre, "at": take.created_at.isoformat(),
            "offer": None if out["open"] else songoffer.start(user)}


class SongReportView(APIView):
    """GET /api/songz/take/<id>/report/ — the line-up of one of YOUR songs, as your tier sees it.

    Free to open and re-open: the listen was paid for once, so a member who goes Premium later opens old songs too."""
    permission_classes = [IsAuthenticated]
    app_key = "songz"

    def get(self, request, pk):
        from .models import TakeScore
        take = TakeScore.objects.filter(pk=pk, user=request.user, app_key=self.app_key).first()
        out = report_for(request.user, take) if take else None
        if not out:
            return Response({"detail": "There's no part-by-part report for that song."},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(out)
