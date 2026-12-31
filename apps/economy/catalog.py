"""Static economy config: SpecZ marketplace, per-tier limits, royalty cashout."""
import math

from .models import TIER_FREE, TIER_PREMIUM, TIER_STATZ, TIER_DEBUG

# ---- SpecZ: metadata a member writes and attaches to an app. ----
#
# This was a catalog of six analytics products — "Audience Demographics",
# "Engagement Heatmap", "Genre Intelligence" and so on, priced 499-1299 — and
# the catalog is gone because NOTHING PRODUCED ANY OF THEM. Nothing read
# `specz_purchases` except the endpoint that wrote it, and no code anywhere
# generated a demographics report. Buying one bought a row in a table.
#
# The tab, meanwhile, had built something that does work: pick an app, write a
# label and a value, attach it. That exists after purchase because the member
# typed it. It just never charged for it — `persist()` wrote to localStorage,
# no API call, no balance touched — while MembershipZ sold SpecZ as THE
# StatZ-only perk.
#
# So there were two SpecZ, one that charged for nothing and one that delivered
# for free, and the fix is not to connect them: wiring the tab to that catalog
# would have taken 999 real SpinaZ for a report that does not exist, which is
# the same bug with a working till attached. SpecZ is the thing that delivers,
# and it charges now.
SPECZ_PRICE_SPINAZ = 250          # flat — what the tab already told people

# Where a SpecZ can be attached. Keys are TAB keys, so a stored SpecZ can link
# back to the app it describes (`goToSpot(app_key)`) instead of naming one and
# leaving the member to go and find it.
SPECZ_APPS = [
    {"key": "postz", "name": "PostZ", "icon": "postz.png"},
    {"key": "battlez", "name": "BattleZ", "icon": "battlez.png"},
    {"key": "collabz", "name": "CollabZ", "icon": "collabz.png"},
    {"key": "singz", "name": "SingZ", "icon": "singz.png"},
    {"key": "rapz", "name": "RapZ", "icon": "rapz.png"},
    {"key": "labelz", "name": "LabelZ", "icon": "labelz.png"},
    {"key": "groupz", "name": "GroupZ", "icon": "groupz.png"},
    {"key": "social", "name": "Social ConnectZ", "icon": "social_connectz.png"},
    {"key": "lessonz", "name": "LessonZ", "icon": "lessonz.png"},
    {"key": "messagez", "name": "MessageZ", "icon": "messagez.png"},
]
SPECZ_APP_KEYS = {a["key"] for a in SPECZ_APPS}

# A label and a value are member-authored text, so they answer to a length the
# server states rather than to a column width — the same rule as everywhere
# else. These are short by design: a SpecZ is a fact about how you work, not a
# document, and the tier's char limit belongs to prose.
SPECZ_LABEL_MAX = 60
SPECZ_VALUE_MAX = 200

# A cap high enough that no human writes past it, while staying a plain int —
# so every `len(x) > cap` and `x[:cap]` in the codebase keeps working, and it
# still serializes to JSON. Clients should render `char_limit_unlimited` rather
# than printing this number.
UNLIMITED_CHARS = 10 ** 9

# Per-tier limits. Single-file uploads in MB (Free 300MB / Premium 1GB /
# StatZ 10GB), total vault storage in MB (Free 500MB / Premium 5GB /
# StatZ 100GB), char limits for messages/posts/comments/AI prompts.
#
# Corey's table set the single-file limits and raised every one of them. Two
# cells in it were read against his "nothing lower" instruction rather than
# literally, because taking them literally would have CUT a limit that is
# already live:
#
#   * Free vault read as 500MB, not the 50MB written. His other two rows are
#     both 5x their single-file limit (1GB→5GB, 10GB→50GB) and 5x100MB is
#     500MB; 50MB would also have been the only vault in the table SMALLER
#     than the file allowed into it, so a Free member could never store the
#     100MB file the same row grants them.
#   * StatZ vault held at 100GB rather than the 50GB written, because 100GB is
#     what StatZ members have today and halving it would strand whatever sits
#     above the new line.
#
# Nothing here is ever lowered without a migration plan for the members already
# over the new number — a quota that retroactively shrinks turns somebody's
# stored work into an error message they didn't cause.
# `soundcloud_import` — tracks one SoundCloud import may bring in at once.
# None is "the whole catalogue", and it is StatZ's: the importer follows SoundCloud's
# pages to the end. A StatZ 12 would sit BELOW Premium's 25, which is not a ladder, so
# the top tier is unlimited here (a recommendation for Nov 2026, reversible in one line).
#
# Volume, not access: posting a SoundCloud link one at a time already works at
# every tier, because WidgetZ reads the id out of the URL and frames the
# provider's own player. Free is 5 rather than 0 — an importer that imports
# nothing is a button that lies.

# `custom_groups` — how many of a member's OWN curated groups they may keep.
#
# FriendZ, FanZ and PartnerZ are derived and therefore free and unlimited for
# everybody: they are read off Follow and finished collabs, so capping them
# would be capping a fact rather than a feature. This governs only the CUSTOM
# ones, which is the part a member curates by hand.
#
# Free is 1 rather than 0, which is the difference between a ladder and a
# wall: one custom group is a working feature — somebody can keep their
# shortlist — and the tiers buy room for more of them.

