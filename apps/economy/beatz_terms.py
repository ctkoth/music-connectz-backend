"""What a BeatZ license lets a buyer do, in one place: the options a producer can sell, the limits on each, and the written
agreement both sides keep.

Every limit is a number a person can check (streams, copies sold, music videos, radio stations, years) or a yes/no, never a
phrase like "limited use". The numbers here are where a new listing STARTS. They are the producer's to change, and they are not
an industry rule: other stores leave them to the producer too.

The agreement is written by this file from those numbers and copied onto the purchase the moment it is bought, so changing a
listing later cannot change what somebody already paid for. It is plain wording, not a lawyer's, and it says so.
"""

# What a buyer gets in the way of files. `audio` is the single file a listing made before previews existed.
FILE_LABEL = {"preview": "Tagged preview (MP3)", "mp3": "MP3 (no tag)", "wav": "WAV (no tag)", "stems": "Stems (.zip)",
              "audio": "The beat"}

LIMITS = (
    ("streams", "Streams", "audio streams, all services together"),
    ("copies", "Copies sold", "downloads and physical copies"),
    ("videos", "Music videos", "music videos"),
    ("radio", "Radio stations", "radio stations"),
    ("years", "Years", "years from the day it is bought"),
)
LIMIT_KEYS = tuple(k for k, _, _ in LIMITS)
LIMIT_MAX = 100_000_000

# `needs`: the file that has to be there before the option can be sold. `gives`: what the buyer can download, best first.
OPTIONS = {
    "free": {"label": "Free, not for profit", "needs": "preview", "gives": ("preview",), "paid": False,
             "says": "The tagged MP3, to write and practise to. Nothing made with it may earn money.",
             "terms": {"streams": 0, "copies": 0, "videos": 0, "radio": 0, "years": None, "shows": False, "share": 50}},
    "mp3": {"label": "MP3 lease", "needs": "mp3", "gives": ("mp3",), "paid": True,
            "says": "The MP3 with no tag. Release a song with it, up to the limits.",
            "terms": {"streams": 50_000, "copies": 2_000, "videos": 1, "radio": 0, "years": None, "shows": True, "share": 50}},
    "wav": {"label": "WAV lease", "needs": "wav", "gives": ("wav", "mp3"), "paid": True,
            "says": "Studio-quality WAV and MP3. Higher limits.",
            "terms": {"streams": 250_000, "copies": 5_000, "videos": 1, "radio": 2, "years": None, "shows": True, "share": 50}},
    "stems": {"label": "Stems lease", "needs": "stems", "gives": ("stems", "wav", "mp3"), "paid": True,
              "says": "Every part on its own track, so it can be mixed around the voice.",
              "terms": {"streams": 500_000, "copies": 10_000, "videos": 2, "radio": 5, "years": None, "shows": True, "share": 50}},
    "unlimited": {"label": "Unlimited lease", "needs": "wav", "gives": ("stems", "wav", "mp3"), "paid": True,
                  "says": "No limits on streams, sales or videos. Other artists can still license the beat.",
                  "terms": {"streams": None, "copies": None, "videos": None, "radio": None, "years": None, "shows": True, "share": 50}},
    "exclusive": {"label": "Exclusive", "needs": "wav", "gives": ("stems", "wav", "mp3"), "paid": True,
                  "says": "One artist. No limits, and the beat comes off the market. Licenses sold before stay valid.",
                  "terms": {"streams": None, "copies": None, "videos": None, "radio": None, "years": None, "shows": True, "share": 50}},
}
ORDER = tuple(OPTIONS)
# Sold before limits were written down: the producer never stated any, so none can be claimed now.
UNSTATED = {**{k: None for k in LIMIT_KEYS}, "shows": True, "share": None}

RULES_NOTE = ("The limits are the producer's own and are written into the agreement you keep. It is plain wording, not legal "
              "advice. For a label deal or an advert, have a lawyer read it.")


