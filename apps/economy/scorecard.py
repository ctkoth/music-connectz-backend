"""The card a member reads after a take: the number first, what is working, and what to do about the rest.

What this module does, and what it deliberately does not:

- THE NUMBER is not made here. `vocalcoach.strength_weighted` makes it: the parts sorted best first and weighted
  by squared rank, so the strongest parts drive it and the weakest still count a little. Its docstring holds the
  fairness argument: it is never above the best part and never below the plain mean. A harder lean would give
  "strong across the board" (8 on the scale) to a take with two great parts and four ordinary ones.
- THE BADGE is the Thorough ladder (`thoroughz.TIERS`), on the same thresholds: 6.9 Thorough 💯, 7.5 Decent 🥈,
  8.9 Legendary 🥇, 9.4 Supreme 🌟, 9.9 Perfect 💎. It is read off the exact number, never the rounded one.
- STRENGTHS are the parts at or above 7, which the scale calls clearly above ordinary, best first. The coach's own
  sentences about what worked ride beside them.
- WORK ON is the parts under 7, weakest first, each with one exercise for that part. The exercises are curated,
  not generated: a member should get the same good exercise for breath every time, and a test holds every scored
  part to one. Where a part slips because a line is forgotten or the beat is lost, a memory aid sits beside it.

Nothing here scores anything. It says what a number already produced means and what to do next.
"""
import re
from functools import lru_cache

from .instruments import LYRIC_SCORE, MIX_SCORE, NEVER_COUNTED_EXTRAS, WIT_SCORE, profile_for_app
from .thoroughz import TIERS

# The two reads that count beside a take. Labels are the names the member sees everywhere else.
HOOK_LABEL, FEELZ_LABEL = "HookZ 🪝", "FeelZ 💗"

# Clearly above ordinary. A part at or over this is a strength; under it, something to work on.
STRONG_AT = 7
# The number leans on strengths, and the card says so in the same words every time.
WEIGHTING = ("Your strongest parts count most in the number, and the weakest still count a little. "
             "It never goes above your best part.")

# Breath is trained away from the screen, so its door is a free practice app, not a writer. The note says so
# before the member presses it. (Moved here from takescorez so both can import it without a cycle.)
BREATH_DOOR = {"key": "breathz", "label": "Train your breath", "tab": "breathz", "target": "breathz-pacer",
               "carry": {}, "cost": None,
               "note": "Free — guided breathing for exactly this. It earns XP for turning up and never "
                       "changes a score; your next take's Breath score is the measure."}

