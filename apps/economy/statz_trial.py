"""The StatZ sample: a first full hour, then fifteen minutes every 24 hours.

FunnelZ's rules hold here because this is an offer: the deadline is real (the
server's `ends_at`, never a client timer that resets on reload), it ends when
it says it ends, and it is offered only to somebody it is true for — a member
who isn't StatZ and has never had one. One per account is also why the
one-person-one-account rule matters to it: a second account would be a second
sample.

It unlocks only what can honestly switch off again when the hour is up:
searching keys by mood and framing whole pages as widgets. Saving a StatZ
coach voice is NOT in it — that is a standing preference, and a sample that
left one behind would be a permanent grant wearing a timer.
"""
from datetime import timedelta

from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import TIER_DEBUG, TIER_STATZ
from .models import StatzTrial, membership_for

# The FIRST sample a member ever has is a full hour — long enough to use StatZ and form an
# opinion — and every later one is TRIAL_MINUTES. An hour is the best first impression; a daily
# fifteen is the habit (ViewZ is worth checking again after you promote a post, and a single
# hour can burn before there is anything to see), so it is both rather than either.
FIRST_TRIAL_MINUTES = 60
TRIAL_MINUTES = 15
# It was one hour, once, ever — which was the whole of what a member could learn about StatZ.
# Fifteen minutes a day is enough to use the thing (read a post's tracks, run a pairing) and
# short enough that the lock, and the way past it, is part of the daily habit rather than a
# one-time cliff. Measured from the START of the last sample, not the calendar day: a member
# in New York must not get a fresh window at 7pm because the server's clock is UTC.
TRIAL_COOLDOWN_HOURS = 24
# When the screen tells a member how long is left, besides the banner that is always there.
WARN_AT_SECONDS = [300, 60]
FEATURES = [
    {"key": "mood_search", "label": "Search keys by mood", "tab": "instrumentalconnectz", "target": "instrumental-mood"},
    {"key": "page_widgets", "label": "Open any scanned site as a widget", "tab": "profilez", "target": "widgets"},
    {"key": "advanced_horoscope", "label": "The advanced daily horoscope", "tab": "zodiacz", "target": "zodiacz-advanced"},
    # BodieZ. The Coach CHOOSING a superset partner, and a rest alert that reaches a
    # locked phone. Both can honestly switch off when the hour is up: a routine the
    # Coach already paired stays paired (it is the member's), and linking two lifts
    # by hand was never gated.
    {"key": "coach_pairing", "label": "Coach supersets: compound + isolation, push + pull", "tab": "bodiez", "target": "bodiez-pairing"},
    {"key": "rest_alerts", "label": "Rest alerts and a screen that stays awake", "tab": "bodiez", "target": "bodiez-rest-alerts"},
    # ViewZ: who viewed a post by name and every visit as a track on a clock, with what
    # each viewer did. It is a READ of what already happened, so it switches off cleanly.
    {"key": "viewz_tracks", "label": "Who viewed your posts, as DAW tracks", "tab": "viewz", "target": "viewz-tracks"},
    {"key": "skill_raters", "label": "Who rated each of your skills, and on which post", "tab": "postz", "target": "skills-used"},
    # VideoZ: a photo's mouth moving with a voice. It runs on the member's device and
    # spends nothing of ours, so the gate is client-side (like rest_alerts) and a
    # video exported during the sample is the member's, like a routine the Coach paired.
    {"key": "lipsync", "label": "Lip-sync a photo to a voice in VideoZ", "tab": "videoz", "target": "videoz-lipsync"},
    # Video ConnectZ Direct: the AI plans (and, if asked, picks) each shot to fit the song. A plan is a
    # read of the song and each run is still paid, so it switches off cleanly; a video
    # rendered from a plan during the sample is the member's.
    {"key": "video_develop", "label": "Direct: each video shot picked to fit your song",
     "tab": "videoconnectz", "target": "video-develop"},
    # Select all on a pick-several list (Corey's call: StatZ, for scarcity). A tier on how
    # FAST, never whether: every row can still be ticked by hand, and Clear is never gated.
    # The gate is client-side like rest_alerts (it spends nothing of ours), and what was
    # ticked during a sample stays ticked.
    # DAW take lanes: a lane the member empties by deleting its last region is removed by itself (a lane that is
    # merely new, e.g. made by an overdub to record into, is never touched). It acts for the member, so it is StatZ's;
    # on the device and free of cost, so client-side like daw_automation. The manual "Remove empty takes" stays free.
    {"key": "daw_autoclean", "label": "DAW take lanes that empty themselves out are deleted automatically", "tab": "arsenal", "target": "daw-select-tracks"},
    {"key": "select_all", "label": "Select all on every list", "tab": "singz", "target": "bosstake-options"},
    # ImageZ's magic eraser and background eraser (Corey's call: StatZ). The editor itself,
    # its layers, masks and the plain eraser are free at every tier, so nobody loses a way to
    # edit — these are the fast way to cut something out. Client-side like lipsync (it runs on
    # the member's device and spends nothing of ours), and a picture cut out during the sample
    # is the member's.
    {"key": "imagez_erasers", "label": "Magic eraser and background eraser in ImageZ", "tab": "imagez", "target": "imagez-erasers"},
    # ImageZ's AI background removal (Corey's call: StatZ). Each run is still paid like any one-photo
    # reading, so it switches off cleanly; the mask a sample made stays in the member's picture.
    # ImageZ's actions (record a series of edits, replay them on another picture) are automation:
    # client-side like the erasers, and a picture edited during the sample is the member's.
    {"key": "imagez_cutout", "label": "Remove background with AI in ImageZ", "tab": "imagez", "target": "imagez-cutout"},
    {"key": "imagez_actions", "label": "Record and replay edits (Actions) in ImageZ", "tab": "imagez", "target": "imagez-actions"},
    # DAW automation — drawing volume / pan lanes and writing fader rides (Corey's call: StatZ). The
    # DAWs themselves are free to open; their features ladder. Client-side like the erasers (it runs on
    # the member's device), and a lane drawn during a sample stays in the session and keeps playing and
    # bouncing — only drawing and writing lock again.
    {"key": "daw_automation", "label": "Automation in every DAW: draw volume and pan, write fader rides", "tab": "arsenal", "target": "daw-automation"},
    # Gain staging and stereo-field suggestions for a DAW session, from a prompt (Corey: StatZ, through Mix ConnectZ's
    # measurements). It acts for the member, so it is StatZ's; each run is still paid, so it switches off cleanly,
    # and levels applied during a sample stay on the faders.
    {"key": "daw_stage", "label": "AI gain staging and stereo field for your stems, from a prompt", "tab": "arsenal", "target": "daw-stage"},
    # Fixing timing and polarity across a session's tracks (Corey: timing, for StatZ). Measured on the member's
    # device and costs nothing of ours, so the gate is client-side like daw_automation; a fix applied during a
    # sample stays in the session.
    {"key": "daw_align", "label": "Fix timing and polarity across your tracks in every DAW", "tab": "arsenal", "target": "daw-timing"},
    # Mix check: headroom staging, frequency-clash dips and ducking the beat under the vocal, measured on the
    # member's device (client-side like daw_align); what a sample applied stays in the session.
    {"key": "daw_mixcheck", "label": "Mix check in every DAW: headroom, frequency clashes, ducking", "tab": "arsenal", "target": "daw-mixcheck"},
    # The plugin-grade track effects (saturation, chorus, de-esser, limiter, glue compressor, pro reverb, pro delay,
    # widener) and autotune, in every DAW (Corey: StatZ effects that compete with VSTs). Built on the member's device;
    # one already on a track keeps playing after a lapse, and a tuned take is the member's.
    {"key": "daw_pro_fx", "label": "Pro track effects in every DAW: saturation, chorus, de-esser, limiter, glue, pro reverb & delay, widener", "tab": "arsenal", "target": "daw-mix"},
    {"key": "daw_autotune", "label": "Autotune: snap a voice to the key, hard or natural", "tab": "arsenal", "target": "daw-autotune"},
    # Auto-accepting challenges is an automation (Corey: every automation is StatZ's). Read when a
    # challenge arrives, so it stops the moment StatZ or the sample does; the setting itself is kept.
    {"key": "challenge_auto_accept", "label": "Auto-accept challenges that clear your filters", "tab": "battlez", "target": "challengez-filters"},
    # Lilith adding tasks to the board by herself, from personas and activity — an automation, so
    # StatZ's. A task she added during a sample stays on the board; she just stops adding more.
    {"key": "lilith_auto", "label": "Lilith adds tasks for you from your personas and what you make", "tab": "lilith", "target": "lilith-auto"},
    # Lilith making a reward for each wish herself (rewardz.py) — an automation, so StatZ's. A reward she made during a
    # sample is the member's and stays; she just stops making more. She cannot buy anything: no shop lets another app check out.
    {"key": "reward_auto", "label": "Lilith makes a reward for each of your wishes, sized to its price and your pace", "tab": "rewardz", "target": "rewardz-auto"},
    # StatZ tying a wish or a piece of gear to the skill it is for, when the rules point at exactly one of the member's skills
    # (wishlistz.auto_tie_*). A tie made during a sample is kept and says why; it just stops tying more.
    {"key": "skill_auto", "label": "Gear and wishes are tied to the skill they are for, by themselves", "tab": "wishlistz", "target": "wishlistz-skill-auto"},
    # Sonday rules that move cards, colour them, set dates and send reminders for the member — an
    # automation, so StatZ's. A rule made during a sample is kept and rests when it ends.
    {"key": "sonday_automations", "label": "Sonday automations: rules that move cards and send reminders for you", "tab": "sonday", "target": "sonday-automations"},
    # Parcel Primate sequences: a welcome and follow-ups that go to each new follower by themselves — an
    # automation, so StatZ's. One made during a sample is kept and rests when it ends.
    {"key": "parcel_sequences", "label": "Parcel Primate sequences: a welcome and follow-ups sent to each new follower for you", "tab": "parcel", "target": "parcel-sequences"},
]

