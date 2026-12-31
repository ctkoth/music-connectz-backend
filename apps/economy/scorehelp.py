"""What each score on the coach's screens MEANS, and the scale it is read against.

A number a member cannot read is decoration. "Breath 4" or "Voice health 10" tells nobody what was
measured, what 10 means, or whether 4 is a disaster or a normal Tuesday. So every score the coach can
give carries a short description served beside it (`DESCRIBE`), and the scale every score is read
against is served once (`SCALE_HELP`). The scale is the one the coach is asked to score by
(instruments.THE SCALE): `test_scorehelp` fails if these words drift from that prompt, and if a score
key a take can carry has no description.

Nothing here scores anything. It only says what a number already produced means.
"""

# One plain sentence per score key. Keys shared by several instruments share one sentence, because the
# meaning is the same whether the instrument is a voice, a guitar or a drum kit.
DESCRIBE = {
    # the voice
    "pitch": "Were the notes on the note? How closely you stayed in tune on each pitch.",
    "tone": "The sound itself: warm and full, or thin, thick or strained.",
    "breath": "Air behind the phrases: whether the breath held for each line, with no gasp mid-phrase.",
    "range": "How cleanly you sat across your range: high and low notes sung, not forced.",
    "agility": "How quick and clean the runs and fast passages were.",
    # rap
    "flow": "How the bars sit on the beat: is the cadence locked in, or drifting?",
    "timing": "Do the notes or words land in time with the beat or the track?",
    "clarity": "Can every word be heard and understood?",
    "delivery": "The performance itself: energy, attitude and commitment, and whether it connects.",
    # guitar, bass and ukulele
    "technique": "How clean the playing is: fingering, muting and the moves between notes.",
    "cleanliness": "How free the notes are of buzz, rattles and stray noise.",
    "dynamics": "How well the loud and soft moments are shaped and controlled.",
    # keys
    "voicing": "How the chords are built and spaced: the notes chosen and where they sit.",
    # drums
    "groove": "Does the beat feel good: the pocket, the swing and the push of it.",
    "consistency": "Is the pulse steady from start to finish, bar after bar?",
    "fills": "How the fills and breaks are played: musical, and back in the groove after.",
    # strings
    "intonation": "Is each note sitting in tune?",
    "bowing": "The bow: smooth, even strokes with steady pressure and speed.",
    "vibrato": "The wobble on held notes: steady and controlled, not wide or shaky.",
    # winds
    "articulation": "How clearly each note is started and separated, with the tongue or the attack.",
    # the producer: the finished recording, not a performance of it
    "sounds": "The sounds chosen and how they are made: the instruments and textures in the track.",
    "arrangement": "How the parts are built and laid out over time: intro, build, drop, and how it develops.",
    "harmony": "The chords and melody: do they fit together and carry the track?",
    "mix": "How the mix sounds: balance between the parts, clarity and punch.",
    # the finished song, heard as a release
    "opening": "The first 10-15 seconds: do they give a new listener a reason to stay?",
    "replay": "Whether you'd play it again: how the song develops, pays off and holds attention to the end.",
    "identity": "What makes it recognisably yours: a voice, a sound or a point of view.",
    "clip": "The best 10-20 seconds on their own: would they land on somebody who has never heard the song?",
    "finish": "Whether the recording would sit beside released songs in its own lane. Judged on what is heard, never the gear.",
    # the dancer: seen, never heard, and never about the body
    "on_beat": "Whether the steps and hits land with the music. Blank when no music can be heard.",
    "moves": "Whether each move is finished, with clear shapes and tidy feet.",
    "control": "Balance, clean stops, isolations and landings.",
    "musicality": "Whether the dancing answers the music: its accents, its build and its quiet moments.",
    "presence": "Focus, attack and commitment: whether the dancing holds you.",
    # the actor and the mime
    "believable": "Whether you seem to mean it: thinking, listening and reacting, not reciting.",
    "voice": "Whether every word is heard and carries its meaning. Blank when no voice can be heard.",
    "expression": "Whether your face, eyes and body say the same thing.",
    "pacing": "Whether lines, pauses and reactions land when they should.",
    "character": "Whether this is one clear person, held from start to finish.",
    "clear_story": "Whether somebody told nothing could say what is happening.",
    "shapes": "Whether each move is exact: a wall that stays put, an object that keeps its size.",
    # every coach
    "style_match": "How close the take sounds to the style you are aiming at.",
    # lyrics, where the coach reads the words
    "rhyme": "How the line endings lock together.",
    "punchlines": "Lines that land with a hit: a sharp turn, wordplay, a line people repeat.",
    "story": "Whether the words tell something, and the sections build to it.",
    "imagery": "Pictures in the words: how vividly the lines show a scene.",
    "freshness": "How new the phrasing is. Stock phrases score low; an original turn scores high.",
    # the mix, where the coach hears a finished recording
    "clarity_mix": "Balance: no part hides another.",
    "low_end": "The bass and kick: solid and controlled, not boomy or thin.",
    "space": "Reverb and depth: a sense of room without mud.",
    "loudness": "The overall level: loud enough to hold its place, without squashing the dynamics.",
    # the extras a member can ask for
    "wit": "How clever the words are, as wordplay or a sharp observation.",
    "depth": "Whether the words mean more than they first say.",
    "wordplay": "Double meanings, puns and clever sound-play in the lines.",
    "metaphor": "Metaphors that carry the idea, not decoration.",
    "lyric_clarity": "How clearly the writing says what it means. Judged on the words alone.",
    "mainstream": "How close it sits to what playlists sound like today. Reach, not quality: never counted in the overall.",
    "sound_imagery": "How vividly the sound itself paints a scene or a mood, with or without words.",
    # the coach's own reads, shown beside the parts
    "hookz": "The hook: does the riff or line stick, and make you want to hear it again?",
    "feelz": "How much of the feeling comes through to a listener.",
    "writing": "How the writing holds up: the lines, the rhymes and the story they tell.",
}

# The scale, from the coach's own anchors (instruments.THE SCALE). Member copy: the same meaning, said to the
# member. A test holds the "6 is normal" line to the prompt's wording.
SCALE_ROWS = [
    {"range": "10", "text": "Exceptional at this level. Say it when a take earns it; it does not have to be rare."},
    {"range": "8–9", "text": "Strong across the board. Clearly good for this level, the kind of take that lands with real listeners."},
    {"range": "7", "text": "Clearly above ordinary: a real strength a listener would point to, and nothing that breaks the take."},
    {"range": "5–6", "text": "A solid, ordinary take at this level. Things to fix, nothing broken. Most takes land here: 6 is normal, not a failure."},
    {"range": "3–4", "text": "A real attempt, but the basics come apart often enough that it is the first thing to fix."},
    {"range": "1–2", "text": "They are performing, but it barely holds together. The take is mostly getting away from them."},
]
SCALE_NOTE = ("Every score is out of 10 and is measured against this level, not against a released record. "
              "The overall is never an average of the parts: the parts show what to work on.")
SCALE_HELP = {"rows": SCALE_ROWS, "note": SCALE_NOTE}