# One curated exercise per scored part. Steps are what to do, `why` is what it fixes, `memory` is the aid for
# when a line is lost or the beat is. Keep each one short enough to read on a phone between takes.
ADVICE = {
    # the voice
    "pitch": {"title": "Drone match", "minutes": 5,
              "steps": ["Hold a tuner or a drone on one note.",
                        "Sing a scale up and down slowly, and stop on each note until it sits still on the drone."],
              "why": "Notes drift off their centre. Matching a fixed note trains the ear and the voice together."},
    "tone": {"title": "Lip trill, then hum", "minutes": 4,
             "steps": ["Lip-trill a rolling 'brrr' up and down a five-note scale for two minutes.",
                       "Hum 'ng' on the same scale to bring the sound forward."],
             "why": "The sound is thin or strained. A trill loosens the throat and balances the voice before you sing."},
    "range": {"title": "Siren glide", "minutes": 3,
              "steps": ["Glide on 'ng' or 'ooo' from your lowest comfortable note to your highest and back, slowly.",
                        "Stop before any strain, and keep the sound the same from bottom to top."],
              "why": "Some notes sit apart from the rest. Gliding across the whole range joins them up."},
    "agility": {"title": "Staccato ladder", "minutes": 5,
                "steps": ["Sing short 'ta-ta-ta' notes up a scale on a metronome at 60.",
                          "Add four bpm each round, and stop when a note starts to rush."],
                "why": "Runs blur or rush. Slow, clean repeats build the quickness before the speed."},
    "breath": {"title": "Hiss ladder", "minutes": 5,
               "steps": ["Breathe in for four counts, then hiss 'sss' as long and even as you can.",
                         "Rest, then add two seconds next time. Then sing one phrase on each breath."],
               "why": "The air runs out before the phrase ends. This builds the support to finish a line."},
    "delivery": {"title": "Play it back", "minutes": 5,
                 "steps": ["Record 30 seconds of the take and play it back.",
                           "Mark the line where the energy drops, then redo that line three times at the energy you want."],
                 "why": "The take is correct but doesn't connect. Watching your own energy shows where it leaves."},
    # rap: the words and the rhythm
    "flow": {"title": "Syllable pulse", "minutes": 6,
             "steps": ["Say the verse on the beat using only the rhythm of the syllables, no words.",
                       "Add the words back one line at a time, keeping the same pulse."],
             "why": "The bars drift off the beat pattern. Locking the rhythm before the words puts the cadence in your body.",
             "memory": "Lost your place? Write the first word of each bar on paper, and say the bars from those cues."},
    "timing": {"title": "Clap, then rap", "minutes": 5,
               "steps": ["Clap on 2 and 4 with the beat for one minute.",
                         "Rap the first four bars over the click, then the beat without it."],
               "why": "Words land early or late. Clapping puts the backbeat in your body, and the click shows where you drift.",
               "memory": "Chunk the verse into four-bar blocks, and start each block on the beat, not on the word."},
    "clarity": {"title": "Consonant pops", "minutes": 5,
                "steps": ["Say the verse at half speed, pushing every final consonant (t, d, k, p, g).",
                          "Speed up one notch every four bars, keeping every word audible."],
                "why": "Words blur into each other. Exaggerated consonants train the mouth to finish each word."},
    # the writing
    "rhyme": {"title": "Rhyme chain", "minutes": 10,
              "steps": ["Write eight end words that share one vowel sound.",
                        "Build four bars from them, one end word per line."],
              "why": "The line endings don't lock together. A fixed set of sounds trains the ear for the rhyme.",
              "memory": "Remember a rhyme by its sound, not its spelling: say the end word aloud before the line."},
    "punchlines": {"title": "Setup, then turn", "minutes": 10,
                   "steps": ["Write a setup line that builds a clear picture.",
                             "Write a turn word in the last line that flips the picture."],
                   "why": "The lines don't land a hit. Setup and turn is the shape most punchlines share."},
    "story": {"title": "Three beats", "minutes": 10,
              "steps": ["Write a beginning, a middle and an end, four bars each.",
                        "Say the verse as a story out loud before you write it down."],
              "why": "The verse goes nowhere. Giving each section a job makes the words build toward something.",
              "memory": "Remember the verse as three pictures, one per section. Recall the pictures, then the words."},
    "imagery": {"title": "Five senses", "minutes": 8,
                "steps": ["Pick one of the five senses for each line.",
                          "Swap the most general word in each line for a concrete one (rain becomes sleet)."],
                "why": "The lines describe rather than show. One sense per line gives the listener something to see."},
    "freshness": {"title": "Ban the first phrase", "minutes": 6,
                  "steps": ["Write the first phrase that comes to mind, then cross it out.",
                            "Rewrite that line without it, twice."],
                  "why": "The phrasing sounds familiar. Crossing out the stock phrase forces an original turn."},
    "wordplay": {"title": "Double meaning", "minutes": 6,
                 "steps": ["Pick one word that has two meanings or two sounds.",
                           "Build a line where both land at once."],
                 "why": "The lines don't play with sound or meaning. One double meaning at a time builds the habit."},
    "wit": {"title": "Sharp observation", "minutes": 5,
            "steps": ["Write one observation about your day in a single line.",
                      "Cut it to the fewest words that keep the joke."],
            "why": "The wit doesn't land. Short observations, cut hard, are where it comes from."},
    "depth": {"title": "Say what it means", "minutes": 8,
              "steps": ["After each line, write the feeling under it in a few words.",
                        "Rewrite one line to state that feeling directly, then go back to the image."],
              "why": "The words stay on the surface. Naming the feeling under each line gives the verse weight."},
    "metaphor": {"title": "One picture, one idea", "minutes": 6,
                 "steps": ["Pick a comparison and write the two things it links.",
                           "Keep only the links that carry the idea, and cut the decoration."],
                 "why": "Comparisons decorate rather than carry the idea. Keeping only the working ones makes them count."},
    "lyric_clarity": {"title": "Read it cold", "minutes": 8,
                      "steps": ["Read the lyrics aloud as a stranger would hear them, with no context.",
                                "Mark every line a listener would have to re-read, then rewrite it plainly."],
                      "why": "The meaning is hard to follow on the page. A cold read finds the lines that need a second listen.",
                      "memory": "Say each line out loud before you record it. If you stumble, the line is too long to hold."},
    "sound_imagery": {"title": "Sound-only sketch", "minutes": 6,
                      "steps": ["Describe a scene using only sounds, no visual words.",
                                "Record it and check whether a listener can picture the scene."],
                      "why": "The sound doesn't paint a scene. Describing a place by its sound builds that picture into the track."},
    # the instruments
    "technique": {"title": "Slow, then faster", "minutes": 10,
                  "steps": ["Play the hardest passage at 60 bpm, three clean times in a row.",
                            "Raise the metronome by four bpm only after three clean repeats."],
                  "why": "The passage falls apart at speed. Clean slow repetition builds the movement first."},
    "cleanliness": {"title": "Mute check", "minutes": 6,
                    "steps": ["Play each note slowly and lift one finger at a time to hear what still rings.",
                              "Fix the one that buzzes, then play the passage again."],
                    "why": "Strings you aren't playing buzz or ring. Muting what isn't sounding removes the noise."},
    "dynamics": {"title": "Four-step crescendo", "minutes": 5,
                 "steps": ["Play a four-note phrase from very soft to very loud in four steps, then back down.",
                           "Keep each note's tone the same as its volume changes."],
                 "why": "The loud and soft moments don't shape the phrase. Practising the steps gives you control of the change."},
    "voicing": {"title": "Three inversions", "minutes": 8,
                "steps": ["Play one chord in three inversions and listen for the one that sits best.",
                          "Move the top note by one step and compare again."],
                "why": "The chords are spaced awkwardly. Inversions show which voicing sits in the track."},
    "groove": {"title": "Lock the pocket", "minutes": 6,
               "steps": ["Loop one bar with the kick on 1 and the snare on 2 and 4 for two minutes.",
                         "Play along and keep every hit landing on the grid."],
               "why": "The beat doesn't feel locked. Locking to a loop trains the pocket."},
    "consistency": {"title": "Even eighths", "minutes": 5,
                    "steps": ["Play eighth notes on the hi-hat to a metronome for two minutes.",
                              "Aim for every hit at the same volume, and stop when one jumps out."],
                    "why": "Hits vary in volume or spacing. Steady eighths train an even hand."},
    "fills": {"title": "Fill at bar four", "minutes": 6,
              "steps": ["Play one fill only at the end of every four bars, the same fill ten times.",
                        "Then vary it, and bring the groove back in cleanly after."],
              "why": "Fills sound unplanned or lose the groove. Repeating one fill in a fixed place makes it deliberate."},
    "intonation": {"title": "Drone check", "minutes": 6,
                   "steps": ["Tune a long drone, then play one note against it and slow down until they sit still.",
                             "Repeat for each note in the passage."],
                   "why": "Notes sit slightly off centre. A drone shows the exact drift."},
    "bowing": {"title": "Long bows", "minutes": 5,
               "steps": ["Play each note on one full bow at a steady speed for four counts.",
                         "Keep the bow speed the same from tip to frog."],
               "why": "The bow strokes are uneven. Long, even bows make the sound steady."},
    "vibrato": {"title": "Slow wobble", "minutes": 4,
                "steps": ["Practise a slow four-count vibrato on one held note.",
                          "Widen it only when the wobble stays steady."],
                "why": "The wobble on held notes is shaky or too wide. Slowing it down first makes it even."},
    "articulation": {"title": "Tu-ku pattern", "minutes": 4,
                     "steps": ["Tongue each note with a crisp 'tu', slowly, on one pitch.",
                               "Alternate 'tu-ku' for an even, faster attack."],
                     "why": "Notes start soft or run together. Clean tonguing gives each note a clear start."},
    # the producer, and the finished recording
    "sounds": {"title": "Sound by sound", "minutes": 10,
               "steps": ["Pick the one sound that feels wrong and swap it for another from your library.",
                         "A/B it against the reference and keep whichever sits right."],
               "why": "The sounds don't fit together. Changing one at a time shows which change carries the track."},
    "arrangement": {"title": "Map the song", "minutes": 10,
                    "steps": ["Draw the sections as boxes with a bar count under each.",
                              "Cut the longest section by four bars and listen again."],
                    "why": "The track doesn't develop. Mapping it shows which section stays too long."},
    "harmony": {"title": "Swap one chord", "minutes": 10,
                "steps": ["Play the progression and swap one chord at a time, keeping the one that suits the melody.",
                          "Note which swap helped."],
                "why": "The chords and melody clash. Swapping one chord at a time shows which one is the problem."},
    "mix": {"title": "Mix pass", "minutes": 10,
            "steps": ["Listen once for balance, once for low end and once for space.",
                      "Fix one thing per pass."],
            "why": "The mix is unbalanced overall. One thing per pass keeps each fix small."},
    "clarity_mix": {"title": "Quiet-room balance", "minutes": 8,
                    "steps": ["Play the mix at low volume and note which part disappears first.",
                              "Bring that part up one step and check again."],
                    "why": "A part hides another. Listening quietly shows which one is buried."},
    "low_end": {"title": "Kick and bass check", "minutes": 8,
                "steps": ["Solo the kick and the bass and listen for where they clash.",
                          "Cut the bass where it muddies the kick."],
                "why": "The low end is boomy or thin. Soloing the two shows where they fight."},
    "space": {"title": "Room check", "minutes": 8,
              "steps": ["Add reverb to one sound at a time and stop at the first hint of mud.",
                        "Keep the vocal drier than the rest."],
              "why": "Depth turns to mud. Changing one sound at a time finds where the room helps rather than blurs."},
    "loudness": {"title": "Reference level", "minutes": 8,
                 "steps": ["Match a reference track you like at the same playback volume.",
                           "Keep the peaks under control and the quiet parts audible."],
                 "why": "The mix is too quiet or squashed. A reference shows the level you're aiming at."},
    # the finished song, heard as a release
    "opening": {"title": "Three openings", "minutes": 15,
                "steps": ["Bounce three versions: one starting as it is, one on the hook, and one with the intro cut in half.",
                          "Play the first 10 seconds of each to somebody new and ask which one they'd let run."],
                "why": "The start doesn't give a reason to stay. Hearing three side by side shows which one does."},
    "replay": {"title": "Find the drop-off", "minutes": 10,
               "steps": ["Listen once without stopping and write down the time your attention first slips.",
                         "Cut, shorten or change that section, then listen through again."],
               "why": "The song loses people part way. Fixing the first slip keeps them for what comes after."},
    "identity": {"title": "The only-you line", "minutes": 10,
                 "steps": ["Write down three things in the song nobody else would have done: a line, a sound, a way of saying it.",
                           "Short of three? Change one generic line or sound to something only you would use."],
                 "why": "The song could be by anybody. One unmistakable detail gives people something to know you by."},
    "clip": {"title": "The 15-second cut", "minutes": 10,
             "steps": ["Cut three different 15-second clips and play each to somebody who hasn't heard the song.",
                       "Keep the one they ask about, and start it on the first word or hit, not before it."],
             "why": "No part of the song stands on its own yet. Testing clips shows which moment needs no explaining."},
    "finish": {"title": "Side by side", "minutes": 15,
               "steps": ["Play your song straight after a released song in the same style, at the same volume.",
                         "Write down the first difference you notice, fix only that, and compare again."],
               "why": "The recording still sounds unfinished. One difference at a time closes the gap without over-mixing."},
    # the dancer: every drill is small, on the spot and safe to do alone
    "on_beat": {"title": "Step and count", "minutes": 5,
                "steps": ["Play the song and step side to side on the beat, counting 1 to 8 out loud.",
                          "Keep the count going and add the first eight counts of your dance."],
                "why": "Steps land before or after the music. Counting out loud ties each step to a beat you can hear."},
    "moves": {"title": "Freeze frames", "minutes": 6,
              "steps": ["Do eight counts slowly and hold the end of every move for two seconds.",
                        "Film it at half speed, find the move that never finishes, and repeat only that one."],
              "why": "Moves get cut short or blur together. Holding the end of each one shows you where it should finish."},
    "control": {"title": "Move and stop", "minutes": 5,
                "steps": ["Move for four counts, then stop completely for four. Nothing drifts, not even your hands.",
                          "Do it again moving only one part: head, then shoulders, then hips."],
                "why": "Stops and balance slip. Practising the stillness is what makes the movement look sharp."},
    "musicality": {"title": "One sound at a time", "minutes": 6,
                   "steps": ["Play 30 seconds and move only when you hear the drums, then again with only the voice.",
                             "Put both in one run, and do nothing on the quietest moment."],
                   "why": "The dancing runs the same way over every part of the song. Picking one sound teaches you to answer it."},
    "presence": {"title": "Pick a spot", "minutes": 5,
                 "steps": ["Choose one spot just above the camera and dance the whole section to it.",
                           "Film it twice, small and then as big as is comfortable, and keep the one you'd watch again."],
                 "why": "The energy drops or your eyes wander. One fixed spot gives the whole section somewhere to go."},
    # the actor and the mime
    "believable": {"title": "Say it to someone", "minutes": 6,
                   "steps": ["Decide who you're talking to and what you want from them, in one sentence each.",
                             "Play the scene to a photo or a chair as if they could say no."],
                   "why": "The lines sound recited. Wanting something from somebody gives every line a reason."},
    "voice": {"title": "Whisper, then talk", "minutes": 5,
              "steps": ["Whisper the scene so every consonant is clear.",
                        "Say it at normal volume with the same consonants, and pause once where the thought changes."],
              "why": "Words get lost or all sound alike. Whispering sharpens them, and a pause gives them weight."},
    "expression": {"title": "Sound off", "minutes": 6,
                   "steps": ["Film 20 seconds and watch it with the sound off. Write down the feeling you see.",
                             "If it isn't the one you meant, change only your eyes and film it again."],
                   "why": "Your face and body aren't saying it yet. Watching in silence shows what really comes across."},
    "pacing": {"title": "One beat longer", "minutes": 5,
               "steps": ["Pick the biggest moment and hold still for one full breath before it.",
                         "Film it again and cut one pause that does nothing."],
               "why": "Moments rush past or drag. One held breath in the right place lets them land."},
    "character": {"title": "Three facts", "minutes": 8,
                  "steps": ["Write what they want, what they're hiding, and how they stand when nobody is looking.",
                            "Walk in as them, play the scene, and stay them for five seconds after the end."],
                  "why": "The person slips in and out. Three clear facts keep them the same from start to finish."},
    "clear_story": {"title": "Tell a stranger", "minutes": 6,
                    "steps": ["Write the story as three short lines: a start, a problem, an end.",
                              "Show it to somebody who knows nothing, ask what happened, and fix the part they missed."],
                    "why": "It isn't clear yet what is happening. Three lines, one action each, make it easy to follow."},
    "shapes": {"title": "The box", "minutes": 5,
               "steps": ["Mime a box on a table: touch the top, both sides, then lift it. Its size never changes.",
                         "Film it from the front and find the moment your hands drift."],
               "why": "Objects change size or walls move. One box, handled slowly, trains your hands to remember."},
    # the two reads that count beside a take
    "hookz": {"title": "Hook test", "minutes": 8,
              "steps": ["Play the hook alone and ask: would I hum it tomorrow?",
                        "Shorten the phrase until the hook is one clear idea."],
              "why": "The hook doesn't stick. A shorter, single idea is easier to remember."},
    "feelz": {"title": "Play it for someone", "minutes": 10,
              "steps": ["Play the take to one person and ask what they felt in the first ten seconds.",
                        "Change the one thing that broke the feeling, then play it again."],
              "why": "The feeling doesn't come through. Hearing it cold shows which moment breaks the mood."},
}

