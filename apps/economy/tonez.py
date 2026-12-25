"""Presets: a member saves a setting under a name and uses it anywhere — one ceiling PER KIND.

Kinds (`KINDS`): a track TONE and a track FX chain (both a DAW effect chain), and a MASTER (Mix
ConnectZ's mastering settings). Corey: presets of each type get the same numbers, so saving FX never
impedes on tones — each kind counts on its own against the tier's `tone_presets` (3 / 6 / 12).

Corey: let members save tone presets, with the tier numbers, so they can make voice presets of
their own. A preset is the chain a DAW track already carries — EQ, compressor, delay, reverb, filter,
gain — so a vocal sound dialled in once in Arsenal is one tap away on the next track, in Witchcraft,
on another device. Nothing is rendered here and nothing is charged; it is a saved setting.

What the server owns is the part that has to hold: whose it is, how many the tier keeps
(`tone_presets`: Free 3, Premium 6, StatZ 12) and that a stored chain is the right SHAPE.
The parameter RANGES are the client's (`src/daw/plugins.js cleanInserts` clamps every value as a
preset is applied), because they are properties of the effects, which live there; a second copy of
every range here is the drift this repo keeps writing about. So this keeps: a known effect type,
on/off, and finite numbers under that effect's own parameter names — nothing else gets stored.

Nobody loses a preset when the ceiling moves: over it, every preset stays usable, renamable and
deletable; only adding a NEW one is refused, with the number.
"""
import math
import re

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import TonePreset

# The effects a chain may hold, and each one's parameter names (mirrors src/daw/plugins.js PLUGINS).
PARAMS = {
    "eq": ("lowGain", "lowFreq", "midGain", "midFreq", "midQ", "highGain", "highFreq"),
    "comp": ("threshold", "ratio", "attack", "release", "knee", "makeup"),
    "delay": ("time", "sync", "feedback", "mix"),
    "reverb": ("decay", "predelay", "mix"),
    "filter": ("mode", "freq", "q", "slope"),
    "gain": ("db",),
    # StatZ's plugin-grade effects (mirrors the `statz: true` entries of PLUGINS). A chain keeps them so a StatZ
    # member's vocal chain survives being saved; whether a member may ADD one is the screen's gate, as it is for a
    # track, and a preset applied without the plan is refused there, not here.
    "saturate": ("drive", "tone", "mix"),
    "chorus": ("rate", "depth", "mix"),
    "deess": ("freq", "threshold", "ratio"),
    "limiter": ("drive", "ceiling", "release"),
    "glue": ("threshold", "ratio", "attack", "release", "makeup", "mix"),
    "proverb": ("type", "decay", "predelay", "damp", "width", "mix"),
    "prodelay": ("time", "sync", "offset", "pingpong", "feedback", "lowcut", "highcut", "drive", "wobble", "mix"),
    "widen": ("width",),
    "duck": ("threshold", "ratio", "attack", "release", "depth"),
    # The effects that hold something besides their numbers: a formula's text, a split's chains, the Grid's patch.
    "formula": ("a", "b", "mix"),
    "split": ("mix", *(f"{k}{n}" for k in ("level", "pan") for n in "ABCD"), "low", "high"),
    "grid": ("level",),
}
MAX_INSERTS = 8
MAX_CHAINS, MAX_PATCH, MAX_DEPTH = 4, 6, 3          # the engine's own bounds (src/daw/plugins.js)
MAX_NESTED = 64                                     # effects in one preset, however they are nested
MAX_EXPR = 200
MAX_MODS, MAX_STEPS = 4, 16
# An EQ's bands ride beside its params: how many is the tier's (`eq_bands`, said on the screen, applied there),
# the engine's own bound is MAX_BANDS, and each band is a known type with finite numbers. A preset keeps every
# band it was saved with, like a member over a ceiling keeps what they have.
# The cuts and the notch are the band types the frontend draws (src/eqbands.js). A cut keeps its slope (12 or 24 dB/oct).
BAND_TYPES = ("lowshelf", "peaking", "highshelf", "highpass", "lowpass", "notch")
BAND_KEYS = ("f", "gain", "q", "slope")
MAX_BANDS = 32