# `widgets_open` — how many link widgets may be tiled at once.
#
# The safe half of the WidgetZ ladder. `page` (framing an arbitrary URL a
# member wrote) is StatZ because of what it can be used for; the COUNT carries
# none of that risk — a player widget is built from an id this codebase
# extracts, so ten of them are exactly as safe as one. Rationing them is about
# screen space and browser memory, not about trust.
#
# Free is 4, which is a board rather than a taste: `useScreenShape` caps at 4
# lanes, so on a phone or a narrow window the SCREEN is the binding constraint
# and this never bites. It starts to bite on a desktop with room for more,
# which is exactly where paying for more is a real difference.
#
# `profile_links` is how many links a member may hold on their profile — their
# portfolio: the tracks, videos, pages and shops that say who they are. It was a
# flat, SILENT 50 for everybody (`social.clean_profile_field` cut the list and
# said nothing), which is both too few for the member the platform most wants and
# a limit nobody was ever told. It ladders because rows are not free — the list
# rides in the full-profile payload and on the public page — but it is generous at
# the bottom: a Free member's work is the reason anybody visits their profile, and
# a tier that rationed it would be rationing the thing the platform exists to
# show. Free 25, Premium 100, StatZ unlimited (None). StatZ has no number because 12
# would sit BELOW Premium's 100, and a top tier that holds fewer links than the one
# under it is not a ladder. Its only bound is `social.LINKS_CEILING`, the work one
# request may ask of the cleaner, which is not a tier. Nobody loses a link when a
# number moves — a member already over a ceiling keeps what they have and cannot
# add more (`social.links_over_cap`).
#
# `imagez_layers` is how many layers one ImageZ picture may hold, and the same
# number counts the tracks in a DAW session, the tracks in a Mix ConnectZ master
# and the VST plugins on one DAW track. The editor is free and runs on the member's
# device; this ladders how MUCH, never whether — 3 still holds a background, a
# picture and its text, and merge down is always there. Free 3, Premium 6, StatZ
# unlimited (None). Unlimited is a recommendation for StatZ, not a 12: a real
# session passes twelve tracks quickly (a drum kit alone can be eight microphones),
# so a 12 would cap the flagship DAW exactly where a song needs it. The engine's own
# bound (128 tracks) is the real ceiling. Nothing is lost when it moves: a project
# over the ceiling still opens with every layer, it just cannot add one.
#
# `imagez_fonts` is how many of ImageZ's fonts a text layer can use. Corey's call:
# the same number as layers — Free 3, Premium 6, StatZ unlimited (every font plus
# any installed on the member's device). Text itself is every tier's.
#
# `tone_presets` is how many saved tones (an effect chain from the DAW, "My vocal") a member keeps.
# Same numbers (Corey's call: Free 3, Premium 6, StatZ 12). Nobody loses a preset when it
# moves: over the ceiling, a member keeps, uses, renames and deletes every one and cannot add.
#
# `anime_shots` is how many 8-second shots one Anime ConnectZ render may hold (Corey's numbers: Free 3,
# Premium 6, StatZ unlimited — up to the format's own ceiling). It says how LONG, never whether.
# StatZ is unlimited rather than 12 (a recommendation, Nov 2026): twelve shots is 96 seconds, and a MovieZ
# scene runs to eight minutes, about sixty shots. A 12-shot cap would sell the top format and be unable to
# deliver it.
#
# `coach_opus_monthly` is how many Opus-written coach takes a month a plan INCLUDES (a rolling 30 days; Corey's call, a recommendation
# at the time). Opus is otherwise paid for in PromptZ (ENGINE_PROMPTZ, 3 PromptZ against ~4.8c a take), and the free daily prompts never cover it.
# Free 0 (Free cannot pick Opus at all), Premium 5, StatZ 12. A take counts only when Opus really WROTE the answer; one that falls back
# to a plain run, or fails, is not counted. Worst case to the platform: 5 x ~4.8c = ~24c a Premium member, 12 x ~4.8c = ~58c on StatZ.
#
# `daw_pitch_tenths` is how far a PART of a semitone may go on a track or clip, in tenths so no float is stored: Free 3 (±0.3),
# Premium 6 (±0.6), StatZ 12 (±1.2) — Corey's numbers read as decimals. Whole semitones are never limited by it (the range is
# `imagez_layers`). It says how FAR a nudge may go, never whether one may be made.
#
# StatZ is UNLIMITED (`None`) on every count that costs the platform nothing to serve (Corey, Nov 2026: "give StatZ unlimited for
# features that don't cost me anything"). That is: `eq_bands`, `split_opens`, `bodiez_float`, `bodiez_autotrim`, `clean_dupe_runs`,
# `daw_pro_runs`, `daw_pitch_runs`, `daw_pitch_tenths` and `daw_undo_steps` — all of them run on the member's own device or are a count of
# rows, and none spends ⚡, 🍥, 🏷️ or a provider call. It is NOT done for a count that does cost something (anime shots, Opus takes,
# FaceZ faces, saved tones, KeyConnectZ clips), and those keep their 12. Free 3 and Premium 6 are unchanged. Each gate already read
# `None` as unlimited; the engine's own bound still applies where there is one (32 EQ bands).
#
# `daw_undo_steps` is how many edits back Undo reaches in a DAW session (the frontend's history, which lives in the open tab only):
# Free 3, Premium 6, StatZ unlimited (`None`) — Corey's call, Nov 2026, in place of the 100 every plan had. Unlimited because
# StatZ's number would otherwise be 12 and a deep history is what a long session on the top plan is for. It says how FAR back,
# never whether: Undo and Redo work at every tier. Nothing stored is lost when it moves, so there is no member "over" it to plan
# for; the oldest steps simply fall off the back as new edits are made. The frontend gives "unlimited" its own bound (the engine's,
# as for tracks), so a session cannot grow without end. The owner's tier is unlimited too.
#
# `daw_pro_runs` is how many times a day (a rolling 24 hours) a member may run one of Arsenal's Pro Tools edits that print or
# rebuild audio: Consolidate, Freeze, Commit, Crossfade, Cut at hits, and a change of a track's pitch. Corey's call: the same
# numbers as the other "times a day" ladders — Free 3, Premium 6, StatZ 12. It says how OFTEN, never whether; the work runs on the
# member's own device and costs us nothing, so this is a plan's shape, not a bill. The things that put a member back where they
# were are NOT counted and never will be: Unfreeze, Heal, Undo; nor the safety switches (Rec Safe, Solo Safe), which a limit would
# defeat, nor moving around (Spot, jumping to a hit). The count is of FINISHED edits only (`dawpro.py`).
#
# `eq_bands` is how many bands one EQ holds — TrackZ's channel strip in Mix ConnectZ and the EQ effect in every DAW
# (Free 5, Premium 10 since Dec 2026, StatZ unlimited; the engine runs to 32). Three is already a whole EQ (lows, one
# middle, highs); a tier buys how many more, never whether. The low cut is a filter, not a band, and is not counted.
# Nothing is lost when it moves: an EQ already over the count keeps playing every band and only adding one locks.
#
# `album_songs` is how many songs one Mix ConnectZ album master holds: Free 12, Premium 16 (raised
# from 8 and 11, Dec 2026), so Free holds a whole EP and Premium an album. StatZ is unlimited (a recommendation,
# Nov 2026), not 12: a deluxe album can run well past twelve tracks, and a cap of 12 would split one album
# across two masters at two loudness targets, which is the thing album mastering exists to prevent. Mastering
# runs on the member's device and is free; the tier says how many songs are brought to one loudness and tone
# together, never whether a song can be mastered (one at a time is every tier's).
#
# `bodiez_float` is how many sessions a day (rolling 24 hours) a member may keep RUNNING ON SCREEN over other apps —
# Corey's numbers again: Free 3, Premium 6, StatZ 12. A live BodieZ session counts once however long it floats;
# pressing it again on the same session is free. It says how OFTEN, never whether: the session itself, its rest clock and
# its beep run in BodieZ at every tier, and a member who has used today's number just reopens BodieZ to see them.
#
# `bodiez_autotrim` is how many lifts a rolling 24 hours BodieZ trims for the member when they move on part-done (3/5 reads
# 3/3) — Corey's numbers: Free 3, Premium 6, StatZ 12. Trimming a lift by hand is free and uncounted at every tier;
# what a tier buys is how often it is done FOR them. A lift counts once per session (`bodiez_autotrim.py`).
#
# `facez_faces` is how many faces a member may keep in FaceZ, by the same numbers (Corey's call: Free 3, Premium 6, StatZ 12).
# Nobody loses a face when it moves: over the ceiling, a member keeps every face and cannot add.
# `group_chats` is how many group chats a member may RUN at once (`chatz.py`). Being in one is never counted, and nobody loses a
# chat when the number moves: only a new one is refused.
# `clean_modes` is how much of Clean ConnectZ a tier holds, in ONE number: how many of its three ways of choosing what
# goes (Size, then Frequency, then Priority) are open — Free 1, Premium 2, StatZ all three. It says how MUCH, never whether: every tier can pick a folder, see every file
# and clear space by a target percent or size. A recommendation of Corey's rule, reversible in one line.
# `clean_dupe_runs` is how many duplicate scans (Windows app) a member may run in a rolling 24 hours — Corey's numbers:
# Free 3, Premium 6, StatZ 12. The finder is open on every plan; the tier says how OFTEN. A scan counts once it has
# finished (a cancelled or failed one costs nothing), and `cleandupes.py` serves the number before the button is pressed.
TIER_LIMITS = {
    TIER_FREE: {"bookz_minutes": 5, "char_limit": 1000, "upload_mb": 300, "storage_mb": 2048, "embeds_per_post": 6,
                "widgets_open": 6, "custom_groups": 6, "soundcloud_import": 25, "profile_links": 25,
                "imagez_layers": 6, "imagez_fonts": 6, "facez_faces": 3, "tone_presets": 3, "anime_shots": 3, "eq_bands": 5, "glow_colors": 5, "split_opens": 6, "album_songs": 12, "bodiez_float": 6, "bodiez_autotrim": 6, "clean_modes": 1, "clean_dupe_runs": 6, "daw_pro_runs": 6, "daw_pitch_tenths": 3, "daw_pitch_runs": 6, "daw_undo_steps": 20, "coach_opus_monthly": 0, "parcel_templates": 6, "parcel_groups": 6, "journals": 6, "journal_templates": 6, "dock_apps": 5, "note_versions": 6, "note_folders": 6, "note_links": 6, "budget_goals": 6, "budget_cat_rules": 6, "group_chats": 6, "scheduled_posts": 6, "breath_patterns": 6},
    TIER_PREMIUM: {"bookz_minutes": 10, "char_limit": 3000, "upload_mb": 1024, "storage_mb": 10240, "embeds_per_post": 12,
                   "widgets_open": 12, "custom_groups": 12, "soundcloud_import": 50, "profile_links": 100,
                   "imagez_layers": 12, "imagez_fonts": 12, "facez_faces": 6, "tone_presets": 6, "anime_shots": 6, "eq_bands": 10, "glow_colors": 8, "split_opens": 12, "album_songs": 16, "bodiez_float": 12, "bodiez_autotrim": 12, "clean_modes": 2, "clean_dupe_runs": 12, "daw_pro_runs": 12, "daw_pitch_tenths": 6, "daw_pitch_runs": 12, "daw_undo_steps": 50, "coach_opus_monthly": 5, "parcel_templates": 12, "parcel_groups": 12, "journals": 12, "journal_templates": 12, "dock_apps": 10, "note_versions": 12, "note_folders": 12, "note_links": 12, "budget_goals": 12, "budget_cat_rules": 12, "group_chats": 12, "scheduled_posts": 12, "breath_patterns": 12},
    # StatZ writes without a character cap (Corey's call). It was 5,000 for a
    # day; nothing was lost either way, since the cap is applied on write.
    #
    # StatZ counts are 12 (Corey, Nov 2026) wherever 12 is strictly above Premium's number. Two kinds of exception,
    # each listed below with its reason: UNLIMITED (None), where 12 would sit below Premium's or cut the work a feature
    # exists for; and a NUMBER that stays, where StatZ already held a count above Premium's. Those are recommendations
    # for Nov 2026, each reversible in one line.
    # Units (characters, MB, storage) are not counts and were never part of the 12.
    #   (Dec 2026: widgets_open, custom_groups and embeds_per_post joined the rung, 3 / 6 / 12. Corey: "everything".
    #   Each only ever refuses a NEW widget, group or embed; a post with 15 embeds keeps them.)
    #   profile_links None     12 would sit below Premium's 100 (see the note above).
    #   soundcloud_import None 12 would sit below Premium's 25.
    #   imagez_layers None     the DAW's track count; a real session passes twelve.
    #   imagez_fonts None      12 would cap a list StatZ has always had in full: every built-in font, plus any installed.
    #   album_songs None       a deluxe album can pass twelve tracks.
    #   anime_shots None       a MovieZ scene is about sixty shots; twelve would be 96 seconds.
    #   clean_modes None       there are three ways to choose; 12 would be a false number.
    #   glow_colors None       the palette has 12 colours; a fixed 12 would lock a 13th colour added later.
    TIER_STATZ: {"bookz_minutes": 15, "char_limit": UNLIMITED_CHARS, "upload_mb": 10240, "storage_mb": 102400, "embeds_per_post": 24,
                 "widgets_open": 24, "custom_groups": 24, "soundcloud_import": None, "profile_links": None,
                 "imagez_layers": None, "imagez_fonts": None, "facez_faces": 12, "tone_presets": 12, "anime_shots": None, "eq_bands": None, "glow_colors": None, "split_opens": None, "album_songs": None, "bodiez_float": None, "bodiez_autotrim": None, "clean_modes": None, "clean_dupe_runs": None, "daw_pro_runs": None, "daw_pitch_tenths": None, "daw_pitch_runs": None, "daw_undo_steps": None, "coach_opus_monthly": 12, "parcel_templates": 24, "parcel_groups": 24, "journals": 24, "journal_templates": 24, "dock_apps": 20, "note_versions": 24, "note_folders": 24, "note_links": 24, "budget_goals": 24, "budget_cat_rules": 24, "group_chats": 24, "scheduled_posts": 24, "breath_patterns": 24},
    # Owner god-mode: effectively unlimited.
    TIER_DEBUG: {"bookz_minutes": 15, "char_limit": UNLIMITED_CHARS, "upload_mb": 1048576, "storage_mb": 10485760, "embeds_per_post": 999,
                 "widgets_open": 999, "custom_groups": 999, "soundcloud_import": None, "profile_links": 999,
                 "imagez_layers": None, "imagez_fonts": None, "facez_faces": None, "tone_presets": None, "anime_shots": None, "eq_bands": None, "glow_colors": None, "split_opens": None, "album_songs": None, "bodiez_float": None, "bodiez_autotrim": None, "clean_modes": None, "clean_dupe_runs": None, "daw_pro_runs": None, "daw_pitch_tenths": None, "daw_pitch_runs": None, "daw_undo_steps": None, "coach_opus_monthly": None, "parcel_templates": None, "parcel_groups": None, "journals": None, "journal_templates": None, "dock_apps": None, "note_versions": None, "note_folders": None, "note_links": None, "budget_goals": None, "budget_cat_rules": None, "group_chats": None, "scheduled_posts": None, "breath_patterns": None},
}