# Style Match is how close the take sounds to the style aimed at, not how well it was done: it is never a
# strength or a weakness on the card, the same rule the overall applies to it.
_NO_CARD = frozenset({"style_match"})


_NOT_NAME = re.compile(r"[^\w\s&'’.,/-]")


def plain_label(label):
    """A dimension's name without its emoji ("Breath 🫁" is "Breath"), for a picture that has no emoji font."""
    return re.sub(r"\s+", " ", _NOT_NAME.sub("", str(label or ""))).strip()


def _soft(label):
    """A name for the middle of a sentence: "Breath" is "breath", "HookZ" stays "HookZ"."""
    name = plain_label(label)
    return name.lower() if name.istitle() or name.islower() else name


soft_name = _soft   # the same name for the middle of a sentence, for a door's label elsewhere


def tier_of(exact):
    """The badge the number has earned, or None under the first rung. Read off the exact number."""
    if exact is None:
        return None
    for at, key, name, emoji in TIERS:  # highest first: the first rung met is the one earned
        if exact >= at:
            return {"key": key, "name": name, "emoji": emoji, "at": at}
    return None


def next_of(exact):
    """The next rung to earn and how far off it is, or None at the top of the ladder."""
    if exact is None:
        return None
    for at, key, name, emoji in sorted(TIERS):  # lowest first: the first rung above the number
        if exact < at:
            return {"key": key, "name": name, "emoji": emoji, "at": at, "gap": round(at - exact, 1)}
    return None


