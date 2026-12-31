"""A platform voice read out in a real person's recorded voice. Corey's, for BookZ summaries worded in the Corey voice.

BookZ has always been read by the device's own voice. That still works everywhere, for every voice. This adds the person:
the owner gives a short clip of themselves talking (`HouseVoice`), and each summary worded in that platform voice is read
out once in it and kept (`BookNarration`), so listening stays free for everybody and costs nothing the second time.

* **Only a person's own voice, given by them.** The clip can be added only by the platform owner, who has to say it is their
  own. It is never a member's, a celebrity's or an author's, and there is no control anywhere that offers one.
* **The clip is the voice, so nobody can fetch it.** It is in the database, not the media folder, and no endpoint returns
  it. This repository is public: a clip, or a voice file made from one, must never be committed here.
* **It is said to be AI** wherever it can be heard (`NOTE`), and the engine writes an inaudible mark into the sound itself.
* **Removing the voice removes everything said in it**: every reading and its file, not only the clip.

HOW A READING IS MADE. The engine needs a graphics card for a few minutes and this server has none, so the hourly cron
(`narrate_books`) opens a container on Modal, which OCC already uses, hands it the clip and the waiting summaries, and
takes back one MP3 each. An hour with nothing waiting opens nothing. `narrator_render.py` is what runs in there; its
docstring says how it checks every sentence. The cron has no disk, so it posts each MP3 to the web service, which does,
with a signature only the two of them can make (`SECRET_KEY`) and that fits that one file.

WHAT IT CAN COST. A T4 is about a cent a minute and a reading takes a few. `MINUTES_A_DAY` is the ceiling on container time,
and a summary that fails `TRIES` times is left to the device's voice.
"""
import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
import tempfile
import wave
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import requests
from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import transaction
from django.db.models import F, Q, Sum
from django.db.models.signals import post_delete
from django.http import HttpResponseRedirect, StreamingHttpResponse
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BookNarration, BookSummary, HouseVoice

log = logging.getLogger(__name__)

RENDERER = Path(__file__).with_name("narrator_render.py")
KEYS = {"corey": "Corey"}                  # the platform voices that may have a person behind them, and that person
NOTE = "{who}'s own voice, made by AI from a recording {who} gave."
COMING = "{who}'s own voice is on its way for this one, usually within an hour or two. Your device reads it until then."
MIN_CLIP, MAX_CLIP = 8, 30                 # seconds given; the engine listens to the first 15
MAX_CLIP_MB, MAX_MP3_MB = 15, 25
TRIES = 3
MINUTES_A_DAY = int(os.environ.get("NARRATOR_MINUTES_A_DAY") or 60)
GPU = os.environ.get("NARRATOR_GPU") or "T4"
SALT = "bookz.narration"
# Exact versions, so what was tried is what runs. The hub refuses a revision that is not the one named.
PACKAGES = ("chatterbox-tts==0.1.7", "setuptools<81")
MODELS = (("ResembleAI/chatterbox-turbo", "749d1c1a46eb10492095d68fbcf55691ccf137cd", "turbo",
           ["t3_turbo_v1.safetensors", "s3gen_meanflow.safetensors", "ve.safetensors", "*.json", "*.txt", "*.yaml"]),
          ("openai/whisper-large-v3-turbo", "41f01f3fe87f28c78e2fbf8b568835947dd65ed9", "ears", ["*.safetensors", "*.json", "*.txt"]))


class NarratorError(Exception):
    """No reading came back. The device's voice still reads the summary."""


# ---- which summaries are read, and what a listener is told
def _voice(preset):
    """The person's voice behind `preset:<key>` or `preset:<key>:sx` (slang, explicit), or None: there is none, or it is off."""
    kind, key = (str(preset).split(":") + [""])[:2]
    return HouseVoice.objects.filter(key=key, on=True).defer("clip").first() if kind == "preset" and key in KEYS else None


def worded(key):
    """Every wording of one platform voice: clean, slang, explicit. Each is its own summary, so each is its own reading."""
    return Q(owner=None) & (Q(voice=f"preset:{key}") | Q(voice__startswith=f"preset:{key}:"))


def can_run():
    from .modal_sandbox import configured
    return configured()


def why_not():
    """For the owner: why nothing is being read. Empty when it can be."""
    from .modal_sandbox import operator_reason
    return "" if can_run() and not operator_reason() else (
        "The reader runs on Modal, and it isn't connected: set MODAL_TOKEN_ID and MODAL_TOKEN_SECRET on the server "
        "(modal.com, Settings, API Tokens) and it starts by itself within the hour.")