# A profile picture is displayed at 56-80px, so a few MB is already generous.
# It lives here rather than on the view because the CLIENT needs it too — it
# was a `const AVATAR_MAX_MB = 8` in ProfileZ.jsx, a second copy of this exact
# number, and two copies of a limit is the "20 free prompts in nine places"
# pattern this whole module exists to end.
AVATAR_MAX_MB = 8

# The tiers a member can actually be sold, in ladder order. DEBUG is left out
# deliberately: it is owner god-mode and publishing it would advertise a tier
# nobody can buy, with numbers that would make every real tier look mean.
PUBLIC_TIERS = [TIER_FREE, TIER_PREMIUM, TIER_STATZ]


def tier_month_cents():
    """What each public tier costs a month, in cents.

    `TierUpgradePrompt.jsx` had "$6/mo" and "$15/mo" typed into it. A price is
    the one number in this app that must never be wrong on a screen: an upgrade
    panel quoting a figure Stripe then charges differently is not a drift bug,
    it is a member being shown a price that is not the price.

    Defined here where PREMIUM_MONTH_CENTS and STATZ_MONTH_CENTS already live,
    so the panel, the checkout and the ladder cannot disagree.
    """
    return {TIER_FREE: 0, TIER_PREMIUM: PREMIUM_MONTH_CENTS, TIER_STATZ: STATZ_MONTH_CENTS}


def tier_ladder():
    """Every public tier's limits, for a client that has to say what a tier UP
    would buy.

    `TierUpgradePrompt.jsx` carried its own copy of this
    (`upload_mb: {free: 300, premium: 1024, statz: 10240}`), which is the same
    table typed twice — and the copy in the client is the one nobody updates
    when the ladder moves, so a member would be sold a number the server does
    not honour.
    """
    prices, yearly = tier_month_cents(), tier_year_cents()
    return {t: {**TIER_LIMITS[t], "month_cents": prices.get(t, 0), "year_cents": yearly.get(t, 0)}
            for t in PUBLIC_TIERS}


def limits_for(tier):
    return TIER_LIMITS.get(tier, TIER_LIMITS[TIER_FREE])


def higher_tiers_keep(read, tier, verb="keeps", unit=""):
    """What the tiers ABOVE `tier` hold of one number, as words a refusal can say.

    `read(t)` returns a tier's number, None meaning unlimited, so a refusal reads the value
    the gate itself reads: "Premium keeps 6, StatZ keeps 12", "StatZ keeps as many as you
    like" when the top tier is unlimited, and "" when there is no tier above to offer.
    `unit` is appended to each number ("Premium opens 6 a day"). Nothing is typed here, so
    a number moved in one place reads right in every refusal.
    """
    out = []
    for t, name in ((TIER_PREMIUM, "Premium"), (TIER_STATZ, "StatZ")):
        if _TIER_RANK[t] <= _TIER_RANK.get(tier, 0):
            continue
        n = read(t)
        out.append(f"{name} {verb} {n}{unit}" if n is not None else f"{name} {verb} as many as you like")
    return ", ".join(out)


# ---- The keyboard's voice: speaking to it, and it speaking back ----
#
# Gated the way translate is gated, and for the same stated reason. The
# wallpaper is Premium because it is DECORATION — nobody loses a capability by
# not having it, which is exactly what makes it fair to sell. Voice is not
# decoration:
#
# * Read-aloud is the second half of translate. Handing a Free member the
#   Portuguese for "where's the studio?" and then charging them to hear how to
#   SAY it is giving away half a capability and selling the other half, which
#   teaches members the free half was bait.
# * Speech input is what you use when typing is the hard part — a motor
#   impairment, a script your phone has no keyboard for, a language easier to
#   speak than to spell. The members who need it most are the least likely to
#   be on the top tier, so an access gate lands hardest on exactly the people
#   it should be helping.
#
# So the tier buys HOW OFTEN, not whether — the same answer BossTake's
# allowance ladder gives, and the same one that keeps translate free.
#
# Clips for listening, characters for reading, because that is the unit each
# action actually comes in: you speak in clips and you read text. One number
# per action, published by GET before either button is pressed.
# Parcel Primate campaigns per rolling 7 days. A campaign can reach up to
# parcel.MAX_RECIPIENTS people at once, so this is how OFTEN, never whether:
# Free sends one a week, which is a real newsletter cadence. StatZ is 12 a week (Nov 2026, from 21):
# above Premium's 7, so the ladder holds. Campaigns already sent are kept; only a new one is refused.
PARCEL_PER_WEEK = {
    TIER_FREE: 1,
    TIER_PREMIUM: 7,
    TIER_STATZ: 12,
    TIER_DEBUG: 10 ** 6,
}

# Clips a day to transcribe. StatZ's 300 is unchanged in Nov 2026: 12 would sit below Premium's 60, so StatZ keeps
# its own number above Premium's (the ladder rule).
KEY_TRANSCRIBE_DAILY_CLIPS = {
    TIER_FREE: 10,
    TIER_PREMIUM: 60,
    TIER_STATZ: 300,
    TIER_DEBUG: 10 ** 6,
}

# Only the SERVER voice is metered. The device's own voice costs us nothing,
# works offline and is unlimited at every tier — see keyconnectz.py. This
# allowance exists for the languages a phone has no voice for, which is
# Yorùbá, Igbo, Hausa and Amharic before it is anything else. Gating that
# behind a tier would mean English speakers read aloud free while Yorùbá
# speakers pay, which is the inverse of what this keyboard is for.
# Characters a day read aloud by the server. StatZ's 100,000 is unchanged in Nov 2026: 12 would sit below Premium's 20,000.
KEY_SPEAK_DAILY_CHARS = {
    TIER_FREE: 2_000,
    TIER_PREMIUM: 20_000,
    TIER_STATZ: 100_000,
    TIER_DEBUG: 10 ** 8,
}

# One clip is one thing said, not a recording session. Sixty seconds is a long
# sentence and a short voice note, and it is what keeps a clip inside a single
# request without anyone re-deriving the transport's limits.
KEY_VOICE_CLIP_MAX_SECONDS = 60
KEY_VOICE_CLIP_MAX_MB = 8


# CoachVoiceZ — reading a Boss Take's feedback aloud. The house voice is free
# at every tier (the substance of KeyConnectZ's "being understood is not a
# luxury" applies to coaching too), and the allowance is what ladders —
# frequency, never whether. Deliberately smaller than KEY_SPEAK_DAILY_CHARS:
# one Boss Take's feedback is a few hundred characters, not a translated
# sentence read on demand, so a much lower daily ceiling still covers real use.
COACH_SPEAK_DAILY_CHARS = {
    TIER_FREE: 1_000,
    TIER_PREMIUM: 10_000,
    TIER_STATZ: 50_000,
    TIER_DEBUG: 10 ** 8,
}


