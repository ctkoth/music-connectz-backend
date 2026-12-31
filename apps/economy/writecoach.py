"""The writing coach: written lyrics scored like a performed take.

A rap or sung take could have its lyrics scored, but only while performed — nothing
could score words on a page. This reads the text itself on the SAME five lyric
dimensions the voice coach uses (instruments.LYRIC_SCORE), so a written verse and a
performed one are measured on one scale.

Same rules as the coach: one number per dimension with its reason and the fix, the
scale anchored (5-7 ordinary, never a reference record), the overall not the weakest
facet, priced before the press and not charged for an unreadable answer, XP for
doing it. Any dimension under FIX_BELOW (Corey's 6) is handed to the Sentence
ConnectZ fixer for that dimension, WITH the member's words — this coach has them.
"""
import json
import logging
import re

import requests
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import literary
from .ghostboard import GENRES
from .catalog import ai_cost
from .gemini import _bill, _key, generate_content
from .instruments import LYRIC_SCORE
from .skillcredit import SKILLS_MAX, clean_skills
from .models import WriteScore, can_afford_ai, daily_prompt_covers, daily_prompt_state

logger = logging.getLogger(__name__)

FIX_BELOW = 6
READ_VERSION = 5      # bump when a read gains fields, so an old saved read is not handed back as a new one
MAX_CHARS = 6000
MAX_CORRECTIONS = 20
# Shown, never scored: lyrics are heard, and bent spelling or grammar is often the craft.
SPELLING_NOTE = "Spelling and grammar take no points off lyrics. Skip any you meant."
# Lyric dimension -> the Sentence ConnectZ fixer that writes for it.
FIXER_FOR = {"rhyme": "rhymes", "punchlines": "punchlines", "story": "storybeats",
             "imagery": "imagery", "freshness": "freshangles"}
# WHAT each number measures, said beside it (the model gives the why and the how).
WHAT = {
    "rhyme": "How the rhymes are built and placed: end and inside rhymes, and whether they bend the line to fit.",
    "punchlines": "Whether lines set something up and pay it off.",
    "story": "Whether the song goes somewhere, section by section.",
    "imagery": "What a listener can see, hear or touch in the words.",
    "freshness": "How much is said your own way rather than the expected way.",
}
# Which ears read it. The words are the same; what counts as working differs between rapping and singing them.
LENSES = {
    "rapz": ("RapZ 🎤", "They will be RAPPED. Read for bar structure, syllable pocket, internal rhyme and punchline timing."),
    "singz": ("SingZ 🎙️", "They will be SUNG. Read for singable vowels, repeatable hooks, phrase length a breath can hold and "
              "verse-to-chorus lift. Dense rhyme is not required and its absence alone is not a fault."),
}


def prompt(text, lens="", genre=""):
    dims = "\n".join(f'- "{k}": {v}' for k, v in LYRIC_SCORE.items())
    return (
        "You are a ghostwriter coaching a developing songwriter or rapper. Score the WRITTEN "
        "lyrics below — the words on the page, not a performance.\n"
        + (LENSES[lens][1] + "\n" if lens in LENSES else "") +
        (f"The writer calls the genre {genre}. Judge it as that genre.\n" if genre else "") +
        f"Dimensions:\n{dims}\n"
        "THE SCALE, for every number: 1-2 not yet working, 3-4 a real attempt mostly getting away, "
        "5-7 solid and ordinary (6 is normal for a developing writer), 8-9 strong, 10 exceptional. "
        "Never compare to famous released songs.\n"
        "The overall is NOT an average and never the weakest facet: weigh it the way a listener "
        "would, where a real strength can carry one fixable weak area. Writing that is weak "
        "throughout still scores low.\n"
        "Answer ONLY with JSON: {\"score\": <overall 1-10 number>, \"verdict\": <one sentence>, "
        "\"scores\": {<each key above>: <1-10 integer>}, \"reasons\": {<each key>: <one sentence: why that "
        "number, quoting a line where you can>}, \"fixes\": {<each key>: <one sentence: the one change>}, "
        "\"strengths\": [<up to 2 short strings>], \"gains\": {<each key>: <points, 0 or more, that fix would add to that "
        "dimension>}, \"potential\": <the overall if every fix were made well>}. If there are no lyrics to read, answer {\"score\": null}.\n\n"
        "Also add \"corrections\": [{\"wrong\": <exact word or short phrase as written>, \"right\": <proper form>}] for real "
        "spelling or grammar slips, including names, places and heritage words typed the way they sound. Leave out slang, "
        "dialect, rhyme-driven spellings and deliberate wordplay. Corrections never change any number.\n"
        + literary.ask() +
        f"LYRICS:\n{text}"
    )


