"""Which skill is this? The coach names what it HEARD, in the words of the SkillZ list, on the take it is already scoring.

RapZ let a member pick a style and then scored against the pick; it never said what the take sounded like. This asks for one more
field in the same answer, so it is not a second AI call and costs nothing extra.

* **Off the list is dropped.** The answer has to be one of the keys offered here, or nothing is shown.
* **Unsure is an answer.** A confidence of 1, or null, shows nothing: a style is never guessed to fill a box.
* **It never touches a score.** What was heard and how good it was are two different questions.
* A coach with no group here (the winds, SongZ) is not asked.

Keys and labels mirror `src/personaSkills.js` in the frontend, so what is heard can be added to a profile as it stands.
"""

from .instruments import ACT_STYLES, DANCE_STYLES, MIME_STYLES, profile_for_app

HEARD = {
    "rapz": ("Rapping", "rap style", {
        "alternative_rap": "Alternative Rap 🎸", "boom_bap": "Boom Bap 🥁", "chopper": "Chopper 🚁", "cloud_rap": "Cloud Rap ☁️",
        "club_rap": "Club 🪩", "conscious_rap": "Conscious Rap 🧠", "crunk": "Crunk 🔥", "drill": "Drill ⚔️", "emo_rap": "Emo Rap 🖤",
        "g_funk": "G-Funk 🌴", "gangsta_rap": "Gangsta Rap ⛓️", "hardcore_hip_hop": "Hardcore Hip Hop 🎤", "jazz_rap": "Jazz Rap 🎷",
        "mumble_rap": "Mumble Rap 💤", "old_school": "Old School 📻", "pop_rap": "Pop 🍭", "snap": "Snap 🫰", "trap": "Trap 🏚️"}),
    "singz": ("Singing", "vocal range class, from the notes actually sung", {
        "bass": "Bass 🧔‍♂️", "baritone": "Baritone 🎙️", "tenor": "Tenor 🎤", "countertenor": "Countertenor 🕊️",
        "contralto": "Contralto 🎻", "alto": "Alto 🎶", "mezzo_soprano": "Mezzo-Soprano 🌊", "soprano": "Soprano ☀️"}),
    "guitarz": ("String Instruments", "instrument", {
        "acoustic_guitar": "Acoustic Guitar 🎸", "electric_guitar": "Electric Guitar 🎸", "ukulele": "Ukulele 🎸",
        "banjo": "Banjo 🎸", "mandolin": "Mandolin 🎸"}),
    "bassz": ("String Instruments", "instrument", {"bass_guitar": "Bass Guitar 🎸", "double_bass": "Double Bass 🎻"}),
    "violinz": ("String Instruments", "instrument", {
        "violin": "Violin 🎻", "viola": "Viola 🎻", "cello": "Cello 🎻", "double_bass": "Double Bass 🎻"}),
    "keyz": ("Keyboard Instruments", "instrument", {
        "acoustic_piano": "Acoustic Piano 🎹", "digital_piano": "Digital Piano 🎹", "synthesizer": "Synthesizer 🎹",
        "organ": "Organ 🎹", "harpsichord": "Harpsichord 🎹", "accordion": "Accordion 🎹"}),
    "drumz": ("Percussion Instruments", "drum or cymbal that leads the take", {
        "drums_snare": "Drums (Snare) 🥁", "drums_bass": "Drums (Bass) 🥁", "drums_bongo": "Drums (Bongo) 🥁", "cymbals": "Cymbals 🥁"}),
    "producez": ("Production Techniques", "production technique that stands out most", {
        "beat_making": "Beat Making 🎚️", "sampling": "Sampling 🎵", "sound_design": "Sound Design 🎛️",
        "arrangement": "Arrangement 🎼", "synthesis": "Synthesis 🎹", "drum_programming": "Drum Programming 🥁"}),
}
HEARD["dancez"] = ("Dance Styles", "dance style", dict(DANCE_STYLES))
HEARD["actz"] = ("Acting", "kind of acting that stands out most", dict(ACT_STYLES))
HEARD["mimez"] = ("Performance", "kind of silent performance", {**dict(MIME_STYLES), "drama": "Drama 🎭", "comedy": "Comedy 😂"})
SURE_ENOUGH = 2     # of 3


def ask(app_key):
    """The instruction, placed before the prompt's own contract. Empty when this coach has no list."""
    row = HEARD.get(app_key)
    if not row:
        return ""
    group, what, skills = row
    see = bool(profile_for_app(app_key).get("visual"))
    return (f"ONE MORE FIELD in the JSON you return, beside the ones listed at the end: \"skill_heard\": "
            f"{{\"key\": \"<one key>\", \"confidence\": <1-3>, \"why\": \"<one short plain sentence: what you {'saw' if see else 'heard'} that says so>\"}}. "
            f"It names the {what} you actually {'SEE' if see else 'HEAR'} in this take, whatever they said they were going for. "
            f"Use exactly one of these keys: {', '.join(skills)}. "
            f"If none fits or you cannot tell, use null. It never changes any score.")


def clean(raw, app_key):
    """{key, label, group, why}, or None. Used on the way in, and again on every way out of storage."""
    row = HEARD.get(app_key)
    if not row or not isinstance(raw, dict):
        return None
    group, _, skills = row
    key = raw.get("key")
    if not isinstance(key, str) or key not in skills:
        return None
    sure = raw.get("confidence", SURE_ENOUGH)
    if isinstance(sure, bool) or not isinstance(sure, (int, float)) or sure < SURE_ENOUGH:
        return None
    return {"key": key, "label": skills[key], "group": group, "why": " ".join(str(raw.get("why") or "").split())[:240]}


def kept(stored):
    """The same check for one already cleaned and stored, where the coach that gave it is not at hand."""
    if not isinstance(stored, dict):
        return None
    for app_key, (group, _, skills) in HEARD.items():
        if stored.get("group") == group:
            if got := clean({"key": stored.get("key"), "why": stored.get("why")}, app_key):
                return got
    return None