def for_listener(summary, request=None):
    """What the player needs to play this summary in the person's own voice, or None when the device reads it."""
    voice = _voice(summary.voice) if summary.owner_id is None else None
    if not voice:
        return None
    who = KEYS[voice.key]
    n = BookNarration.objects.filter(summary=summary, voice_mark=voice.mark).exclude(file="").first()
    if n:
        path = reverse("economy-bookz-narration-file", args=[n.pk, os.path.basename(n.file.name)])
        return {"state": "ready", "by": who, "note": NOTE.format(who=who), "starts": n.starts, "seconds": n.seconds,
                "url": request.build_absolute_uri(path) if request is not None else path}
    given_up = BookNarration.objects.filter(summary=summary, tries__gte=TRIES).exists()
    return {"state": "coming", "by": who, "note": COMING.format(who=who)} if can_run() and not given_up else None


def read_books(preset, owner, top):
    """{"who", "books": {book key: [minutes]}} already read out in the person's voice, for the shelf that says so, or None."""
    voice = _voice(preset) if owner is None else None
    books = {}
    if voice:
        for key, m in (BookNarration.objects.filter(voice=voice, voice_mark=voice.mark, summary__voice=preset, summary__minutes__lte=top).exclude(file="")
                       .order_by("summary__minutes").values_list("summary__book_key", "summary__minutes")):
            books.setdefault(key, []).append(m)
    return {"who": KEYS[voice.key], "books": books} if books else None


def waiting(voice, now=None):
    """Summaries still to read in this voice, newest first: somebody asked for the newest a moment ago."""
    now = now or timezone.now()
    done = Q(narration__voice_mark=voice.mark) & ~Q(narration__file="")
    # `keep` clears both of these, so what is left is one being read now, or one that broke the reader too often.
    return (BookSummary.objects.filter(worded(voice.key)).exclude(done)
            .exclude(narration__tried_at__gt=now - timedelta(hours=2)).exclude(narration__tries__gte=TRIES).order_by("-id"))


# ---- keeping a reading
def keep(summary, voice, mp3, meta):
    """Store one finished reading, replacing an older one. Checks it fits the summary and the voice as they are now."""
    starts = meta.get("starts")
    if not mp3[:3] == b"ID3" and not (len(mp3) > 1000 and mp3[0] == 0xFF and mp3[1] & 0xE0 == 0xE0):
        raise NarratorError("That isn't an MP3.")
    if (not isinstance(starts, list) or len(starts) != len(summary.lines) or starts != sorted(starts)
            or not all(isinstance(x, (int, float)) and x >= 0 for x in starts)):
        raise NarratorError("The line times don't fit this summary.")
    with transaction.atomic():
        n, _ = BookNarration.objects.select_for_update().get_or_create(summary=summary, defaults={"voice": voice})
        old = (n.file.storage, n.file.name) if n.file else None
        n.voice, n.voice_mark, n.starts = voice, voice.mark, starts
        n.seconds = float(meta.get("seconds") or 0)
        n.report = {k: meta.get(k) for k in ("stretches", "redone", "unsure", "like", "words", "took")}
        n.tries, n.tried_at, n.made_at = 0, None, timezone.now()
        n.file.save(f"{summary.book_key[:60]}-{summary.minutes}-{secrets.token_hex(6)}.mp3", ContentFile(mp3), save=False)
        n.save()
        if old:
            transaction.on_commit(lambda: _forget(*old))
    return n


def _forget(storage, name):
    try:
        storage.delete(name)
    except Exception:                                       # a storage hiccup is not a reason to fail the removal
        log.exception("Narrator: could not delete %s", name)


def _on_delete(sender, instance, **kw):
    if instance.file:
        f = (instance.file.storage, instance.file.name)
        transaction.on_commit(lambda: _forget(*f))


post_delete.connect(_on_delete, sender=BookNarration, dispatch_uid="mcz_book_narration_delete")


def ticket(summary_id, mp3):
    """Proof, from the cron to the web service, that this file is the reading of this summary. Good for a quarter of an hour."""
    return signing.dumps({"s": int(summary_id), "h": hashlib.sha256(mp3).hexdigest()}, salt=SALT)


def _post(summary, voice, mp3, meta):
    base = getattr(settings, "API_PUBLIC_URL", "").rstrip("/")
    r = requests.post(f"{base}{reverse('economy-bookz-narration-in')}", timeout=120, headers={"X-Narration": ticket(summary.pk, mp3)},
                      data={"meta": json.dumps({**meta, "voice_mark": voice.mark})}, files={"file": ("n.mp3", mp3, "audio/mpeg")})
    if r.status_code != 201:
        raise NarratorError(f"The web service answered {r.status_code}: {r.text[:200]}")


