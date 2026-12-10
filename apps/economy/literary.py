"""Literary devices the Ghostwriter coach looks for. Each has what it is, said in the app. A device is scored only
where the member's own words use it, and the quoted line has to be in what they wrote. None of this moves the overall."""
import re

DEVICES = {
    # Comparing
    "metaphor": ("Metaphor", "Comparing", "Calls one thing another: \"my mind is a prison\"."),
    "simile": ("Simile", "Comparing", "Compares with like or as: \"cold like January\"."),
    "analogy": ("Analogy", "Comparing", "Explains one thing by walking through how it works like another."),
    "personification": ("Personification", "Comparing", "Gives a thing human actions: \"the city don't sleep\"."),
    "symbolism": ("Symbolism", "Comparing", "An object stands for an idea: a cage for being stuck."),
    "allusion": ("Allusion", "Comparing", "Points at a person, story or event the listener knows."),
    # Wordplay
    "double_meaning": ("Double meaning (double entendre)", "Wordplay", "One line that reads two ways, both on purpose."),
    "pun": ("Pun", "Wordplay", "Plays on a word with two senses or a sound-alike."),
    "homophone": ("Homophone play", "Wordplay", "Words that sound the same and mean different things: mourning / morning."),
    "homonym": ("Homonym play", "Wordplay", "One spelling or sound doing two jobs: \"spit\" as rapping and as saliva."),
    "idiom": ("Idiom flip", "Wordplay", "Takes a common saying and twists it."),
    "euphemism": ("Euphemism", "Wordplay", "A softer way to say a hard thing: \"passed\" for died."),
    "metonymy": ("Metonymy", "Wordplay", "Names something by what goes with it: \"the crown\" for the king."),
    "synecdoche": ("Synecdoche", "Wordplay", "A part for the whole: \"wheels\" for a car."),
    # Sound
    "alliteration": ("Alliteration", "Sound", "Same starting sound close together: \"pain pays poorly\"."),
    "assonance": ("Assonance", "Sound", "Repeated vowel sounds: \"low road home\"."),
    "consonance": ("Consonance", "Sound", "Repeated consonant sounds inside or at the end of words."),
    "onomatopoeia": ("Onomatopoeia", "Sound", "A word that sounds like the noise: \"bang\", \"hiss\"."),
    "internal_rhyme": ("Internal rhyme", "Sound", "Rhymes inside a line, not only at the end."),
    # Contrast and emphasis
    "hyperbole": ("Hyperbole", "Emphasis", "Deliberate overstatement: \"I waited a thousand years\"."),
    "understatement": ("Understatement", "Emphasis", "Says less than is meant so it hits harder."),
    "irony": ("Irony", "Emphasis", "What happens or is said runs against what was expected."),
    "oxymoron": ("Oxymoron", "Emphasis", "Two opposite words together: \"loud silence\"."),
    "paradox": ("Paradox", "Emphasis", "Sounds impossible but is true: \"I lost to find myself\"."),
    "antithesis": ("Antithesis", "Emphasis", "Opposites set in matching halves of a line."),
    "juxtaposition": ("Juxtaposition", "Emphasis", "Two unlike images side by side so each shows the other."),
    # Structure
    "anaphora": ("Anaphora", "Structure", "Lines that start with the same words."),
    "epistrophe": ("Epistrophe", "Structure", "Lines that end with the same words."),
    "repetition": ("Repetition / refrain", "Structure", "A word or line brought back so it sticks."),
    "enjambment": ("Enjambment", "Structure", "A sentence that runs past the end of its line."),
    "foreshadowing": ("Foreshadowing", "Structure", "A hint early on of what comes later."),
    # Speaking to the listener
    "rhetorical_question": ("Rhetorical question", "Persuasion", "A question asked to make a point, not to be answered."),
    "apostrophe": ("Apostrophe", "Persuasion", "Talking straight to someone absent, or to a thing: \"Death, back up\"."),
    "bandwagon": ("Bandwagon (herd mentality, ad populum)", "Persuasion", "Pulls the listener in because everyone is doing it."),
    "ethos": ("Ethos", "Persuasion", "Asks to be believed because of who you are or what you lived."),
    "pathos": ("Pathos", "Persuasion", "Moves the listener through feeling."),
    "logos": ("Logos", "Persuasion", "Makes the case with reasons or facts."),
}

MAX_SUGGESTIONS = 8
MAX_USES = 24