# The whole BadgeZ ladder, lowest rung first, for a card and a score screen to draw. Served, never typed: these
# are thoroughz.TIERS, the same badges a member wears on a routine, so a take at 9.9 and a routine at 9.9 are the
# same Perfect.
LADDER = tuple({"key": key, "name": name, "emoji": emoji, "at": at} for at, key, name, emoji in sorted(TIERS))


def ladder():
    """A copy of the ladder, so a caller that edits its list cannot change the badges for everyone."""
    return [dict(rung) for rung in LADDER]


@lru_cache(maxsize=None)
def labels_for(app_key):
    """Every score name a member can see on a take: the instrument's own, the lyric and mix reads, and the
    HookZ and FeelZ reads that count beside it. Static per instrument, so it is cached."""
    return {**profile_for_app(app_key)["scores"], **LYRIC_SCORE, **MIX_SCORE, **WIT_SCORE,
            "hookz": HOOK_LABEL, "feelz": FEELZ_LABEL}


def _tool(tab, target, label, note):
    return {"key": "tool", "label": label, "tab": tab, "target": target, "carry": {}, "cost": None, "note": note}


# Where each scored part is trained. Every target is a real control in the app (a data-tour anchor the frontend's
# partTools.test.mjs pins), so no button lands on nothing. The SkillZ drill panel is not one of them: no coach has
# drills seeded, so a door to it opened an empty panel. A part with no tool of its own goes back to its coach's
# recorder, with the exercise in ADVICE as the drill.
_TRAINER = "Free — MetZ's tempo trainer adds speed a little at a time."
_CLICK = "Free — play to MetZ's click."
_PAD = "Free — write the exercise in the rhyme pad. Rhymes and syllables are marked on your device."
_MIX = "Free — work on it in Mix ConnectZ, on your device."
_MAP = "Free — open your file in SongZ's Song map and hear the parts on their own."
PART_TOOLS = {
    "pitch": _tool("tunerz", "tunerz-singscale", "Pitch drill",
                   "Free — sing a scale on TunerZ and see which notes you held. Practice, not a rating."),
    "range": _tool("tunerz", "tunerz-singscale", "Range drill",
                   "Free — TunerZ's range expander goes a note at a time and stops at the first that won't hold."),
    "intonation": _tool("tunerz", "tunerz-tuner", "Tuning drill",
                        "Free — hold long notes on the tuner until the needle sits still."),
    "tone": _tool("tunerz", "tunerz-tuner", "Tone drill", "Free — hold long, steady notes on the tuner."),
    "agility": _tool("metz", "metz-trainer", "Speed drill", _TRAINER),
    "technique": _tool("metz", "metz-trainer", "Technique drill", _TRAINER),
    "cleanliness": _tool("metz", "metz-trainer", "Clean-notes drill", _TRAINER),
    "articulation": _tool("metz", "metz-trainer", "Tonguing drill", _TRAINER),
    "clarity": _tool("metz", "metz-trainer", "Clarity drill", _TRAINER),
    "timing": _tool("metz", "metz-bpm", "Timing drill", _CLICK),
    "consistency": _tool("metz", "metz-bpm", "Steadiness drill", _CLICK),
    "bowing": _tool("metz", "metz-bpm", "Bowing drill", _CLICK),
    "vibrato": _tool("metz", "metz-bpm", "Vibrato drill", _CLICK),
    "on_beat": _tool("metz", "metz-bpm", "Beat drill", _CLICK),
    "groove": _tool("metz", "metz-beats", "Groove drill", "Free — loop a beat on MetZ and lock to it."),
    "fills": _tool("metz", "metz-beats", "Fill drill", "Free — loop a beat on MetZ and drop a fill at bar four."),
    "voicing": _tool("chordz", "chordz-diagram", "Voicing drill", "Free — compare a chord's shapes on ChordZ."),
    "harmony": _tool("chordz", "chordz-progressions", "Chord drill",
                     "Free — try chords in a progression on ChordZ."),
    "rhyme": _tool("sentenceconnectz", "sentencez-rhymes", "Rhyme drill", _PAD),
    **{k: _tool("sentenceconnectz", "sentencez-rhymes", "Writing drill", _PAD)
       for k in ("punchlines", "story", "imagery", "freshness", "wit", "depth", "wordplay", "metaphor",
                 "lyric_clarity", "identity")},
    **{k: _tool("mixconnectz", "mixz-start", "Fix it in Mix ConnectZ", _MIX)
       for k in ("mix", "clarity_mix", "low_end", "loudness", "finish")},
    # Mastering adds no room, so depth is the DAW's reverb (the same door Inspiration uses; it opens the app).
    "space": _tool("arsenal", "", "Add space in Arsenal",
                   "Free, on your device. Add the Reverb insert to the track in the Mix window."),
    "arrangement": _tool("songz", "songz-songmap", "Map the song", _MAP),
    "opening": _tool("songz", "songz-songmap", "Song map", _MAP),
    "replay": _tool("songz", "songz-songmap", "Song map", _MAP),
    "clip": _tool("songz", "songz-songmap", "Clip cutter", _MAP),
    "hookz": _tool("songz", "songz-songmap", "Hook test", _MAP),
}
# The same part means something different on one coach.
APP_TOOLS = {
    ("singz", "tone"): _tool("tunerz", "tunerz-singscale", "Tone drill", "Free — warm your voice on a scale on TunerZ."),
    ("rapz", "flow"): _tool("rapz", "rapz-ridethebeat", "Flow drill",
                            "Free — rap over a beat and see where every syllable landed."),
    ("rapz", "timing"): _tool("rapz", "rapz-ridethebeat", "Timing drill",
                              "Free — rap over a beat and see where every syllable landed."),
}