# ---- making one
def job_for(voice, summaries, budget):
    from .bookz import thin_emoji                           # kept with emoji in them; nobody reads one out
    return {"voice": {"seed": 7}, "budget": budget, "items": [{"id": str(s.pk), "lines": thin_emoji(s.lines, "none")} for s in summaries]}


def _image(modal):
    fetch = "; ".join(f"d({repo!r}, revision={rev!r}, local_dir='/models/{to}', allow_patterns={only!r})" for repo, rev, to, only in MODELS)
    return (modal.Image.debian_slim(python_version="3.11").apt_install("ffmpeg").pip_install(*PACKAGES)
            .run_commands(f'python -c "from huggingface_hub import snapshot_download as d; {fetch}"')
            .add_local_file(str(RENDERER), "/narrator/render.py"))


def on_modal(voice, summaries, budget):
    """Yields (summary, mp3, meta) for each one finished. The container has no network and is always closed."""
    import modal
    by_id = {str(s.pk): s for s in summaries}
    try:
        app = modal.App.lookup(getattr(settings, "MODAL_APP_NAME", "music-connectz-occ"), create_if_missing=True)
        box = modal.Sandbox.create("sleep", str(budget + 300), image=_image(modal), app=app, gpu=GPU, cpu=2, memory=12288,
                                   timeout=budget + 360, block_network=True)
    except Exception as exc:
        raise NarratorError(f"The container didn't start: {str(exc)[:300]}") from exc
    try:
        fs = box.filesystem
        fs.write_bytes(bytes(HouseVoice.objects.get(pk=voice.pk).clip), "/job/voice.wav")
        fs.write_text(json.dumps(job_for(voice, summaries, budget)), "/job/job.json")
        run = box.exec("python", "/narrator/render.py", "/job", "/models", timeout=budget + 240)
        for line in run.stdout:
            log.info("Narrator: %s", line.rstrip()[:300])
        code = run.wait()
        if code:
            log.error("Narrator: the reader stopped with %s: %s", code, (run.stderr.read() or "")[-800:])
        for sid, s in by_id.items():
            try:
                meta, mp3 = json.loads(fs.read_text(f"/job/{sid}.json")), fs.read_bytes(f"/job/{sid}.mp3")
            except Exception:                               # not reached, or the reader stopped on it
                continue
            yield s, mp3, meta
        if code:
            raise NarratorError(f"The reader stopped with {code}.")
    except NarratorError:
        raise
    except Exception as exc:
        raise NarratorError(f"The container was lost: {str(exc)[:300]}") from exc
    finally:
        try:
            box.terminate()
        except Exception:                                   # Modal's own timeout closes it
            log.warning("Narrator: could not close the container", exc_info=True)