def key_voice_limits(tier):
    """{clips, chars} — this tier's daily voice allowance."""
    return {
        "clips": KEY_TRANSCRIBE_DAILY_CLIPS.get(tier, KEY_TRANSCRIBE_DAILY_CLIPS[TIER_FREE]),
        "chars": KEY_SPEAK_DAILY_CHARS.get(tier, KEY_SPEAK_DAILY_CHARS[TIER_FREE]),
    }


def key_voice_ladder():
    """The whole ladder, for the client to show what a tier up would buy.

    Same shape as BossTake's: what tier buys here is frequency, and a member
    who has spent today's allowance deserves "a tier up gets you sixty" rather
    than a wall with nothing behind it.
    """
    return [{"tier": t,
             "clips": KEY_TRANSCRIBE_DAILY_CLIPS[t],
             "chars": KEY_SPEAK_DAILY_CHARS[t]}
            for t in (TIER_FREE, TIER_PREMIUM, TIER_STATZ)]


# Genre detections a day (genredetect.py). Free at every tier: the picker always works by hand.
GENRE_DETECT_DAILY = {
    TIER_FREE: 20,
    TIER_PREMIUM: 60,
    TIER_STATZ: 200,
    TIER_DEBUG: 10 ** 6,
}


def genre_detect_cap(tier):
    return GENRE_DETECT_DAILY.get(tier, GENRE_DETECT_DAILY[TIER_FREE])


# Sentence ConnectZ's brief is not a post. It is the material the writer works
# FROM — a resume is written from a pasted work history, an essay from the sources
# it must cite — and the 400 characters a Free member may publish in a post is a
# fraction of one job. At the social limit a resume is not "harder for a free
# member", it is impossible, which is the ladder rule's whole failure case: a tier
# may say how MUCH, never whether. So the brief has its own ladder. It only ever
# raises what the writer accepted (it answered to `char_limit` before), and what it
# costs is bounded by DAILY_PROMPT_MAX_CENTS, which caps the price of a free run
# whatever its length.
WRITER_BRIEF_CHARS = {
    TIER_FREE: 6000,
    TIER_PREMIUM: 12000,
    TIER_STATZ: UNLIMITED_CHARS,
    TIER_DEBUG: UNLIMITED_CHARS,
}


# VoiceZ: how many voices of their own a member may keep. A recommendation,
# Corey's to move. Presets (Corey / Standard / Technical) are every tier's;
# MAKING and USING a custom voice is StatZ's, a capability on top of one
# everybody already has. A lapse pauses voices and never erases them, and a
# member over a ceiling keeps everything they wrote.
# Writing voices of a member's own (VoiceZ). Corey: Premium or StatZ can change the voice from Corey's, and how many
# is the tier numbers — Premium 6, StatZ 12 (Nov 2026; `VOICES_MAX` is the engine's bound for unlimited, which only the
# owner's tier holds now). Free has the four voices we made and may write their own IN PLACE OF some of them: four places
# in all, so the number 4 here is the ceiling and `voicez.slots_state` is the rule (writing one means giving one of ours
# up). Paid plans keep all four and add theirs on top. A member over a number keeps every voice they wrote and cannot add one.
CUSTOM_VOICE_LIMITS = {TIER_FREE: 4, TIER_PREMIUM: 6, TIER_STATZ: 12, TIER_DEBUG: None}
VOICES_MAX = 50


def custom_voice_limit(tier):
    """How many voices of their own this tier keeps: a number, or VOICES_MAX for unlimited (so every
    comparison stays a plain `>=`). `CUSTOM_VOICE_LIMITS` holds None for the ladder to print "Unlimited"."""
    v = CUSTOM_VOICE_LIMITS.get(tier, 0)
    return VOICES_MAX if v is None else v


def writer_brief_chars(tier):
    return WRITER_BRIEF_CHARS.get(tier, WRITER_BRIEF_CHARS[TIER_FREE])


def over_writer_brief(text, tier):
    """The cap a Sentence ConnectZ brief broke for this tier, or None if it fits."""
    cap = writer_brief_chars(tier)
    return None if len(text or "") <= cap else cap


# Mix ConnectZ — how much compression a master may use, per tier.
#
# The mastering itself runs on the member's own device (a JS engine measures
# BS.1770 loudness, true peak and the spectrum, then EQs, compresses, limits and
# dithers), so a master costs the platform nothing and a tier cannot be paying
# for compute here. What the ladder sells is HOW MUCH of the heavy end a member
# reaches — Corey's call: compression for Premium, the heaviest for StatZ — and
# never WHETHER: Free still gets automatic glue compression at low and medium,
# because a "master" with no dynamics control is not a master, and a free tier
# that could not finish a song would be a door out rather than a step on a ladder.
#
# * `intensities` — the presets the member may pick, lightest first. `max` is the
#   heaviest compression on offer (fastest attack, steepest ratio, the most
#   limiting) and is labelled "Heaviest" on screen (MASTERING_INTENSITY_LABELS);
#   it is a sound some genres want and most masters should not have.
# * `manual_glue` — whether the member may set the glue compressor's amount by
#   hand rather than taking the intensity's own.
# * `glue_db_max` — the most gain reduction, in dB, the glue compressor may apply:
#   automatically on Free, by hand above it.
# * `wav_bits` — the deepest WAV the master may be exported as (Corey's call:
#   24-bit for StatZ, 16-bit for Premium). 0 means MP3 only: Free still takes its
#   master away, the tier decides how much of it survives the trip, never whether.
#
# A recommendation like every number here, and Corey's to move. The engine
# masters at whatever intensity it is handed, so the client reads this ladder
# from the server (/api/economy/mixz/) and never decides it.
MASTERING = {
    TIER_FREE: {"intensities": ["low", "medium"], "manual_glue": False, "glue_db_max": 2, "wav_bits": 0},
    TIER_PREMIUM: {"intensities": ["low", "medium", "high"], "manual_glue": True, "glue_db_max": 4, "wav_bits": 16},
    TIER_STATZ: {"intensities": ["low", "medium", "high", "max"], "manual_glue": True, "glue_db_max": 8,
                 "wav_bits": 24},
    TIER_DEBUG: {"intensities": ["low", "medium", "high", "max"], "manual_glue": True, "glue_db_max": 8,
                 "wav_bits": 24},
}

# The screen's words for each intensity, served so no client retypes them.
MASTERING_INTENSITY_LABELS = {"low": "Low", "medium": "Medium", "high": "High", "max": "Heaviest"}


def mastering_for(tier):
    """{intensities, manual_glue, glue_db_max, wav_bits} for this tier — a copy,
    so a caller editing it cannot move the ladder."""
    row = MASTERING.get(tier, MASTERING[TIER_FREE])
    return {"intensities": list(row["intensities"]), "manual_glue": row["manual_glue"],
            "glue_db_max": row["glue_db_max"], "wav_bits": row["wav_bits"]}


def mastering_ladder():
    """Every public tier's mastering row, lightest first, so a screen can say what
    a tier up would add without typing it."""
    from .models import TIER_CHOICES
    labels = dict(TIER_CHOICES)
    return [{"tier": t, "label": labels.get(t, t), **mastering_for(t)} for t in PUBLIC_TIERS]


def chars_unlimited(tier):
    """True when this tier writes without a character cap."""
    return limits_for(tier)["char_limit"] >= UNLIMITED_CHARS


def over_char_limit(text, tier):
    """The cap `text` broke for this tier, or None if it fits.

    Every member-authored text field should run through this rather than
    hardcoding a number — a literal cap silently cuts a Premium member's 1,500
    characters and refuses a StatZ member the unlimited writing they paid for.
    """
    cap = limits_for(tier)["char_limit"]
    return None if len(text or "") <= cap else cap


# How long after posting a message/comment/post/rating you can still edit it, by
# tier: Free 15 min, Premium 2 hours, StatZ 24 hours. (Owner/debug: no limit.)
EDIT_WINDOW_SECONDS = {
    TIER_FREE: 15 * 60,          # raised from 4 minutes (Dec 2026): a typo noticed a few minutes later is fixable
    TIER_PREMIUM: 2 * 3600,
    TIER_STATZ: 24 * 3600,
    TIER_DEBUG: 10 ** 9,
}


def edit_window_for(tier):
    return EDIT_WINDOW_SECONDS.get(tier, EDIT_WINDOW_SECONDS[TIER_FREE])


