"""Reads text out in a recorded person's voice. This file runs INSIDE the voice container, never in Django.

`narrator.py` copies it into a container on Modal together with a job, or runs it on this machine for a check. It knows
nothing about members, books or the database: it gets a clip of somebody talking and some lines, and gives back one MP3
per piece, where each line starts in it, and what it had to do to get there.

    python narrator_render.py JOB_DIR MODEL_DIR
    JOB_DIR/job.json     {"voice": {...}, "items": [{"id": "7", "lines": [{"h": true, "t": "..."}]}], "budget": 1500}
    JOB_DIR/voice.wav    the clip. A full second of silence in the middle makes it two: how they talk, then how they sound
    JOB_DIR/7.mp3, 7.json, done.json     what it leaves behind, one piece at a time, so a cut-off run keeps what it finished

The engine is Chatterbox Turbo (Resemble AI, MIT). Left alone it says most sentences right and now and then swaps a word:
"stop asking how big your goal is" came out once as "START asking". So nothing is kept unheard. Every stretch is written
back down by a speech recogniser and compared with the text, and one that is wrong is said again with another seed.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("TQDM_DISABLE", "1")
RATE = 24000                  # what the engine makes
STRETCH = 230                 # characters said in one go: long enough to flow, short enough to stay on the text
TRIES = 5                     # at most, for one stretch; the best of them is kept
STEADY = .5                   # the engine's own .8 is livelier and blurs the small words
PACE, SLOWEST = 176, .86      # words a minute while talking, for a book; how far a quicker reading may be slowed to it
PAUSE = {"stretch": .38, "line": .8, "before_h": 1.1, "after_h": .75}
LOUDNESS, PEAK = -18.0, .84   # one voice, one channel: the usual level for spoken audio
# The average balance of ten people talking close to a good microphone: [hz, dB against their own 200 to 1000 Hz].
CLOSE = [[90, 9.0], [129, 6.1], [184, 7.0], [264, 4.7], [377, 5.5], [540, 3.7], [773, -5.6], [1106, -7.6], [1583, -10.8], [2265, -15.4],
         [3242, -19.1], [4639, -20.3], [6639, -25.0], [9500, -31.3]]
ENDS = re.compile(r"(?<=[.!?…])[\"”’')\]]?\s+(?=[\"“‘'(\[]?[A-Z0-9])")

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
        "eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


# ---- what is said (pure, tested without the engine)
def number(n):
    """A whole number in words."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (f"-{ONES[n % 10]}" if n % 10 else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            rest = n % size
            return f"{number(n // size)} {name}" + (f" {number(rest)}" if rest else "")


def year(n):
    if n % 1000 < 10 or not 1000 <= n < 2100:
        return number(n)
    a, b = divmod(n, 100)
    return f"{number(a)} " + ("hundred" if not b else f"oh {ONES[b]}" if b < 10 else number(b))