def part_door(key, app_key):
    """The tool that trains one scored part of one coach. Never None: the recorder is the last resort."""
    key = "hookz" if key == "hook" else key          # the history calls it "hook"
    if key == "breath":
        return BREATH_DOOR
    door = APP_TOOLS.get((app_key, key)) or PART_TOOLS.get(key)
    if door:
        return dict(door)            # a copy, so a caller that edits its door cannot change everybody's
    return _tool(app_key, f"{app_key}-take", "Practise, then record again",
                 "Do the exercise, then send another take. Practising is free; a new take's price is on its button.")


def _advice_for(part, app_key):
    a = ADVICE.get(part["key"], {})
    return {"key": part["key"], "label": part["label"], "value": part["value"],
            "title": a.get("title", ""), "minutes": a.get("minutes", 0), "steps": list(a.get("steps", [])),
            "why": a.get("why", ""), "memory": a.get("memory", ""), "door": part_door(part["key"], app_key)}


def record_door(app_key):
    """A coach's own recorder, for a weakness that is cured by sending more takes."""
    return _tool(app_key, f"{app_key}-take", "Record a take",
                 "Recording is free. A take's price is beside the button before you send it.")


def _guide_for(part, app_key):
    """One scored part's next step. Every part gets its drill, strong ones too (to stay sharp); a weak one (under
    STRONG_AT) also gets the exercise itself, so the member is told what to do and not only where to go."""
    weak = part["value"] < STRONG_AT
    a = ADVICE.get(part["key"]) if weak else None
    return {"key": part["key"], "label": part["label"], "value": part["value"], "weak": weak,
            "door": part_door(part["key"], app_key),
            "how": ({"title": a["title"], "minutes": a["minutes"], "steps": list(a["steps"]), "why": a["why"]}
                    if a else None)}


