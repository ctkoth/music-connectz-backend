"""The instrument catalogue Instrumental ConnectZ offers beyond its core parts, from the family/origin list the
composer was given (instrument_catalog.csv). Each entry is ONE playable part with the General MIDI voice the .mid
will use for it.

Two honest limits, both shown to the member rather than hidden:

  * ``approx`` — the GM voice is the NEAREST standard sound, not the instrument itself. A Koto is a real koto; a Balalaika
    plays as a nylon guitar. The picker marks these so nobody thinks the .mid carries the real instrument.
  * Not offered at all, on purpose: unpitched percussion (congas, djembe, tabla, cajón, taiko, shakers…) and solo voices
    (soprano, throat singing, beatboxing…). The composer writes PITCHED lines, and an unpitched part on the drum channel
    would play the kit's sounds, not the instrument's. Choir is already a part (``choir``), and the kit is ``drums``.

Regions come from the list's own Origin_Type column (``region_of``), so the picker can group by where an instrument is
from. They describe origin, not who plays it.
"""

# (id, label, family, origin, General MIDI program, approx)
CATALOG = [
    # Strings – Plucked
    ("classical_guitar", "Classical guitar", "Strings – Plucked", "Western", 24, False),
    ("mandolin", "Mandolin", "Strings – Plucked", "Western / Italian", 25, True),
    ("banjo", "Banjo", "Strings – Plucked", "American", 105, False),
    ("ukulele", "Ukulele", "Strings – Plucked", "Hawaiian", 24, True),
    ("harp", "Harp", "Strings – Plucked", "Various", 46, False),
    ("lute", "Lute", "Strings – Plucked", "European", 24, True),
    ("oud", "Oud", "Strings – Plucked", "Middle Eastern", 24, True),
    ("sitar", "Sitar", "Strings – Plucked", "Indian", 104, False),
    ("balalaika", "Balalaika", "Strings – Plucked", "Russian", 24, True),
    ("koto", "Koto", "Strings – Plucked", "Japanese", 107, False),
    ("shamisen", "Shamisen", "Strings – Plucked", "Japanese", 106, False),
    ("pipa", "Pipa", "Strings – Plucked", "Chinese", 107, True),
    ("charango", "Charango", "Strings – Plucked", "Andean", 24, True),
    ("cuatro", "Cuatro", "Strings – Plucked", "Latin American", 24, True),
    ("kora", "Kora", "Strings – Plucked", "West African", 46, True),
    ("kalimba", "Kalimba / mbira", "Strings – Plucked", "African", 108, False),
    ("qanun", "Qanun", "Strings – Plucked", "Middle Eastern", 15, True),
    ("santoor", "Santoor", "Strings – Plucked", "Indian / Persian", 15, True),
    ("bandura", "Bandura", "Strings – Plucked", "Ukrainian", 24, True),
    ("bouzouki", "Bouzouki", "Strings – Plucked", "Greek", 105, True),
    ("domra", "Domra", "Strings – Plucked", "Russian", 24, True),
    # Strings – Bowed
    ("violin", "Violin", "Strings – Bowed", "Western", 40, False),
    ("viola", "Viola", "Strings – Bowed", "Western", 41, False),
    ("cello", "Cello", "Strings – Bowed", "Western", 42, False),
    ("double_bass", "Double bass", "Strings – Bowed", "Western", 43, False),
    ("erhu", "Erhu", "Strings – Bowed", "Chinese", 110, True),
    ("sarangi", "Sarangi", "Strings – Bowed", "Indian", 110, True),
    ("nyckelharpa", "Nyckelharpa", "Strings – Bowed", "Swedish", 110, True),
    ("hardanger_fiddle", "Hardanger fiddle", "Strings – Bowed", "Norwegian", 110, True),
    ("rebab", "Rebab", "Strings – Bowed", "Middle Eastern / SE Asian", 110, True),
    ("kemenche", "Kemenche", "Strings – Bowed", "Turkish / Greek", 110, True),
    ("gadulka", "Gadulka", "Strings – Bowed", "Bulgarian", 110, True),
    ("morin_khuur", "Morin khuur", "Strings – Bowed", "Mongolian", 110, True),
    # Woodwinds
    ("piccolo", "Piccolo", "Woodwinds", "Western", 72, False),
    ("flute", "Flute", "Woodwinds", "Western", 73, False),
    ("clarinet", "Clarinet", "Woodwinds", "Western", 71, False),
    ("bass_clarinet", "Bass clarinet", "Woodwinds", "Western", 71, True),
    ("oboe", "Oboe", "Woodwinds", "Western", 68, False),
    ("english_horn", "English horn", "Woodwinds", "Western", 69, False),
    ("bassoon", "Bassoon", "Woodwinds", "Western", 70, False),
    ("sax_soprano", "Saxophone (soprano)", "Woodwinds", "Western", 64, False),
    ("sax_alto", "Saxophone (alto)", "Woodwinds", "Western", 65, False),
    ("sax_tenor", "Saxophone (tenor)", "Woodwinds", "Western", 66, False),
    ("sax_baritone", "Saxophone (baritone)", "Woodwinds", "Western", 67, False),
    ("recorder", "Recorder", "Woodwinds", "Western", 74, False),
    ("shakuhachi", "Shakuhachi", "Woodwinds", "Japanese", 77, False),
    ("bansuri", "Bansuri", "Woodwinds", "Indian", 73, True),
    ("dizi", "Dizi", "Woodwinds", "Chinese", 73, True),
    ("quena", "Quena", "Woodwinds", "Andean", 73, True),
    ("ney", "Ney", "Woodwinds", "Middle Eastern", 73, True),
    ("duduk", "Duduk", "Woodwinds", "Armenian", 68, True),
    ("zurna", "Zurna", "Woodwinds", "Middle Eastern / Balkan", 68, True),
    ("pan_flute", "Pan flute", "Woodwinds", "Andean / Various", 75, False),
    ("bagpipes", "Bagpipes", "Woodwinds", "Various", 109, False),
    ("shawm", "Shawm", "Woodwinds", "European / Middle Eastern", 68, True),
    ("hulusi", "Hulusi", "Woodwinds", "Chinese", 76, True),
    # Brass
    ("trumpet", "Trumpet", "Brass", "Western", 56, False),
    ("cornet", "Cornet", "Brass", "Western", 56, True),
    ("flugelhorn", "Flugelhorn", "Brass", "Western", 56, True),
    ("french_horn", "French horn", "Brass", "Western", 60, False),
    ("trombone", "Trombone", "Brass", "Western", 57, False),
    ("bass_trombone", "Bass trombone", "Brass", "Western", 57, True),
    ("euphonium", "Euphonium", "Brass", "Western", 58, True),
    ("tuba", "Tuba", "Brass", "Western", 58, False),
    ("alpine_horn", "Alpine horn", "Brass", "Swiss", 60, True),
    ("didgeridoo", "Didgeridoo", "Brass", "Australian Aboriginal", 76, True),
    # Keyboards
    ("harpsichord", "Harpsichord", "Keyboards", "Western", 6, False),
    ("clavichord", "Clavichord", "Keyboards", "Western", 6, True),
    ("celesta", "Celesta", "Keyboards", "Western", 8, False),
    ("accordion", "Accordion", "Keyboards", "European", 21, False),
    ("harmonium", "Harmonium", "Keyboards", "Indian / Western", 20, True),
    ("melodica", "Melodica", "Keyboards", "Western", 22, True),
    ("wurlitzer", "Electric piano (Wurlitzer)", "Keyboards", "Western", 5, True),
    ("pipe_organ", "Pipe organ", "Keyboards", "Western", 19, False),
    # Percussion – Pitched
    ("marimba", "Marimba", "Percussion – Pitched", "African / Western", 12, False),
    ("vibraphone", "Vibraphone", "Percussion – Pitched", "Western", 11, False),
    ("xylophone", "Xylophone", "Percussion – Pitched", "Various", 13, False),
    ("glockenspiel", "Glockenspiel", "Percussion – Pitched", "Western", 9, False),
    ("steel_pan", "Steel pan", "Percussion – Pitched", "Trinidadian", 114, False),
    ("handpan", "Handpan", "Percussion – Pitched", "Modern", 114, True),
    ("balafon", "Balafon", "Percussion – Pitched", "West African", 12, True),
    ("tubular_bells", "Tubular bells", "Percussion – Pitched", "Western", 14, False),
    ("hang_drum", "Hang drum", "Percussion – Pitched", "Modern", 114, True),
    # Electronic / Modern (the pitched ones; synth patches are already the lead and pad parts)
    ("theremin", "Theremin", "Electronic / Modern", "Electronic", 92, True),
    ("ondes_martenot", "Ondes Martenot", "Electronic / Modern", "Electronic", 92, True),
    ("stylophone", "Stylophone", "Electronic / Modern", "Electronic", 80, True),
]