# How long a sent message can still be edited: the tier's own number x 10 minutes (Corey, Dec 2026). Free 3 -> 30 minutes,
# Premium 6 -> 60, StatZ 12 -> 120. The number is the same 3 / 6 / 12 every other ladder uses, so moving it moves
# this with it, and `test_ladders` style tests read it from here rather than retyping the minutes. This is for MESSAGES:
# comments, posts and ratings keep EDIT_WINDOW_SECONDS above.
DM_EDIT_TIER_NUMBER = {TIER_FREE: 3, TIER_PREMIUM: 6}
DM_EDIT_STATZ_HOURS = 12      # Corey: StatZ edits for twelve hours, not the 120 minutes the number x 10 would give
DM_EDIT_MINUTES_PER_NUMBER = 10
# The owner tier has no limit. StatZ gets twelve hours (Corey); every rewrite is kept in edit_history either way.
DM_EDIT_UNLIMITED = 10 ** 9


def dm_edit_window_for(tier):
    """Seconds a sent message may be edited, by the sender's tier. The owner tier has no limit."""
    if tier == TIER_DEBUG:
        return DM_EDIT_UNLIMITED
    if tier == TIER_STATZ:
        return DM_EDIT_STATZ_HOURS * 3600
    return DM_EDIT_TIER_NUMBER.get(tier, DM_EDIT_TIER_NUMBER[TIER_FREE]) * DM_EDIT_MINUTES_PER_NUMBER * 60


# Pinned messages in one conversation (what chat apps allow: a few, so a pin still means "this one").
DM_PIN_MAX = 3


# JournalZ — what one entry can carry, by tier.
#
# Note what is NOT in here: how far back a member can read their own diary, and
# how many entries they may keep. Those were the obvious places to put a wall
# and they are the wrong ones — a journal that hides last year behind a payment
# is holding somebody's own words hostage, and nobody upgrades out of resentment.
# What a tier buys instead is ROOM: more attachments on a day, more people and
# tags on an entry, more entries in one day. The words are always free and
# always readable.
#
# The body length is NOT here either — it runs through `over_char_limit`, like
# every other member-authored field, so a Premium member gets their 1,500 and a
# StatZ member writes without a cap.
JOURNAL_LIMITS = {
    # Corey's tier numbers (Dec 2026): all four counts are Free 3 / Premium 6 / StatZ 12, like every other count.
    # It lowers Premium (tags 20, people 10, entries a day 10) and StatZ (tags 60) and Free's tags (5), so the
    # rule that makes that safe is in `journalz._edit`: an edit keeps whatever the entry already holds, and a
    # number only ever refuses a NEW tag, person, attachment or entry.
    # Raised (Dec 2026, while the platform is small and comfort matters more than scarcity): 5 / 10 / 20. A number only
    # ever refuses a NEW tag, person, attachment or entry, so nothing a member holds is touched.
    TIER_FREE: {"attachments": 6, "tags": 6, "people": 6, "per_day": 6},
    TIER_PREMIUM: {"attachments": 12, "tags": 12, "people": 12, "per_day": 12},
    TIER_STATZ: {"attachments": 24, "tags": 24, "people": 24, "per_day": 24},
    # The owner keeps the old generous numbers where they were above 12; attachments follow the engine's bound.
    TIER_DEBUG: {"attachments": 24, "tags": 60, "people": 30, "per_day": 500},
}


def journal_limits_for(tier):
    return JOURNAL_LIMITS.get(tier, JOURNAL_LIMITS[TIER_FREE])


# Royalty cashout tax by plan. Weekly is its own per-tier schedule
# (Free 10% / Premium 6% / StatZ 3%) — matches the developer-tax rates.
# The others are flat.
CASHOUT_INSTANT = 0.15
CASHOUT_MONTHLY = 0.01
CASHOUT_QUARTERLY = 0.0
CASHOUT_WEEKLY = {TIER_FREE: 0.10, TIER_PREMIUM: 0.06, TIER_STATZ: 0.03, TIER_DEBUG: 0.0}


def cashout_rate(plan, tier):
    if plan == "instant":
        return CASHOUT_INSTANT
    if plan == "weekly":
        return CASHOUT_WEEKLY.get(tier, CASHOUT_WEEKLY[TIER_FREE])
    if plan == "monthly":
        return CASHOUT_MONTHLY
    if plan == "quarterly":
        return CASHOUT_QUARTERLY
    return None


# ---- Playlist royalties (passive income from plays) ----
#
# Posts on public playlists generate revenue based on plays. A "play" is
# ListenProgress where seconds >= 10 (wall-clock clamped on the backend, so real
# listening time). CPM = cents per 1000 plays. Creator keeps (100 - dev_tax)%,
# platform keeps dev_tax% via the standard split_cents().
#
# Accrued daily by management command; no UI involvement. Transparent in
# creator's Transaction ledger with source "playlist_streams".
PLAYLIST_CPM_BASE = 100                 # 1 cent per 10 plays, ~$1 per 1000
PLAYLIST_RECENCY_BOOST_DAYS = 7         # posts < 7 days old get bonus
PLAYLIST_RECENCY_BOOST_MULTIPLIER = 1.5 # fresh content earns 50% more


# AI model per-message cost in cents — the *minimum* to cover the model run
# (pass-through, no markup). Corey GPT is priced a touch under the cheapest other
# voice so it's always the value option; it's tuned on member input + the built-in
# curricula so it costs the least to serve.
# Per-message minimum to cover the model (pass-through, no markup). Corey GPT is
# deliberately the cheapest voice.
# Corey's rule: ONE task costs ONE PromptZ, whatever engine ran it. A task that
# genuinely combines several (a stitched video: one clip per shot) is charged one
# PromptZ for every task in it. This is below the provider's real cost on the dearer
# engines, so it is a subsidy by design; the daily prompts (PROMPT_ALLOWANCE) still come first.
AI_TASK_PROMPTZ = 1

# Corey (Nov 2026), on the margin audit: what costs the platform real money is priced near what it costs, not 1.
# 1 PromptZ is about 0.8¢ (PROMPTZ_BONUS). The numbers are recommendations, reversible here (video also by env).
VIDEO_CLIP_PROMPTZ = 250          # one ~8 s Veo clip: Google charges very roughly $1-6; 250 PromptZ is about $2.00
IMAGE_PROMPTZ = 5                 # one generated picture: about 4¢ to make; 5 PromptZ is about 4¢
# What one AI run costs on each Claude engine, in PromptZ (Corey, Dec 2026): Haiku 1, Sonnet 2, Opus 3, Fable 4.
# The ⚡ a run takes follows the same ladder (models.AI_ENERGY_BASE), so a dearer engine costs more of both.
# This is a SUBSIDY on the dear end by design: 1 PromptZ is about 0.8¢, so Opus (~4.8¢ a typical coach take) is
# priced at ~2.4¢ and Fable (~9.6¢) at ~3.2¢. Reversible here, in one line each.
ENGINE_PROMPTZ = {"haiku": 1, "sonnet": 2, "opus": 3, "fable": 4}
# The engines a free daily prompt never covers: they are paid in PromptZ (or an included Opus take). Haiku and
# Sonnet are the ones a free prompt still pays for, one prompt per run whatever its PromptZ price.
ENGINES_NOT_FREE = ("opus", "fable")


def engine_cost(engine):
    """PromptZ for one AI run written by this engine: the engine's own price, or the standard one."""
    return ENGINE_PROMPTZ.get(str(engine or "").lower(), AI_TASK_PROMPTZ)


AI_MODEL_COSTS = {
    "corey-gpt": AI_TASK_PROMPTZ,
    "standard": AI_TASK_PROMPTZ,
    "technical": AI_TASK_PROMPTZ,
}


# ---- Subscription pricing — Corey's numbers, typed once.
#
#     Premium   $7/mo    $60/yr    (about three and a half months free)
#     StatZ     $15/mo   $150/yr   (two months free)
#
# Annual is always cheaper than twelve months, and StatZ always costs more
# than Premium at the same interval. Those two are the rules the tests hold;
# the exact discount is a price, and prices are Corey's call.

PREMIUM_MONTH_CENTS = 700                            # $7/mo
PREMIUM_YEAR_CENTS = 6000                            # $60/yr
PREMIUM_PLANS = {
    "year": {"mode": "subscription", "cents": PREMIUM_YEAR_CENTS, "interval": "year", "kind": "premium_sub"},
    "month": {"mode": "subscription", "cents": PREMIUM_MONTH_CENTS, "interval": "month", "kind": "premium_sub"},
}

# StatZ — the top subscription.
STATZ_MONTH_CENTS = 1500                             # $15/mo
STATZ_YEAR_CENTS = 15000                             # $150/yr
LIFETIME_PRICE_CENTS = 30000                         # $300 one-time, StatZ forever
STATZ_PLANS = {
    "lifetime": {"mode": "payment", "cents": LIFETIME_PRICE_CENTS, "interval": None, "kind": "lifetime"},
    "year": {"mode": "subscription", "cents": STATZ_YEAR_CENTS, "interval": "year", "kind": "statz_sub"},
    "month": {"mode": "subscription", "cents": STATZ_MONTH_CENTS, "interval": "month", "kind": "statz_sub"},
}