def own_parts(scores, app_key):
    """The instrument's own dimensions that were scored, as [{key, label, value}] in the instrument's order.

    These are the spokes of the radar and nothing else: the lyric, mix and wit reads and HookZ / FeelZ are
    extras that count beside a take, and a radar of twelve of them would be a shape nobody can read. Style Match
    is closeness to a style, never a dimension of the performance. The number is the coach's, as it was stored."""
    try:
        own = profile_for_app(app_key)["scores"]
    except Exception:                                    # an instrument this build does not know has no radar
        return []
    return [{"key": k, "label": label, "value": (scores or {})[k]}
            for k, label in own.items()
            if k not in _NO_CARD and k not in NEVER_COUNTED_EXTRAS
            and isinstance((scores or {}).get(k), (int, float)) and not isinstance((scores or {}).get(k), bool)]


def feedback_line(strong, weak, best, polish, advice=True):
    """One line saying which part is strongest and which to work on: "Strong pitch and range, improve breath."

    Worded from the card's own strengths and work, which are the parts at or over seven and the lowest ones under
    it. It claims nothing a number does not say, and a reference listen (which gets no advice) gets praise only."""
    if strong:
        head = "Strong " + " and ".join(_soft(p["label"]) for p in strong[:2])
        if weak and advice:
            if polish and weak[0]["key"] in {p["key"] for p in strong}:
                return head + "."              # the one part there is: nothing else to say about it
            return f"{head}, {'polish' if polish else 'improve'} {_soft(weak[0]['label'])}."
        return head + "."
    if best and weak and advice:
        return f"Best so far: {_soft(best['label'])}. Work on {_soft(weak[0]['label'])}."
    if weak and advice:
        return f"Work on {_soft(weak[0]['label'])}."
    return ""