def _potential(value, overall):
    """The estimated overall with the fixes made: never under today's number, never over 10. None if not given."""
    extra = literary.gain(None if value is None else value, 10)
    return None if extra is None else round(max(overall, extra), 1)


def corrections(rows, text):
    """Only slips that are really on the page, as whole words, once each."""
    out, seen = [], set()
    for row in rows if isinstance(rows, list) else []:
        try:
            wrong, right = str(row["wrong"]).strip()[:80], str(row["right"]).strip()[:80]
        except (KeyError, TypeError):
            continue
        if (wrong and right and wrong != right and wrong not in seen and len(out) < MAX_CORRECTIONS
                and re.search(rf"(?<!\w){re.escape(wrong)}(?!\w)", text)):
            seen.add(wrong)
            out.append({"wrong": wrong, "right": right})
    return out


def saved_read(user, text, lens, genre="", skills=()):
    """An earlier read of exactly these words through the same ears, so asking again spends nothing."""
    for row in WriteScore.objects.filter(user=user, text=text)[:10]:
        read = row.read or {}
        if read.get("v") == READ_VERSION and read.get("lens") == lens and read.get("genre", "") == genre:
            more = [s for s in skills if s not in row.skills_used]
            if more:                        # the same words, now shown for another skill: credited, never read again
                row.skills_used = [*row.skills_used, *more][:SKILLS_MAX]
                row.save(update_fields=["skills_used"])
            return {**read, "score": round(row.overall), "score_exact": row.overall, "id": row.id, "skills_used": row.skills_used,
                    "charged_cents": 0, "cached": True, "fix_below": FIX_BELOW}
    return None


def parse(raw, text=""):
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        d = json.loads(raw[start:end])
    except Exception:
        return None
    if d.get("score") is None:
        return None
    scores = {}
    for k in LYRIC_SCORE:
        try:
            scores[k] = max(1, min(10, int(round(float((d.get("scores") or {}).get(k))))))
        except (TypeError, ValueError):
            return None                      # a dimension missing is an unreadable answer
    try:
        overall = max(1.0, min(10.0, float(d["score"])))
    except (TypeError, ValueError):
        return None
    reasons, fixes = d.get("reasons") or {}, d.get("fixes") or {}
    return {
        "score": round(overall), "score_exact": round(overall, 1),
        **literary.read(d, text, overall),
        "corrections": corrections(d.get("corrections"), text), "spelling_note": SPELLING_NOTE,
        "potential": _potential(d.get("potential"), overall),
        "verdict": str(d.get("verdict") or "")[:300],
        "strengths": [str(x)[:140] for x in (d.get("strengths") or [])][:2],
        "dimensions": [{"key": k, "label": LYRIC_SCORE[k], "what": WHAT[k], "score": scores[k],
                        "why": str(reasons.get(k) or "")[:300], "fix": str(fixes.get(k) or "")[:300],
                        "gain": literary.gain((d.get("gains") or {}).get(k), 10 - scores[k]),
                        **({"fixer": FIXER_FOR[k]} if scores[k] < FIX_BELOW and k in FIXER_FOR else {})}
                       for k in LYRIC_SCORE],
    }


def price_for(user):
    cost = ai_cost("standard")
    _, allowance, left = daily_prompt_state(user)
    return {"cost_cents": cost, "free_today": bool(left > 0 and daily_prompt_covers(cost)),
            "daily_remaining": left, "affordable": can_afford_ai(user, cost) or left > 0,
            "configured": bool(_key()), "max_chars": MAX_CHARS, "fix_below": FIX_BELOW,
            "dimensions": LYRIC_SCORE,
            "devices": [{"key": k, "name": n, "group": g, "what": w} for k, (n, g, w) in literary.DEVICES.items()],
            "lenses": {k: v[0] for k, v in LENSES.items()}, "genres": GENRES,
            "caveat": "One read of the words on the page. How they land performed is the voice coach's job."}