# THE AUDIT: every place StatZ is the difference, and whether the daily sample covers it.
#
# A feature belongs in the sample only if it can honestly switch off again when the
# hour is up (a read, a picker, a control). A STANDING grant wearing a timer — a saved
# voice, a visibility setting, a limit — is not, and the audit says why for each one
# rather than leaving the next reader to guess. `test_statz_drivers` walks the source:
# a module that asks `has_statz` / `feature_tier` and is not named here fails, and the
# sampled rows must be exactly FEATURES, so the list the screen shows and the list the
# server gates cannot drift.
#
# `modules` is where the gate lives. Limits (characters, uploads, links, prompts) are
# not features: they are read from the tier and never from the sample.
DRIVERS = [
    {"key": "mood_search", "sampled": True, "modules": ["instrumentalz"]},
    {"key": "page_widgets", "sampled": True, "modules": ["widgetz"]},
    {"key": "advanced_horoscope", "sampled": True, "modules": ["metricz"]},
    {"key": "coach_pairing", "sampled": True, "modules": ["superset", "bodiez"]},
    {"key": "rest_alerts", "sampled": True, "modules": []},
    {"key": "viewz_tracks", "sampled": True, "modules": ["viewz"]},
    {"key": "skill_raters", "sampled": True, "modules": ["ratez"]},
    {"key": "lipsync", "sampled": True, "modules": []},
    {"key": "video_develop", "sampled": True, "modules": ["videodevelop"]},
    {"key": "select_all", "sampled": True, "modules": []},
    {"key": "imagez_erasers", "sampled": True, "modules": []},
    {"key": "imagez_cutout", "sampled": True, "modules": ["imagez_cutout"]},
    {"key": "imagez_actions", "sampled": True, "modules": []},
    {"key": "daw_automation", "sampled": True, "modules": []},
    {"key": "daw_autoclean", "sampled": True, "modules": []},
    {"key": "daw_stage", "sampled": True, "modules": ["mixz_stage"]},
    {"key": "daw_align", "sampled": True, "modules": []},
    {"key": "daw_mixcheck", "sampled": True, "modules": []},
    {"key": "daw_pro_fx", "sampled": True, "modules": []},
    {"key": "daw_autotune", "sampled": True, "modules": []},
    {"key": "challenge_auto_accept", "sampled": True, "modules": ["callouts"]},
    {"key": "lilith_auto", "sampled": True, "modules": ["lilith_auto"]},
    {"key": "reward_auto", "sampled": True, "modules": ["rewardz"]},
    {"key": "skill_auto", "sampled": True, "modules": ["wishlistz"]},
    {"key": "sonday_automations", "sampled": True, "modules": ["sonday_auto"]},
    {"key": "parcel_sequences", "sampled": True, "modules": ["parcel_sequences"]},
    {"key": "instrumental_mix", "sampled": False, "modules": ["instrumentalz"],
     "why_not": "A kept set of levels is a saved preference on a stored piece — a sample that left one behind would be a permanent grant wearing a timer."},
    {"key": "mix_presets", "sampled": False, "modules": [],
     "why_not": "Keeping a preset's mix and a saved library of AI presets are saved preferences — a sample that left them behind would be a permanent grant wearing a timer."},
    {"key": "budget_bank", "sampled": False, "modules": [],
     "why_not": "A linked bank is a standing connection that keeps importing — a sample that left one behind would be a permanent grant wearing a timer."},
    {"key": "coach_voices", "sampled": False, "modules": ["coachvoice"],
     "why_not": "Saving a coach voice is a standing preference — a sample that left one behind would be a permanent grant wearing a timer."},
    {"key": "custom_voices", "sampled": False, "modules": ["voicez"],
     "why_not": "A cloned voice is a stored asset that costs real compute to make; it does not switch off."},
    {"key": "shop_markets", "sampled": False, "modules": ["lookmaxz"],
     "why_not": "Your own marketplace list is a saved preference — a sample that left one behind would be a permanent grant wearing a timer."},
    {"key": "code_sandbox", "sampled": False, "modules": ["modal_sandbox"],
     "why_not": "Every run spends real compute, so a free sample of it every day is a cost with no sale attached."},
    {"key": "lesson_visibility", "sampled": False, "modules": ["lessonz"],
     "why_not": "Setting a lesson StatZ-only changes what OTHER members can see; it must not flip back under them when an hour ends."},
    {"key": "sound_packs", "sampled": False, "modules": ["soundz"],
     "why_not": "A chosen sound pack is a saved setting; a sample that left one behind would be a permanent grant wearing a timer."},
    {"key": "limits", "sampled": False, "modules": ["catalog"],
     "why_not": "Characters, uploads, storage, links and prompts are limits read from the tier, never from a sample."},
]
FEATURE_MODULES = {m for d in DRIVERS for m in d["modules"]}
UPGRADE = {"tab": "membershipz", "target": "membershipz-plans", "label": "Upgrade to StatZ"}