# Where a What if puts one part: up to strong (8 on the scale), or two higher when it is nearly there already.
WHAT_IF_STEP, WHAT_IF_STRONG = 2, 8


def what_if_target(value):
    return min(10, max(value + WHAT_IF_STEP, WHAT_IF_STRONG))


WHAT_IF_NOTE = ("Arithmetic on this song's own scores: the same number worked out again with one part higher. "
                "It says where the work pays, not what the next version will get.")


def what_if(parts, exact):
    """What the number would be with one part raised, biggest move first, or None.

    The same formula that made the number, never a guess. If the parts on the card don't reproduce the number they
    sit under (an extra score that was shown but not counted), there is no honest sum to show, so there is none.
    """
    from .vocalcoach import strength_weighted_exact
    now = {p["key"]: p["value"] for p in parts}
    if strength_weighted_exact(now) != exact:
        return None
    rows = []
    for p in parts:
        to = what_if_target(p["value"])
        overall = strength_weighted_exact({**now, p["key"]: to})
        if overall > exact:
            rows.append({"key": p["key"], "label": p["label"], "from": p["value"], "to": to, "overall": overall,
                         "gain": round(overall - exact, 1), "title": (ADVICE.get(p["key"]) or {}).get("title", "")})
    # Between two that move it the same, the lower part: there is more room to get there.
    rows.sort(key=lambda r: (-r["gain"], r["from"], r["label"]))
    # The number leans on strengths, so ranking by gain alone would only ever say "polish what's already good". The
    # weakest part keeps a row, with the smaller move it honestly makes.
    lowest = min(rows, key=lambda r: (r["from"], r["label"])) if rows else None
    shown = rows[:3] if lowest in rows[:3] else rows[:2] + [lowest]
    return {"now": exact, "rows": shown, "note": WHAT_IF_NOTE} if rows else None