def ordinal(n):
    word = number(n)
    head, sep, last = word.rpartition("-") if "-" in word.split()[-1] else word.rpartition(" ")
    odd = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
    return head + sep + (odd.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th"))


def for_the_ear(text):
    """The words as they are said: figures in words, no symbols, and our own names the way people say them."""
    t = str(text).replace("’", "'").replace("‘", "'")
    t = re.sub(r"(?<=[a-z])Z(?![a-z])", "s", t)                       # BookZ is said "Books", ConnectZ "Connects"
    t = re.sub(r"\band/or\b", "or", t)
    whole = lambda s: int(s.replace(",", ""))                         # noqa: E731
    t = re.sub(r"\$(\d[\d,]*)\.(\d\d)\b", lambda m: f"{number(whole(m[1]))} dollars and {number(int(m[2]))} cents", t)
    t = re.sub(r"\$(\d[\d,]*)( (?:thousand|million|billion|trillion))?", lambda m: f"{number(whole(m[1]))}{m[2] or ''} dollars", t)
    t = re.sub(r"\b(1[1-9]|20)(\d)0s\b", lambda m: f"{number(int(m[1]))} " + ("hundreds" if m[2] == "0" else "tens" if m[2] == "1" else TENS[int(m[2])][:-1] + "ies"), t)
    t = re.sub(r"\b(\d[\d,]*)(?:st|nd|rd|th)\b", lambda m: ordinal(whole(m[1])), t)
    t = re.sub(r"(\d[\d,]*)\.(\d+)", lambda m: f"{number(whole(m[1]))} point " + " ".join(ONES[int(c)] for c in m[2]), t)
    t = re.sub(r"(?<!\d)(?<!\d,)(1\d\d\d|20\d\d)(?!,?\d)", lambda m: year(int(m[1])), t)
    t = re.sub(r"\d[\d,]*\d|\d", lambda m: number(whole(m[0])) if whole(m[0]) < 10**12 else m[0], t)
    for a, b in (("%", " percent"), ("&", " and "), ("—", ", "), ("–", ", "), ("…", "."), ("/", " or "), ("*", ""), ("_", " ")):
        t = t.replace(a, b)
    return re.sub(r"\s+([,.!?;:])", r"\1", re.sub(r"\s+", " ", t)).strip()


def stretches(text, most=STRETCH):
    """A line cut into pieces to say in one go: whole sentences together, a long one split at a comma or a space."""
    out = []
    for s in ENDS.split(text.strip()):
        while len(s) > most * 1.35:
            cut = max(s.rfind(c, int(most * .4), most) for c in ("; ", ": ", ", "))
            cut = cut + 1 if cut > 0 else s.rfind(" ", 0, most)
            if cut <= 0:
                break
            out.append(s[:cut].strip())
            s = s[cut:].strip()
        if out and len(out[-1]) + len(s) + 1 <= most and re.search(r"[.!?]\W*$", out[-1]):
            out[-1] += " " + s
        elif s:
            out.append(s)
    return out


SAME = {"okay": "ok", "gonna": "going to", "wanna": "want to", "cannot": "can not", "alright": "all right", "mr": "mister",
        "mrs": "missus", "dr": "doctor", "st": "saint", "vs": "versus", "grey": "gray", "towards": "toward", "till": "until"}


def words(text):
    """Text as bare words, so "it's 12%" heard as "It is twelve percent" is not called a mistake."""
    t = for_the_ear(text).lower().replace("-", " ")
    t = re.sub(r"\b(it|he|she|that|there|here|what|who|where|how|let)'s\b", r"\1 is", t).replace("let is", "let us")
    for a, b in (("won't", "will not"), ("can't", "can not"), ("n't", " not"), ("'re", " are"), ("'ve", " have"), ("'ll", " will"),
                 ("'d", " would"), ("i'm", "i am")):
        t = t.replace(a, b)
    return " ".join(SAME.get(w, w) for w in re.sub(r"[^a-z0-9 ]", "", t).split()).split()


def stem(w):
    return re.sub(r"(?<=[a-z]{2}[a-z])(?:es|ed|s|d)$", "", w)


def wrong(want, heard):
    """The share of the words that were changed, left out or added. "Asked for" said at an ordinary pace is heard as "ask
    for" by anybody, so a word that lost or gained only its ending counts for a fifth."""
    a, b = words(want), words(heard)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            change = 0 if x == y else .2 if stem(x) == stem(y) else 1
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + change)
    return row[-1] / max(1, len(a))


def better(a, b):
    """Of two tries at one stretch, whether `a` beats `b`: fewer wrong words first, then the closer voice."""
    return b is None or (round(a["wrong"], 3), -a["like"]) < (round(b["wrong"], 3), -b["like"])


def split(x, rate, gap=.8, least=5.2):
    """A clip cut at its first long dead silence into [how they talk, how they sound], or left whole. Only exact silence
    counts: a real pause in a room is never that."""
    start = None
    for i in range(len(x) + 1):
        if i < len(x) and x[i] == 0:
            start = i if start is None else start
        elif start is not None:
            if i - start >= gap * rate and start >= least * rate and len(x) - i >= least * rate:
                return [x[:start], x[i:]]
            start = None
    return [x]