class WriteScoreView(APIView):
    """GET /api/economy/writecoach/<id>/ — one of your own past reads in full, with the words it was about. Free."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        row = WriteScore.objects.filter(pk=pk, user=request.user).first()
        if not row:
            return Response({"detail": "That read isn't here."}, status=status.HTTP_404_NOT_FOUND)
        read = row.read or {}
        return Response({"id": row.id, "title": row.title, "text": row.text, "score_exact": row.overall, "scores": row.scores,
                         "verdict": read.get("verdict", ""), "strengths": read.get("strengths") or [],
                         "dimensions": read.get("dimensions") or [], "skills_used": row.skills_used, "created_at": row.created_at.isoformat()})


class WriteCoachView(APIView):
    """GET /api/economy/writecoach/ — price, limits and the dimensions; history.
    POST {text, title?} — score it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = WriteScore.objects.filter(user=request.user)[:20]
        return Response({**price_for(request.user),
                         "history": [{"id": r.id, "title": r.title, "overall": r.overall, "scores": r.scores,
                                      "created_at": r.created_at.isoformat()} for r in rows]})

    def post(self, request):
        from apps.skillz.models import TrainingProfile
        from .vocalcoach import coach_xp_base
        text = str(request.data.get("text") or "").strip()
        if not text:
            return Response({"detail": "Write or paste some lyrics first."}, status=status.HTTP_400_BAD_REQUEST)
        if len(text) > MAX_CHARS:
            return Response({"detail": f"Up to {MAX_CHARS:,} characters in one read — score a verse at a time."},
                            status=status.HTTP_400_BAD_REQUEST)
        lens = str(request.data.get("lens") or "")
        lens = lens if lens in LENSES else ""
        genre = str(request.data.get("genre") or "")
        genre = genre if genre in GENRES else ""
        # Refused before anything is spent: only a skill on their profile can be credited.
        skills, refused = clean_skills(request.user, request.data.get("skills_used") or [])
        if refused:
            return Response(refused[0], status=refused[1])
        again = saved_read(request.user, text, lens, genre, skills)
        if again:
            return Response(again)
        key = _key()
        if not key:
            return Response({"detail": "The writing coach isn't switched on yet."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        p = price_for(request.user)
        if not p["affordable"]:
            return Response({"detail": "Not enough PromptZ or balance for this one.", "cost_cents": p["cost_cents"]},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        body = {"contents": [{"parts": [{"text": prompt(text, lens, genre)}]}],
                "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
        try:
            resp, _ = generate_content("text", body, key=key, timeout=60, label="WriteCoach")
        except requests.RequestException:
            return Response({"detail": "Couldn't reach the coach. Nothing was charged — try again."},
                            status=status.HTTP_502_BAD_GATEWAY)
        raw = ""
        if resp is not None and resp.status_code == 200:
            try:
                raw = "".join(str(x.get("text", "")) for x in resp.json()["candidates"][0]["content"]["parts"])
            except Exception:
                raw = ""
        out = parse(raw, text)
        if out is None:
            return Response({"detail": "The coach couldn't read lyrics in that. Nothing was charged."},
                            status=status.HTTP_502_BAD_GATEWAY)
        charged = _bill(request.user, "WriteCoach · lyrics", count_daily=True)
        if charged is None:
            return Response({"detail": "Not enough PromptZ or balance for this one.", "cost_cents": p["cost_cents"]},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        row = WriteScore.objects.create(
            user=request.user, title=str(request.data.get("title") or "")[:120], text=text,
            overall=out["score_exact"], skills_used=skills, scores={d["key"]: d["score"] for d in out["dimensions"]},
            read={**{k: out[k] for k in ("verdict", "strengths", "dimensions", "devices", "suggestions", "combos", "potential", "corrections", "spelling_note")},
                  "lens": lens, "genre": genre, "v": READ_VERSION})
        try:
            prof, _ = TrainingProfile.objects.get_or_create(user=request.user, app_key="sentencez")
            out["xp_awarded"] = prof.add_xp(coach_xp_base(out["score_exact"]))
            prof.save(update_fields=["xp"])
        except Exception:                                  # pragma: no cover
            logger.exception("WriteCoach XP failed")
        return Response({**out, "lens": lens, "genre": genre, "id": row.id, "skills_used": skills, "charged_cents": charged, "fix_below": FIX_BELOW},
                        status=status.HTTP_201_CREATED)
