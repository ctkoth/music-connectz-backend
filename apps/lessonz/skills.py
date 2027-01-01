"""What can be taught, and what counts as being good enough to teach it.

Teaching opens at 6 out of 10, and until January 2027 the only number most members could reach it with was their SkillZ level:
500 XP a level, earned by turning up. Nobody had to be any good. It is one of these three now, the highest of them:

- **the AI coach**: the middle score of the last 10 takes in that skill, once there are 3;
- **other members**: the middle rating of the work they used the skill on, once 3 people have rated it;
- a rating the platform's owner set by hand.

The skill in the menu was "guitar" and the coach's is "guitarz", so a guitarist could never qualify at all. `key_of` is what
makes them one skill, whichever way it was written.
"""
MIN_RATERS = 3
MIN_TAKES = 3
LAST_TAKES = 10

# key, label, emoji, the coach that hears it (or ""), and the words a member's own skill has in it.
SKILLS = [
    ("singz", "Singing", "🎤", "singz", ("sing", "vocal")),
    ("rapz", "Rapping", "🎙️", "rapz", ("rap", "emcee")),
    ("guitarz", "Guitar", "🎸", "guitarz", ("guitar",)),
    ("bassz", "Bass", "🎸", "bassz", ("bass",)),
    ("keyz", "Piano & keys", "🎹", "keyz", ("piano", "key", "synth", "organ")),
    ("drumz", "Drums", "🥁", "drumz", ("drum", "percussion")),
    ("violinz", "Violin & strings", "🎻", "violinz", ("violin", "fiddle", "strings", "viola", "cello")),
    ("saxz", "Saxophone", "🎷", "saxz", ("sax",)),
    ("trumpetz", "Trumpet & brass", "🎺", "trumpetz", ("trumpet", "trombone", "brass")),
    ("flutez", "Flute", "🪈", "flutez", ("flute",)),
    ("clarinetz", "Clarinet", "🎶", "clarinetz", ("clarinet",)),
    ("producez", "Making beats", "🎛️", "producez", ("produc", "beat", "daw")),
    ("songz", "Songwriting", "📝", "songz", ("songwrit", "lyric", "write")),
    ("dj", "DJing", "🎧", "", ("dj", "deejay", "scratch", "turntabl")),
    ("mixing", "Mixing & mastering", "🎚️", "", ("mix", "master")),
    ("designz", "Design", "🎨", "designz", ("design", "illustrat", "photoshop")),
    ("shotz", "Photo & video", "📷", "", ("photo", "video", "film", "shot", "camera")),
    ("directz", "Directing", "🎬", "", ("direct",)),
    ("dancez", "Dance", "💃", "dancez", ("danc", "choreo")),
    ("actz", "Acting", "🎭", "actz", ("act", "theat", "drama")),
    ("mimez", "Mime", "🤫", "mimez", ("mime", "pantomime")),
]
BY_KEY = {s[0]: s for s in SKILLS}


def tidy(skill):
    return " ".join(str(skill or "").strip().lower().split())[:60]


def key_of(skill):
    """The skill this is, or the words as they came when it is none of ours."""
    s = tidy(skill)
    if s in BY_KEY:
        return s
    # "beatmatching" is DJing and "bass guitar" is bass, so the more particular ones are asked first.
    if "beatmatch" in s or "beat juggl" in s or "beat_juggl" in s:
        return "dj"
    if s in ("mc", "emcee"):
        return "rapz"
    for key in ["bassz"] + [k[0] for k in SKILLS]:
        for word in BY_KEY[key][4]:
            if s.startswith(word) or any(part.startswith(word) for part in s.replace("_", " ").replace("-", " ").split()):
                return key
    return s


def names_for(skill):
    """Every way this skill was written down before there was one list."""
    key = key_of(skill)
    out = {key, tidy(skill)}
    if key in BY_KEY:
        out |= set(BY_KEY[key][4]) | {BY_KEY[key][1].lower(), key.rstrip("z")}
        out |= {"singz": {"vocals"}, "drumz": {"drums"}, "saxz": {"saxophone"}, "producez": {"dawz"}, "songz": {"writez"}}.get(key, set())
    return out


def label_of(skill):
    s = BY_KEY.get(key_of(skill))
    return s[1] if s else tidy(skill).title()


def served():
    return [{"key": k, "label": lab, "emoji": e, "coach": c} for k, lab, e, c, _ in SKILLS]


def _middle(scores):
    scores = sorted(scores)
    n = len(scores)
    return scores[n // 2] if n % 2 else round((scores[n // 2 - 1] + scores[n // 2]) / 2, 1)


def standing(user, skill):
    """{rating, why, next}: the rating, where it came from, and what is still missing when there is none."""
    from apps.economy.models import DesignScore, SkillRating, TakeScore

    from .models import TeacherSkillRating
    key, found, short = key_of(skill), [], []
    row = TeacherSkillRating.objects.filter(user=user, skill__in=names_for(skill)).order_by("-rating").first()
    if row:
        found.append((float(row.rating), "Set by Music ConnectZ"))
    coach = BY_KEY[key][3] if key in BY_KEY else ""
    if coach:
        word = "design" if coach == "designz" else "take"
        # The design coach keeps its reads in a table of their own: a picture is not a take.
        reads = (DesignScore.objects.filter(user=user) if coach == "designz"
                 else TakeScore.objects.filter(user=user, app_key=coach, overall__isnull=False))
        takes = list(reads
                     .order_by("-created_at").values_list("overall", flat=True)[:LAST_TAKES])
        if len(takes) >= MIN_TAKES:
            found.append((float(_middle(takes)), f"The AI coach, over your last {len(takes)} {word}s"))
        else:
            n = MIN_TAKES - len(takes)
            short.append(f"{n} more {word}{'' if n == 1 else 's'} scored by the AI coach")
    votes = [s for name, s in SkillRating.objects.filter(subject=user).values_list("skill", "score") if key_of(name) == key]
    if len(votes) >= MIN_RATERS:
        found.append((float(_middle(votes)), f"{len(votes)} ratings from other members"))
    else:
        n = MIN_RATERS - len(votes)
        short.append(f"{n} more member{'' if n == 1 else 's'} rating work you used it on")
    best = max(found, default=(0.0, ""))
    return {"skill": key, "label": label_of(skill), "rating": best[0], "why": best[1], "coach": coach,
            "next": "" if best[0] >= 6 else ("Needs " + ", or ".join(short) + "." if short else "It opens at 6 out of 10.")}