# Founding StatZ: the first 50 members get StatZ at a discount — as a one-time
# lifetime seat, or grandfathered founding rates by year / month. Derived from
# the StatZ prices above so the discount is always exactly what it says.
#
# 30% off, down from 50% (Corey's call): at half price a founding member who used
# every daily AI run cost more in model spend (~$8.25/mo) than the seat brought in
# after Stripe ($6-7/mo). At 30% the yearly seat nets ~$8.47/mo and the monthly
# ~$9.90. Seats already sold keep the price they paid — every checkout fixes its own
# amount at Stripe, and the terms promise "we don't raise it underneath you".
# The lifetime seat is one payment against a cost that never stops, so at full use
# it is paid off after ~2 years whatever its price; it is capped at 50 with the rest.
#
# Half of StatZ must still cost more than Premium at every interval, or the
# first 50 pay less for more. At Premium $10 it did not ($7.50 < $10) and the
# monthly and yearly seats were withdrawn for a day; at Premium $7 it does
# again ($7.50 > $7, $75 > $60), so they are back. The assertion below is what
# decides — move a price and it says whether the founding seats still fit.
FOUNDING_TIER = TIER_STATZ
FOUNDING_LIMIT = 50
FOUNDING_DISCOUNT = 0.30              # first 50 pay 70%
_founding = lambda cents: int(round(cents * (1 - FOUNDING_DISCOUNT)))
FOUNDING_PRICE_CENTS = _founding(LIFETIME_PRICE_CENTS)   # $210 lifetime
FOUNDING_YEAR_CENTS = _founding(STATZ_YEAR_CENTS)        # $105/yr
FOUNDING_MONTH_CENTS = _founding(STATZ_MONTH_CENTS)      # $10.50/mo
FOUNDING_PLANS = {
    "lifetime": {"mode": "payment", "cents": FOUNDING_PRICE_CENTS, "interval": None, "kind": "lifetime"},
    "year": {"mode": "subscription", "cents": FOUNDING_YEAR_CENTS, "interval": "year", "kind": "founding_sub"},
    "month": {"mode": "subscription", "cents": FOUNDING_MONTH_CENTS, "interval": "month", "kind": "founding_sub"},
}

# The ladder must never invert: StatZ above Premium at every interval, annual
# under twelve months, and founding StatZ above Premium at every interval.
assert STATZ_MONTH_CENTS > PREMIUM_MONTH_CENTS and STATZ_YEAR_CENTS > PREMIUM_YEAR_CENTS, "StatZ must cost more than Premium."
assert PREMIUM_YEAR_CENTS < PREMIUM_MONTH_CENTS * 12 and STATZ_YEAR_CENTS < STATZ_MONTH_CENTS * 12, "Annual must beat monthly."
assert FOUNDING_MONTH_CENTS > PREMIUM_MONTH_CENTS and FOUNDING_YEAR_CENTS > PREMIUM_YEAR_CENTS, (
    "Founding StatZ must cost more than Premium — the ladder is inverted.")
assert FOUNDING_PRICE_CENTS > PREMIUM_YEAR_CENTS, "The founding lifetime seat undercuts a year of Premium."


# SpinaZ pays for a membership too (Corey, Dec 2026): 100 🍥 = $1, which is the 1¢-a-🍥 valuation
# the rest of the economy is already read in. A 🍥 purchase buys a FIXED PERIOD, never a recurring
# charge: a month is 30 days and a year is 365. Lifetime is forever, as it is on a card.
SPINAZ_PER_DOLLAR = 100
SPINAZ_PERIOD_DAYS = {"month": 30, "year": 365}