def clean_bands(raw):
    out = []
    for b in raw if isinstance(raw, list) else []:
        if not isinstance(b, dict) or b.get("type") not in BAND_TYPES:
            continue
        band = {"type": b["type"]}
        for k in BAND_KEYS:
            try:
                v = float(b.get(k))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                band[k] = v
        if "f" in band:
            out.append(band)
        if len(out) >= MAX_BANDS:
            break
    return out
NAME_MAX = 60
NOTE_MAX = 200
WHO = "Your presets are yours: they follow you to every DAW and every device. Nobody else sees them."


def _numbers(given, names):
    out = {}
    for k in names:
        try:
            v = float(given.get(k))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            out[k] = v
    return out


def clean_mods(raw):
    """What moves an effect's settings by itself: an LFO, steps, a track's loudness, its hits. The SHAPE only, like everything here."""
    out = []
    for m in raw if isinstance(raw, list) else []:
        if not isinstance(m, dict) or not m.get("p"):
            continue
        row = {k: str(m[k])[:40] for k in ("id", "p", "kind", "shape", "src") if isinstance(m.get(k), str)}
        row.update(_numbers(m, ("depth", "beats", "rise", "fall")))
        row.update({k: True for k in ("glide", "oct") if m.get(k) is True})
        if isinstance(m.get("steps"), list):
            row["steps"] = [float(v) for v in m["steps"][:MAX_STEPS] if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
        out.append(row)
    return out[:MAX_MODS]


def clean_chain(raw, depth=0, room=None):
    """The chain as stored: known effects only, on/off, finite numbers under their own names, and what an effect holds inside it.
    `room` is how many more effects this preset may hold, counted across every level of it."""
    room = room if room is not None else [MAX_NESTED]
    out = []
    for ins in raw if isinstance(raw, list) else []:
        if not isinstance(ins, dict) or ins.get("type") not in PARAMS or room[0] <= 0 or len(out) >= MAX_INSERTS:
            continue
        kind = ins["type"]
        if kind == "split" and depth >= MAX_DEPTH:
            continue
        room[0] -= 1
        given = ins.get("params") if isinstance(ins.get("params"), dict) else {}
        row = {"type": kind, "on": ins.get("on") is not False, "params": _numbers(given, PARAMS[kind])}
        if kind == "eq" and isinstance(ins.get("bands"), list):
            row["bands"] = clean_bands(ins["bands"])
        if kind == "formula" and isinstance(ins.get("expr"), str):
            row["expr"] = ins["expr"][:MAX_EXPR]
        if kind == "split":
            row["chains"] = [clean_chain(c, depth + 1, room) for c in (ins.get("chains") if isinstance(ins.get("chains"), list) else [])[:MAX_CHAINS]]
            if ins.get("way") in ("bands", "ms"):
                row["way"] = ins["way"]
            if isinstance(ins.get("strip"), list):
                row["strip"] = [{k: True for k in ("mute", "solo") if isinstance(x, dict) and x.get(k) is True} for x in ins["strip"][:MAX_CHAINS]]
        if kind == "grid":
            row["patch"] = []
            for m in (ins.get("patch") if isinstance(ins.get("patch"), list) else [])[:MAX_PATCH]:
                inside = [] if not isinstance(m, dict) or m.get("type") in ("grid", "split", "duck") else clean_chain([m], depth + 1, room)
                if inside:
                    row["patch"].append({**inside[0], "id": str(m.get("id") or "")[:40], "from": str(m.get("from") or "in")[:40], "out": m.get("out") is True})
        mods = clean_mods(ins.get("mods"))
        if mods:
            row["mods"] = mods
        # StatZ's blend: how much of the effect is heard against the untouched sound. Kept only when it is not
        # the full 100, so a chain saved before it existed reads exactly as it did.
        amt = _numbers(ins, ("amount",)).get("amount", 100.0)
        if amt < 100:
            row["amount"] = max(0.0, amt)
        out.append(row)
    return out


def clean_master(raw):
    """A mastering preset is Mix ConnectZ's settings, kept by the same rule as a saved master."""
    from .mixz import clean_settings
    out = clean_settings(raw)
    for k in ("bitDepth", "dither", "format", "kbps", "exportRate"):   # export choices are not the sound
        out.pop(k, None)
    return out


STRIP_SPEEDS = ("fast", "medium", "slow")


def clean_strip(raw):
    """A TrackZ channel strip (Mix ConnectZ): its low cut, its EQ bands and its compressor. The SHAPE is
    kept here; the ranges are strip.js's (`cleanStrip` clamps as a preset is applied), same rule as a chain.
    Empty when nothing in it is a number, so a blank strip cannot be saved as a preset."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    try:
        hp = float(raw.get("hp"))
        if math.isfinite(hp):
            out["hp"] = hp
    except (TypeError, ValueError):
        pass
    if isinstance(raw.get("bands"), list):
        out["bands"] = clean_bands(raw["bands"])
    c = raw.get("comp")
    if isinstance(c, dict):
        comp = {"on": c.get("on") is True}
        for k in ("thresholdDb", "ratio", "makeupDb"):
            try:
                v = float(c.get(k))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                comp[k] = v
        if c.get("speed") in STRIP_SPEEDS:
            comp["speed"] = c["speed"]
        out["comp"] = comp
    return out if (out.get("bands") or "hp" in out or out.get("comp")) else {}


# A VST3 plugin preset: the plugin's own saved state (the base64 blob the Windows app's host returns), kept
# under the plugin's id. The blob is opaque — only that plugin can read it — so the server keeps its SHAPE
# (base64, a size bound) and nothing about what is inside. Counted PER PLUGIN: a member's compressor and
# their EQ each get the tier's number, the way a plugin's own preset browser belongs to that plugin.
VST_STATE_MAX = 400_000          # characters of base64 (~300 KB); a heavy plugin's state is well under this
_B64 = re.compile(r"^[A-Za-z0-9+/=]+$")
_UID = re.compile(r"^[A-Za-z0-9]{8,64}$")


def clean_vst(raw):
    if not isinstance(raw, dict):
        return {}
    uid = str(raw.get("uid") or "").strip()
    state = "".join(str(raw.get("state") or "").split())
    if not _UID.match(uid) or not state or len(state) > VST_STATE_MAX or not _B64.match(state):
        return {}
    def clip(k):
        return " ".join(str(raw.get(k) or "").split())[:80]
    return {"uid": uid, "plugin": clip("plugin"), "vendor": clip("vendor"), "state": state}


SYNTH_KEYS = {"name", "oscs", "sub", "noise", "filter", "amp", "env2", "lfo1", "lfo2", "mods", "fx", "gain", "voices"}
SYNTH_MAX_JSON = 8000
SYNTH_MAX_DEPTH = 4


def _synth_clean(v, depth=0):
    """Plain JSON only: finite numbers, short strings, booleans, bounded lists and dicts. The SHAPE is kept here and the
    RANGES are the synth's (src/daw/synth/patch.js `cleanPatch` clamps whatever is stored when a patch is loaded)."""
    if depth > SYNTH_MAX_DEPTH:
        return None
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return v if v == v and abs(v) < 1e9 else 0
    if isinstance(v, str):
        return v[:40]
    if isinstance(v, list):
        return [_synth_clean(x, depth + 1) for x in v[:16]]
    if isinstance(v, dict):
        return {str(k)[:24]: _synth_clean(x, depth + 1) for k, x in list(v.items())[:24]}
    return None


def clean_synth(raw):
    """A synth patch (the DAW's synth engine). Empty when it holds no oscillators, so a blank cannot be saved."""
    import json
    if not isinstance(raw, dict) or not isinstance(raw.get("oscs"), list) or not raw["oscs"]:
        return {}
    out = {k: _synth_clean(v) for k, v in raw.items() if k in SYNTH_KEYS}
    return out if len(json.dumps(out)) <= SYNTH_MAX_JSON else {}


# Each kind: what it is called on screen, and how its stored value is cleaned. A new kind is one row.
KINDS = {
    "tone": {"label": "Track tone", "clean": clean_chain},
    "fx": {"label": "Track FX", "clean": clean_chain},
    "master": {"label": "Mastering", "clean": clean_master},
    "strip": {"label": "Channel strip", "clean": clean_strip},
    "vst": {"label": "Plugin", "clean": clean_vst, "per_plugin": True},
    "synth": {"label": "Synth patch", "clean": clean_synth},
}


def _in_scope(rows, kind, chain):
    """The rows one ceiling counts: the whole kind, or — for a plugin preset — that plugin's own."""
    same = [p for p in rows if p.kind == kind]
    if KINDS[kind].get("per_plugin"):
        return [p for p in same if isinstance(p.chain, dict) and p.chain.get("uid") == chain.get("uid")]
    return same


def cap_for(user):
    from .catalog import limits_for
    from .models import membership_for
    return limits_for(membership_for(user).tier).get("tone_presets")


def _row(p):
    return {"id": p.id, "kind": p.kind, "name": p.name, "note": p.note, "chain": p.chain, "updated_at": p.updated_at.isoformat()}


def _state(user):
    rows = list(TonePreset.objects.filter(owner=user))
    cap = cap_for(user)
    from .catalog import limits_for
    kinds = {}
    for k, spec in KINDS.items():
        n = sum(1 for p in rows if p.kind == k)
        kinds[k] = {"label": spec["label"], "count": n, "full": cap is not None and n >= cap and not spec.get("per_plugin")}
    plugins = {}
    for p in rows:
        if p.kind == "vst" and isinstance(p.chain, dict) and p.chain.get("uid"):
            plugins[p.chain["uid"]] = plugins.get(p.chain["uid"], 0) + 1
    return {"presets": [_row(p) for p in rows], "kinds": kinds, "limit": cap, "per_kind": True, "per_plugin": plugins,
            "who": WHO, "cost": "Free",
            "ladder": {t: limits_for(t)["tone_presets"] for t in ("free", "premium", "statz")}}


class ToneZView(APIView):
    """GET your presets and the ceiling; POST {name, chain, note?, id?} saves one (an id updates it)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_state(request.user))

    def post(self, request):
        d = request.data or {}
        name = " ".join(str(d.get("name") or "").split())[:NAME_MAX]
        if not name:
            return Response({"detail": "Give the preset a name, like “My vocal”."}, status=status.HTTP_400_BAD_REQUEST)
        kind = str(d.get("kind") or "tone")
        if kind not in KINDS:
            return Response({"detail": "Save it as a track tone, track FX, mastering, channel strip or plugin preset."}, status=status.HTTP_400_BAD_REQUEST)
        chain = KINDS[kind]["clean"](d.get("chain"))
        if not chain:
            return Response({"detail": "There's nothing to save yet: add an effect first." if kind not in ("master", "vst", "synth")
                             else "There are no settings to save yet."}, status=status.HTTP_400_BAD_REQUEST)
        note = " ".join(str(d.get("note") or "").split())[:NOTE_MAX]
        mine = _in_scope(list(TonePreset.objects.filter(owner=request.user, kind=kind)), kind, chain)
        existing = None
        if d.get("id"):
            existing = TonePreset.objects.filter(owner=request.user, pk=d.get("id")).first()
            if existing is None:
                return Response({"detail": "That preset isn't yours, or was deleted."}, status=status.HTTP_404_NOT_FOUND)
            if kind == "vst" and (not isinstance(existing.chain, dict) or existing.chain.get("uid") != chain["uid"]):
                return Response({"detail": "A preset belongs to the plugin it was saved from — save this as a new one instead."},
                                status=status.HTTP_400_BAD_REQUEST)
            if existing.kind != kind:
                return Response({"detail": "A preset keeps its kind — save this as a new one instead."},
                                status=status.HTTP_400_BAD_REQUEST)
        if any(p.name.lower() == name.lower() and (existing is None or p.pk != existing.pk) for p in mine):
            return Response({"detail": f"You already have a preset called “{name}”. Pick another name, or update that one."},
                            status=status.HTTP_409_CONFLICT)
        if existing is None:
            cap = cap_for(request.user)
            if cap is not None and len(mine) >= cap:
                from .catalog import higher_tiers_keep, limits_for
                from .models import membership_for
                words = higher_tiers_keep(lambda t: limits_for(t)["tone_presets"], membership_for(request.user).tier)
                scope = " for this plugin" if KINDS[kind].get("per_plugin") else ""
                return Response({"detail": f"Your plan keeps {cap} {KINDS[kind]['label'].lower()} presets{scope}. "
                                           "Update or delete one to make room"
                                           + (f", or upgrade ({words})." if words else "."),
                                 "limit": cap},
                                status=status.HTTP_403_FORBIDDEN)
            existing = TonePreset(owner=request.user)
        existing.kind, existing.name, existing.chain, existing.note = kind, name, chain, note
        existing.save()
        return Response({"preset": _row(existing), **_state(request.user)}, status=status.HTTP_201_CREATED)


class ToneZDetailView(APIView):
    """DELETE one of your presets."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        n, _ = TonePreset.objects.filter(owner=request.user, pk=pk).delete()
        if not n:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(_state(request.user))
