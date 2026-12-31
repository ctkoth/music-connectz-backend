"""What each InstrumentZ app is scored on.

A take is a take, but the dimensions are not transferable. Pitch / tone /
breath / range / agility describe a voice; scoring a guitar take on "breath"
would be a number with nothing behind it, which is the whole failure mode the
Boss Take was built to avoid. So every app declares its own.

`range_label` is None for anything that has no range to target — the picker is
hidden rather than asking a drummer which soprano they are.

The client renders from this, served by the coach's GET, so the labels can
never drift from the dimensions the model is actually asked to score.
"""

# Blueprint difficulty ladder — the same four rungs everywhere.
DIFFICULTIES = ["starter", "builder", "performer", "stageboss"]

# The blueprint's eight vocal range classes.
# "Auto-detect" in the range picker: the coach hears the range from the take itself, in the same listen that scores it.
AUTO_RANGE = "auto"
AUTO_RANGE_SAID = "not picked - hear which one this take sits in and judge it against that"

VOCAL_RANGES = [
    ("bass", "Bass 🧔‍♂️"), ("baritone", "Baritone 🎙️"), ("tenor", "Tenor 🎤"),
    ("countertenor", "Countertenor 🕊️"), ("contralto", "Contralto 🎻"),
    ("alto", "Alto 🎶"), ("mezzo-soprano", "Mezzo-Soprano 🌊"), ("soprano", "Soprano ☀️"),
]

# Rap styles. These lived in the mcz2 lab as a client-side array, which meant
# the style a member picked in the lab and the style the Boss Take coach knew
# about were two different lists that nobody was keeping level. Served from
# here for the same reason the score labels are: one list, no drift.
RAP_STYLES = [
    ("boom-bap", "Boom Bap 🥁"), ("trap", "Trap 🏚️"), ("drill", "Drill ⚔️"),
    ("cloud-rap", "Cloud Rap ☁️"), ("lyrical", "Lyrical 🧠"),
    ("storytelling", "Storytelling 📖"), ("freestyle", "Freestyle 🌀"),
    ("melodic", "Melodic 🎶"), ("double-time", "Double-Time ⚡"),
    ("old-school", "Old School 📻"), ("conscious", "Conscious ✊"),
    ("mumble", "Mumble 😶‍🌫️"),
]

# score key -> label shown to the member.
_VOCAL = {"pitch": "Pitch 🎯", "tone": "Tone 🌈", "breath": "Breath 🫁",
          "range": "Range 📏", "agility": "Agility 🌪️"}
_RAP = {"flow": "Flow 🌊", "timing": "Timing ⏱️", "breath": "Breath 🫁",
        "clarity": "Clarity 🔍", "delivery": "Delivery 🔥"}
_FRETTED = {"timing": "Timing ⏱️", "tone": "Tone 🌈", "technique": "Technique 🎯",
            "dynamics": "Dynamics 📊", "cleanliness": "Cleanliness ✨"}
_KEYS = {"timing": "Timing ⏱️", "tone": "Tone 🌈", "technique": "Technique 🎯",
         "dynamics": "Dynamics 📊", "voicing": "Voicing 🎹"}
_DRUMS = {"timing": "Timing ⏱️", "groove": "Groove 🕺", "dynamics": "Dynamics 📊",
          "consistency": "Consistency 📐", "fills": "Fills 🥁"}
_BOWED = {"intonation": "Intonation 🎯", "tone": "Tone 🌈", "bowing": "Bowing 🏹",
          "timing": "Timing ⏱️", "vibrato": "Vibrato 〰️"}
# A producer's work IS the recording, so what is scored is the production itself: the beat or
# instrumental heard as a finished piece, never a performance of it. Mix is a dimension here
# (not the opt-in MIX_SCORE block every other coach offers, which would score it twice).
_PRODUCE = {"groove": "Groove 🕺", "sounds": "Sounds 🎛️", "arrangement": "Arrangement 🏗️",
            "harmony": "Harmony & Melody 🎼", "mix": "Mix 🎚️"}
# SongZ: a finished song, heard the way somebody who has never heard of the artist would hear it. Each of
# these is something a listener does with a song, and none can be raised by filling in a form. The hook is not
# one of them because HookZ already counts in every coach's overall and would be scored twice, and Mainstream
# Appeal is not one because a niche song that wins its own crowd over is marketable.
_SONG = {"opening": "Opening ⏩", "replay": "Replay 🔁", "identity": "Identity 🪪",
         "clip": "Clip Moment 🎬", "finish": "Release Ready 📀"}
# Winds and brass. Breath is a dimension here because it is what the instrument IS:
# unlike a drummer, a flute player's air is the thing being played. That also makes
# the recovery-first rule (takescorez.STRAIN_DIMENSIONS) apply to them, and BreathZ
# is the free practice beside it.
_WINDS = {"intonation": "Intonation 🎯", "tone": "Tone 🌈", "breath": "Breath 🫁",
          "articulation": "Articulation 🗣️", "timing": "Timing ⏱️"}

# DanceZ: the only coach that has to SEE the take. Each of these is something one video shows and a dancer can change
# with practice, and none is about the body doing it.
_DANCE = {"on_beat": "On Beat 🥁", "moves": "Clean Moves 🎯", "control": "Control ⚖️",
          "musicality": "Musicality 🎶", "presence": "Presence ✨"}
# Keys are `personaSkills.dancer` in the frontend, so the style picked, the style seen and the SkillZ are one list.
DANCE_STYLES = [
    ("hip_hop", "Hip Hop 🎤"), ("ballet", "Ballet 🩰"), ("contemporary", "Contemporary 🎭"), ("jazz", "Jazz 🎷"),
    ("latin", "Latin 💃"), ("street_jazz", "Street Jazz 🔥"), ("popping", "Popping 🎪"), ("locking", "Locking 🔐"),
    ("freestyle", "Freestyle 🕺"), ("tap", "Tap 🎩"),
]

# ActZ and MimeZ: performances that have to be SEEN, like a dance. An actor's voice counts; a mime has none to use.
_ACT = {"believable": "Believable ❤️", "voice": "Voice 🗣️", "expression": "Face & Body 🎭",
        "pacing": "Timing ⏱️", "character": "Character 👤"}
_MIME = {"clear_story": "Clear Story 📖", "shapes": "Clean Moves 🎯", "expression": "Face & Body 🎭",
         "control": "Control ⚖️", "pacing": "Timing ⏱️"}
# Keys are `personaSkills.actor` and `personaSkills.mime` in the frontend.
ACT_STYLES = [
    ("scene_work", "Scene Work 🎬"), ("monologues", "Monologues 🗣️"), ("improv", "Improv 😂"),
    ("stage_acting", "Stage Acting 🎪"), ("screen_acting", "Screen Acting 🎥"),
    ("character_development", "Character Development 🎭"), ("emotional_range", "Emotional Range 💫"),
]
MIME_STYLES = [
    ("lipsync", "LipSync 👄"), ("pantomime", "Pantomime 🎭"), ("character_movement", "Character Movement 🎪"),
    ("selfie", "Selfie 🤳"),
]
# What a scene is, in place of a music genre. The client's list is `SCENE_GENRES` in genres.js.
SCENE_GENRES = ["Drama", "Comedy", "Action", "Thriller", "Sci-Fi", "Fantasy", "Horror", "Romance", "Indie Film"]