def gain(value, room):
    """The model's estimate of points to be won, held between 0 and the points that are left. None if it gave none."""
    try:
        return round(max(0.0, min(float(room), float(value))), 1)
    except (TypeError, ValueError):
        return None


def ask():
    keys = ", ".join(f"{k} ({v[0]})" for k, v in DEVICES.items())
    return (
        "ALSO read for these literary devices: " + keys + ".\n"
        "Add to the JSON: \"devices\": [one row for EVERY time the lyrics REALLY use one (a device used three times is three rows, and words doing two devices at once are a row for each): {\"key\", \"score\": <1-10 how well it works>, "
        "\"quote\": <the exact words from the lyrics>, \"why\": <one sentence>, \"try\": <one sentence: how to make it hit harder>, \"gain\": <points that change would add to this use's score>}], "
        f"\"suggestions\": [up to {MAX_SUGGESTIONS} devices NOT used that would fit this song: {{\"key\", \"why\", "
        "\"try\": <an example line written for this song>, \"gain\": <points, to one decimal, adding it would add to the overall>}]. "
        "Be honest with every gain: 0 is a valid answer. Never claim a device that isn't there. The devices used do not change the overall.\n"
    )


def _flat(s):
    return " ".join(re.findall(r"[a-z0-9']+", str(s).lower().replace("’", "'")))


COMBO_STEP, COMBO_MIN, COMBO_MAX = 0.5, 6, 2.0


def combos(used, words):
    """Two or more different devices working on the same words. Counted here from the quotes, so it costs no model run.
    The best one's score, plus COMBO_STEP for each other device that scores COMBO_MIN or better: a weak one adds nothing."""
    line = words.split()
    spans = []
    for u in used:
        q = _flat(u["quote"]).split()
        at = next((i for i in range(len(line) - len(q) + 1) if line[i:i + len(q)] == q), None)
        if at is not None and u["score"] >= COMBO_MIN:
            spans.append((at, at + len(q), u))
    out, taken = [], set()
    for a, b, head in sorted(spans, key=lambda s: (-s[2]["score"], s[1] - s[0])):
        if (a, head["key"]) in taken:
            continue
        group = {head["key"]: (a, b, head)}
        for c, e, u in spans:
            shared = min(b, e) - max(a, c)
            # sharing the whole of the shorter quote, or two words: touching on one stray word is not a combination
            if u["key"] not in group and (c, u["key"]) not in taken and shared > 0 and shared >= min(2, b - a, e - c):
                group[u["key"]] = (c, e, u)
        if len(group) < 2:
            continue
        taken.update((s[0], k) for k, s in group.items())
        bonus = min(COMBO_MAX, COMBO_STEP * (len(group) - 1), 10 - head["score"])
        out.append({"quote": head["quote"], "names": [s[2]["name"] for s in group.values()],
                    "base": head["score"], "bonus": bonus, "score": head["score"] + bonus})
    return out


def read(d, text, overall=10):
    """The model's devices, kept only where the key is ours and the quote is really in the lyrics."""
    def meta(k):
        name, group, what = DEVICES[k]
        return {"key": k, "name": name, "group": group, "what": what}

    words = f" {_flat(text)} "
    used, seen = [], set()
    for row in d.get("devices") if isinstance(d.get("devices"), list) else []:
        try:
            k, quote = row["key"], str(row["quote"]).strip()
            score = max(1, min(10, int(round(float(row["score"])))))
        except (KeyError, TypeError, ValueError):
            continue
        if len(used) >= MAX_USES or (k, _flat(quote)) in seen or k not in DEVICES or not _flat(quote) or f" {_flat(quote)} " not in words:
            continue
        seen.add((k, _flat(quote)))
        used.append({**meta(k), "score": score, "gain": gain(row.get("gain"), 10 - score), "quote": quote[:200],
                     "why": str(row.get("why") or "")[:300], "try": str(row.get("try") or "")[:300]})
    ideas = []
    seen = {u["key"] for u in used}
    for row in d.get("suggestions") if isinstance(d.get("suggestions"), list) else []:
        k = row.get("key") if isinstance(row, dict) else None
        if k in DEVICES and k not in seen and len(ideas) < MAX_SUGGESTIONS:
            seen.add(k)
            ideas.append({**meta(k), "gain": gain(row.get("gain"), 10 - overall), "why": str(row.get("why") or "")[:300], "try": str(row.get("try") or "")[:300]})
    return {"devices": used, "suggestions": ideas, "combos": combos(used, words)}