def on_this_machine(voice, summaries, budget, python, models):
    """The same reader, run here. For a check on a machine that has the engine; never in production."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "voice.wav").write_bytes(bytes(HouseVoice.objects.get(pk=voice.pk).clip))
        (d / "job.json").write_text(json.dumps(job_for(voice, summaries, budget)))
        r = subprocess.run([python, str(RENDERER), str(d), str(models)], capture_output=True, text=True)
        if r.returncode:
            log.error("Narrator: %s", r.stderr[-1500:])
        for s in summaries:
            if (d / f"{s.pk}.json").exists() and (d / f"{s.pk}.mp3").exists():
                yield s, (d / f"{s.pk}.mp3").read_bytes(), json.loads((d / f"{s.pk}.json").read_text())
        if r.returncode:
            raise NarratorError(f"The reader stopped with {r.returncode}.")


def minutes_left(now=None):
    since = (now or timezone.now()) - timedelta(hours=24)
    used = sum(float((r or {}).get("took") or 0) for r in BookNarration.objects.filter(made_at__gt=since).values_list("report", flat=True))
    return max(0, MINUTES_A_DAY - used / 60)


def run_due(minutes=40, limit=12, make=None, deliver=None):
    """Read what is waiting. Returns (how many were read, a sentence for the log). An idle hour opens no container."""
    make, deliver, made = make or on_modal, deliver or _post, 0
    if make is on_modal and not can_run():
        return 0, "The reader isn't connected to Modal."
    for voice in HouseVoice.objects.filter(on=True, key__in=KEYS).defer("clip"):
        budget = int(min(minutes, minutes_left()) * 60)
        todo = list(waiting(voice)[:limit]) if budget >= 120 else []
        if not todo:
            continue
        now = timezone.now()
        for s in todo:                                      # counted before it is tried: one that kills the reader must not come back for ever
            BookNarration.objects.get_or_create(summary=s, defaults={"voice": voice})
        BookNarration.objects.filter(summary__in=todo).update(tries=F("tries") + 1, tried_at=now)
        got, stopped = set(), ""
        try:
            for s, mp3, meta in make(voice, todo, budget):
                deliver(s, voice, mp3, meta)
                got.add(s.pk)
        except (NarratorError, requests.RequestException) as exc:
            stopped = str(exc)
            log.error("Narrator: %s", stopped)
        made += len(got)
        left = [s.pk for s in todo if s.pk not in got]
        if left:
            # Nothing is wrong with one there was no time for. When the reader stopped, the first one left is what it stopped on.
            free = left[1:] if stopped else left
            BookNarration.objects.filter(summary__in=free).update(tries=F("tries") - 1, tried_at=None)
        if stopped:
            return made, f"Read {made}. Stopped: {stopped}"
    return made, f"Read {made}."


# ---- the clip
def clean_clip(raw):
    """(mono WAV bytes, seconds) of whatever audio was given."""
    from .videostitch import ffmpeg_exe
    exe = ffmpeg_exe()
    if not exe:
        raise NarratorError("This server can't open audio files right now.")
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(raw)
        f.flush()
        r = subprocess.run([exe, "-v", "error", "-i", f.name, "-vn", "-ac", "1", "-ar", "24000", "-map_metadata", "-1", "-f", "wav", "-"],
                           capture_output=True, timeout=60)
    pcm = _pcm(r.stdout)
    seconds = len(pcm) / 48000
    if r.returncode or not pcm:
        raise NarratorError("That file couldn't be opened as audio. Try an MP3, WAV or M4A.")
    if not MIN_CLIP <= seconds <= MAX_CLIP:
        raise NarratorError(f"That clip is {seconds:.0f} seconds. Give {MIN_CLIP} to {MAX_CLIP} seconds of plain talking: one person, no music.")
    out = BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)
    return out.getvalue(), round(seconds, 1)


def _pcm(wav):
    """The samples of a WAV that ffmpeg wrote to a pipe, whose header says nothing useful about its length."""
    at = wav.find(b"data")
    return wav[at + 8:at + 8 + (len(wav) - at - 8) // 2 * 2] if at > 0 else b""


# ---- views
def _owner(user):
    from .views import is_owner
    return is_owner(user)


class HouseVoiceView(APIView):
    """The owner's control. GET how it stands · POST clip, mine · PATCH {on} · DELETE. Never returns the clip."""

    permission_classes = [IsAuthenticated]
    KEY = "corey"

    def _refuse(self, request):
        return None if _owner(request.user) else Response({"detail": "Only the platform owner can do that."}, status=status.HTTP_403_FORBIDDEN)

    def _state(self, request, http=status.HTTP_200_OK, **more):
        v = HouseVoice.objects.filter(key=self.KEY).defer("clip").first()
        ready = BookNarration.objects.filter(voice=v, voice_mark=v.mark).exclude(file="") if v else BookNarration.objects.none()
        last = ready.select_related("summary").order_by("-made_at").first()
        return Response({
            "who": KEYS[self.KEY], "min_seconds": MIN_CLIP, "max_seconds": MAX_CLIP, "max_mb": MAX_CLIP_MB,
            "voice": v and {"on": v.on, "seconds": v.seconds, "given_at": v.given_at},
            "ready": ready.count(), "hours": round((ready.aggregate(n=Sum("seconds"))["n"] or 0) / 3600, 1),
            "waiting": waiting(v).count() if v else BookSummary.objects.filter(worded(self.KEY)).count(),
            "gave_up": BookNarration.objects.filter(voice=v, tries__gte=TRIES).count() if v else 0,
            "why_not": why_not(), "last": last and {"book_key": last.summary.book_key, "minutes": last.summary.minutes, "made_at": last.made_at},
            "note": NOTE.format(who=KEYS[self.KEY]), **more}, status=http)

    def get(self, request):
        return self._refuse(request) or self._state(request)

    def post(self, request):
        bad = self._refuse(request)
        if bad:
            return bad
        if str(request.data.get("mine")).lower() not in ("true", "1", "yes"):
            return Response({"detail": "Tick that this is your own voice first. BookZ only ever uses a voice its owner gave."},
                            status=status.HTTP_400_BAD_REQUEST)
        f = request.FILES.get("clip")
        if not f or f.size > MAX_CLIP_MB * 1024 * 1024:
            return Response({"detail": f"Add an audio clip of up to {MAX_CLIP_MB} MB."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            clip, seconds = clean_clip(f.read())
        except (NarratorError, subprocess.SubprocessError, OSError) as exc:
            return Response({"detail": str(exc) if isinstance(exc, NarratorError) else "That file couldn't be opened as audio."},
                            status=status.HTTP_400_BAD_REQUEST)
        HouseVoice.objects.update_or_create(key=self.KEY, defaults={
            "clip": clip, "seconds": seconds, "mark": hashlib.sha256(clip).hexdigest()[:16], "on": True, "given_by": request.user,
            "given_at": timezone.now()})
        # A new clip is a new voice, so everything is read again. What is there stays playable to nobody until then.
        BookNarration.objects.filter(voice__key=self.KEY).update(tries=0, tried_at=None)
        return self._state(request, status.HTTP_201_CREATED)

    def patch(self, request):
        bad = self._refuse(request)
        if bad:
            return bad
        if not isinstance((request.data or {}).get("on"), bool):
            return Response({"detail": "Say on: true or on: false."}, status=status.HTTP_400_BAD_REQUEST)
        HouseVoice.objects.filter(key=self.KEY).update(on=request.data["on"])
        return self._state(request)

    def delete(self, request):
        bad = self._refuse(request)
        if bad:
            return bad
        HouseVoice.objects.filter(key=self.KEY).delete()
        return self._state(request)


class NarrationInView(APIView):
    """Where the cron hands a finished reading over. No sign-in: the ticket is the proof, and it fits one file."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        f = request.FILES.get("file")
        mp3 = f.read() if f and f.size <= MAX_MP3_MB * 1024 * 1024 else b""
        try:
            t = signing.loads(request.headers.get("X-Narration", ""), salt=SALT, max_age=900)
            ok = bool(mp3) and secrets.compare_digest(str(t["h"]), hashlib.sha256(mp3).hexdigest())
        except (signing.BadSignature, KeyError, TypeError):
            ok = False
        if not ok:
            return Response({"detail": "No."}, status=status.HTTP_403_FORBIDDEN)
        try:
            meta = json.loads(request.data.get("meta") or "{}")
            s = BookSummary.objects.get(pk=t["s"], owner=None)
            voice = _voice(s.voice)
            if not voice or voice.mark != meta.get("voice_mark"):
                raise NarratorError("That voice was changed or switched off while this was being read.")
            n = keep(s, voice, mp3, meta)
        except (BookSummary.DoesNotExist, NarratorError, ValueError, TypeError, AttributeError) as exc:
            return Response({"detail": str(exc)[:200]}, status=status.HTTP_409_CONFLICT)
        return Response({"id": n.pk}, status=status.HTTP_201_CREATED)


class NarrationFileView(APIView):
    """One reading's MP3, a part at a time when asked: without that a player can't jump to a chapter it hasn't loaded.

    No sign-in, because <audio src> can't send one. The name carries a random part, so only somebody who was given the
    address has it (the same as every other media address here)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk, filename):
        n = BookNarration.objects.filter(pk=pk).only("id", "file").first()
        if not n or not n.file or os.path.basename(n.file.name) != filename:
            return Response({"detail": "That reading isn't here."}, status=status.HTTP_404_NOT_FOUND)
        if not isinstance(n.file.storage, FileSystemStorage):
            return HttpResponseRedirect(n.file.url)
        try:
            size, f = n.file.storage.size(n.file.name), n.file.storage.open(n.file.name, "rb")
        except OSError:
            return Response({"detail": "That reading isn't here."}, status=status.HTTP_404_NOT_FOUND)
        return ranged(request, f, size, "audio/mpeg")


def ranged(request, f, size, kind):
    """The whole file, or the one stretch of it a `Range` header asked for."""
    a, b, part = 0, size - 1, False
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("Range", "").strip())
    if m and (m[1] or m[2]):
        if m[1]:
            a, b = int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1
        else:
            a = max(0, size - int(m[2]))
        if a > b or a >= size:
            f.close()
            r = Response(status=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE)
            r["Content-Range"] = f"bytes */{size}"
            return r
        part = True

    def body():
        left = b - a + 1
        with f:
            f.seek(a)
            while left > 0:
                piece = f.read(min(65536, left))
                if not piece:
                    return
                left -= len(piece)
                yield piece

    r = StreamingHttpResponse(body(), status=206 if part else 200, content_type=kind)
    r["Accept-Ranges"], r["Content-Length"], r["Cache-Control"] = "bytes", str(b - a + 1), "public, max-age=31536000, immutable"
    if part:
        r["Content-Range"] = f"bytes {a}-{b}/{size}"
    return r