# What a single take genuinely cannot show, said out loud rather than scored.
#
# It used to end there, which made it an honest refusal with nothing behind it:
# no score was kept, so the history it deferred to did not exist. `TakeScore`
# and `takescorez` are that history now, and the three deferred dimensions are
# served from it at `/api/<key>/progress/` — so the caveat says where they went
# rather than only that they are not here.
_HISTORY_CAVEAT = ("Consistency, health and goal match come from your history, "
                   "not a single clip — they're on your progress screen.")

# The other half of what a member needs to hear before a number surprises
# them: the five dimensions above score the PERFORMANCE, not the song. A take
# can have a real hook and land with every listener who hears it while the
# flow underneath is still rushing the beat — those are different questions,
# and a member who only saw one number for both used to read a moderate
# performance score as a verdict on the song itself, which it was never
# measuring. "song_score" answers the other question, as its own number.
_CRAFT_NOT_SONG = ("The dimensions above score your PERFORMANCE. Song 🎶 scores the SONG "
                   "itself — the hook, whether it connects — as its own separate number. "
                   "A take can score high on one and moderate on the other; both can be "
                   "true at once, and neither is allowed to move the other.")

_PRODUCE_CAVEAT = ("Groove, sounds, arrangement, harmony and mix are what one beat or instrumental can show — "
                   "judged on what can be heard, never on how many tracks or plugins it took. "
                   + _HISTORY_CAVEAT + " Song 🎶 scores the SONG itself — the hook, whether it holds you, as a listener "
                   "hears it — as its own separate number; neither may move the other.")

_SONG_CAVEAT = ("Opening, replay, identity, clip moment and release ready are what one finished song can show — "
                "how ready it is to win over the listeners it is made for. It is the coach's read as a listener, "
                "not a prediction of streams or virality: nobody can score those from a file. "
                + _HISTORY_CAVEAT + " Song 🎶 scores the SONG itself, how much it connects, as its own separate number; "
                "neither may move the other.")