# The list's own Origin_Type strings, grouped. Anything not named here is "Other", and a test holds every catalogue
# origin to a group so a new origin cannot quietly land nowhere.
_REGIONS = {
    "European": ("Western", "Western / Italian", "European", "Swiss", "Swedish", "Norwegian", "Bulgarian", "Greek"),
    "American": ("American", "Latin American", "Andean", "Hawaiian", "Trinidadian", "Afro-Cuban"),
    "Indian": ("Indian", "Indian / Persian", "Indian / Western"),
    "Russian": ("Russian", "Ukrainian"),
    "Asian": ("Chinese", "Japanese", "Mongolian"),
    "Middle Eastern": ("Middle Eastern", "Middle Eastern / SE Asian", "Middle Eastern / Balkan", "European / Middle Eastern",
                       "Turkish / Greek", "Armenian"),
    "African": ("African", "West African"),
    "Other": ("Various", "Andean / Various", "Modern", "Electronic", "Australian Aboriginal"),
}
REGION_ORDER = ("European", "American", "Indian", "Russian", "Asian", "Middle Eastern", "African", "Other")
_ORIGIN_REGION = {origin: region for region, origins in _REGIONS.items() for origin in origins}


def region_of(origin):
    """The region an Origin_Type string belongs to. Unknown origins are 'Other', never dropped."""
    return _ORIGIN_REGION.get(origin, "Other")


def entries():
    """Every catalogue entry as the backend's instrument table holds it."""
    return {
        iid: {"label": label, "program": program, "family": family, "origin": origin,
              "region": region_of(origin), "approx": approx}
        for iid, label, family, origin, program, approx in CATALOG
    }


# Not offered, and why. Read by the test that pins the boundary, so a row cannot be dropped silently.
NOT_OFFERED = {
    "unpitched percussion": "the composer writes pitched lines; the drum channel would play the kit, not the instrument",
    "solo voices": "a solo sung part is a voice, not an instrument; Choir is the voice part",
    "duplicates": "Hammond organ, electric organ, Electric Piano (Rhodes) and the synth parts are already offered",
}