def clean_terms(raw, option):
    """The producer's limits for one option. Junk keeps the starting number; blank or None is no limit. Raises ValueError."""
    base = dict(OPTIONS[option]["terms"])
    if option in ("free", "unlimited", "exclusive"):     # what these words MEAN is fixed; only the songwriting share is theirs
        keys = ("share",)
    else:
        keys = (*LIMIT_KEYS, "shows", "share")
    raw = raw if isinstance(raw, dict) else {}
    for k in keys:
        if k not in raw:
            continue
        v = raw[k]
        if k == "shows":
            if not isinstance(v, bool):
                raise ValueError("Paid shows is yes or no.")
            base[k] = v
            continue
        if v in (None, "") and k != "share":
            base[k] = None
            continue
        if isinstance(v, bool) or not str(v).strip().isdigit():
            raise ValueError(f"{'Songwriting share' if k == 'share' else dict((a, b) for a, b, _ in LIMITS)[k]} is a whole number.")
        n = int(str(v).strip())
        top = 100 if k == "share" else 99 if k == "years" else LIMIT_MAX
        if n > top:
            raise ValueError(f"That's over {top:,}. Leave it blank for no limit." if k != "share" else "A share is 0 to 100%.")
        if k == "years" and n == 0:
            raise ValueError("A license lasts at least a year. Leave it blank for no end date.")
        base[k] = n
    return base


def lines(terms, option):
    """The limits as sentences, the same ones on the button, in the library and in the agreement."""
    t = {**UNSTATED, **(terms or {})}
    if option == "free":
        return ["Write, practise and post it for nothing", "Nothing made with it may earn money", "Credit the producer"]
    out = []
    for k, _, what in LIMITS[:4]:
        n = t.get(k)
        if n is None:
            continue
        out.append(f"No {what}" if n == 0 else f"Up to {n:,} {what if n != 1 else what[:-1]}")
    if not out:
        out.append("No limit on streams, sales, videos or radio")
    out.append("Paid shows: yes" if t.get("shows") else "Paid shows: no")
    out.append("No end date" if t.get("years") is None else f"Ends after {t['years']} year{'' if t['years'] == 1 else 's'}")
    if t.get("share") is not None:
        out.append(f"Songwriting: the producer keeps {t['share']}% of the publishing")
    out.append("Credit the producer")
    return out


def money(cents):
    return f"${(cents or 0) / 100:,.2f}"


def agreement(*, number, title, producer, buyer, option, terms, price_cents, on, files, ends=None):
    """The agreement as plain text. Built only from what the listing said when it was bought."""
    o = OPTIONS[option]
    t = {**UNSTATED, **(terms or {})}
    body = [
        "BEAT LICENSE", "",
        f"License number: {number}",
        f"Beat: {title}",
        f"Producer (licensor): @{producer} on Music ConnectZ",
        f"Artist (licensee): @{buyer} on Music ConnectZ",
        f"License: {o['label']}",
        f"Price paid: {money(price_cents) if price_cents else 'nothing'}",
        f"Date: {on:%B %d, %Y}".replace(" 0", " "),
        f"Ends: {f'{ends:%B %d, %Y}'.replace(' 0', ' ') if ends else 'no end date'}",
        f"Files: {', '.join(FILE_LABEL[f] for f in files) or 'none'}", "",
        "1. WHAT THE ARTIST MAY DO",
    ]
    body += [f"   - {x}." for x in lines(t, option)]
    if option == "free":
        body += ["", "2. MONEY", "   This license is for work that earns nothing. To release or sell a song with the beat, buy one of the paid licenses."]
    else:
        body += ["", "2. THE SONG",
                 "   The artist may record over the beat, change its length and arrangement, and release the finished song in their own "
                 "name. The artist owns their words and their performance."]
    if option == "exclusive":
        body += ["", "3. EXCLUSIVE",
                 "   From this date the producer will not license the beat to anybody else. Licenses sold before this date stay valid "
                 "on their own terms. The producer remains its author."]
    else:
        body += ["", "3. NOT EXCLUSIVE",
                 "   The producer still owns the beat and may license it to other artists. The artist may not register the song or the "
                 "beat with YouTube Content ID or any similar system in a way that claims other people's use of the beat."]
    body += ["", "4. WHAT THE ARTIST MAY NOT DO",
             "   Sell, lend or give away the beat itself, on its own or as a sample or loop, or claim to have made it.",
             "", "5. CREDIT", f"   Where credits are shown, name the producer: \"Produced by {producer}\"."]
    if t.get("share") is not None and option != "free":
        body += ["", "6. SONGWRITING",
                 f"   The producer keeps {t['share']}% of the publishing (the songwriter's share) in the finished song. The artist keeps "
                 f"{100 - t['share']}%."]
    body += ["", "The producer states that the beat is their own work, or that they have the right to license it.", "",
             "This is a plain-language agreement made by both members on Music ConnectZ. Music ConnectZ is not a party to it. It is not "
             "legal advice."]
    return "\n".join(body)