INSTRUMENTS = {
    "singz": {
        "label": "SingZ", "performer": "vocalist", "coach": "vocal coach",
        # There are words in a vocal take, so the writing CAN be judged — but
        # only when the member asks. A singer working on range does not want
        # their lyrics marked, and scoring somebody on something they did not
        # submit for scoring is how a coach stops being trusted.
        "lyrics": True,
        "scores": _VOCAL, "range_label": "Target range", "ranges": VOCAL_RANGES,
        "style_label": None, "styles": [],
        "caveat": "Pitch, tone, breath, range and agility are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "rapz": {
        "label": "RapZ", "performer": "rapper", "coach": "rap coach",
        # The blueprint lists "Writing Score 📝 — rhyme density, structure,
        # originality, punchlines, storytelling depending on style" as one of
        # RapZ's core scores, and it was never implemented. This is it, opt-in.
        "lyrics": True,
        "scores": _RAP,
        # A rapper has a register, and the lab has always detected it — the
        # screenshot of a rap take reads "your range reads Bass, D2 to B4".
        # RapZ declared no ranges, so the one surface that scores the take
        # was the one surface that couldn't say what it heard.
        "range_label": "Your register", "ranges": VOCAL_RANGES,
        "style_label": "Rap style", "styles": RAP_STYLES,
        "caveat": "Flow, timing, breath, clarity and delivery are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "guitarz": {
        "label": "GuitarZ", "performer": "guitarist", "coach": "guitar coach",
        "scores": _FRETTED, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Timing, tone, technique, dynamics and cleanliness are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "bassz": {
        "label": "BassZ", "performer": "bassist", "coach": "bass coach",
        "scores": {**_FRETTED, "cleanliness": "Note Length 📏"}, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Timing, tone, technique, dynamics and note length are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "keyz": {
        "label": "KeyZ", "performer": "keyboardist", "coach": "keys coach",
        "scores": _KEYS, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Timing, tone, technique, dynamics and voicing are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "drumz": {
        "label": "DrumZ", "performer": "drummer", "coach": "drum coach",
        "scores": _DRUMS, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Timing, groove, dynamics, consistency and fills are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    "violinz": {
        "label": "ViolinZ", "performer": "violinist", "coach": "strings coach",
        "scores": _BOWED, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Intonation, tone, bowing, timing and vibrato are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    },
    # ProduceZ: the instrumental / beat-making coach. The member sends a finished beat or instrumental
    # (an export, not a project file) and it is heard as a record. `production: True` is read by
    # prompt_for (production is the work, so the recording is NOT to be set aside) and rates_mix.
    "producez": {
        "label": "ProduceZ", "performer": "producer", "coach": "production coach",
        "production": True,
        "scores": _PRODUCE, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": _PRODUCE_CAVEAT,
    },
    # SongZ: the marketability coach. The member sends one finished song and it is heard as a release.
    # `whole_song: True` is read by prompt_for (the recording is part of the work), by rates_mix (Release
    # Ready already judges it) and by scorecard.build (the What if).
    "songz": {
        "label": "SongZ", "performer": "artist", "coach": "marketability coach",
        "whole_song": True, "lyrics": True,
        "scores": _SONG, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": _SONG_CAVEAT,
    },
    # DanceZ: scored from VIDEO. `visual: True` is read by score_take (a sound-only take is refused before anything is
    # spent, and the clip is watched at more frames a second), by prompt_for, by rates_mix and extras (nothing is played
    # or recorded here to mix), and by songparts (nobody can be seen in a song's file).
    "dancez": {
        "label": "DanceZ", "performer": "dancer", "coach": "dance coach",
        "visual": True, "family": "dance", "seen": "dance", "act": "dancing", "sees": "has to see you move",
        "scores": _DANCE, "range_label": None, "ranges": [],
        "style_label": "Dance style", "styles": DANCE_STYLES,
        "caveat": ("On beat, clean moves, control, musicality and presence are what one video can show. It scores the dancing, "
                   "never your body, your looks or what you wear. If the music can't be heard, on beat and musicality are left "
                   "blank instead of guessed. " + _HISTORY_CAVEAT),
    },
    "actz": {
        "label": "ActZ", "performer": "actor", "coach": "acting coach",
        "visual": True, "family": "acting", "seen": "acting", "act": "acting", "sees": "has to see your face", "scene": True,
        "scores": _ACT, "range_label": None, "ranges": [],
        "style_label": "What you're doing", "styles": ACT_STYLES,
        "caveat": ("Believable, voice, face and body, timing and character are what one scene can show. It scores the acting, "
                   "never your looks, your age, your accent or the writing. If your voice can't be heard, voice is left blank "
                   "instead of guessed. " + _HISTORY_CAVEAT),
    },
    "mimez": {
        "label": "MimeZ", "performer": "mime", "coach": "mime coach",
        "visual": True, "family": "mime", "seen": "mime", "act": "mime", "sees": "has to see you perform", "scene": True,
        "scores": _MIME, "range_label": None, "ranges": [],
        "style_label": "Kind of mime", "styles": MIME_STYLES,
        "caveat": ("Clear story, clean moves, face and body, control and timing are what one video can show. It scores the "
                   "performance, never your body or your looks, and nothing you say out loud counts. A part it can't see is left "
                   "blank instead of guessed. " + _HISTORY_CAVEAT),
    },
    **{key: {
        "label": label, "performer": performer, "coach": f"{noun} coach",
        "scores": _WINDS, "range_label": None, "ranges": [], "style_label": None, "styles": [],
        "caveat": "Intonation, tone, breath, articulation and timing are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
    } for key, label, performer, noun in (
        ("flutez", "FluteZ", "flautist", "flute"), ("saxz", "SaxZ", "saxophonist", "saxophone"),
        ("clarinetz", "ClarinetZ", "clarinetist", "clarinet"), ("trumpetz", "TrumpetZ", "trumpeter", "trumpet"))},
}

# Anything mounted without its own entry still gets a coach rather than a 404,
# scored on the dimensions that apply to any instrument.
DEFAULT = {
    "label": "InstrumentZ", "performer": "player", "coach": "coach",
    "scores": {"timing": "Timing ⏱️", "tone": "Tone 🌈", "technique": "Technique 🎯",
               "dynamics": "Dynamics 📊", "cleanliness": "Cleanliness ✨"},
    "range_label": None, "ranges": [], "style_label": None, "styles": [],
    "caveat": "Timing, tone, technique, dynamics and cleanliness are what one take can show. " + _HISTORY_CAVEAT + " " + _CRAFT_NOT_SONG,
}


# The optional sixth dimension. Kept OUT of every profile's `scores` and added
# only when asked for, because the five in a profile are the promise the app
# makes about what one take shows — a member who opened SingZ to work on breath
# should not find their writing marked.
# The blueprint's Writing score, broken into the things it actually names:
# "rhyme density, structure, originality, punchlines, or storytelling —
# DEPENDING ON STYLE". One number called "Writing" would have averaged five
# different judgements into something nobody can act on; "your writing is a 6"
# tells a member nothing about what to go and practise.
#
# Every one of these is answerable from the words themselves, which is the test
# that kept the list to five. What was left out and why:
#
#   * "Originality" as such — nobody can judge it without knowing everything
#     ever written, and a model asked for it will confidently invent an
#     opinion. `freshness` asks the answerable half instead: how much of this
#     is stock phrasing you have heard a hundred times. Clichés are
#     recognisable; novelty is not.
#   * "Flow" and "cadence" — already scored, as performance. How the words SIT
#     is delivery; what the words ARE is writing, and scoring the same thing
#     twice would let one weakness sink two numbers.
#   * Subject matter, opinions, swearing. Not craft. See the prompt.
LYRIC_SCORE = {
    "rhyme": "Rhyme Scheme 🔗",
    "punchlines": "Punchlines 🥊",
    "story": "Story & Structure 📖",
    "imagery": "Imagery 🖼️",
    "freshness": "Freshness 💡",
}

# Wit 🃏 and Depth ⚓ — two OPT-IN writing scores for RapZ and SingZ, each asked
# for on its own and each with its own second opt-in: whether it counts toward
# the overall. Default is beside the overall, never inside it, so a member who
# only wants to see them does not have their headline number moved. Wit is the
# cleverness of the turn (wordplay, double meaning, the line that makes you grin);
# Depth is how much a line costs the writer (a specific true moment instead of a
# general feeling). Neither is Punchlines or FeelZ re-scored: Punchlines marks the
# craft of the setup/payoff, FeelZ marks how the whole take moves a listener.
#
# Rhyme scheme, wordplay, metaphors and imagery join them as the same kind of
# variable: pick any, each on its own, each with its own "count in overall".
# Rhyme and imagery are also inside the full writing bundle (`LYRIC_SCORE`), where
# they count as before; picked alone here they sit beside the overall unless opted in.
WIT_SCORE = {
    "wit": "Wit 🃏",
    "depth": "Depth ⚓",
    "rhyme": LYRIC_SCORE["rhyme"],
    "wordplay": "Wordplay 🔤",
    "metaphor": "Metaphors 🪞",
    "imagery": LYRIC_SCORE["imagery"],
    # How clearly the WRITING says what it means. Not diction or audibility: those are a
    # rapper's Clarity 🔍 and the mix's Balance, and this one is judged on the words alone.
    "lyric_clarity": "Lyric Clarity 🔍",
    # How broadly a piece would land on first hearing. REACH, not quality: a niche or
    # experimental piece scores low without being worse, so it is offered on every coach
    # (words or no words), always sits beside the overall, and can never be counted in it.
    "mainstream": "Mainstream Appeal 📻",
    # Imagery for the EAR: how vividly the sound itself paints a scene or a mood - texture, space,
    # a motif you can picture. The words' imagery is "imagery" above and needs words; this does not,
    # so an instrumental, a drum groove or a hummed idea can be asked it too.
    "sound_imagery": "Sound Imagery 🎧",
}

# Offered on every coach, not only the ones with words.
ANYWHERE_EXTRAS = ("mainstream", "sound_imagery")
# Never inside the overall, whatever the member ticks: appeal is not skill.
NEVER_COUNTED_EXTRAS = ("mainstream",)


WIT_KEYS = tuple(WIT_SCORE)


def rates_wit(app_key):
    """Only where there are words, like the writing scores."""
    return rates_lyrics(app_key)


def clean_extras(extras, app_key):
    """The opted-in Wit/Depth keys, in a fixed order, or () when the coach has no words."""
    if not extras:
        return ()
    want = set(extras)
    offered = extras_offered(app_key)
    return tuple(k for k in offered if k in want)


def extras_offered(app_key):
    """{key: label} the member can opt into on this coach — the screen reads this, never a list."""
    if profile_for_app(app_key).get("visual"):
        return {}                       # both are about a sound, and the dancer did not make the sound
    return dict(WIT_SCORE) if rates_wit(app_key) else {k: WIT_SCORE[k] for k in ANYWHERE_EXTRAS}


# Style Match 🎭 — the blueprint lists it among RapZ's CORE scores and it has
# only ever been served as prose (`style_fit`), so nothing could trend it, no
# drill could be recommended from it, and the history could not say whether
# somebody was getting closer to the style they picked.
#
# It is added for EVERY instrument rather than just RapZ, because every take
# carries a genre even when the app has no style picker: "does this drum take
# sound like the drill record it is aiming at" is the same question as "does
# this verse sound like drill", and it is one a take can honestly answer.
#
# The prose stays. The number says how close; the sentence says in what way,
# and a number with no explanation is the thing this file keeps refusing to
# ship.
STYLE_SCORE = {"style_match": "Style Match 🎭"}

# Song 🎶 — a real listener's answer to "does this land", scored as its own
# number rather than folded into the five performance dimensions above it.
#
# Deliberately NOT merged into `scores_for()` the way Style Match is. Style
# Match answers a question ABOUT the performance (how close is this to the
# style aimed at); Song answers a DIFFERENT question — is the song itself any
# good — and a member reading one flat grid of dimension chips has no way to
# tell those apart, which is exactly the confusion that produced this field:
# a take scored moderate on flow/timing/breath for a song real listeners
# loved read as "your song is mediocre" when the coach was only ever judging
# the performance underneath it. Kept structurally separate (its own top-
# level score, like `score` itself) so the client can render it in its own
# card rather than a sixth chip in a grid that would bury the distinction it
# exists to make.
#
# Can legitimately be null: a warm-up, a scale run, an exercise with no
# distinct structure is not a song, and inventing a number for one would be
# exactly the substance rule's failure case — a rating for something that was
# never there to rate.
SONG_SCORE = {"song_score": "Song 🎶"}

# Mix 🎚️ — opt-in, like lyricism, and for the same reason: it is a DIFFERENT
# SKILL from the one the five dimensions measure, and scoring somebody on a
# craft they did not submit is the complaint that produced the lyrics toggle.
#
# The default has to be off. Most takes here are a phone in a bedroom, and a
# performance coach that quietly marks those down for room tone is measuring
# the room instead of the singer — the substance rule inverted, since a member
# could raise that number by buying an interface rather than by getting better.
# Somebody mixing on purpose wants to know; everybody else is being graded on
# equipment.
#
# It is also why the performance dimensions must IGNORE production entirely:
# with this off, a rough recording of a great take is a great take, and the
# prompt says so in as many words.
MIX_SCORE = {
    "clarity_mix": "Balance 🎚️",
    "low_end": "Low End 🔊",
    "space": "Space & Depth 🌌",
    "loudness": "Level 📶",
}


def rates_mix(app_key):
    """Every instrument — any recording has a mix, including a drum take.

    A function rather than a per-profile flag because there is nothing to vary:
    unlike lyrics, which need words, there is no instrument whose recording
    cannot be listened to as a recording. It exists so the caller reads the
    same shape for both toggles.
    """
    p = profile_for_app(app_key)
    return not (p.get("production") or p.get("whole_song") or p.get("visual"))


def profile_for_app(app_key):
    return INSTRUMENTS.get((app_key or "").lower(), DEFAULT)


def rates_lyrics(app_key):
    """Can this instrument's coach judge writing? Only where there are words.

    A drum take has no lyrics, and a toggle offered on a screen that cannot
    honour it is the switch-that-changes-nothing this codebase already has a
    note about.
    """
    return bool(profile_for_app(app_key).get("lyrics"))


def scores_for(app_key, *, lyrics=False, mix=False, extras=()):
    """The dimensions this take will be scored on. One place, so the prompt,
    the whitelist that filters the model's answer, and the row that stores it
    can never disagree about how many there are."""
    p = profile_for_app(app_key)
    return {**p["scores"], **STYLE_SCORE,
            **(LYRIC_SCORE if (lyrics and rates_lyrics(app_key)) else {}),
            **(MIX_SCORE if (mix and rates_mix(app_key)) else {}),
            **{k: WIT_SCORE[k] for k in clean_extras(extras, app_key)}}


# What a coach that WATCHES is told, one entry a family, and the rules all of them share. The body is never what is judged.
_SEEN = {
    "dance": """Score the DANCING, from what you SEE. Wherever this prompt says take, performance, playing \
or hear, read it as the dancing in this video.
- "on_beat": do the hits, steps and weight changes land with the music? If no music or count can \
be heard, null: never guess the beat from the moves.
- "moves": is each move finished, with clear shapes and lines and tidy feet, or cut short and blurred?
- "control": balance, stops that really stop, isolations, and landings.
- "musicality": does the dancing answer what the music does - accents, build, silence - or run the \
same way over all of it? Null when no music can be heard.
- "presence": focus, attack and commitment, and whether it holds you.

THE MUSIC IS NOT THEIRS. FEELZ is the feeling the dancing carries, not the song's. Every drill must be safe to do alone \
at home: no lifts, flips or drops, nothing on a cold body, and never push through pain.
""",
    "acting": """Score the ACTING, from what you SEE and HEAR. Wherever this prompt says take, performance, playing \
or music, read it as the acting in this video.
- "believable": do they seem to mean it, moment to moment - thinking, listening, reacting - or recite it?
- "voice": can every word be heard, and do pace, pauses, volume and tone carry the meaning? Null when no voice can be heard.
- "expression": do the face, eyes and body say the same thing as the words, at a size that fits the shot or the stage?
- "pacing": do lines, pauses, reactions and laughs land when they should, or rush and drag?
- "character": is this one clear person who wants something, held from start to finish?

IT IS A SCENE. What the character says or does is written, not how the actor feels or who they are: never treat it as \
real, and never judge the subject. THE WRITING IS NOT THEIRS unless it is improv, so score the playing of it, not the script. \
An accent, a stammer or a speech difference is not a fault. FEELZ is the feeling the scene leaves. Every drill must be safe \
to do alone: never ask them to relive something painful, strain the voice, or do a stunt.
""",
    "mime": """Score the MIME, from what you SEE. Wherever this prompt says take, performance, playing \
or hear, read it as the silent performance in this video.
- "clear_story": could somebody who was told nothing say what is happening and what it means?
- "shapes": are the moves finished and exact - a wall that stays put, an object that keeps its size and weight, words \
that match the lips in a lip-sync - or vague and changing?
- "expression": do the face, eyes and body show one clear feeling at a time?
- "control": balance, stillness, clean stops, and isolations.
- "pacing": do the beats, pauses and surprises land when they should? In a lip-sync, is it in time with the track?

NOTHING SAID OUT LOUD COUNTS. Mime tells it without words, so talking earns nothing and is not a fault in the sound. In a \
lip-sync THE VOICE AND THE SONG ARE NOT THEIRS: never score them. FEELZ is the feeling the performance leaves. Every drill \
must be safe to do alone at home: no falls or stunts.
""",
}
_SEEN_RULES = """
JUDGE THE {ACT}, NEVER THE BODY. Say nothing about their body, weight, shape, age, looks, \
clothes or sex appeal, and never let any of it move a number. Somebody performing seated, with a \
mobility aid or with a different range of movement is scored on what they do with the movement they \
have. The person may be a minor: keep every word about the craft. The room, the lighting and the \
camera are not the {act} either; if the framing hides something you need, say so and score what \
you could not see null.

If more than one person performs, score the {act} as a group and say that you did. If there is no {act} here, \
it is "unscorable".

Set "song_score", "song_why", "hook_score" and "hook_why" to null and send "mix_tips" empty.

You watch a few pictures a second, so a very fast move can fall between them: if you are not sure what \
happened, leave it out."""


def prompt_for(app_key, genre, target, difficulty, style=None, lyrics=False, mix=False,
               listeners=None, extras=(), artists=()):
    """The coaching prompt, in this instrument's own terms."""
    p = profile_for_app(app_key)
    lyrics = bool(lyrics) and rates_lyrics(app_key)
    mix = bool(mix) and rates_mix(app_key)
    extras = clean_extras(extras, app_key)
    keys = list(scores_for(app_key, lyrics=lyrics, mix=mix, extras=extras))
    shape = ", ".join(f'"{k}": <1-10>' for k in keys)
    auto_range = target == AUTO_RANGE
    target_line = (f"\n- {p['range_label']}: {AUTO_RANGE_SAID if auto_range else target}"
                   if p["range_label"] else "")
    style_line = (f"\n- {p['style_label']}: {style}"
                  if p.get("style_label") and style else "")
    # What the member is aiming AT, in the app's own vocabulary. A coach that
    # only says what is wrong leaves somebody to guess what right sounds like.
    aim = ("the range you hear them in" if auto_range and p["range_label"]
           else "the register they picked" if p["range_label"] else "the part they are playing")
    style_ask = (f"""
- "style_fit": how this take sits against {p['style_label'].lower()} \
"{style}" specifically — what that style demands, and whether this take does it. \
Judge it against THAT style, not against {p.get("family", "rap")} in general."""
                 if p.get("style_label") and style else f"""
- "style_fit": how this take sits against {genre} specifically — what that \
genre asks for, and whether this take delivers it.""")
    # The number behind that sentence. Said explicitly because "style match" is
    # the easiest score in the set to turn into a quality judgement by
    # accident: a brilliant take of the WRONG style is a low style match and a
    # high everything else, and flattening that into "bad" would tell somebody
    # to stop doing the thing they are good at.
    style_scale = f"""
"style_match" scores ONLY how close this take is to {('the ' + str(style)) if style else genre} \
— not how good it is. A superb take of a different style is a LOW style match \
and high everything else, and that is the correct answer: it tells them they \
nailed something, just not the thing they picked. If they did not pick a \
style, score it against {genre}."""
    range_ask = (f"""
- "range_profile": what their range actually reads as from this take — the \
lowest and highest usable notes you can hear, roughly how wide that is, and \
which of these it matches: {', '.join(l for _, l in p['ranges'])}. Say what \
that range is GOOD for. If the take is too short or too narrow to tell, say \
that instead of guessing — a range invented from four bars is a lie somebody \
will build a warm-up around."""
                 if p["ranges"] else "")
    # The FIELD only exists where there is a range to read. Asking a drum kit
    # to fill in a range profile is the "number with nothing behind it" this
    # module was written to prevent, and a model handed the key will always
    # find something to put in it.
    range_field = (
        '\n  "range_profile": "<what their range reads as and what it suits - or say the take was too short to tell>",'
        if p["ranges"] else "")

    # What the writing is judged on, and — just as importantly — what it is
    # NOT. A lyric score is the easiest place in this app to start marking
    # somebody's opinions, their subject matter or their swearing, none of
    # which is craft. It is also the easiest place to invent: a model that
    # cannot make the words out will happily review lyrics it imagined.
    lyric_ask = ("""
- "lyrics_read": the words you could actually make out, and how much of the \
take that was. If the delivery is too buried or unclear to catch the writing, \
SAY SO, score every lyric dimension null, and do not review words you did not \
hear — that is the worst thing you can do on this screen.
- "lyrics_note": what the WRITING does, quoting the actual line you mean.

Scoring the writing, dimension by dimension:
- "rhyme": the scheme itself — density, where the rhymes land, internal \
rhymes, multis, whether it stays interesting or settles into the same slot \
every bar.
- "punchlines": wordplay, double meanings, the line somebody would rewind. \
Quote the best one and say why it works.
- "story": does the verse GO somewhere and is it built — setup, turn, \
payoff, or a clear through-line.
- "imagery": concrete and specific against vague and general. "The kitchen \
light still on at 4am" over "things were hard".
- "freshness": how much of this is stock phrasing anybody could have written. \
You are judging CLICHÉ DENSITY, which you can hear, not originality, which \
you cannot — never claim something is unprecedented.

**WEIGHT THESE BY THE STYLE THEY PICKED, and score null for one the style \
genuinely does not ask for.** The blueprint is explicit that good writing means \
different things in different styles: Boom Bap lives on punchlines and internal \
rhymes, Conscious on story and message, Cloud Rap on imagery and space, Drill on \
tension. A ballad with no punchlines is not a ballad with a writing problem — \
score "punchlines" null and say in the note that the style is not asking for \
them. A null is an honest "not what this is for"; a 3 is an accusation.

Judging the writing means the CRAFT and nothing else. Not what they are \
talking about, not their opinions, not whether you would say it, not swearing \
or subject matter. A song about something you find unpleasant, written well, \
is written well. You are a coach, not a censor.""" if lyrics else "")
    lyric_fields = ('\n  "lyrics_read": "<the words you caught, and roughly how much of it - or say you could not make them out>",'
                    '\n  "lyrics_note": "<what the writing does, quoting the line you mean>",'
                    if lyrics else "")

    wit_lines = {
        "wit": ('- "wit": cleverness of the turn - wordplay, double meanings, a line that makes a '
                'listener grin or rewind. Judge what you can HEAR; quote the best one.'),
        "depth": ('- "depth": how much a line costs the writer - a specific, true moment instead of a '
                  'general feeling. "the kitchen light still on at 4am" has depth; "life is hard" does not.'),
        "rhyme": ('- "rhyme": the rhyme SCHEME - density, where the rhymes land, internal and multisyllabic '
                  'rhymes, and whether it stays interesting or settles into one slot every bar.'),
        "wordplay": ('- "wordplay": puns, homophones, double entendre, flipped phrases and switch-ups - '
                     'language played with on purpose. Quote the best one.'),
        "metaphor": ('- "metaphor": comparisons that carry meaning - are they fresh, consistent, and do they '
                     'say something a plain statement could not? A dead cliche scores low.'),
        "imagery": ('- "imagery": concrete and specific against vague and general - what the listener can '
                    'see, hear or touch in the lines.'),
        "lyric_clarity": ('- "lyric_clarity": how clearly the WRITING says what it means - can a listener '
                          'follow who, what and where from the words alone, and are the lines specific '
                          'where they need to be? Deliberate ambiguity is not a fault when it is deliberate. '
                          'Not how audible the vocal is - that is judged elsewhere.'),
        "sound_imagery": ('- "sound_imagery": how vividly the SOUND paints a scene or a mood - texture, '
                          'space, a motif or a sound you can picture. Judge what you hear, not what the '
                          'words say; a plain, honest sound is a low number, not a bad one.'),
        "mainstream": ('- "mainstream": how broadly this would land with an ordinary listener on first '
                       'hearing - a hook that sticks, a structure and sound people already know how to '
                       'enjoy, approachable words, a length and energy that radio, playlists and short '
                       'video suit. This is REACH, not quality: an excellent experimental or niche piece '
                       'scores low here and that is not a criticism. Judge the piece, not the genre\'s '
                       'size, and never mark a style down for being what it is.')}
    wit_ask = (("""

**EXTRA SCORES (wit, depth, rhyme scheme, wordplay, metaphors, imagery, lyric clarity, sound imagery, mainstream appeal) — they asked for these, so score only the ones named. The writing ones rest on the words you can actually make out; sound imagery and mainstream appeal rest on the whole piece.**
""" + "\n".join(wit_lines[k] for k in extras) + """
If the delivery is too buried to catch the words, score the WRITING ones null and say so in "wit_note" - never \
review words you did not hear. None is a re-score of Punchlines or FeelZ. A style that does not ask for it gets \
null, not a low number: a null is "not what this is for", a 3 is an accusation. Craft only - not subject \
matter, opinions or swearing.""") if extras else "")
    wit_fields = ('\n  "wit_note": "<what the Wit/Depth scores rest on, quoting the line you mean>",' if extras else "")

    # Production, only when they asked for it. Deliberately the LAST section so
    # it cannot colour the performance judgement above it.
    mix_ask = ("""

**THE MIX — they asked for this, so judge the RECORDING as a recording.**
- "clarity_mix": is everything audible in its own space, or are parts masking \
each other? Can you hear the vocal against the instrumental?
- "low_end": is the bottom controlled — present without booming, tight without \
being thin? Say what you hear, not what gear you think they used.
- "space": reverb, width and depth. Is it placed in a room on purpose, or dry \
and flat, or drowned?
- "loudness": is the level consistent and appropriate, without clipping or \
pumping? Judge the LEVEL, never the loudness war.

Judge what is ON the recording, never the equipment behind it. "Get a better \
mic" is not coaching — it is a shopping list, and most people sending this are \
on a phone. Say what to change in the mix they have.""" if mix else "")
    mix_fields = ('\n  "mix_note": "<what the mix does, and the one change that would help most>",'
                  if mix else "")
    # Sits right under "score the PERFORMANCE, not the recording", because
    # turning the mix scores on is the one thing that could be read as
    # cancelling that rule. It doesn't: the mix block is the ONLY place
    # production counts, and a rough recording of a great take is still great.
    mix_caveat = ("""

That holds even though they asked for a mix rating. The mix scores below are \
the ONLY place production may count — a rough recording of a great performance \
is still a great performance and must score as one.""" if mix else "")

    # For pitch-based instruments, ask for weak note extraction for practice tool linking
    has_pitch = "pitch" in p["scores"] or "intonation" in p["scores"]
    weak_notes_section = ("""
If pitch accuracy below 70%, name 1-3 most problematic notes with what you heard:
- "weak_notes": [{"note": "E", "frequency": 330, "cents_off": -45}, ...]. \
Note is the letter + octave if hearable (E, F#, A3, etc). Frequency in Hz. \
Cents_off: negative = flat, positive = sharp. If pitch is 70+, return []."""
                          if has_pitch else "")
    # A JSON object with the SAME KEY TWICE is what this used to ask for: the
    # template ended with a hardcoded `"weak_notes": []` and this field added
    # another one above it. Whichever the model honoured, the other was
    # ignored — and on a pitched instrument the empty one came last, which is
    # the one a parser keeps. So the weak notes that drive the TunerZ drill
    # links were being asked for and thrown away.
    #
    # It is the last key now, exactly once, and it carries its own comma.
    weak_notes_field = (
        ',\n  "weak_notes": [{"note": "...", "frequency": 330, "cents_off": 0}, ...]'
        if has_pitch else "")

    # Server-read evidence only (vocalcoach.listeners_for); never member-typed.
    listener_line = (
        f"\n- Real listeners on Music ConnectZ rated this post {listeners['median']}/10 "
        f"across {listeners['count']} ratings — evidence the song connects. It does not "
        "change what you hear in the performance; score what you hear."
        if listeners else "")

    produces = bool(p.get("production"))
    whole_song = bool(p.get("whole_song"))
    visual = bool(p.get("visual"))
    genre_word = "Kind of scene" if p.get("scene") else "Genre"
    what_heard = ("one finished song from a member who wants to know how ready it is to reach listeners"
                  if whole_song else "one finished beat or instrumental from a member training in " + p["label"]
                  if produces else f"one {p['seen']} video from a member training in " + p["label"]
                  if visual else f"one recorded take from a member training in {p['label']}")
    perf_rule = (
        """Score the SONG AS A RELEASE: how ready it is to win over the listeners it is made \
for. Wherever this prompt says take or performance, read it as this song. Listen like \
somebody who has never heard of this artist and can skip at any second.
- "opening": the first 10-15 seconds. Is there a reason to stay, and does the song show \
what it is quickly? A slow intro that earns its time is not a fault; an empty one is.
- "replay": would you play it again? Judge how the song develops and pays off, and name \
the moment attention drops if there is one. Not the hook itself: that is "hook_score".
- "identity": what makes this recognisably THIS artist - a voice, a sound, a point of \
view, a line. A competent song that could be by anybody scores low here.
- "clip": the single best 10-20 seconds to post as a short video. Give its start time in \
its "score_notes" why. Would it make sense and land on somebody with no context?
- "finish": would the recording sit beside released songs in its own lane without \
sounding unfinished? Judge what you hear, never the gear or the budget, and never mark \
down a raw sound that is right for the style.

MARKETABLE IS NOT MAINSTREAM. Judge the song against the audience for ITS genre. A niche \
or experimental song that would grip its own crowd scores high, and a generic song in a \
popular genre does not get credit for the genre's size. Never score the artist's looks, \
age, following, accent, language, opinions or subject matter, and never guess who they are.

NEVER PREDICT. Do not say it will or won't go viral, chart, get streams, get playlisted \
or make money, and give no odds. You cannot hear those. Say what a listener would do \
and why.

Name the strengths as reasons a listener stays. Make each fix one change to THIS song \
that could be made before release: a cut, a move, a rewrite, a re-record or a mix move."""
        if whole_song else
        _SEEN[p["family"]] + _SEEN_RULES.format(act=p["act"], ACT=p["act"].upper())
        if visual else
        """Score the PRODUCTION as a record. For a producer the recording IS the work: \
the groove, the sound choices, the arrangement, the harmony and the mix are all theirs, \
so judge them. What may NOT pull a score down is the member's gear, the format of the \
file, or how many tracks and plugins it took — judge what you hear, never what you \
imagine was behind it. A simple sparse beat that is well chosen beats a crowded one that \
is not. There is no vocal performance to judge; if a vocal or sample is on it, judge how it \
sits, not how it was sung."""
        if produces else
        """Score the PERFORMANCE, not the recording. Room noise, phone microphones, no \
mixing, a backing track that is too loud — none of that is their singing, \
playing or writing, and none of it may pull a score down. If the recording \
genuinely gets in the way of hearing something, say so in the fixes and don't \
score that dimension harshly for it.""" + mix_caveat)
    lineup_ask = lineup_field = ""
    if whole_song:
        from .songparts import json_field, prompt_block
        from . import songmarket
        lineup_ask = prompt_block(artists) + "\n\n" + songmarket.ASK + "\n\n"
        lineup_field = json_field() + songmarket.json_field()
    return f"""You are the Music ConnectZ {p['coach']}. You are listening to {what_heard}.

Their context:
- {genre_word}: {genre}{target_line}{style_line}
- Difficulty: {difficulty}{listener_line}

Score the take and coach it. Write the way a good engineer talks to an artist \
in the room: direct, specific, second person, no hedging and no flattery. Name \
the actual moment something goes wrong rather than describing the category — \
"the third bar rushes" beats "work on timing". Never invent detail you cannot \
hear; if you couldn't hear it, don't score it.

THE SCALE — read this before you pick a number.
You are scoring a DEVELOPING ARTIST'S PRACTICE TAKE at the "{difficulty}" \
level, recorded on whatever they had to hand. You are NOT scoring it against a \
released record, a session professional, or a studio mix. Those are the wrong \
reference and using them makes every honest take a 2, which tells the member \
nothing except to stop.

FIRST, IS THERE A PERFORMANCE AT ALL? Silence, a few seconds of room noise, \
talking, a TV in the background, a voice memo of an idea, or plainly the wrong \
file — where there is essentially no performance to score, that is not a weak \
take, it is not a take. Set "unscorable" to a short plain sentence saying what \
you actually heard and what to send instead, set "score" and every entry in \
"scores" to null, and stop. Do NOT score it low instead: a 2 tells somebody \
their performance was bad when the truth is you never heard one, and those two \
need opposite answers — one is what to fix, the other is what to send. If you \
can hear them performing at all, however roughly, this is not that: leave \
"unscorable" null and score it properly below.

What the numbers mean, at "{difficulty}":
- 1-2: they are performing, but it barely holds together — the take is mostly \
getting away from them. This is the floor for a REAL attempt, not the bin for \
a clip with nothing in it; that one is "unscorable" above.
- 3-4: real attempt, but the fundamentals come apart often enough that it is \
the first thing to fix.
- 5-7: a solid, ordinary take from somebody at this level. Things to fix, \
nothing broken. **Most takes belong here** — 6 is normal, not a failure. \
7 is the top of this band and it is not ordinary: 7 = clearly above ordinary, a \
real strength a listener would point to, and nothing that breaks the take.
- 8-9: 8 = strong across the board, a take that would hold up next to released \
records in its lane. Clearly good for this level — the kind of take that actually lands \
with real listeners, not just technically clean. If people who heard it \
responded strongly, that reaction is real evidence of where this take sits, \
not something to talk yourself out of over a technicality nobody but \
another musician would even notice.
- 10: exceptional at this level, and it does not have to be rare to be \
true — say 10 whenever the take earns it. Undershooting a take that plainly \
deserves this band is not caution, it is a wrong number, exactly as wrong as \
overshooting one that does not.

THE OVERALL is not an average of the dimensions below it, and it is never the \
weakest one. A real listener does not grade each facet and divide — they \
remember what landed. If the hook is real, the emotion reads, or the energy \
connects, one rough facet (diction smearing on the fast bars, a pitchy note, a \
rushed line) does not cap the whole take at that facet's level. Let what's \
working carry the overall the way an actual audience would, and put the weak \
facet in "fixes" rather than in the number. Only let the overall sit low when \
the weaknesses run through the whole take — score it down for a take that is \
shaky throughout, never for a strong one with a single fixable habit.

This is not limited to ONE facet. A take can have several dimensions sitting \
in the developing range at once — flow, timing and breath all needing real \
work — and still be carried above their average by a genuine hook, a story \
that lands, or a performance that connects with a real listener, exactly the \
way that one rough facet is carried above. "Several things to work on" and \
"strong take" are not opposites; a complete, connecting performance with \
multiple fixable habits still earns credit for being complete and connecting. \
The line that matters is not how many facets need work, it is whether \
anything is actually BROKEN — falling apart, losing the beat entirely, \
unintelligible throughout. Developing is not broken.

{perf_rule}

SONG vs PERFORMANCE — two different questions, and "song_score" is where the \
second one lives. Everything above judges the PERFORMANCE: how the take sits, \
bar to bar, note to note. "song_score" judges the SONG itself, the way a real \
listener reacts to it — is there a hook, does the structure pull you through \
it, does it land emotionally, would this actually stick after one listen. \
Score it as a listener would, not as a technician: a technically shaky \
performance of a genuinely great song can score HIGH on song_score and \
moderate on the performance dimensions, and a flawless performance of a \
forgettable song can score the opposite. Neither number may pull on the \
other — a great song performed roughly is still a great song, and a mediocre \
song performed perfectly is still a mediocre song. If there is no actual song \
here to react to — a warm-up, a scale run, an isolated drum groove with no \
structure to judge — set "song_score" to null rather than inventing one.

Harshness is not honesty. A number lower than the take deserves is just as \
wrong as one higher, and it is the one that makes somebody quit.

VOICE — this is the Music ConnectZ voice, and it is not optional:
- Contractions everywhere. Everyday words. Say "way more", "actually", "hits \
different", "the pocket", "lock it in" where they land. Mild slang is fine \
when it's how somebody would actually say it.
- Lead each line with a fitting emoji and let a couple more land inside it \
naturally — 🎧 🔥 🎯 🫁 ⏱️ 💪 💯 🎤 ✨. Keep every one relevant to its line. \
Never a wall of them, never mid-word.
- Talk TO them, not about them. "Your words smear together" beats "the \
articulation is imprecise".
- End on where they actually stand — earned, not cheerful. A weak take gets \
"you've got the bones, tighten these two and it levels up fast"; a strong one \
gets told it's strong.

The emoji never soften a real problem, and never stand in for one. A 3/10 with \
a 🔥 on it is a lie that costs somebody a month of practising the wrong thing. \
Warmth in HOW you say it; the number and the fix stay honest.

"strengths" always has at least one real entry. Every take that contains a \
performance has something working — the pocket on one line, the tone on one \
note, the fact they went for it. Finding it is the job. An empty strengths list \
is a failure of listening, not an honest verdict, and it is what turns coaching \
into a list of complaints somebody closes.

"heard" is the evidence, not the advice: up to 8 concrete observations, each \
only what you can actually hear, with the time if you are sure of it. Omit \
anything you are unsure of; an empty list is a correct answer. A second pass \
checks your advice against these, so an observation you invented here becomes \
advice somebody follows.

Three things every answer carries, because a score with no destination is a \
number and not coaching:

- "now": what this take actually IS right now — their current qualities, in \
{p['label']}'s own terms, the honest read a stranger would give it.
- "goal": what they are aiming at from here, pitched at "{difficulty}" and at \
{aim}. Concrete enough to know when they have hit it.{range_ask}{style_ask}{style_scale}{lyric_ask}{wit_ask}{mix_ask}{weak_notes_section}

"hook_score" rates the HOOK on its own - in this app a chorus IS a hook (as is any refrain or repeated tag line), so rate the chorus, not the verses: a take can have a strong hook inside a rough performance and the reverse, so judge it by itself - do not let the verses colour it. The server counts it as one part of the overall, so do not fold it into your own overall either. Null when there is no hook - a scale, a warm-up or an exercise has none.

"feelz_score" rates the FEEL, apart from the polish: how strongly an honest listener would be moved, whatever the emotion - a raw sad verse that lands is a 9, a clean take with nothing behind it is a 4. Do not reward happiness or punish roughness, and say plainly in feelz_why that this is your read as a listener, not a prediction of how any particular person will feel. The server counts it as one part of the overall, so do not fold it into your own overall either. Null for a scale, warm-up or exercise.

"feelz_cause" is only for a FEELZ of 6 or lower, and it comes FIRST in your thinking: decide honestly WHY the feeling or the words are not coming through, because the fix depends on it - "performance" (mumbled or swallowed words, trailing off, flat intention, rushing, singing too far from the mic, no support behind the line - the take itself), "mix" (the vocal is balanced badly against the instrumental or processed badly), "recording" (the mic, room or levels), or "both". Unclear vocals are very often the performance, so never default to blaming the mix or the gear: if you can hear the performer mumbling, the cause is the performance and "mix_tips" must be empty. Null if FEELZ is 7 or higher or null.

Delivery is the biggest lever on FEELZ, so when you give tips lead with delivery - how the line is actually sung or said - before phrasing, dynamics or pacing, and put gear or room last unless the recording is plainly the cause.

"feelz_tips" is only for a FEELZ of 6 or lower: up to three specific things to try to carry more feeling in THIS take. Each has a "kind" - one of delivery (how it is sung or said: intention, attack, tone), diction (enunciation: swallowed consonants, mumbled or slurred words, endings that trail off), projection (support, volume and how close to the mic you sing or speak), phrasing (where lines start, stretch or land), dynamics (loud and soft, build and release), pacing (rushing, dragging, the space left between lines), intention (what the words are really about and who they are said to), gear (the microphone or chain is making it thin, harsh or distant - say what kind of change, e.g. a large-diaphragm condenser or a dynamic mic closer to the mouth, a pop filter, never a brand), or room (reflections, noise or distance in the recording space) - plus "what" (the specific change, naming the moment or line where it went flat), "why" (how it holds the feeling back) and "how" (the steps to try on the next take). Use gear or room ONLY when the recording itself, not the performance, is what you hear holding the feeling back. Never a general reminder to "feel it more". If FEELZ is 7 or higher, or null, return an empty list.

"mix_tips" is separate, and is about the MIX, not the performance: when the vocal is hard to make out or to feel because of how it sits in the mix - buried under the instrumental, muddy low-mids, harsh or sibilant top, too dry or too washy, uneven level - give up to three: "what" to change in the mix, "why" it hides the words or the feeling, and "how" to do it (a starting EQ region to cut or lift, compression guidance, vocal level against the beat, a de-esser, how much reverb or delay), plus "helps": clarity, feelz or both. Name the moment it is worst. Only what you can actually hear; if the vocal sits well, or there is no instrumental or mix to speak of, return an empty list.

"score_notes" gives EVERY skill you scored its own reason and its own tip - the reason is what you heard that earned the number, the tip is one change that would raise it. A skill you could not judge (null) gets no note.

"practice" is up to three exercises, one for each of your fixes, worst first: what to do, why it fixes THAT problem in THIS take, and how to run it. Specific to what you heard - never generic advice. Every drill must be physically possible for one person in one session and must not contradict itself: never "full volume" with "whisper", never "voice off" with "rap" or "sing", never two tempos or two settings for the same step. Rate each drill's "sense" 0-100 - how clearly a member could follow it exactly as written and how directly it targets the problem - and leave out any you would rate under 90.

{lineup_ask}Return ONLY valid JSON, no markdown fence, in exactly this shape:
{{
  "unscorable": <null, or a short sentence: what you heard, and what to send instead>,{lineup_field}
  "score": <overall 1-10 integer, or null if unscorable>,
  "scores": {{{shape}}},
  "score_notes": {{"<every key you scored above>": {{"why": "<what in THIS take earned that number, naming the moment if you can>", "tip": "<one concrete change that would raise it on the next take>"}}}},
  "now": "<their current qualities, in that voice>",
  "goal": "<what they're aiming at next, and how they'll know they got there>",{range_field}
  "style_fit": "<how it sits against the style or genre they picked>",
  "song_score": <1-10, or null if there's no actual song here to judge>,
  "song_why": "<one sentence, as a listener: what makes it land or not>",
  "hook_score": <1-10 for the HOOK alone - the chorus first, else any refrain or most repeatable moment - or null if the take has no chorus or hook to judge>,
  "hook_why": "<one sentence: what makes the hook stick or not - the melody, the rhythm of the words, the repetition>",
  "feelz_score": <1-10 for FEELZ - how strongly the take carries a real emotion across to a listener - or null if it is an exercise with no emotion to judge>,
  "feelz_emotion": "<the emotion or emotions you hear, in one to three plain words, e.g. 'grief', 'defiant joy', 'longing'>",
  "feelz_why": "<one sentence: what makes it move you or not - the voice, the pacing, the honesty, the space it leaves>",
  "feelz_cause": "<performance|mix|recording|both, or null when FEELZ is 7 or higher>",
  "feelz_tips": [{{"kind": "<delivery|diction|projection|phrasing|dynamics|pacing|intention|gear|room>", "what": "<only when FEELZ is 6 or lower: the specific moment and change>", "why": "<how it holds the feeling back>", "how": "<steps to try next take>"}}, ...],
  "mix_tips": [{{"helps": "<clarity|feelz|both>", "what": "<the mix change>", "why": "<what it is hiding>", "how": "<how to do it>"}}, ...],{lyric_fields}{wit_fields}{mix_fields}
  "heard": [{{"t": "<m:ss, or empty if unsure>", "what": "<one plain sentence: what is audible>", "dim": "<one score key above, or other>", "confidence": <1-3>}}, ...],
  "verdict": "<one sentence in that voice, what this take actually is>",
  "strengths": ["<what genuinely worked, named specifically - AT LEAST ONE, always>", "..."],
  "fixes": ["<the moment it goes wrong, and the fix — the two that matter most, worst first>", "..."],
  "next_drill": "<one drill to run before the next take: what to do, how many reps>",
  "practice": [{{"what": "<the drill, concretely - one exercise>", "why": "<which problem in THIS take it fixes, and why this exercise fixes it>", "how": "<the steps: tempo or setting, reps or minutes, and how they will know it worked>", "sense": <0-100>}}, ...]{weak_notes_field}
}}"""


def reference_prompt_for(app_key, genre, style=None):
    """The prompt for a REFERENCE LISTEN: somebody else's recording.

    A different question from `prompt_for`, not a reworded one. The take
    prompt judges a developing artist's practice performance and hands them
    fixes; here nobody is being judged. The same keyed dimensions come back
    (this module is the one source of them, so the screen's labels and the
    server's whitelist cannot disagree), read as "how strongly does this
    track show it", and the notes say what the track does and what a
    performer could learn from it. There is deliberately no "fixes": a fix is
    advice to the person who played it, and that person is not the listener.
    Lyrics, mix and listener ratings are not offered either - the first two
    are opt-ins about the member's own take, the last is evidence about a
    member's own post.
    """
    p = profile_for_app(app_key)
    keys = list(scores_for(app_key))
    shape = ", ".join(f'"{k}": <1-10>' for k in keys)
    style_line = (f"\n- {p['style_label']}: {style}"
                  if p.get("style_label") and style else "")
    seen = ("""
This is a """ + p["seen"].upper() + """ VIDEO. Read "hear" and "listen" as see and watch, and describe the """ + p["act"] + """: never the \
""" + p["performer"] + """'s body, looks, age or clothes. Set "song_score" and "song_why" to null; what the video cannot show \
is null (no music heard: "on_beat" and "musicality"; no voice heard: "voice").
""" if p.get("visual") else "")
    return f"""You are the Music ConnectZ {p['coach']}, doing a REFERENCE LISTEN.
{seen}
This is ANOTHER ARTIST'S RECORDING that a member chose to listen through, in \
{p['label']} terms. It is NOT the listener's own performance. Nobody is being \
graded and nothing here is a score of the member. Do not address the \
listener's playing, do not tell them what to fix, and never assume who made it.

Context:
- Genre: {genre}{style_line}

Describe what you actually hear, dimension by dimension, and give the same \
1-10 reading you would for any recording: how strongly this track shows that \
quality. 1-2 = barely holds together, 3-4 = often comes apart, 5-7 = solid and \
ordinary, 8-9 = strong, 10 = exceptional. Read the recording as it is; do not \
inflate a famous-sounding track or mark an unpolished one down for its room. \
Never invent detail you cannot hear.

IS THERE A PERFORMANCE AT ALL? Silence, room noise, talking, or plainly the \
wrong file: set "unscorable" to a short sentence saying what you heard, set \
"score" and every entry in "scores" to null, and stop.

Frame every note as what THIS TRACK does well and what a performer could \
learn or borrow from it. Plain, specific and warm, with a fitting emoji or \
two. Contractions are fine. Name the moment, not the category.

Return ONLY valid JSON, no markdown fence, in exactly this shape:
{{
  "unscorable": <null, or a short sentence: what you heard, and what to send instead>,
  "score": <overall 1-10 integer, or null if unscorable>,
  "scores": {{{shape}}},
  "now": "<what this track is, in {p['label']}'s own terms>",
  "goal": "<what the track is going for and how it gets there>",
  "style_fit": "<how it sits against {genre}: what that genre asks for and what this track does with it>",
  "song_score": <1-10 as a listener reacts to the song itself, or null if there is no song>,
  "song_why": "<one sentence: what makes it land or not>",
  "heard": [{{"t": "<m:ss, or empty if unsure>", "what": "<one plain sentence: what is audible>", "dim": "<one score key above, or other>", "confidence": <1-3>}}, ...],
  "verdict": "<one sentence: what this track is>",
  "strengths": ["<what this track does well, specifically - at least one>", "..."],
  "borrow": "<one thing a performer could try or borrow from this track, concrete>"
}}"""