def _trial(user):
    return StatzTrial.objects.filter(user=user).first()


def trial_active(user):
    t = _trial(user)
    return bool(t and t.ends_at > timezone.now())


def has_statz(user):
    """StatZ-only features: the real tier, or a sample that hasn't ended."""
    return membership_for(user).tier in (TIER_STATZ, TIER_DEBUG) or trial_active(user)


def feature_tier(user):
    """The tier to judge a StatZ-only FEATURE by — StatZ while a sample runs.
    Never use this for prices, allowances or limits; only for the features
    the sample lists."""
    return TIER_STATZ if trial_active(user) else membership_for(user).tier


def _window_minutes(t):
    """How long the member's LAST window was (the first one is an hour), or None if never."""
    return round((t.ends_at - t.started_at).total_seconds() / 60) if t else None


def _next_minutes(t):
    """How long the window they would get NEXT is: the hour once, then fifteen."""
    return FIRST_TRIAL_MINUTES if t is None else TRIAL_MINUTES


def _next_at(t):
    return t.started_at + timedelta(hours=TRIAL_COOLDOWN_HOURS) if t else None


def state(user):
    tier = membership_for(user).tier
    t = _trial(user)
    now = timezone.now()
    active = bool(t and t.ends_at > now)
    is_statz = tier in (TIER_STATZ, TIER_DEBUG)
    nxt = _next_at(t)
    # Available: never had one, or the last one started at least a day ago and has ended.
    available = (not is_statz) and (t is None or (not active and now >= nxt))
    return {
        "is_statz": is_statz,
        "available": available,
        "active": active,
        # Used = today's sample is spent and the next one is not due yet.
        "used": t is not None and not active and not available and not is_statz,
        "ends_at": t.ends_at.isoformat() if t else None,
        "seconds_left": max(0, int((t.ends_at - now).total_seconds())) if active else 0,
        # When the next free sample opens — said as a time, so "back tomorrow" is a fact.
        "next_at": nxt.isoformat() if (t and not available and not is_statz) else None,
        "seconds_until_next": max(0, int((nxt - now).total_seconds())) if (t and not available and not is_statz) else 0,
        # `minutes` is the window on offer now (60 the first time, then 15); `last_minutes` is
        # the one just used, so "your free hour is used" never says fifteen.
        "minutes": _next_minutes(t),
        "last_minutes": _window_minutes(t),
        "first": t is None and not is_statz,
        "daily_minutes": TRIAL_MINUTES,
        "daily": True,
        "features": FEATURES,
        # What StatZ holds that the daily sample does NOT, and why — so the screen can say
        # "keeping it" and mean the whole of it, not only the sample's list.
        "also_in_statz": [{"key": d["key"], "why_not": d["why_not"]} for d in DRIVERS if not d["sampled"]],
        "upgrade": UPGRADE,
        "warn_at_seconds": WARN_AT_SECONDS,
    }


class StatzTrialView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(state(request.user))

    def post(self, request):
        s = state(request.user)
        if s["is_statz"]:
            return Response({"detail": "You already have StatZ.", **s}, status=status.HTTP_400_BAD_REQUEST)
        if s["active"]:
            return Response(s)                      # pressing it again is not a second window
        if not s["available"]:
            return Response({"detail": "Today's free StatZ minutes are used — the next ones open at the time shown, "
                                       "or upgrading keeps it for good.", **s}, status=status.HTTP_409_CONFLICT)
        now = timezone.now()
        ends = now + timedelta(minutes=_next_minutes(_trial(request.user)))
        try:
            row = _trial(request.user)
            if row is None:
                StatzTrial.objects.create(user=request.user, ends_at=ends)
            else:
                # Re-arm the one row. `started_at` is auto_now_add, so it is written explicitly;
                # a conditional update means two presses at once cannot open two windows.
                StatzTrial.objects.filter(pk=row.pk, started_at=row.started_at).update(started_at=now, ends_at=ends)
        except IntegrityError:
            pass
        return Response(state(request.user), status=status.HTTP_201_CREATED)
