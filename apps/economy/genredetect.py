"""Which genre is this? Heard from a short clip, after media is attached.

PostZ and the coach recorder send a clip (the client cuts ~45 seconds) and get back ONE genre from the list the
pickers offer, or nothing. It only fills a dropdown the member can still change.

* **Unsure is an answer.** Speech, silence or a model that names something off the list returns no genre; nothing is
  guessed to fill the box.
* **Free**, with a daily count by tier (how MUCH, never whether: the picker always works by hand). The count is kept
  in `KeyVoiceUse` under its own kind, so it never eats the keyboard's voice clips.
* Nothing is stored: not the clip, not the answer.

GENRES mirrors `src/genres.js` in the frontend. A genre missing here is never detected; a name here that the frontend
lacks is ignored by it.
"""
import base64
import json
import logging
import re
from datetime import timedelta

import requests
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import genre_detect_cap
from .gemini import _key as gemini_key, generate_content
from .models import KeyVoiceUse, membership_for
from .vocalcoach import INLINE_MAX_MB, gemini_mime

logger = logging.getLogger(__name__)

KIND = "genre"

GENRES = (
    "Trap", "Drill", "Boom Bap", "Cloud Rap", "Hip Hop", "Alternative Rap", "Conscious Rap", "Jazz Rap",
    "Gangsta Rap", "Hardcore Hip Hop", "Old School", "G-Funk", "Crunk", "Chopper", "Emo Rap", "Mumble Rap", "Snap",
    "Grime", "Afro Drill",
    "R&B", "Soul", "Neo Soul", "Funk", "Gospel", "Blues", "Motown",
    "Pop", "Dance Pop", "Electropop", "Synth-Pop", "Indie Pop", "Pop Rap", "Pop Punk", "Art Pop",
    "Club", "EDM", "Dance", "Tech House", "Trance", "Baltimore Club",
    "Rock", "Indie", "Alternative", "Punk", "Metal", "Emo", "Folk", "Country", "Singer-Songwriter",
    "House", "Techno", "Electronic", "Ambient", "Lo-Fi", "Drum & Bass", "Dubstep", "Garage", "Hyperpop",
    "Synthwave", "Jersey Club", "Phonk",
    "Afrobeats", "Amapiano", "Dancehall", "Reggae", "Reggaeton", "Latin", "Bachata", "Salsa", "K-Pop", "Bollywood",
    "Highlife", "Baile Funk",
    "Jazz", "Classical", "Opera", "Musical Theatre", "Orchestral", "Score / Soundtrack", "Instrumental",
    "Spoken Word", "Poetry", "Comedy", "Podcast", "Experimental", "Other",
)
_BY_FOLD = {g.casefold(): g for g in GENRES}

PROMPT = (
    "Listen to this clip and name its genre. Choose exactly one from this list:\n"
    + "; ".join(g for g in GENRES if g != "Other")
    + '\nIf you cannot tell (silence, noise, no music or performance, or nothing fits), answer with an empty string. '
      'Do not guess. Return ONLY JSON: {"genre": "..."}'
)


def _state(user):
    """(used, cap, remaining) over a rolling 24 hours."""
    used = KeyVoiceUse.objects.filter(
        user=user, kind=KIND, created_at__gte=timezone.now() - timedelta(hours=24)).count()
    cap = genre_detect_cap(membership_for(user).tier)
    return used, cap, max(0, cap - used)


def _genre_in(resp):
    """The listed genre the reply names, "" for unsure, None for a reply that can't be read."""
    try:
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        match = re.search(r"\{.*\}", text, re.S)
        name = json.loads(match.group(0)).get("genre")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    return _BY_FOLD.get(str(name or "").strip().casefold(), "")


class GenreDetectView(APIView):
    """GET → whether it's on and what's left today. POST multipart `clip` → {"genre": name or ""}."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        used, cap, left = _state(request.user)
        return Response({"available": bool(gemini_key()), "daily": cap, "used_today": used,
                         "remaining": left, "cost_cents": 0})

    def post(self, request):
        f = request.FILES.get("clip")
        if not f:
            return Response({"detail": "No clip to listen to."}, status=status.HTTP_400_BAD_REQUEST)
        used, cap, left = _state(request.user)
        if left <= 0:
            return Response({"detail": f"That's today's {cap} genre detections. Pick the genre yourself; "
                                       "it resets on a rolling 24 hours.", "remaining": 0},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        if f.size > INLINE_MAX_MB * 1024 * 1024:
            return Response({"detail": "That file is too big to listen to for a genre. Pick it yourself."},
                            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        mime = gemini_mime(getattr(f, "content_type", ""))
        if not mime:
            return Response({"detail": "Genre detection can't read that format. Pick it yourself."},
                            status=status.HTTP_400_BAD_REQUEST)
        key = gemini_key()
        if not key:
            return Response({"detail": "Genre detection isn't switched on."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        body = {"contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(f.read()).decode("ascii")}},
        ]}], "generationConfig": {"temperature": 0.1}}
        failed = Response({"detail": "Couldn't detect the genre. Pick it yourself."},
                          status=status.HTTP_502_BAD_GATEWAY)
        try:
            resp, tried = generate_content("text", body, key=key, timeout=25,
                                           env_vars=("GEMINI_AUDIO_MODEL",), label="Genre detect")
        except requests.RequestException:
            logger.exception("Genre detect: could not reach Gemini")
            return failed
        if resp is None or resp.status_code != 200:
            logger.error("Genre detect: Gemini %s mime=%s — %s", getattr(resp, "status_code", 0), mime,
                         getattr(resp, "text", "")[:300])
            return failed
        genre = _genre_in(resp)
        if genre is None:
            return failed
        KeyVoiceUse.objects.create(user=request.user, kind=KIND, units=1)
        return Response({"genre": genre, "remaining": left - 1, "cost_cents": 0})