def spinaz_for_cents(cents):
    """What a cash price costs in 🍥 at the one rate. Rounded UP, so a price that is not a whole number
    of 🍥 is never rounded in the member's favour at the platform's expense."""
    return -(-int(cents) * SPINAZ_PER_DOLLAR // 100)


def tier_year_cents():
    """What each public tier costs a year, in cents — the annual half of
    `tier_month_cents`, so no screen types "$90/yr"."""
    return {TIER_FREE: 0, TIER_PREMIUM: PREMIUM_YEAR_CENTS, TIER_STATZ: STATZ_YEAR_CENTS}


def ai_cost(model):
    return AI_MODEL_COSTS.get(model, AI_MODEL_COSTS["corey-gpt"])


# ---- Which engine runs the AI, who may pick it, and what it costs.
#
# The bill for every model run in this app lands on ONE Anthropic account — the
# platform's. A member spending their PromptZ is reimbursing that account, so a
# per-message price below the real cost is the platform paying people to use it.
#
# Two things were tangled together before this and are now separate:
#
#   * VOICE is tone. Corey / standard / technical are system prompts. Tone is
#     free — a Free member gets the founder's voice, same as anyone.
#   * MODEL is the engine. It has a real per-token price, so it is what gets
#     charged for and what tier gates.
#
# Keeping them tangled is how Corey GPT — the cheapest voice at 1c — ended up
# running on Fable 5, the most expensive model in the catalogue. The app was
# losing money fastest on the option it advertised as the value pick.
#
# `cost_cents` is the per-message minimum for a TYPICAL OCC turn: about 10,000
# input tokens (voice prompt + courses + eight turns of history) and about 800
# output. Published per-million rates, rounded up, because history grows:
#
#     Haiku 4.5   $1/$5    ->  1.0c + 0.4c  =  1.4c  ->  2c
#     Sonnet 5    $3/$15   ->  3.0c + 1.2c  =  4.2c  ->  5c
#     Opus 5      $5/$25   ->  5.0c + 2.0c  =  7.0c  ->  8c
#     Fable 5     $10/$50  -> 10.0c + 4.0c  = 14.0c  -> 15c
#
# These are minimums to cover a run, not a margin. If the model prices move,
# this table moves — it is the only place they are written down.
# `cost_cents` is the flat price of one CHAT message — a single call, where a
# fixed price is close enough and simple to state.
#
# `in_cents_mtok` / `out_cents_mtok` are the real API rates, in cents per
# million tokens, and they are what an AGENT RUN is billed on. A run is 20-80
# calls with a project in context; a flat per-message price there is a promise
# the data doesn't support, which is the exact failure this codebase keeps
# having to fix. See `ai_run_cost_cents`.
# Which tier reaches which engine is Corey's ladder (Nov 2026): Free picks Haiku or Sonnet, Premium reaches Opus,
# StatZ reaches Fable. Each tier keeps every rung below its own, so upgrading only ever adds. The models are the
# current generation of each (Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2), at their list prices. All four take
# `effort` and task budgets now; none of them accepts `temperature`, a forced tool_choice, a prefill or a thinking
# budget, and nothing here sends any of those. Haiku 5.5 thinks by default, which a 300-token reply cannot afford, so
# its short calls send `short` (thinking off at low effort — allowed on Haiku 5.5 at effort `high` or below).
AI_MODELS = {
    "haiku": {
        "id": "claude-haiku-5-5", "name": "Haiku", "emoji": "⚡",
        "tier": TIER_FREE, "cost_cents": ENGINE_PROMPTZ["haiku"],
        "in_cents_mtok": 10, "out_cents_mtok": 50,         # $0.10 / $0.50
        "effort": True, "task_budget": True,
        "short": {"thinking": {"type": "disabled"}, "output_config": {"effort": "low"}},
        "blurb": "Fast and cheap. Plenty for chat, translation and quick answers.",
    },
    "sonnet": {
        "id": "claude-sonnet-5-5", "name": "Sonnet", "emoji": "🎼",
        "tier": TIER_FREE, "cost_cents": ENGINE_PROMPTZ["sonnet"],
        "in_cents_mtok": 200, "out_cents_mtok": 1000,      # $2 / $10
        "effort": True, "task_budget": True,
        "blurb": "The balanced one. Near-flagship work at a fraction of the price.",
    },
    "opus": {
        "id": "claude-opus-5-5", "name": "Opus", "emoji": "🎹",
        "tier": TIER_PREMIUM, "cost_cents": ENGINE_PROMPTZ["opus"],
        "in_cents_mtok": 400, "out_cents_mtok": 2000,      # $4 / $20
        "effort": True, "task_budget": True,
        "blurb": "Flagship. Long-horizon work, code, and anything that has to be right.",
    },
    "fable": {
        "id": "claude-fable-5-2", "name": "Fable", "emoji": "📖",
        "tier": TIER_STATZ, "cost_cents": ENGINE_PROMPTZ["fable"],
        "in_cents_mtok": 800, "out_cents_mtok": 4000,      # $8 / $40
        "effort": True, "task_budget": True,
        "blurb": "The most capable model there is. The hardest problems, at the highest price.",
    },
}

# What the API charges for cached input, as a multiple of the normal input rate.
# Worth modelling rather than ignoring: an agent re-sends the whole project on
# every turn, so most of a run's input is a cache READ at a tenth of the price.
# Billing those at full rate would overcharge a long run by roughly ten times.
CACHE_READ_MULTIPLIER = 0.1
CACHE_WRITE_MULTIPLIER = 1.25

# Cheapest first — the order the picker renders, and the order a fallback walks.
AI_MODEL_ORDER = ("haiku", "sonnet", "opus", "fable")

# PromptZ are sold at a bonus: `pay_cents * PROMPTZ_BONUS` credits. It lived as a
# bare 1.25 inside PromptzBuyView, which is how its effect on agent pricing went
# unnoticed — a pricing relationship nobody could see from the code that priced
# against it. Named here so the two can be reasoned about together.
PROMPTZ_BONUS = 1.25

# What one PromptZ actually cost the member, in cents. The number that makes
# pass-through pricing a loss: sell at 0.8c, owe Anthropic 1c.
PROMPTZ_CENTS_PER_UNIT = 1 / PROMPTZ_BONUS

# SpinaZ buy PromptZ, at a thousand to one (Corey's call, as an inflation sink).
#
# Before this, PromptZ could be bought with CASH and nothing else — so every
# free way to earn on this platform (rating, referring, AdZ, OfferZ, finishing
# OnboardZ) paid out in a currency that could not reach the thing members
# actually come here for. A member could rate two hundred takes, hold 🍥 they
# had genuinely worked for, and still be told the coach costs money. That is a
# dead end, and this codebase's own rule is that nothing is a dead end.
#
# Ten to one, not one to one, and the ratio is the whole design: AdZ pegs 🍥 to
# cents, so parity would make watching an ad strictly better than paying and
# nobody would ever pay. At 10:1 the grind is real but slow — 150 🍥 from
# OnboardZ is 15 🏷️, about seven Haiku runs, a genuine welcome and not a
# living. Cash stays the fast lane and the subscription stays the shortcut.
# What changes is that a member without either is no longer stuck.
#
# THEN MOVED to 1000:1, on purpose, by Corey: "cost prompts 1000 spinaz, make it
# expensive, that's economics". 🍥 is minted by ratings, referrals, ads and the
# zodiac bonuses and has no other sink, so a cheap conversion lets supply pile up
# unspent; a dear one makes prompts a long-run sink that soaks it back up. The
# cost, stated plainly so it can be reversed: at 1000 the door is shut for
# anyone who just arrived (150 🍥 from OnboardZ is 0.15 of a prompt), so the
# daily FREE allowance, the subscription and cash are now the real ways to AI
# and this is the long-game one. A tier still says how much, never whether —
# the free allowance is what keeps that true.
SPINAZ_PER_PROMPTZ = 1000

# ⚡ to open a conversation with someone you have no history with. A tier never
# changes it (how MUCH, never whether): free regeneration is at least
# ENERGY_FLOOR_PER_HOUR, so a first message is always reachable.
DM_COLD_ENERGY = 2

# ⚡ to call someone out to a 1v1 (refunded if they decline), and the comment
# allowance: a few a day are free, then each comment on someone else's post
# costs one. Replying on your own post is always free.
BATTLE_CALLOUT_ENERGY = 2
COMMENT_FREE_PER_DAY = 3
COMMENT_ENERGY = 1

# Following notifies the person followed, so mass-following is a spam route:
# FOLLOW_FREE_PER_DAY a day are free, then each new follow costs FOLLOW_ENERGY.
# Following back someone who already follows you is always free.
FOLLOW_FREE_PER_DAY = 10
FOLLOW_ENERGY = 1

# Hosting an open battle puts a listing in everyone's BattleZ.
BATTLE_HOST_ENERGY = 1

# Every post costs at least this much ⚡, whatever skills went into it. A post with
# no priced skill used to be free, so the cheapest thing to do was also the thing
# nothing paid for. Not a wall: a post still goes through with less than this.
POST_ENERGY_FLOOR = 1

# Boosting a post: ⚡ buys a day near the top of the feed for a PUBLIC post of
# yours. It buys visibility only - never ratings, plays or royalties - and it is
# labelled "Boosted" on the card. At most BOOST_SLOTS boosted posts lead the feed
# at once (the most recently boosted), so paying cannot bury everything else.
BOOST_ENERGY = 40
BOOST_HOURS = 24
BOOST_MAX_AHEAD_HOURS = 72
BOOST_SLOTS = 3

# More submissions today, bought with ⚡: a pack adds SUBMISSION_PACK to today's cap
# only (it does not carry over), at most SUBMISSION_PACKS_MAX packs a day, so the cap
# still does its job of stopping a flood while letting someone with ⚡ to spare keep going.
SUBMISSION_PACK = 5
SUBMISSION_PACK_ENERGY = 30
SUBMISSION_PACKS_MAX = 4

# Coaching a freshly recorded take also costs a little ⚡. Unlike the post door it
# NEVER refuses: it takes what is there, so the core coach loop is not gated by Energy.
# FLAT, for the reason COACH_POST_ENERGY is flat below: it was 2 / 6 / 20 ("an hour of
# the tier's regeneration"), so StatZ paid ten times Free for the same take — paying more
# for paying more, and the opposite direction to the prompt's own ⚡. The same 2 ⚡ is
# fewer minutes of regeneration on a higher tier, which is the benefit.
COACH_TAKE_ENERGY = {t: 2 for t in ("free", "premium", "statz", "debug")}

# ⚡ to coach a POST from PostZ (the post door; a freshly recorded take stays
# PromptZ-only). Corey: ten times the prompt's PromptZ cost, by tier. (Not the prompt's ⚡,
# which is AI_ENERGY_PER_PROMPT in models and is taken on top.) The base is 10 x
# AI_TASK_PROMPTZ and each tier multiplies it by how much more it regenerates
# (ENERGY_FLOOR_PER_HOUR 2 / 6 / 20 an hour = x1 / x3 / x10), so it is felt at every
# tier and never a wall: the tier buys how MUCH regenerates, not whether it runs.
COACH_POST_ENERGY_BASE = 10 * AI_TASK_PROMPTZ
#
# Then made FLAT (Corey's call): scaled by tier, a StatZ member saw a price ten times a
# Free member's for the same action, which reads as paying more for paying more. The
# same 10 ⚡ is fewer hours of regeneration on a higher tier, which is the benefit.
COACH_POST_ENERGY = {t: COACH_POST_ENERGY_BASE for t in ("free", "premium", "statz", "debug")}

# What an agent run is CHARGED, as a multiple of what it COST to serve.
#
# This exists because pass-through pricing loses money here, and it took the
# arithmetic to see it. PromptZ are sold at a 25% bonus — `PromptzBuyView` grants
# `pay_cents * 1.25`, so 80c buys 100 PromptZ. Charge a run its raw cost and the
# platform collects 80c for every 100c it owes Anthropic: a 20% loss that grows
# with usage, which is precisely backwards.
#
# So 1.25 is BREAK-EVEN, not margin — it recovers the bonus and funds nothing.
# 1.6 collects 128c per 100c of cost (1.6 x 0.8), a ~28% net margin, which is
# what pays for the platform's own runs rather than merely surviving members'.
#
# The rest of the AI surface — chat, translation, the small per-message actions —
# keeps the plain bonus and stays pass-through. This multiplier applies to agent
# runs only, because agent runs are the only place where one action can cost
# real money.
AGENT_PRICE_MULTIPLIER = 1.6

# The most a single agent run may CHARGE, by tier, in PromptZ (1 PromptZ = 1c).
#
# This is a CEILING the member is told before they press anything — not an
# estimate. An estimate of a thing nobody can predict (how many turns a task
# takes) is a guess wearing a number's clothes; a ceiling is a promise. The run
# stops when it reaches this, and the member is charged what it actually used,
# which is nearly always less.
#
# Charged, not cost: this is the number on the button, so it has to be the number
# that leaves the member's wallet.
AI_RUN_BUDGET_CENTS = {
    TIER_FREE: 25,          # a small fix, or a look around a project
    TIER_PREMIUM: 200,
    TIER_STATZ: 1_000,
    TIER_DEBUG: 100_000,
}

def ai_run_cost_cents(model_key, usage):
    """What one agent run actually cost, in whole cents, rounded up.

    `usage` is the accumulated token counts for the WHOLE run — every call in
    the loop added together — not one message. Rounding once at the end matters:
    rounding each of forty turns up to a cent would bill 40c for a run that
    genuinely cost 8.

    Accepts either an Anthropic usage object or a plain dict, because the tests
    use dicts and the loop passes the real thing.
    """
    spec = AI_MODELS.get(model_key) or AI_MODELS[AI_MODEL_ORDER[0]]

    def field(name):
        value = (usage.get(name) if isinstance(usage, dict)
                 else getattr(usage, name, 0))
        return int(value or 0)

    fresh_in = field("input_tokens")
    cache_read = field("cache_read_input_tokens")
    cache_write = field("cache_creation_input_tokens")
    out = field("output_tokens")

    micros = (
        fresh_in * spec["in_cents_mtok"]
        + cache_read * spec["in_cents_mtok"] * CACHE_READ_MULTIPLIER
        + cache_write * spec["in_cents_mtok"] * CACHE_WRITE_MULTIPLIER
        + out * spec["out_cents_mtok"]
    )
    cents = micros / 1_000_000
    if cents <= 0:
        return 0
    # Round UP, so a run that cost a fraction of a cent still costs something —
    # a free tier of tiny runs is a hole somebody eventually drives a loop
    # through. One cent is the smallest honest charge.
    return max(1, math.ceil(cents))


def ai_run_charge_cents(model_key, usage):
    """What the member PAYS for a run, in whole cents — cost plus margin.

    Deliberately a second function rather than a parameter on the first. Cost is
    a fact about what Anthropic billed; charge is a decision about what to sell
    it for. Collapsing the two into one number is exactly how a 25% PromptZ bonus
    quietly turned every agent run into a 20% loss — nothing in the code
    distinguished the money owed from the money taken, so nothing could disagree.

    Never less than the cost. A run cheap enough to round to nothing still can't
    charge below what it cost to serve.
    """
    cost = ai_run_cost_cents(model_key, usage)
    if cost <= 0:
        return 0
    return max(cost, math.ceil(cost * AGENT_PRICE_MULTIPLIER))


def ai_run_budget(tier):
    """The charge ceiling for this tier's agent runs."""
    return {"max_cents": AI_RUN_BUDGET_CENTS.get(tier, AI_RUN_BUDGET_CENTS[TIER_FREE])}


# Which tiers can reach which rung. A tier gets its own rung and every rung
# below it, so upgrading only ever adds.
_TIER_RANK = {TIER_FREE: 0, TIER_PREMIUM: 1, TIER_STATZ: 2, TIER_DEBUG: 3}


def ai_models_for(tier):
    """The model keys this tier may pick, cheapest first."""
    rank = _TIER_RANK.get(tier, 0)
    return [k for k in AI_MODEL_ORDER
            if _TIER_RANK.get(AI_MODELS[k]["tier"], 0) <= rank]


def default_ai_model(tier):
    """What a member gets before they choose: the best rung their tier owns.

    The best rung the free daily prompts still cover (Sonnet once a tier reaches
    it): Opus and Fable are paid in PromptZ (ENGINES_NOT_FREE), and a member who never
    opened the picker must not start paying for an engine they never chose. Picking
    one is always open to them, at the price shown.
    """
    allowed = ai_models_for(tier)
    covered = [k for k in allowed if k not in ENGINES_NOT_FREE]
    return (covered or allowed or ["haiku"])[-1]


def ai_model_for(key, tier):
    """Resolve a member's stored choice against what their tier can reach.

    Returns (key, spec). A choice above the member's tier falls back rather than
    refusing — a lapsed StatZ member's saved 'fable' becomes their best current
    rung instead of an error on a screen they didn't come to fix.
    """
    allowed = ai_models_for(tier)
    if key not in allowed:
        key = default_ai_model(tier)
    return key, AI_MODELS[key]


# What a TYPICAL message on an engine costs the platform in model fees, from the list
# prices above. Every engine is charged 1 PromptZ (AI_TASK_PROMPTZ), so the price a
# member pays cannot tell the free daily allowance which engines it can afford to
# cover; this can. A typical message is ~2,000 tokens in and ~500 out (a chat turn with
# some history); a long conversation costs more, so this is a floor, not a ceiling.
TYPICAL_MESSAGE_TOKENS = (2_000, 500)


def engine_typical_cents(key):
    """Cents of model fees for one typical message on this engine, or None if unknown."""
    spec = AI_MODELS.get(str(key or "").lower())
    if not spec:
        return None
    tin, tout = TYPICAL_MESSAGE_TOKENS
    return (tin * spec["in_cents_mtok"] + tout * spec["out_cents_mtok"]) / 1_000_000


def ai_model_cost(key, tier):
    """What one message on this member's model costs them, in cents."""
    return ai_model_for(key, tier)[1]["cost_cents"]


# ---- How big one AI message is allowed to be.
#
# These are the other half of the prices above, and without them those prices
# are fiction. `cost_cents` is worked out for a turn of roughly 10,000 input
# tokens; nothing enforced that, so every field the client sends — the prompt,
# the taught knowledge, the CodeZ acronyms, the conversation history — went into
# the model unbounded while the charge stayed flat.
#
# The ceiling that existed was Django's default 2.5MB request body. At Fable's
# $10 per million input tokens that is about $6 of tokens for a 15c charge, on
# the platform's own Anthropic account, repeatable by anyone with a login.
#
# So: a cap per field for sanity, and a TOTAL budget that holds the price
# honest. ~4 characters to a token, so 40,000 characters is the ~10,000 the
# prices were built on.
OCC_MAX_PROMPT_CHARS = 8_000        # one message from the member
OCC_MAX_KNOWLEDGE_ITEMS = 20        # things they've taught OCC
OCC_MAX_KNOWLEDGE_CHARS = 2_000     # per taught item
OCC_MAX_ACRONYMS = 60               # CodeZ shorthand entries
OCC_MAX_ACRONYM_CHARS = 120         # per entry
OCC_MAX_HISTORY_TURNS = 8           # turns of conversation carried back
OCC_MAX_HISTORY_CHARS = 4_000       # per turn
OCC_MAX_TOTAL_CHARS = 40_000        # the whole assembled prompt
# The vision image, as base64 inside a data URL. Missed on the first pass of
# this cap and found while writing the tests for it — same hole, different
# field. ~1.5MB of base64 is a ~1.1MB image, more than enough for a photo of a
# pedalboard or a screenshot.
OCC_MAX_IMAGE_B64 = 1_500_000
# What the model will actually accept. The media type used to be whatever the
# client wrote in its own data URL header and it went straight through to the
# API — the same passthrough that made the coach refuse every Chrome recording.
OCC_IMAGE_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp")

# ---- FileZ: what OCC may keep between turns ----
#
# The editor held one string in React state, so nothing OCC wrote survived the
# reply that wrote it. These are the caps on the store that replaces it.
#
# A path cap and a per-file cap stop one runaway write; the per-project counts
# stop a thousand small ones, which is the same lesson the prompt budget above
# had to learn twice. Files are member-authored text, so the CONTENT cap is the
# only one that scales with tier — a Free member gets fewer files, not shorter
# lines, because a 400-character source file is not a source file.
OCC_MAX_PATH_CHARS = 200            # "src/apps/BossTake.jsx" and then some
OCC_MAX_FILE_CHARS = 200_000        # one file; matches modal_sandbox.MAX_SOURCE_CHARS
OCC_MAX_PROJECT_NAME_CHARS = 80
# StatZ's 4,000 files stay: files in ONE project are volume, not a count of things made (projects are 3 / 6 / 12).
OCC_PROJECT_FILES = {               # files per project, by tier
    TIER_FREE: 100,
    TIER_PREMIUM: 1_000,
    TIER_STATZ: 4_000,
    TIER_DEBUG: 40_000,
}
OCC_PROJECTS = {                    # projects per member, by tier: 3 / 6 / 12 (Corey, Dec 2026); only a NEW one is refused
    TIER_FREE: 5,
    TIER_PREMIUM: 10,
    TIER_STATZ: 20,
    TIER_DEBUG: 2_000,
}


def occ_file_limits(tier):
    """The FileZ ceilings for a tier, published so the client states them first.

    Returned per-tier rather than as one table because the member only needs
    their own numbers, and a screen that renders every tier's limits next to a
    Save button is telling them about a purchase, not about their file.
    """
    return {
        "path_chars": OCC_MAX_PATH_CHARS,
        "file_chars": OCC_MAX_FILE_CHARS,
        "project_name_chars": OCC_MAX_PROJECT_NAME_CHARS,
        "files_per_project": OCC_PROJECT_FILES.get(tier, OCC_PROJECT_FILES[TIER_FREE]),
        "projects": OCC_PROJECTS.get(tier, OCC_PROJECTS[TIER_FREE]),
    }


def occ_limits():
    """Published so the composer can stop a member BEFORE they lose the typing.

    A cap discovered by hitting it is the same mistake as a price discovered by
    paying it.
    """
    return {
        "prompt_chars": OCC_MAX_PROMPT_CHARS,
        "knowledge_items": OCC_MAX_KNOWLEDGE_ITEMS,
        "knowledge_chars": OCC_MAX_KNOWLEDGE_CHARS,
        "acronyms": OCC_MAX_ACRONYMS,
        "acronym_chars": OCC_MAX_ACRONYM_CHARS,
        "history_turns": OCC_MAX_HISTORY_TURNS,
        "history_chars": OCC_MAX_HISTORY_CHARS,
        "total_chars": OCC_MAX_TOTAL_CHARS,
        "image_b64": OCC_MAX_IMAGE_B64,
        "image_types": list(OCC_IMAGE_TYPES),
    }


# ---- Withdrawals -------------------------------------------------------------
# The floor is operational, not a price: a provider charges to move money, and
# paying that to shift 50 cents costs more than it moves. The ceiling is a
# blast radius — one compromised session should not be able to drain a balance
# in a single call.
PAYOUT_MIN_CENTS = 2000          # $20
PAYOUT_MAX_CENTS = 500_000       # $5,000 per withdrawal
# What WE take. Zero, deliberately: a fee here is a cut of money a member has
# already earned, and setting one is a pricing decision — recorded for Corey
# rather than made here, the same way PROMPT_ALLOWANCE's ladder is. The
# mechanism exists so the number lands in one place the day he wants one.
PAYOUT_FEE_CENTS = 0