# ---- the sound
class Reader:
    def __init__(self, job, models, voice):
        import librosa
        import numpy as np
        import torch
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
        self.np, self.torch, self.librosa, self.voice = np, torch, librosa, voice
        gpu = torch.cuda.is_available()
        self.device, self.kind = ("cuda", torch.float16) if gpu else ("cpu", torch.float32)
        plain = ChatterboxTurboTTS.norm_loudness        # under numpy 2 it comes back as float64, which the engine refuses
        ChatterboxTurboTTS.norm_loudness = lambda s, w, sr, target_lufs=-27: plain(s, w, sr, target_lufs).astype(np.float32)
        self.tts = ChatterboxTurboTTS.from_local(str(models / "turbo"), self.device)
        self.ears = WhisperForConditionalGeneration.from_pretrained(str(models / "ears"), dtype=self.kind).to(self.device).eval()
        self.ear = WhisperProcessor.from_pretrained(str(models / "ears"))
        self._learn(job)
        self.print = self.tts.conds.t3.speaker_emb.reshape(-1).float().cpu().numpy()

    def _learn(self, job):
        """Take the voice from the clip. The engine learns two things from it: how somebody talks (their pace, how clearly they
        say things) and how they sound. One recording is rarely the best at both, so a clip may hold one for each."""
        import soundfile as sf
        x, sr = sf.read(str(job / "voice.wav"), dtype="float32", always_2d=True)
        for i, part in enumerate(split(x[:, 0], sr)):
            sf.write(str(job / f"part{i}.wav"), part, sr)
            self.tts.prepare_conditionals(str(job / f"part{i}.wav"))
            if i == 0:
                talks = self.tts.conds.t3
        talks.speaker_emb = self.tts.conds.t3.speaker_emb
        self.tts.conds.t3 = talks

    def _tone(self, x):
        """Bring the sound's overall balance most of the way to a voice close to a good microphone. A clip recorded across a
        room makes a voice that sounds like it is across a room; this gives the clearness back and leaves the voice alone."""
        from scipy.signal import fftconvolve, firwin2, welch
        np = self.np
        f, p = welch(x, RATE, nperseg=4096)
        level = 10 * np.log10(p + 1e-14)
        level -= level[(f >= 200) & (f < 1000)].mean()
        hz, want = np.array(CLOSE).T
        now = np.array([level[(f >= h / 1.26) & (f <= h * 1.26)].mean() for h in hz])
        db = np.clip(.8 * (want - now), -9, 9)
        db[hz < 250] = np.minimum(db[hz < 250], 3)          # a higher voice has little down there but rumble
        db[hz < 120] = np.minimum(db[hz < 120], 0)
        h = firwin2(1023, [0, *(hz / (RATE / 2)), 1], 10 ** (np.concatenate([db[:1], db, db[-1:]]) / 20))
        return fftconvolve(x, h)[len(h) // 2:][:len(x)]

    def _hear(self, x16):
        """What somebody listening would write down."""
        with self.torch.inference_mode():
            mel = self.ear(x16, sampling_rate=16000, return_tensors="pt").input_features.to(self.device, self.kind)
            ids = self.ears.generate(mel, language="en", task="transcribe", max_new_tokens=220)
        return self.ear.batch_decode(ids, skip_special_tokens=True)[0].strip()

    def _say(self, text, seed):
        self.torch.manual_seed(seed)
        with self.torch.inference_mode():
            x = self.tts.generate(text, temperature=STEADY).squeeze(0).cpu().numpy().astype(self.np.float32)
        x = self._trim(x)
        x16 = self.librosa.resample(x, orig_sr=RATE, target_sr=16000)
        heard = self._hear(x16)
        v = self.tts.ve.embeds_from_wavs([x16], sample_rate=16000).reshape(-1)
        like = float(v @ self.print / (self.np.linalg.norm(v) * self.np.linalg.norm(self.print) + 1e-9))
        return {"x": x, "heard": heard, "wrong": wrong(text, heard), "like": like}

    def _trim(self, x):
        np = self.np
        k = int(.01 * RATE)
        e = np.sqrt((x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1)) if len(x) >= k else np.zeros(1)
        loud = np.flatnonzero(e > max(e.max() * .03, 1e-4))
        if not len(loud):
            return x
        x = x[max(0, loud[0] * k - int(.03 * RATE)):min(len(x), (loud[-1] + 1) * k + int(.09 * RATE))].copy()
        f = min(int(.01 * RATE), len(x) // 2)
        ramp = np.linspace(0, 1, f)
        x[:f] *= ramp
        x[-f:] *= ramp[::-1]
        talk = np.sqrt((x ** 2).mean())
        return x * (.08 / talk) if talk > 1e-5 else x

    def read(self, lines, stop_at):
        """(sound, where each line starts, report), or None when the time ran out part way through."""
        np, out, at, starts, n, talking = self.np, [], 0, [], 0, 0
        report = {"stretches": 0, "redone": 0, "unsure": [], "like": 1.0}

        def add(x):
            nonlocal at
            out.append(x)
            at += len(x)

        for i, line in enumerate(lines):
            if i:
                add(np.zeros(int(RATE * (PAUSE["before_h"] if line.get("h") else PAUSE["after_h"] if lines[i - 1].get("h") else PAUSE["line"])), np.float32))
            starts.append(round(at / RATE, 2))
            for j, text in enumerate(stretches(for_the_ear(line["t"]))):
                if time.time() > stop_at:
                    return None
                best = None
                for t in range(int(self.voice.get("tries") or TRIES)):
                    got = self._say(text, 1000 * n + t + int(self.voice.get("seed", 7)))
                    print(f"  line {i} try {t + 1}: {100 * got['wrong']:.0f}% wrong, {got['like']:.2f} like, {len(got['x']) / RATE:.1f}s"
                          + (f" -- wanted: {text} -- heard: {got['heard']}" if got["wrong"] else ""), flush=True)
                    if better(got, best):
                        best = got
                    if best["wrong"] < .02 and (best["like"] >= .7 or len(best["x"]) < 2.5 * RATE):
                        break                              # a voice can't be told from a word or two, so a heading isn't judged on it
                n += 1
                report["stretches"] += 1
                report["redone"] += bool(t)
                report["like"] = round(min(report["like"], best["like"]), 3)
                if best["wrong"] > .12:
                    report["unsure"].append({"line": i, "want": text, "heard": best["heard"]})
                if j:
                    add(np.zeros(int(RATE * PAUSE["stretch"]), np.float32))
                add(best["x"])
                talking += len(best["x"]) / RATE
        x = np.concatenate(out)
        x = self._tone(x)
        import pyloudnorm
        x = x * 10 ** ((LOUDNESS - pyloudnorm.Meter(RATE).integrated_loudness(x)) / 20)
        over = np.abs(x) > PEAK * .8                      # round the few loudest peaks off instead of turning everything down
        x[over] = np.sign(x[over]) * (PEAK * .8 + PEAK * .2 * np.tanh((np.abs(x[over]) - PEAK * .8) / (PEAK * .2)))
        report["words"] = sum(len(words(line["t"])) for line in lines)
        slow = report["slow"] = round(min(1, max(SLOWEST, PACE / (report["words"] / talking * 60))), 3)
        report["seconds"] = round(len(x) / RATE / slow, 2)
        return x.astype(np.float32), [round(s / slow, 2) for s in starts], report


def mp3(x, path, slow=1):
    """One channel at a steady rate, so a jump to a second lands on that second. `slow` changes the pace and not the pitch."""
    import numpy as np
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af", f"atempo={slow}", "-c:a", "libmp3lame",
                    "-b:a", "56k", "-map_metadata", "-1", str(path)], input=pcm, check=True)


def main(job, models):
    t0 = time.time()
    spec = json.loads((job / "job.json").read_text())
    stop_at = t0 + float(spec.get("budget") or 3600)
    reader = Reader(job, models, spec["voice"])
    done = []
    for item in spec["items"]:
        t = time.time()
        got = reader.read(item["lines"], stop_at)
        if not got:
            break
        x, starts, report = got
        report["took"] = round(time.time() - t, 1)
        mp3(x, job / f"{item['id']}.mp3", report["slow"])
        (job / f"{item['id']}.json").write_text(json.dumps({"starts": starts, **report}))
        done.append(item["id"])
        print(f"read {item['id']}: {report['seconds']}s of speech in {report['took']}s, {report['redone']} redone", flush=True)
    (job / "done.json").write_text(json.dumps({"done": done, "took": round(time.time() - t0, 1)}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