def build(scores, *, exact, app_key, strengths=(), fixes=(), advice=True, what_ifs=None):
    """The card for one take.

    `scores` are the take's parts (1-10 each, HookZ and FeelZ included when they counted), `exact` the overall to
    one decimal, `strengths` and `fixes` the coach's own sentences. A reference listen passes `advice=False`: it
    gets praise only, because nothing in it is advice to the listener. None when there is no number to stand behind.
    """
    if exact is None:
        return None
    exact = round(float(exact), 1)
    labels = labels_for(app_key)
    parts = [{"key": k, "label": labels[k], "value": v}
             for k, v in (scores or {}).items()
             if k in labels and k not in _NO_CARD and k not in NEVER_COUNTED_EXTRAS
             and isinstance(v, (int, float))]
    best_first = sorted(parts, key=lambda p: (-p["value"], p["label"]))
    strong_all = [p for p in best_first if p["value"] >= STRONG_AT]
    weak = sorted((p for p in parts if p["value"] < STRONG_AT), key=lambda p: (p["value"], p["label"]))[:2]
    polish = False
    if advice and not weak and strong_all:
        # Nothing is under 7, so the honest next step is the LOWEST part there is, not a made-up weakness, and not
        # whichever of the two shown strengths happens to be lower: with Breath at 8 under two 9s, "polish agility"
        # would send somebody to work on a 9. That part is the work, so it is not also listed as a strength.
        target = min(strong_all, key=lambda p: (p["value"], p["label"]))
        weak, polish = [target], True
        rest = [p for p in strong_all if p["key"] != target["key"]]
        strong_all = rest or [target]          # one scored part is both: it stays praised, and nothing else is claimed
    strong = strong_all[:2]
    work = [_advice_for(p, app_key) for p in weak] if advice else []
    return {
        "overall": {"exact": exact, "score": int(exact + 0.5), "tier": tier_of(exact), "next": next_of(exact)},
        # What a picture of the card draws. `parts` are the instrument's own dimensions with the numbers the coach
        # gave them, in the instrument's order: a radar's spokes. A dimension the coach did not score is not here,
        # never a zero, and nothing in this list is rounded or worked out: it is the stored score.
        "parts": own_parts(scores, app_key),
        "feedback": feedback_line(strong, weak, best_first[0] if best_first and not strong else None, polish, advice),
        "drill": ({"key": work[0]["key"], "title": work[0]["title"], "minutes": work[0]["minutes"],
                   "builds": plain_label(work[0]["label"])} if work and work[0]["title"] else None),
        "strengths": [{"key": p["key"], "label": p["label"], "value": p["value"]} for p in strong],
        "best": ({"key": best_first[0]["key"], "label": best_first[0]["label"], "value": best_first[0]["value"]}
                 if best_first and not strong else None),
        "work": work,
        # Every scored part's drill (and, for a weak one, how to do it), for the rows and sentences that name a part.
        # A reference listen is nobody's to work on, so it has none.
        "guide": [_guide_for(p, app_key) for p in parts] if advice else [],
        "polish": polish,
        "praise": [str(s)[:300] for s in (strengths or [])][:2],
        "fixes": [str(f)[:300] for f in (fixes or [])][:2] if advice else [],
        "weighting": WEIGHTING,
        # SongZ and the parts of its report (`what_ifs`); None everywhere else, and on a reference listen (it is
        # advice, and that isn't their song).
        "what_if": (what_if(parts, exact) if advice and (profile_for_app(app_key).get("whole_song")
                                                       if what_ifs is None else what_ifs) else None),
        "ladder": ladder(),
    }
