"""Lilith — the task manager, and the reward rules that keep it from being a mint.

The blueprint calls it "Apple Things-style productivity with Music ConnectZ
mission logic". The productivity half is easy. The half that can sink the
platform is the rewards, so that is what most of this file is about.

**The danger, stated plainly.** Paying a member currency for ticking a box
they typed themselves is paying them to type. Write "task: breathe", tick it,
collect, repeat — the substance rule's exact failure case ("could a member get
a good number without getting good?"), with a wallet attached.

**The shape that fixes it: Lilith routes, it does not mint.** A task that
points at a real action — record a take, rate three posts, reply to a collab —
pays whatever that action already pays, through the hooks those actions
already have. Lilith adds XP and a streak. It does not hand out a second
reward for the same work, and it never invents one for work nobody can see.

Corey's call, against the recommendation on this page and recorded here
because a decision is worth more written down than won: a self-made task DOES
pay a token 🍥, hard-capped. So the caps below are not belt-and-braces, they
are the only thing between this feature and a faucet. Read them as load-
bearing.

Four numbers, anchored to the economy that already exists rather than
invented: a referral pays 300/100, onboarding pays 150, a rating pays 1 ⚡
against a 20/day cap, and a ZodiacZ bonus is 20/50 with a 3/day cap.
"""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import F
from django.utils import timezone

# The choice tuples live in models.py beside the columns they define, exactly
# as FUNNEL_KINDS does — a `choices=` argument is part of a column, and
# keeping it here would mean models.py importing this file while this file
# imports models.py.
from . import lilith_when as _W  # noqa: E402
from . import lilith_remind as _R  # noqa: E402
from . import lilith_evening as _E  # noqa: E402
from . import lilith_projects as _P  # noqa: E402
from . import lilith_logbook as _L  # noqa: E402
from .models import (BUCKETS, KINDS, LilithPayout, LilithRoutine,  # noqa: E402
                     LilithSponsorship, LilithTask, SOURCES)


# ------------------------------------------------------------- the economy

# A self-made task. One coin, three a day — the same daily ceiling ZodiacZ
# uses, for the same reason: it stops somebody clearing the board in one
# afternoon. 3/day is ~90 a month, under a third of one referral.
SELF_TASK_SPINAZ = 1
SELF_TASK_DAILY_CAP = 3
# A VERIFIED task (source "platform": a row on this platform proves it was done) pays more than a typed one, because it cannot be
# typed. Corey: engagement is rewarded the moment it happens, whether or not the member opened Lilith. 5 🍥 (5 cents) a task,
# five a day (25 🍥, 25 cents a member a day at most), once per task. A recommendation, Corey's to move.
PLATFORM_TASK_SPINAZ = 50
PLATFORM_TASK_DAILY_CAP = 5
# NO ⚡ on a self-made task, deliberately. Paying a token coin for a typed
# checkbox is already one faucet more than this file recommends; adding a
# second currency to the same unverified action doubles it for nothing. The
# XP is the reward here, and XP is the resource effort is allowed to move.
SELF_TASK_ENERGY = 0

# XP is the resource effort is allowed to move (CLAUDE.md: "XP and badges may
# reward effort. Ratings and skill levels may not"), so it scales with the
# work and needs no cap of its own.
XP_FOR = {"quick": 5, "standard": 10, "deep": 25, "boss": 40, "auto": 0, "statz": 15}

# Keeping a routine is the one thing here that cannot be faked by typing —
# you cannot backdate consistency. So it is the biggest payer, and it pays at
# milestones rather than per tick so it is a habit rather than a wage.
ROUTINE_MILESTONES = {7: 20, 30: 50, 100: 150}                # daily (kept under this name: others read it)
# ⚡ beside the coin at each milestone. Cheap for us, and it hands back the
# capacity to keep doing the thing that earned it — which is the point of a
# streak reward rather than a trophy.
ROUTINE_MILESTONE_ENERGY = {7: 10, 30: 25, 100: 50}

# Weekly and monthly routines count PERIODS, so their rungs are fewer — but the same three payouts.
# That is deliberate: what cannot be faked is TIME, and 26 weeks or 12 months takes longer than 100
# days, with far fewer ticks to farm. Each rung is the same 20 / 50 / 150 🍥 (and ⚡) as the daily one.
CADENCE_MILESTONES = {
    "daily": ROUTINE_MILESTONES,
    "weekly": {4: 20, 12: 50, 26: 150},
    "monthly": {3: 20, 6: 50, 12: 150},
}
CADENCE_MILESTONE_ENERGY = {
    "daily": ROUTINE_MILESTONE_ENERGY,
    "weekly": {4: 10, 12: 25, 26: 50},
    "monthly": {3: 10, 6: 25, 12: 50},
}
CADENCES = ("daily", "weekly", "monthly")
PERIOD_NOUN = {"daily": "day", "weekly": "week", "monthly": "month"}
PERIOD_NOW = {"daily": "today", "weekly": "this week", "monthly": "this month"}

# Three in a day, and every Today task cleared. XP only: both are counts of
# things already rewarded once, and paying coin again would be paying twice
# for one afternoon.
COMBO_CHAIN_XP = 15
CLEAN_SWEEP_XP = 30

# ⚡ IS THE RIGHT CURRENCY FOR HELPING, AND 🍥 IS NOT.
#
# Energy cannot be cashed out and cannot leave the platform — it is spent
# HERE, so paying it funds more activity instead of inflating anything. 🍥
# converts to PromptZ at the catalog.SPINAZ_PER_PROMPTZ rate, which is real
# model spend, so every coin has a cost to us. The rule that falls out:
# **pay ⚡ generously, pay 🍥 carefully.**
#
# 50 ⚡ is Corey's number and it is the right one. Onboarding grants exactly
# 50, so this says helping a newcomer is worth what arriving is worth; a free
# member passively regenerates 48 a day (ENERGY_FLOOR_PER_HOUR), so it is
# about a day of capacity; and a rating pays 1, so it ranks this at fifty
# ratings — which is roughly the truth.
COLLAB_WITH_BEGINNER_ENERGY = 50
# Capped per day like every other faucet: many beginners must not become a
# job, and the ceiling is what stops it.
COLLAB_WITH_BEGINNER_DAILY_CAP = 3

# Helping somebody who is still new. The largest payout in this file, and the
# only one that is not paid for effort at all — see `graduate` below.
#
# Double the collab grant in ⚡ because graduation is the OUTCOME the platform
# actually wants and is the hardest thing here to fake, being gated on a third
# party's behaviour rather than the helper's.
SPONSOR_GRADUATION_ENERGY = 100
SPONSOR_GRADUATION_SPINAZ = 200
# And helping somebody already established. Deliberately small: the platform's
# scarce good is a member's FIRST real collaboration, not their fiftieth.
HELP_GRADUATED_SPINAZ = 5
HELP_GRADUATED_DAILY_CAP = 3


def routines_full(count, limits):
    """At the routine ceiling? None is unlimited (the owner's tier)."""
    return limits["routines"] is not None and count >= limits["routines"]


def _repeat_limit(t):
    from .lilith_when import limit_for
    return limit_for(t)


def _project_limit(t):
    from .lilith_projects import limit_for
    return limit_for(t)


def _remind_limit(t):
    from .lilith_remind import limit_for
    return limit_for(t)


def max_lines(t):
    from .lilith_checklist import max_lines as m
    return m(t)


def tier_limits(tier):
    """What each tier gets, per the blueprint's automation boundaries.

    A ladder of HOW MANY and HOW CLEVER, never whether: a free member has a
    working task manager, which is the whole product Apple gives away. The
    tiers buy automation, not access — `catalog.py`'s rule that a limit may
    never say "whether" applies here as much as anywhere.
    """
    t = (tier or "free").lower()
    return {
        # Open tasks at once. StatZ's 1000 is a number, not unlimited and not 12: 12 would sit below Premium's 250, and
        # the ladder rule (test_ladders.StatZLadderRuleTests) keeps StatZ above Premium wherever both are numbers. The
        # owner's tier falls through to the same 1000 (no entry for it here). Unchanged in Nov 2026.
        "active_tasks": {"free": 50, "premium": 250}.get(t, 1000),
        # Corey's numbers (Nov 2026): Free 3, Premium 6, StatZ 12. The ceiling only stops a NEW routine: a member
        # already over it keeps every one, keeps them running, and can move, trash and restore them under the count.
        "routines": {"free": 3, "premium": 6, "statz": 12}.get(t),
        # Lines in ONE task's checklist: a volume number inside a task, not a count of tasks (lilith_checklist.py).
        "checklist_lines": max_lines(t),
        # Tasks that repeat at once: Free 3, Premium 6, StatZ 12, the routines' rung (lilith_when.py). Only a NEW
        # repeat is refused; one already repeating keeps going.
        "repeating_tasks": _repeat_limit(t),
        # Tasks carrying a reminder at once: the same rung (lilith_remind.py). Only a NEW reminder is refused.
        "reminders": _remind_limit(t),
        # Open projects at once: the rung (lilith_projects.py). Only a NEW project is refused.
        "projects": _project_limit(t),
        # Areas above projects: the same rung (lilith_projects.py). Only a NEW area is refused.
        "areas": _project_limit(t),

        # These five were `t == "statz"` — five booleans directly under a
        # docstring promising a ladder of how many and how clever, "never
        # whether". They are numbers now, and every tier gets a working one.
        #
        # It mattered more than an unbuilt feature usually would, because the
        # tab RENDERS this: a free member was told "StatZ adds auto-schedule,
        # persona automation and AI breakdowns" on every visit. A capability
        # named and withheld is how somebody decides an app is not for them,
        # and they decide it before the feature they were refused even exists.
        # Automations are StatZ's on every app (Corey's call, Nov 2026 — as OCC suggestions are
        # Premium's), so auto-schedule and automation rules are 0 below StatZ. Neither is BUILT yet,
        # and the screen no longer names them: a number for a feature that does not exist is the
        # substance rule's failure case. These are the numbers they ship with.
        # A horizon in DAYS: a unit, not a count. How far ahead Lilith may schedule. 30 for StatZ and the owner.
        "auto_schedule_days": 30 if t in ("statz", "debug") else 0,
        # StatZ 12 (Corey, Nov 2026); the owner's tier stays unlimited.
        "automation_rules": 12 if t == "statz" else (None if t == "debug" else 0),
        # StatZ 12 (Corey, Nov 2026; was 25). Free 1 and Premium 5 are not numbers Corey set, so they stay.
        # Nobody over the number loses a quest: a member keeps every one and cannot add until under it.
        "recurring_quests": {"free": 1, "premium": 5, "statz": 12}.get(t, 25),
        # Priced per run out of the member's daily AI allowance, like every
        # other model call — so the ladder here is the allowance, not a flag.
        "ai_breakdown": True,

        # A SORT, not a score. It was "smart_priority", which would have been a
        # single blended number computed from deadline, money impact and
        # "growth value" — fields the member typed, presented back as
        # judgement. Members learn to pad the fields rather than do the work,
        # which is `directz_ai_rating` wearing a to-do list. Ordering by a
        # named axis is honest; scoring by a secret blend of them is not.
        "priority_sort": True,

        # Premium and up.
        "reward_customization": t in ("premium", "statz"),
    }


# ------------------------------------------------------------------- voice

# Lilith is warm and certain, never chirpy, and never a nag. A task manager
# that scolds is one people close — the whole reason somebody keeps an app
# like this is that opening it does not feel like being told off.
#
# Written here rather than in the client for the reason every string in this
# codebase is: one voice stated in three screens reads three ways within a
# year. The art is gothic and the voice is soft on purpose — warmth in a dark
# room reads as intimacy; the same words on a bright one read as a corporate
# assistant.
VOICE = {
    "greet_morning": "Morning. Three things matter today — the rest can wait.",
    "greet_evening": "Late one. Pick the smallest thing and let the rest go.",
    "empty": "Nothing here. That's allowed.",
    "done_one": "Good. That one's closed.",
    "combo": "Three today. You're in it now.",
    "sweep": "Everything you set out to do. Rare, that.",
    "streak_kept": "{days} in a row. You keep showing up.",
    "streak_lost": "The run ended. It counted while it lasted — start another.",
    "milestone": "{days}. That isn't luck.",
    "sponsor_paid": "{who} made their first collab. You had a hand in that.",
    "capped": "That's today's coin. The XP still counts, and so does tomorrow.",
    "health_kept": "Kept. Looking after yourself counts for more than any run, and a missed day isn't a failure.",
}

# The four models live in models.py with every other model in this app.
# Django only discovers models.py, so a model class in here would never get a
# table — silently, with no migration and no error. The RULES stay here; the
# columns live where the app actually looks for them.
# ------------------------------------------------------------- paying out

def _paid_today(user, kind):
    """How many payouts of one kind this member has had in 24 hours."""
    since = timezone.now() - timedelta(hours=24)
    return LilithPayout.objects.filter(user=user, kind=kind, created_at__gte=since).count()


# What each payout was for, as LogZ says it, so a member never reads a code name.
PAID_FOR = {
    "self_task": "a task you finished",
    "verified_task": "a task she checked off for you",
    "routine_milestone": "keeping a routine going",
    "sponsor_graduation": "helping a new member get going",
    "help_graduated": "helping a new member get going",
    "daily_engage": "a daily reward",
    "collab_beginner": "working with a new member",
    "task_xp": "a task you finished",
    "health_keep": "keeping a health routine",
}


def paid_note(kind, ref=""):
    """"Lilith — daily reward: Get a take scored"."""
    if kind == "daily_engage":
        from .lilith_engage import QUESTS, _specs
        key = str(ref).split(":")[1] if str(ref).count(":") >= 2 else ""
        action = next((q["action"] for q in QUESTS if q["key"] == key), "")
        if action in _specs():
            return f"Lilith — daily reward: {_specs()[action]['label']}"
    return f"Lilith — {PAID_FOR.get(kind, 'a reward')}"


def readable_note(note):
    """A line written before Dec 25, 2026 carries the kind's code name; this is that line in words."""
    head, _, kind = str(note or "").partition("Lilith — ")
    return f"Lilith — {PAID_FOR[kind]}" if not head and kind in PAID_FOR else note


def _pay(user, kind, *, spinaz=0, energy=0, xp=0, ref=""):
    """Move the resources and write the row. One place, so the ledger cannot
    disagree with the wallet."""
    from .models import award_energy, award_spinaz
    # app_key/target ride along so the LogZ row is a door back to Lilith
    # rather than a sentence — the gap CLAUDE.md names as this rule's own
    # counter-example. A reward written today with no way back to what earned
    # it is one more row for that sweep to fix later.
    if spinaz:
        award_spinaz(user, spinaz, paid_note(kind, ref), app_key="lilith", target="lilith:logbook")
    if energy:
        award_energy(user, energy, paid_note(kind, ref), app_key="lilith", target="lilith:logbook")
    if xp:
        _award_xp(user, xp)
    return LilithPayout.objects.create(user=user, kind=kind, spinaz=spinaz,
                                       energy=energy, xp=xp, ref=str(ref)[:64])


def _award_xp(user, xp):
    """XP goes to the SkillZ profile that already holds it, under Lilith's own
    app_key. A second XP store would be a second answer to "what level am I"."""
    try:
        from apps.skillz.models import TrainingProfile
        prof, _ = TrainingProfile.objects.get_or_create(user=user, app_key="lilith")
        prof.add_xp(xp)
        prof.save(update_fields=["xp"])
    except Exception:
        # A task must complete whether or not the XP lands, the same way
        # signbonus.try_award swallows: the member did the thing.
        pass


def complete(task):
    """Tick a task. Returns what it paid and why, for the screen to state.

    The whole rule in one function: **what a task pays depends on where it
    came from**, because that is the only thing that says whether anybody
    verified it happened.
    """
    if task.done_at:
        return {"already": True, "spinaz": 0, "energy": 0, "xp": 0}

    # One conditional update claims the tick, so two presses at once pay (and repeat) once.
    now = timezone.now()
    if not LilithTask.objects.filter(pk=task.pk, done_at__isnull=True).update(done_at=now, bucket="logbook"):
        return {"already": True, "spinaz": 0, "energy": 0, "xp": 0}
    task.done_at, task.bucket = now, "logbook"

    # Ticked before and reopened: that tick already paid, so this one closes the task and nothing else (lilith_logbook).
    if task.reopened:
        return {"already": False, "spinaz": 0, "energy": 0, "xp": 0, "said": VOICE["done_one"],
                "note": "It was paid the first time you ticked it.", **_next_copy(task)}

    xp = XP_FOR.get(task.kind, 10)
    spinaz = energy = 0
    note = ""

    if task.source == "self" and task.from_repeat:
        # A copy a repeat made: nobody typed it, so it mints no coin. The XP still counts.
        note = "Repeats pay XP and no coin: the first one you typed is the one that did."
    elif task.source == "self":
        # Typed by the member and verified by nobody. Token coin, hard cap.
        if _paid_today(task.user, LilithPayout.KIND_SELF) < SELF_TASK_DAILY_CAP:
            spinaz = SELF_TASK_SPINAZ
        else:
            note = VOICE["capped"]
    elif task.source == "platform" and task.action:
        # A verified task: the platform's own record proves it was done, so it pays, and it pays when it HAPPENS (the hourly sweep
        # ticks it whether or not the member opened Lilith). The action it points at has its own economy; this is the nudge for
        # doing the thing Lilith asked, so it is small and capped per day, and it is stated on the row before it is earned.
        # (`task.action` is what makes it verified: a "platform" task that only names an app is a DOOR, proven by nothing, and pays nothing.)
        from . import lilith_engage as _E
        if _paid_today(task.user, LilithPayout.KIND_VERIFIED) < PLATFORM_TASK_DAILY_CAP and _E.left_today(task.user) >= PLATFORM_TASK_SPINAZ:
            spinaz = PLATFORM_TASK_SPINAZ
        else:
            note = VOICE["capped"]
    elif task.source == "auto":
        # Automation may not mint. The blueprint's own boundary.
        spinaz = 0

    _pay(task.user, LilithPayout.KIND_VERIFIED if (spinaz and task.source == "platform") else LilithPayout.KIND_SELF if spinaz else "task_xp",
         spinaz=spinaz, energy=energy, xp=xp, ref=f"task:{task.pk}")

    out = {"already": False, "spinaz": spinaz, "energy": energy, "xp": xp,
           "note": note, "said": VOICE["done_one"]}
    out.update(_combo_and_sweep(task.user))
    if task.routine_id:
        out["routine"] = keep_routine(task.routine)
    out.update(_next_copy(task))
    return out


def _next_copy(task):
    """What ticking a repeating task left behind: the next one, or why there is none."""
    if not task.repeat:
        return {}
    try:
        nxt = _W.spawn_next(task)
    except Exception:               # the tick has already happened; a copy must never undo it
        nxt = None
    if nxt:
        return {"next": {"id": nxt.pk, "title": nxt.title, "start": nxt.start.isoformat()}}
    return {"repeat_ended": _W.end_sentence(task)} if _W.ended(task) else {}


def _combo_and_sweep(user):
    """Three in a day, and a cleared Today. XP only — both are counts of work
    already rewarded once, and coin again would pay twice for one afternoon."""
    since = timezone.now() - timedelta(hours=24)
    done = LilithTask.objects.filter(user=user, done_at__gte=since).count()
    out = {}
    if done == 3:
        _award_xp(user, COMBO_CHAIN_XP)
        out["combo"] = {"xp": COMBO_CHAIN_XP, "said": VOICE["combo"]}
    left = LilithTask.objects.filter(user=user, bucket="today", done_at__isnull=True).count()
    if not left and done:
        _award_xp(user, CLEAN_SWEEP_XP)
        out["sweep"] = {"xp": CLEAN_SWEEP_XP, "said": VOICE["sweep"]}
    return out


def period_start(d, cadence):
    """The first day of the period `d` falls in: the day, the ISO week's Monday, the month's 1st."""
    if cadence == "weekly":
        return d - timedelta(days=d.weekday())
    if cadence == "monthly":
        return d.replace(day=1)
    return d


def previous_period_start(start, cadence):
    if cadence == "weekly":
        return start - timedelta(days=7)
    if cadence == "monthly":
        return (start - timedelta(days=1)).replace(day=1)
    return start - timedelta(days=1)


# What a kept self-reported health routine pays, once per period: effort, in XP only.
HEALTH_KEEP_XP = 10


def kept_this_period(routine, today=None):
    today = today or timezone.localdate()
    c = routine.cadence if routine.cadence in CADENCES else "daily"
    return bool(routine.last_done and period_start(routine.last_done, c) == period_start(today, c))


def _count(n, cadence):
    return f"{n} {PERIOD_NOUN[cadence]}{'' if n == 1 else 's'}"


def _stable_ref(routine, streak):
    """A reference for a milestone that survives deleting and re-making the routine. The rung is
    once-for-life per STARTER (or per title for one the member wrote), not once per row — else the
    way to re-earn 20 🍥 at day seven is to delete the routine and start over."""
    import hashlib
    who = routine.template or "t" + hashlib.sha1((routine.title or "").strip().lower().encode()).hexdigest()[:10]
    return f"ms:{who}:{routine.cadence}:{streak}"[:64]


def keep_routine(routine, on=None):
    """Advance a streak, and pay a milestone the first time it is reached.

    Consistency is the one thing in this app that cannot be faked by typing —
    you cannot backdate a habit — which is why it is the biggest earner here
    and why it needs no cap beyond once-each. A streak counts PERIODS in a row:
    days, ISO weeks (Monday to Sunday) or calendar months, per `routine.cadence`.
    Keeping a weekly routine twice in one week is one keep, not two.
    """
    cadence = routine.cadence if routine.cadence in CADENCES else "daily"
    today = on or timezone.localdate()
    if kept_this_period(routine, today):
        return {"streak": routine.streak, "already": True}

    now_p = period_start(today, cadence)
    last_p = period_start(routine.last_done, cadence) if routine.last_done else None
    routine.streak = routine.streak + 1 if last_p == previous_period_start(now_p, cadence) else 1
    routine.longest = max(routine.longest, routine.streak)
    routine.last_done = today

    # HealthZ routines (starters keyed `health_*`) pay XP and NOTHING else. A medication or treatment tick is
    # self-reported — no row on this platform can confirm a dose — so there is no 🍥 or ⚡ milestone to earn by
    # claiming one, and no streak message that could read as pressure. Sleep (verified) is a different thing
    # and is handled by the sweep like every other verified routine.
    if (routine.template or "").startswith("health_") and not routine.action:
        _pay(routine.user, "health_keep", xp=HEALTH_KEEP_XP, ref=_stable_ref(routine, routine.streak))
        routine.save(update_fields=["streak", "longest", "last_done"])
        return {"streak": routine.streak, "longest": routine.longest, "cadence": cadence,
                "milestone": None, "xp": HEALTH_KEEP_XP, "said": VOICE["health_kept"]}

    paid = None
    rungs = CADENCE_MILESTONES[cadence]
    reward = rungs.get(routine.streak)
    ref = _stable_ref(routine, routine.streak)
    if reward and routine.streak not in (routine.paid_milestones or []) \
            and not LilithPayout.objects.filter(user=routine.user, kind=LilithPayout.KIND_MILESTONE, ref=ref).exists():
        energy = CADENCE_MILESTONE_ENERGY[cadence].get(routine.streak, 0)
        _pay(routine.user, LilithPayout.KIND_MILESTONE, spinaz=reward, energy=energy, ref=ref)
        routine.paid_milestones = list(routine.paid_milestones or []) + [routine.streak]
        paid = {"days": routine.streak, "periods": routine.streak, "cadence": cadence,
                "spinaz": reward, "energy": energy,
                "said": VOICE["milestone"].format(days=_count(routine.streak, cadence))}

    routine.save(update_fields=["streak", "longest", "last_done", "paid_milestones"])
    return {"streak": routine.streak, "longest": routine.longest, "cadence": cadence,
            "milestone": paid, "said": VOICE["streak_kept"].format(days=_count(routine.streak, cadence))}


# --------------------------------------------------------------- the trash

TRASH_DAYS = 30


def open_tasks(user):
    """Tasks that are still to do: not done, and not in the Trash. Every ceiling, sweep and count
    reads this one definition, so a trashed task cannot fill a tier's quota or tick itself."""
    return LilithTask.objects.filter(user=user, done_at__isnull=True).exclude(bucket="trash")


def live_routines(user):
    return LilithRoutine.objects.filter(user=user, trashed_at__isnull=True)


def purge_trash(user):
    """Empty what has sat in the Trash for TRASH_DAYS. Run on a board read (no cron; idempotent)."""
    cutoff = timezone.now() - timedelta(days=TRASH_DAYS)
    LilithTask.objects.filter(user=user, bucket="trash", trashed_at__lt=cutoff).delete()
    LilithRoutine.objects.filter(user=user, trashed_at__lt=cutoff).delete()


# ------------------------------------------- call-to-action: Lilith keeps them

def _progress_label(n, goal, cadence=None):
    return {"done": n, "goal": goal, "met": n >= goal,
            "period": PERIOD_NOW.get(cadence, "since you set it")}


def sweep_routine(routine):
    """Keep a verified routine for the member, from the platform's own records.

    Only rows created AFTER the routine existed count (you cannot backdate a habit), and the
    streak is caught up period by period — so the board not being opened for a week does not
    break a run the member actually kept. Returns (kept: list of keep_routine results, progress).
    """
    from . import lilith_actions as A
    cadence = routine.cadence if routine.cadence in CADENCES else "daily"
    goal = max(1, routine.goal or 1)
    since = routine.created_at
    dates = [A.localdate(ts) for ts in A.events(routine.user, routine.action, since)]
    per = {}
    for d in dates:
        p = period_start(d, cadence)
        n, latest = per.get(p, (0, d))
        per[p] = (n + 1, max(latest, d))
    last_p = period_start(routine.last_done, cadence) if routine.last_done else None
    kept = []
    for p in sorted(per):
        n, latest = per[p]
        if n >= goal and (last_p is None or p > last_p):
            res = keep_routine(routine, on=latest)
            if not res.get("already"):
                kept.append(res)
    now_p = period_start(timezone.localdate(), cadence)
    return kept, _progress_label(per.get(now_p, (0, None))[0], goal, cadence)


def sweep_task(task):
    """Tick a verified task when the records show the member did it `goal` times since it was made."""
    from . import lilith_actions as A
    goal = max(1, task.goal or 1)
    n = len(A.events(task.user, task.action, task.created_at))
    if n >= goal and not task.done_at:
        return complete(task), _progress_label(n, goal)
    return None, _progress_label(n, goal)


def sweep(user):
    """Run every verified task and routine. Returns (swept, progress): what Lilith just closed,
    and where each stands. Idempotent, and it never raises — the board must open."""
    swept, progress = [], {}
    try:
        for t in open_tasks(user).exclude(action=""):
            res, prog = sweep_task(t)
            progress[("task", t.pk)] = prog
            if res:
                swept.append({"kind": "task", "id": t.pk, "title": t.title, **res})
        for r in live_routines(user).exclude(action=""):
            kept, prog = sweep_routine(r)
            progress[("routine", r.pk)] = prog
            for k in kept:
                swept.append({"kind": "routine", "id": r.pk, "title": r.title, **k})
    except Exception:                                          # pragma: no cover
        import logging
        logging.getLogger(__name__).exception("lilith sweep failed")
    return swept, progress


# -------------------------------------------------- helping somebody new

# How long an account counts as "new" if it never graduates. Without a ceiling
# a sponsorship sits open forever and pays out on a collab two years later,
# which is not the behaviour anybody is being rewarded for.
NEW_FOR_DAYS = 60


def is_beginner(user):
    """Still new, in the sense Corey defined: has not yet completed a real
    collab or battle WITH ANOTHER MEMBER.

    Not account age, and not post count. Graduation is a two-sided act —
    somebody else had to agree — which is exactly why it is the line: it is
    the first thing a member does that another person had to say yes to.
    """
    from .models import BattleEntry, CollabDeal

    # RELEASED, not merely created. A draft nobody funded is an intention; a
    # released deal is escrow that actually paid out, which is the point at
    # which two people finished something together.
    #
    # `participants` is a JSON list of {"username": ...}, so membership is
    # checked against the column rather than a join — there is no FK to
    # follow, and inventing one here would be a second model of who is in a
    # deal.
    if CollabDeal.objects.filter(initiator=user, status=CollabDeal.STATUS_RELEASED).exists():
        return False
    if _in_released_deal(user):
        return False
    if BattleEntry.objects.filter(user=user).exists():
        return False
    return True


def _in_released_deal(user):
    """Is this member named in a released deal they did not initiate?

    `participants__contains` is Postgres-only and the suite runs on SQLite —
    the gap CLAUDE.md says to respect. `offerz_engine` answers that by
    skipping the query where it cannot run, which is right there (a missing
    offer) and wrong here: skipping would make every non-initiator a beginner
    forever, on the backend every test uses, so the guard against paying
    somebody twice would be untested and would look like it worked.

    So the fallback scans in Python instead, bounded to deals touched since
    the member joined — a deal released before they existed cannot name them.
    """
    from django.db import connection
    from .models import CollabDeal

    qs = CollabDeal.objects.filter(status=CollabDeal.STATUS_RELEASED)
    if connection.vendor == "postgresql":
        return qs.filter(participants__contains=[{"username": user.username}]).exists()
    rows = qs.filter(updated_at__gte=user.date_joined).values_list("participants", flat=True)
    return any(isinstance(e, dict) and e.get("username") == user.username
               for parts in rows[:2000] for e in (parts or []))


def sponsor(helper, newcomer):
    """Record that `helper` is helping `newcomer`. Pays nothing yet."""
    if helper == newcomer or not is_beginner(newcomer):
        return None
    row, _ = LilithSponsorship.objects.get_or_create(helper=helper, newcomer=newcomer)
    return row


def graduate(newcomer, partner=None, partners=()):
    """The newcomer completed a real collab or battle. Pay whoever helped.

    Every guard lives here rather than at the call site, because a payout rule
    spread across three callers is three rules within a year.

    `partners` is the OTHER people on the thing that graduated them — a battle
    or a five-way collab has more than one, and a rule that only checked the
    first would pay a two-person circle the moment they invited a third.
    """
    others = {p for p in (list(partners) + [partner]) if p is not None}
    from .dupez import has_strong, signals_between

    paid = []
    open_rows = LilithSponsorship.objects.filter(newcomer=newcomer, paid=False,
                                                 graduated_at__isnull=True)
    for row in open_rows.select_related("helper"):
        row.graduated_at = timezone.now()

        # 1. A pair cannot be its own loop. If the thing that graduated them
        #    was done WITH the helper, the helper is not a sponsor, they are
        #    the other half of a two-person circle.
        if row.helper in others:
            row.refused = "graduated with the helper"
        # 2. DupeZ decides what one person is, and it already does. A strong
        #    signal between the two accounts means this is somebody paying
        #    themselves.
        elif has_strong(signals_between(row.helper, newcomer)):
            row.refused = "accounts strongly linked"
        # 3. Stale. A sponsorship from eighteen months ago is not what caused
        #    this.
        elif row.created_at < timezone.now() - timedelta(days=NEW_FOR_DAYS):
            row.refused = "sponsorship older than the new-member window"
        else:
            _pay(row.helper, LilithPayout.KIND_SPONSOR,
                 spinaz=SPONSOR_GRADUATION_SPINAZ, energy=SPONSOR_GRADUATION_ENERGY,
                 ref=f"grad:{newcomer.pk}")
            row.paid = True
            paid.append({
                "helper": row.helper.username,
                "spinaz": SPONSOR_GRADUATION_SPINAZ,
                "energy": SPONSOR_GRADUATION_ENERGY,
                "said": VOICE["sponsor_paid"].format(who=newcomer.username),
            })
        row.save(update_fields=["graduated_at", "paid", "refused"])
    return paid


def collabed_with_beginner(user, other, *, beginner=None):
    """`user` completed a collab or battle with somebody still new. Pay ⚡.

    Separate from sponsorship and much smaller: this is the act itself rather
    than the outcome of helping somebody over months, and it happens far more
    often, so it is capped per day.

    **`beginner` must be read BEFORE the thing completes.** `is_beginner`
    answers off released deals and battle entries, so by the time a caller has
    one to report, the newcomer is no longer new by its own definition and
    every one of these payouts would be zero. The ordering trap is the whole
    reason this parameter exists; `settle_together` is the caller that gets it
    right.
    """
    from .dupez import has_strong, signals_between
    if user == other:
        return None
    if not (is_beginner(other) if beginner is None else beginner):
        return None
    if has_strong(signals_between(user, other)):
        return None
    if _paid_today(user, "collab_beginner") >= COLLAB_WITH_BEGINNER_DAILY_CAP:
        return {"capped": True, "energy": 0, "said": VOICE["capped"]}
    _pay(user, "collab_beginner", energy=COLLAB_WITH_BEGINNER_ENERGY,
         ref=f"beginner:{other.pk}")
    return {"capped": False, "energy": COLLAB_WITH_BEGINNER_ENERGY}


def helped_graduated(user, other, *, beginner=None):
    """The same act with somebody already established. Deliberately small.

    The platform's scarce good is a member's FIRST real collaboration, not
    their fiftieth — so this exists to not be zero, rather than to compete.
    """
    if user == other:
        return None
    if (is_beginner(other) if beginner is None else beginner):
        return None
    if _paid_today(user, LilithPayout.KIND_HELP) >= HELP_GRADUATED_DAILY_CAP:
        return {"capped": True, "spinaz": 0}
    _pay(user, LilithPayout.KIND_HELP, spinaz=HELP_GRADUATED_SPINAZ, ref=f"help:{other.pk}")
    return {"capped": False, "spinaz": HELP_GRADUATED_SPINAZ}


# ---------------------------------------------- the one call sites make

def beginners_among(users):
    """Who, of these people, is still new — read BEFORE the thing completes.

    Two people finishing a collab together both stop being beginners the
    instant the deal flips to RELEASED, so a caller that asked afterwards
    would find nobody new and pay nothing, forever, with no error to notice.
    That is the entire reason this is a separate call.
    """
    return {u.pk for u in users if u is not None and is_beginner(u)}


def settle_together(users, was_beginner):
    """Everyone who just finished a collab or battle together. Pay the helping.

    `was_beginner` is the set of pks from `beginners_among`, taken before the
    thing completed. One function so the three payouts cannot get out of step
    across call sites — CLAUDE.md's "a payout rule spread across three callers
    is three rules within a year", applied before it happens rather than after.

    It swallows, like `signbonus.try_award`: releasing escrow and entering a
    battle must succeed whether or not a bonus does.
    """
    people = [u for u in users if u is not None]
    out = {"beginner": [], "help": [], "graduated": []}
    try:
        for a in people:
            for b in people:
                if a.pk == b.pk:
                    continue
                if b.pk in was_beginner:
                    got = collabed_with_beginner(a, b, beginner=True)
                    if got and not got.get("capped"):
                        out["beginner"].append({"who": b.username, **got})
                else:
                    got = helped_graduated(a, b, beginner=False)
                    if got and not got.get("capped"):
                        out["help"].append({"who": b.username, **got})
        # And the sponsorships. A newcomer graduates once — the payout goes to
        # whoever signed up to help them, never to the people in the room.
        for b in people:
            if b.pk in was_beginner:
                paid = graduate(b, partners=people)
                if paid:
                    out["graduated"].append({"who": b.username, "paid": paid})
    except Exception:
        pass
    return out

# ------------------------------------------------------- what it all pays

def rewards_table():
    """Every number this file can pay, published BEFORE anything is pressed.

    The cost/gain rule with nothing on the cost side: Lilith spends none of a
    member's resources, so this is all gain — and the gain half is the half
    that gets forgotten. A reward found out by accident is a coincidence, and
    a coincidence changes nobody's behaviour.

    It is also the honest version of the caps. A member who ticks a fourth
    self-made task and gets no coin has met a rule; if they were not told the
    rule first, they have met a bug.
    """
    return [
        {"key": "self_task", "what": "Tick a task you wrote yourself",
         "spinaz": SELF_TASK_SPINAZ, "energy": SELF_TASK_ENERGY,
         "xp": XP_FOR["standard"], "cap": f"{SELF_TASK_DAILY_CAP} a day",
         "why": "Nobody verified it happened, so the coin is a token and the XP is the reward."},
        {"key": "platform_task", "what": "Tick a task that points at a real action",
         "spinaz": 0, "energy": 0, "xp": XP_FOR["standard"], "cap": "",
         "why": "The action itself already pays. Lilith routes you to it, it does not pay twice."},
        {"key": "auto_task", "what": "An automation ticks one for you",
         "spinaz": 0, "energy": 0, "xp": 0, "cap": "",
         "why": "Automation may never mint. A rule that earns while you sleep is pay-to-win."},
        {"key": "combo", "what": "Three done in a day",
         "spinaz": 0, "energy": 0, "xp": COMBO_CHAIN_XP, "cap": "once a day"},
        {"key": "sweep", "what": "Clear everything in Today",
         "spinaz": 0, "energy": 0, "xp": CLEAN_SWEEP_XP, "cap": "once a day"},
    ] + [
        {"key": f"routine_{c}_{d}",
         "what": f"Keep a {c} routine {d} {PERIOD_NOUN[c]}s running",
         "spinaz": CADENCE_MILESTONES[c][d], "energy": CADENCE_MILESTONE_ENERGY[c][d],
         "xp": 0, "cap": "once, for life",
         "why": "Consistency is the one thing here nobody can fake by typing."}
        for c in CADENCES for d in sorted(CADENCE_MILESTONES[c])
    ] + [
        {"key": "collab_beginner",
         "what": "Finish a collab or battle with a member who is still new",
         "spinaz": 0, "energy": COLLAB_WITH_BEGINNER_ENERGY, "xp": 0,
         "cap": f"{COLLAB_WITH_BEGINNER_DAILY_CAP} a day",
         "why": "⚡ is spent here and cannot be cashed out, so it can be generous."},
        {"key": "sponsor_graduation",
         "what": "Somebody you helped completes their first collab or battle",
         "spinaz": SPONSOR_GRADUATION_SPINAZ, "energy": SPONSOR_GRADUATION_ENERGY,
         "xp": 0, "cap": "once per member you help",
         "why": "It pays on THEIR outcome, with somebody other than you, so it cannot be farmed alone."},
        {"key": "help_graduated", "what": "Help a member who is already established",
         "spinaz": HELP_GRADUATED_SPINAZ, "energy": 0, "xp": 0,
         "cap": f"{HELP_GRADUATED_DAILY_CAP} a day",
         "why": "Worth something, deliberately less: the scarce good is a member's FIRST collab."},
    ]


# --------------------------------------------------------------- the board

def _action_bits(obj, progress):
    return {"action": obj.action or "", "goal": obj.goal or 1,
            "verified": bool(obj.action),
            "progress": (progress or {}).get(("task" if isinstance(obj, LilithTask) else "routine", obj.pk))}


def _due_day(t):
    from .lilith_checklist import due_day
    return due_day(t)


def _overdue(t):
    from .lilith_checklist import overdue
    return overdue(t)


def _check_summary(t):
    from .lilith_checklist import summary
    return summary(t)


def _task_dict(t, progress=None):
    return {**_action_bits(t, progress),
        "id": t.pk, "title": t.title, "note": t.note, "kind": t.kind,
        "bucket": t.bucket, "source": t.source,
        "app_key": t.app_key, "target": t.target,
        "cost_cents": t.cost_cents, "budget_category": t.budget_category,
        "due": t.due.isoformat() if t.due else None,
        "due_day": _due_day(t), "overdue": _overdue(t),
        "start": t.start.isoformat() if t.start else None, "waiting": _W.waiting(t),
        "repeat": t.repeat, "from_repeat": t.from_repeat, "evening": _E.shown(t),
        "repeat_after": t.repeat_after, "repeat_until": t.repeat_until.isoformat() if t.repeat_until else None,
        "repeat_times": t.repeat_times,
        "repeat_last": _W.ended(t) if not t.done_at else False,
        "project": t.project_id, "project_name": t.project.name if t.project_id else "",
        "heading": t.heading_id, "heading_name": t.heading.name if t.heading_id else "",
        "position": t.position,
        **(lambda a: {"area": a[0], "area_name": a[1], "area_direct": a[2]})(_P.effective_area(t)),
        "remind": t.remind, "remind_hour": t.remind_hour if t.remind_hour is not None else _R.DEFAULT_HOUR,
        "remind_day": (_R.target_day(t).isoformat() if t.remind and _R.target_day(t) else None),
        "snoozed_until": t.snoozed_until.isoformat() if t.snoozed_until else None, "can_snooze": _R.can_snooze(t),
        **_check_summary(t),
        "routine_id": t.routine_id,
        "done_at": t.done_at.isoformat() if t.done_at else None,
        # What ticking THIS one pays, on the row, before it is ticked. A board
        # that stated one average price for six different sources would be
        # stating a price nobody can check.
        "reopened": t.reopened, "can_reopen": bool(t.done_at and t.bucket != "trash" and not _L.why_not(t)),
        "pays": {"spinaz": 0, "energy": 0, "xp": 0} if t.reopened else {"spinaz": SELF_TASK_SPINAZ if t.source == "self" and not t.from_repeat else PLATFORM_TASK_SPINAZ if t.source == "platform" and t.action else 0,
                 "energy": 0,
                 "xp": XP_FOR.get(t.kind, 10)},
        # The cross-pollination half: a task that names an action carries the
        # jump to the control that performs it, not the tab it lives on.
        "open_in": {"tab": t.app_key, "target": t.target} if t.app_key else None,
    }


def _routine_dict(r, progress=None):
    cadence = r.cadence if r.cadence in CADENCES else "daily"
    rungs = CADENCE_MILESTONES[cadence]
    nxt = min((d for d in sorted(rungs) if d > r.streak), default=None)
    kept = kept_this_period(r)
    return {
        **_action_bits(r, progress),
        "id": r.pk, "title": r.title, "note": r.note, "streak": r.streak, "longest": r.longest,
        "cadence": cadence, "unit": PERIOD_NOUN[cadence], "period_now": PERIOD_NOW[cadence],
        "last_done": r.last_done.isoformat() if r.last_done else None,
        "app_key": r.app_key, "target": r.target,
        "open_in": {"tab": r.app_key, "target": r.target} if r.app_key else None,
        # `done_today` is the older name; it now means "kept in this routine's current period".
        "done_today": kept, "done_period": kept,
        "next_milestone": ({"days": nxt, "periods": nxt, "unit": PERIOD_NOUN[cadence],
                            "spinaz": rungs[nxt],
                            "energy": CADENCE_MILESTONE_ENERGY[cadence][nxt],
                            "away": nxt - r.streak} if nxt else None),
    }


def _suggested(user, routines):
    """Routines Lilith thinks this member should have, with the reason. Never raises."""
    try:
        from .lilith_suggest import suggest
        tasks = LilithTask.objects.filter(user=user, done_at__isnull=True).exclude(template="").exclude(bucket="trash")
        return suggest(user, on_board_routines={r.template for r in routines if r.template},
                       on_board_tasks=set(tasks.values_list("template", flat=True)))
    except Exception:                                        # pragma: no cover
        return []


def _health_self(spec):
    """A HealthZ starter nothing on the platform can verify (medication, treatment): XP only."""
    return str(spec.get("key", "")).startswith("health_") and not spec.get("action")


def starters_for(user, tasks, routines):
    """The ready-made tasks and routines, each marked if it is already on this board. Built from
    the rows `board` already fetched, so the catalogue costs no extra query."""
    from . import lilith_starters as ST
    have_t = {t.template for t in tasks if t.template and not t.done_at}
    have_r = {r.template for r in routines if r.template}
    return {
        "tasks": [{**{k: t[k] for k in ("key", "title", "note", "kind", "bucket", "app_key", "target")},
                   "verified": bool(t.get("action")), "goal": t.get("goal", 1),
                   "on_board": t["key"] in have_t,
                   "pays": {"spinaz": 0, "energy": 0, "xp": XP_FOR.get(t["kind"], 10)}}
                  for t in ST.TASKS],
        "routines": [{**{k: r[k] for k in ("key", "title", "note", "cadence", "app_key", "target")},
                      "verified": bool(r.get("action")), "goal": r.get("goal", 1),
                      "on_board": r["key"] in have_r,
                      # A self-reported health routine pays XP per kept period and no coin, so the screen must
                      # not list milestones it will never pay (the cost/gain rule: say it before, and say it true).
                      "milestones": [] if _health_self(r) else [
                          {"periods": d, "unit": PERIOD_NOUN[r["cadence"]],
                           "spinaz": CADENCE_MILESTONES[r["cadence"]][d],
                           "energy": CADENCE_MILESTONE_ENERGY[r["cadence"]][d]}
                          for d in sorted(CADENCE_MILESTONES[r["cadence"]])],
                      "pays_xp": HEALTH_KEEP_XP if _health_self(r) else 0}
                     for r in ST.ROUTINES],
    }


def _greeting():
    """Warm, brief, and never a scold. Hour is the server's, which is wrong for
    somebody in another timezone — so the copy never claims a clock, only a
    mood, and being wrong about that costs nothing."""
    return VOICE["greet_morning"] if timezone.localtime().hour < 17 else VOICE["greet_evening"]


def board(user):
    from .models import membership_for
    from . import lilith_actions as A
    tier = membership_for(user).tier
    limits = tier_limits(tier)
    # Lilith closes what the member has already DONE before drawing the board, so the board is
    # never behind the records. (A write on a read, deliberately: there is no cron to do it, and
    # every call is idempotent.)
    purge_trash(user)
    _W.release_due(user)
    _L.heal(user)
    swept, progress = sweep(user)
    # StatZ: Lilith adds today's automatic tasks before the board is drawn (lilith_auto).
    from . import lilith_auto
    try:
        auto_added = lilith_auto.run(user)
    except Exception:           # an automation must never take the board down
        auto_added = []

    # Open and finished are read apart, and open is never cut: see lilith_logbook for what one list did in production.
    open_list = list(_L.full(_L.open_rows(user)).order_by(*_L.OPEN_ORDER))
    trashed = list(_L.full(LilithTask.objects.filter(user=user, bucket="trash")).order_by(F("trashed_at").desc(nulls_last=True), "-id")[:200])
    finished, logbook = _L.page(user)
    buckets = {key: [] for key, _ in BUCKETS}
    for t in open_list + trashed:
        buckets.setdefault(t.bucket, []).append(_task_dict(t, progress))
    buckets["logbook"] = [_task_dict(t) for t in finished]

    routines = list(live_routines(user))
    trashed_routines = list(LilithRoutine.objects.filter(user=user, trashed_at__isnull=False))
    since = timezone.now() - timedelta(hours=24)
    return {
        "said": _greeting() if open_list else VOICE["empty"],
        "tier": tier,
        "limits": limits,
        "buckets": buckets,
        "logbook": logbook,
        "kinds": [{"key": k, "label": v, "xp": XP_FOR.get(k, 10)} for k, v in KINDS],
        "bucket_labels": [{"key": k, "label": v} for k, v in BUCKETS],
        "routines": [_routine_dict(r, progress) for r in routines],
        "trash_routines": [{**_routine_dict(r), "trashed_at": r.trashed_at.isoformat()} for r in trashed_routines],
        "trash_days": TRASH_DAYS,
        "swept": swept,
        "actions": A.catalogue(),
        "suggested": _suggested(user, routines),
        "auto": lilith_auto.state(user, auto_added),
        "starters": starters_for(user, open_list, routines),
        "rewards": rewards_table(),
        "engage": _engage_state(user),
        # The caps, as counters rather than rules, so a member can see how
        # much of today's allowance is left before they spend the effort.
        "today": {
            "self_paid": _paid_today(user, LilithPayout.KIND_SELF),
            "self_cap": SELF_TASK_DAILY_CAP,
            "done": LilithTask.objects.filter(user=user, done_at__gte=since).count(),
            "combo_at": 3,
        },
        "when": {"note": _W.WHEN_NOTE, "repeat_note": _W.REPEAT_NOTE,
                 "repeats": [{"key": k, "label": v} for k, v in _W.REPEATS],
                 "repeating": _W.repeating_count(user), "repeat_limit": limits["repeating_tasks"],
                 "today": _W.today().isoformat(),
                 "remind_note": _R.REMIND_NOTE,
                 "reminds": [{"key": k, "label": v} for k, v in _R.REMINDS],
                 "snoozes": [{"key": k, "label": v} for k, v in _R.SNOOZES], "snooze_note": _R.SNOOZE_NOTE,
                 "reminding": _R.reminding_count(user), "remind_limit": limits["reminders"]},
        "projects": _P.serve(user, tier),
        "at_task_limit": len(open_list) >= limits["active_tasks"],
        "at_routine_limit": routines_full(len(routines), limits),
    }


# ----------------------------------------------------------------- the API

from rest_framework import status  # noqa: E402
from rest_framework.permissions import IsAuthenticated  # noqa: E402
from rest_framework.response import Response  # noqa: E402
from rest_framework.views import APIView  # noqa: E402

_KIND_KEYS = {k for k, _ in KINDS}
_BUCKET_KEYS = {k for k, _ in BUCKETS}


class LilithBoardView(APIView):
    """GET /api/economy/lilith/ — everything one open of the app needs.

    One request rather than five, because this renders on every open and a
    board assembled from five round trips is a board that flickers.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(board(request.user))


def _clean_action(d, A):
    """(action, goal) from a request: only a key the server verifies, goal 1..50, else ("", 1)."""
    action = str(d.get("action") or "")
    if action not in A.specs():
        return "", 1
    try:
        goal = int(d.get("goal") or 1)
    except (TypeError, ValueError):
        goal = 1
    return action, max(1, min(50, goal))


class LilithTaskListView(APIView):
    """POST /api/economy/lilith/tasks/ — add one."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .models import membership_for
        d = request.data
        title = (d.get("title") or "").strip()
        if not title:
            return Response({"detail": "A task needs a title."}, status=400)

        limits = tier_limits(membership_for(request.user).tier)
        open_now = open_tasks(request.user).count()
        if open_now >= limits["active_tasks"]:
            # A ladder that says HOW MANY, never whether — and it says what
            # the next rung buys rather than only refusing.
            return Response({
                "detail": f"{limits['active_tasks']} open tasks is this tier's ceiling. "
                          "Finish or archive one, or a tier up raises it.",
                "at_limit": True, "active_tasks": limits["active_tasks"],
            }, status=status.HTTP_402_PAYMENT_REQUIRED)

        kind = d.get("kind") if d.get("kind") in _KIND_KEYS else "standard"
        # A new task is never born finished or thrown away, whichever tab was open when it was typed.
        bucket = d.get("bucket") if d.get("bucket") in _BUCKET_KEYS - {"logbook", "trash"} else "inbox"
        # A member may not declare their own task a `platform` one — that is
        # the flag that decides what it pays, and a client that could set it
        # could set its own price.
        source = "platform" if (d.get("app_key") or "").strip() else "self"
        # A call-to-action: the member picks WHAT from the server's list of verifiable actions,
        # and the control it opens comes from that list, not from the request.
        from . import lilith_actions as A
        action, goal = _clean_action(d, A)
        app_key, target = str(d.get("app_key") or "")[:32], str(d.get("target") or "")[:64]
        if action:
            spec = A.specs()[action]
            app_key, target, source = spec["app_key"], spec["target"], "platform"

        from .lilith_checklist import clean_due
        try:
            due = clean_due(d.get("due"))
            start = _W.clean_start(d.get("start"))
            repeat = _W.clean_repeat(d.get("repeat"))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        t = LilithTask(
            user=request.user, title=title[:140],
            note=str(d.get("note") or "")[:2000],
            kind=kind, bucket=bucket, source=source,
            app_key=app_key, target=target, action=action, goal=goal,
            due=due, start=start,
            cost_cents=_cost_cents(d.get("cost")), budget_category=str(d.get("budget_category") or "")[:40],
        )
        if repeat:
            t.repeat = repeat
            why = _W.may_repeat(t, request.user, membership_for(request.user).tier)
            if why:
                full = why != _W.ONLY_OWN
                return Response({"detail": why, "at_limit": full, "repeating_tasks": limits["repeating_tasks"]},
                                status=status.HTTP_402_PAYMENT_REQUIRED if full else 400)
        why = _W.apply_refine(t, d)
        if why:
            return Response({"detail": why}, status=400)
        if "project" in d:
            try:
                t.project = _P.project_for(request.user, d["project"])
                if "heading" in d:
                    t.heading = _P.heading_for(request.user, t.project, d["heading"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
        bad_area = _P.apply_area(t, d, request.user)
        if bad_area:
            return Response({"detail": bad_area}, status=400)
        if start and d.get("bucket") not in _BUCKET_KEYS:
            t.bucket = _W.placement(t) or t.bucket
        bad = _R.apply(t, d, request.user, membership_for(request.user).tier)
        if bad:
            return Response({"detail": bad[0], "at_limit": bad[1], "reminders": limits["reminders"]},
                            status=status.HTTP_402_PAYMENT_REQUIRED if bad[1] else 400)
        t.save()
        return Response(_task_dict(t), status=status.HTTP_201_CREATED)


class LilithTaskDetailView(APIView):
    """PATCH / DELETE /api/economy/lilith/tasks/<id>/"""
    permission_classes = [IsAuthenticated]

    def _own(self, request, task_id):
        return LilithTask.objects.filter(pk=task_id, user=request.user).first()

    def patch(self, request, task_id):
        t = self._own(request, task_id)
        if not t:
            return Response({"detail": "No such task."}, status=404)
        d = request.data
        if "move" in d:
            from . import lilith_order
            return lilith_order.move(request.user, t, d["move"])
        # Only ticking files a task in the Logbook, and only Reopen takes one out of it.
        if d.get("bucket") in _BUCKET_KEYS and d["bucket"] != "trash" and (t.done_at or d["bucket"] == "logbook"):
            return Response({"detail": "A finished task stays in the Logbook. Reopen it to do it again." if t.done_at
                             else "Tick a task to send it to the Logbook."}, status=400)
        fields = []
        if "title" in d and str(d["title"]).strip():
            t.title = str(d["title"]).strip()[:140]
            fields.append("title")
        if "note" in d:
            t.note = str(d["note"] or "")[:2000]
            fields.append("note")
        if d.get("bucket") in _BUCKET_KEYS:
            t.bucket = d["bucket"]
            t.trashed_at = timezone.now() if d["bucket"] == "trash" else None
            fields.append("trashed_at")
            fields.append("bucket")
        extra = {}
        if "start" in d:
            try:
                t.start = _W.clean_start(d["start"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            fields.append("start")
            if d.get("bucket") not in _BUCKET_KEYS:
                to = _W.placement(t)
                if to and to != t.bucket:
                    t.bucket = to
                    fields.append("bucket")
        elif d.get("bucket") in _BUCKET_KEYS and _W.clear_start_if_bounces(t, d["bucket"]):
            fields.append("start")
            extra["start_cleared"] = "Its When date had already come, so Lilith cleared it."
        if "repeat" in d:
            from .models import membership_for
            try:
                new = _W.clean_repeat(d["repeat"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            if new and not t.repeat:
                t.repeat = new
                why = _W.may_repeat(t, request.user, membership_for(request.user).tier)
                if why:
                    full = why != _W.ONLY_OWN
                    return Response({"detail": why, "at_limit": full},
                                    status=status.HTTP_402_PAYMENT_REQUIRED if full else 400)
            else:
                t.repeat = new
            fields.append("repeat")
        if "repeat" in d or "repeat_after" in d or "repeat_until" in d or "repeat_times" in d:
            why = _W.apply_refine(t, d)
            if why:
                return Response({"detail": why}, status=400)
            fields += ["repeat_after", "repeat_until", "repeat_times"]
        if d.get("kind") in _KIND_KEYS:
            t.kind = d["kind"]
            fields.append("kind")
        if "due" in d:
            from .lilith_checklist import clean_due
            try:
                t.due = clean_due(d["due"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            fields.append("due")
        if "project" in d:
            try:
                t.project = _P.project_for(request.user, d["project"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            fields += ["project", "heading"]
            _P.settle_heading(t)
        if "heading" in d:
            try:
                t.heading = _P.heading_for(request.user, t.project, d["heading"])
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            if "heading" not in fields:
                fields.append("heading")
        if "project" in d or "area" in d:
            bad_area = _P.apply_area(t, d, request.user)
            if bad_area:
                return Response({"detail": bad_area}, status=400)
            fields.append("area")
        if "remind" in d or "remind_hour" in d:
            from .models import membership_for
            bad = _R.apply(t, d, request.user, membership_for(request.user).tier)
            if bad:
                return Response({"detail": bad[0], "at_limit": bad[1]},
                                status=status.HTTP_402_PAYMENT_REQUIRED if bad[1] else 400)
            fields += ["remind", "remind_hour", "reminded_for", "snoozed_until"]
        if "cost" in d:
            t.cost_cents = _cost_cents(d["cost"])
            fields.append("cost_cents")
        if "budget_category" in d:
            t.budget_category = str(d["budget_category"] or "")[:40]
            fields.append("budget_category")
        if _E.settle(t):
            fields.append("evening")
        bad_evening = _E.apply(t, d)
        if bad_evening:
            return Response({"detail": bad_evening}, status=400)
        if "evening" in d:
            fields.append("evening")
        if fields:
            t.save(update_fields=sorted(set(fields)))
        return Response({**_task_dict(t), **extra})

    def delete(self, request, task_id):
        t = self._own(request, task_id)
        if not t:
            return Response({"detail": "No such task."}, status=404)
        t.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LilithTaskCompleteView(APIView):
    """POST /api/economy/lilith/tasks/<id>/complete/ — tick it, and say what
    it paid.

    The response reports what the SERVER actually paid, never what the row
    said it would: the daily cap is the server's and a client that printed its
    own optimistic figure would be the second place the cap lives.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        t = LilithTask.objects.filter(pk=task_id, user=request.user).first()
        if not t:
            return Response({"detail": "No such task."}, status=404)
        if t.bucket == "trash":
            return Response({"detail": "It's in the Trash. Move it back first."}, status=400)
        if t.action and not t.done_at:
            # Verified: Lilith ticks it herself from the records. A member's own tick would turn a
            # checked claim into a typed one.
            res, prog = sweep_task(t)
            if not res:
                return Response({"verified": True, "done": False, "progress": prog,
                                 "detail": f"Lilith ticks this one herself once you've done it — "
                                           f"{prog['done']} of {prog['goal']} so far."}, status=409)
            res["task"] = _task_dict(t, {("task", t.pk): prog})
            return Response(res)
        out = complete(t)
        out["task"] = _task_dict(t)
        out["today"] = {"self_paid": _paid_today(request.user, LilithPayout.KIND_SELF),
                        "self_cap": SELF_TASK_DAILY_CAP}
        return Response(out)


class LilithRoutineListView(APIView):
    """GET / POST /api/economy/lilith/routines/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = live_routines(request.user)
        return Response({"routines": [_routine_dict(r) for r in rows],
                         "milestones": [{"days": d, "spinaz": ROUTINE_MILESTONES[d],
                                         "energy": ROUTINE_MILESTONE_ENERGY[d]}
                                        for d in sorted(ROUTINE_MILESTONES)],
                         "cadences": {c: [{"periods": d, "unit": PERIOD_NOUN[c],
                                           "spinaz": CADENCE_MILESTONES[c][d],
                                           "energy": CADENCE_MILESTONE_ENERGY[c][d]}
                                          for d in sorted(CADENCE_MILESTONES[c])] for c in CADENCES}})

    def post(self, request):
        from .models import membership_for
        d = request.data
        title = (d.get("title") or "").strip()
        if not title:
            return Response({"detail": "A routine needs a title."}, status=400)
        limits = tier_limits(membership_for(request.user).tier)
        if routines_full(live_routines(request.user).count(), limits):
            return Response({
                "detail": f"{limits['routines']} routines is this tier's ceiling. "
                          "A tier up raises it.",
                "at_limit": True, "routines": limits["routines"],
            }, status=status.HTTP_402_PAYMENT_REQUIRED)
        cadence = d.get("cadence") if d.get("cadence") in CADENCES else "daily"
        from . import lilith_actions as A
        action, goal = _clean_action(d, A)
        app_key, target = str(d.get("app_key") or "")[:32], str(d.get("target") or "")[:64]
        if action:
            spec = A.specs()[action]
            app_key, target = spec["app_key"], spec["target"]
        r = LilithRoutine.objects.create(
            user=request.user, title=title[:140], cadence=cadence,
            note=str(d.get("note") or "")[:500], action=action, goal=goal,
            app_key=app_key, target=target,
        )
        return Response(_routine_dict(r), status=status.HTTP_201_CREATED)


class LilithRoutineDetailView(APIView):
    """POST (keep) / DELETE /api/economy/lilith/routines/<id>/"""
    permission_classes = [IsAuthenticated]

    def post(self, request, routine_id):
        r = LilithRoutine.objects.filter(pk=routine_id, user=request.user).first()
        if not r:
            return Response({"detail": "No such routine."}, status=404)
        if r.trashed_at:
            return Response({"detail": "It's in the Trash. Move it back first."}, status=400)
        if r.action:
            kept, prog = sweep_routine(r)
            if not kept and not kept_this_period(r):
                return Response({"verified": True, "kept": False, "progress": prog,
                                 "detail": f"Lilith keeps this one herself once you've done it — "
                                           f"{prog['done']} of {prog['goal']} {PERIOD_NOW[r.cadence]} so far."},
                                status=409)
            out = kept[-1] if kept else {"streak": r.streak, "already": True}
            out["routine"] = _routine_dict(r, {("routine", r.pk): prog})
            return Response(out)
        out = keep_routine(r)
        out["routine"] = _routine_dict(r)
        return Response(out)

    def delete(self, request, routine_id):
        r = LilithRoutine.objects.filter(pk=routine_id, user=request.user).first()
        if not r:
            return Response({"detail": "No such routine."}, status=404)
        r.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LilithSponsorView(APIView):
    """POST /api/economy/lilith/sponsor/ — say you are helping somebody new.

    It records an intention and pays nothing. The payout happens when THEY
    graduate, with somebody else, which is the whole reason this cannot be
    farmed: the helper controls none of the three conditions.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django.contrib.auth import get_user_model
        who = (request.data.get("username") or "").strip()
        other = get_user_model().objects.filter(username__iexact=who).first()
        if not other:
            return Response({"detail": "No such member."}, status=404)
        row = sponsor(request.user, other)
        if not row:
            return Response({"detail": "They have already completed a collab or "
                                       "battle, so they are not new any more.",
                             "sponsored": False}, status=400)
        return Response({
            "sponsored": True,
            "newcomer": other.username,
            "pays_on": "their first completed collab or battle with somebody else",
            "spinaz": SPONSOR_GRADUATION_SPINAZ,
            "energy": SPONSOR_GRADUATION_ENERGY,
        }, status=status.HTTP_201_CREATED)


def _coach_for(request, spec, key):
    from . import lilith_actions as A
    app = str(request.data.get("app_key") or "")
    from .lilith_starters import INSTRUMENT_AWARE
    if key in INSTRUMENT_AWARE and app in A.coaches():
        return app
    return spec["app_key"]


class LilithStarterAddView(APIView):
    """POST /api/economy/lilith/starters/ {kind: "task"|"routine", key} — put a starter on my board.

    The same ceilings as adding one by hand, and the content comes ONLY from the server's own list
    (`lilith_starters`): a client that could name its own app_key here would be naming its own
    `platform` source, which is the flag that decides what a task pays. Adding one that is already
    on the board is a no-op that says so, rather than a second copy.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from . import lilith_starters as ST
        from .models import membership_for
        kind = str(request.data.get("kind") or "")
        key = str(request.data.get("key") or "")
        limits = tier_limits(membership_for(request.user).tier)

        if kind == "task":
            spec = ST.task_by_key(key)
            if not spec:
                return Response({"detail": "No such starter."}, status=404)
            if open_tasks(request.user).filter(template=key).exists():
                return Response({"detail": "That one is already on your board.", "already": True}, status=200)
            back = LilithTask.objects.filter(user=request.user, template=key, bucket="trash").first()
            if back:                                  # it is in the Trash: bring it back, don't make a second copy
                back.bucket, back.trashed_at = spec["bucket"], None
                back.save(update_fields=["bucket", "trashed_at"])
                return Response({**_task_dict(back), "restored": True}, status=200)
            if open_tasks(request.user).count() >= limits["active_tasks"]:
                return Response({"detail": f"{limits['active_tasks']} open tasks is this tier's ceiling. "
                                           "Finish or archive one, or a tier up raises it.",
                                 "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
            t = LilithTask.objects.create(
                user=request.user, title=spec["title"], note=spec["note"], kind=spec["kind"],
                bucket=spec["bucket"], source="platform", app_key=_coach_for(request, spec, key),
                target=spec["target"], template=key,
                action=spec.get("action", ""), goal=spec.get("goal", 1))
            return Response(_task_dict(t), status=status.HTTP_201_CREATED)

        if kind == "routine":
            spec = ST.routine_by_key(key)
            if not spec:
                return Response({"detail": "No such starter."}, status=404)
            # The member may keep it on a different rhythm than the starter's own. Only WHICH of the
            # three, from the closed list: the title, action and goal still come from the server.
            cadence = str(request.data.get("cadence") or spec["cadence"])
            if cadence not in CADENCES:
                return Response({"detail": "Choose daily, weekly or monthly."}, status=400)
            if live_routines(request.user).filter(template=key).exists():
                return Response({"detail": "That one is already on your board.", "already": True}, status=200)
            back = LilithRoutine.objects.filter(user=request.user, template=key, trashed_at__isnull=False).first()
            if back:
                back.trashed_at = None
                back.save(update_fields=["trashed_at"])
                return Response({**_routine_dict(back), "restored": True}, status=200)
            if routines_full(live_routines(request.user).count(), limits):
                return Response({"detail": f"{limits['routines']} routines is this tier's ceiling. "
                                           "A tier up raises it.", "at_limit": True},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            r = LilithRoutine.objects.create(
                user=request.user, title=spec["title"], note=spec["note"], cadence=cadence,
                app_key=_coach_for(request, spec, key), target=spec["target"], template=key,
                action=spec.get("action", ""), goal=spec.get("goal", 1))
            return Response(_routine_dict(r), status=status.HTTP_201_CREATED)

        return Response({"detail": "Say whether it is a task or a routine."}, status=400)


def _cost_cents(raw):
    """Dollars typed by a member -> cents; blank, junk or negative is 0 (no cost)."""
    try:
        v = int(round(float(raw) * 100))
    except (TypeError, ValueError):
        return 0
    return v if 0 < v <= 100_000_000 else 0


class LilithBudgetView(APIView):
    """GET /api/economy/lilith/budget/ — BudgetZ's verdict on every open task with a price, in one pass
    (one budget read for all of them, not one per row)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from . import budgetz
        d = budgetz.summary(request.user, budgetz._month(None))
        rows = (LilithTask.objects.filter(user=request.user, done_at__isnull=True, cost_cents__gt=0)
                .exclude(bucket__in=("trash", "logbook"))[:100])
        return Response({"month": d["month"], "left_cents": d["left_cents"],
                         "tasks": [{"id": t.pk, "title": t.title, "bucket": t.bucket,
                                    "verdict": budgetz.afford(request.user, t.cost_cents, t.budget_category, month_data=d)}
                                   for t in rows]})


class LilithGoAheadView(APIView):
    """POST /api/economy/lilith/tasks/<id>/goahead/ — BudgetZ's yes, then Today.

    The verdict is read HERE, never taken from the client. A yes moves the task to Today and nothing
    else: no money is spent or set aside, because a go-ahead is not a purchase. A no says why and
    moves nothing."""
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        from . import budgetz
        t = LilithTask.objects.filter(pk=task_id, user=request.user).first()
        if not t:
            return Response({"detail": "No such task."}, status=404)
        if t.done_at or t.bucket in ("trash", "logbook"):
            return Response({"detail": "That one is finished or in the Trash."}, status=400)
        v = budgetz.afford(request.user, t.cost_cents, t.budget_category)
        if not v["affordable"]:
            return Response({"detail": v["reason"], "verdict": v}, status=status.HTTP_409_CONFLICT)
        if t.bucket != "today":
            t.bucket = "today"
            t.save(update_fields=["bucket"])
        return Response({"task": _task_dict(t), "verdict": v})


class LilithMoveView(APIView):
    """POST /api/economy/lilith/move/ {kind: "task"|"routine", id, to, bucket?} — move any entry anywhere.

    * a task → any bucket (not the Logbook, which is where DONE things go and only ticking puts them there)
    * a task → a routine: `to` is "daily" | "weekly" | "monthly"
    * a routine → a task: `to` is "task" (lands in `bucket`, default Today) — the streak goes with it
    * a routine → another cadence: `to` is "daily" | "weekly" | "monthly"

    The entry keeps what it points at (`app_key`, `target`) and, if it is a verified call-to-action, its
    `action` and `goal` — so a verified task becomes a verified routine and back. What does NOT carry is
    anything that was earned: a finished task cannot be moved (it is history), a routine moved to another
    cadence restarts its run (a streak of weeks is not a streak of days), and a routine turned into a task
    loses its streak — the response says so, and the screen asks first. Nothing here pays, and no loop
    through it pays twice: milestone rungs are once-for-life by their ledger ref, and a task's XP is paid
    on completion, once per task.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .models import membership_for
        d = request.data
        kind, to = str(d.get("kind") or ""), str(d.get("to") or "")
        try:
            pk = int(d.get("id"))
        except (TypeError, ValueError):
            return Response({"detail": "Say which entry."}, status=400)
        limits = tier_limits(membership_for(request.user).tier)

        if kind == "task":
            t = LilithTask.objects.filter(pk=pk, user=request.user).first()
            if not t:
                return Response({"detail": "No such task."}, status=404)
            if t.done_at:
                # The Trash and back is all that moves a finished task; Reopen is what puts it back to do.
                if to == "trash" or t.bucket == "trash":
                    binned = to == "trash"
                    t.bucket, t.trashed_at = ("trash", timezone.now()) if binned else ("logbook", None)
                    t.save(update_fields=["bucket", "trashed_at"])
                    return Response({"moved": "trash" if binned else "logbook", "task": _task_dict(t)})
                return Response({"detail": "A finished task is history — it stays in the Logbook. Reopen it to do it again."}, status=400)
            if to in _BUCKET_KEYS and to != "logbook":
                if to != "trash" and t.bucket == "trash" and open_tasks(request.user).count() >= limits["active_tasks"]:
                    return Response({"detail": f"{limits['active_tasks']} open tasks is this tier's ceiling — "
                                               "there's no room to bring it back.", "at_limit": True},
                                    status=status.HTTP_402_PAYMENT_REQUIRED)
                t.bucket = to
                t.trashed_at = timezone.now() if to == "trash" else None
                cleared = _W.clear_start_if_bounces(t, to)
                evening_off = _E.settle(t)
                t.save(update_fields=["bucket", "trashed_at"] + (["start"] if cleared else []) + (["evening"] if evening_off else []))
                out = {"moved": "trash" if to == "trash" else "bucket", "task": _task_dict(t)}
                if cleared:
                    out["start_cleared"] = ("Its When date had already come, so Lilith cleared it: otherwise the "
                                            "next time you opened the board it would have gone straight back to Today.")
                return Response(out)
            if to in CADENCES:
                if routines_full(live_routines(request.user).count(), limits):
                    return Response({"detail": f"{limits['routines']} routines is this tier's ceiling. "
                                               "A tier up raises it.", "at_limit": True},
                                    status=status.HTTP_402_PAYMENT_REQUIRED)
                r = LilithRoutine.objects.create(
                    user=request.user, title=t.title, note=(t.note or "")[:500], cadence=to,
                    app_key=t.app_key, target=t.target, action=t.action, goal=t.goal or 1)
                t.delete()
                return Response({"moved": "routine", "routine": _routine_dict(r)}, status=status.HTTP_201_CREATED)
            return Response({"detail": "Move it to a bucket or to a routine cadence."}, status=400)

        if kind == "routine":
            r = LilithRoutine.objects.filter(pk=pk, user=request.user).first()
            if not r:
                return Response({"detail": "No such routine."}, status=404)
            if to == "trash":
                r.trashed_at = timezone.now()
                r.save(update_fields=["trashed_at"])
                return Response({"moved": "trash", "routine": _routine_dict(r)})
            if r.trashed_at and to in CADENCES + ("task",) \
                    and routines_full(live_routines(request.user).count(), limits) and to != "task":
                return Response({"detail": f"{limits['routines']} routines is this tier's ceiling — "
                                           "there's no room to bring it back.", "at_limit": True},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            if to in CADENCES:
                if to == r.cadence and not r.trashed_at:
                    return Response({"moved": "same", "routine": _routine_dict(r)})
                lost = r.streak
                restored = bool(r.trashed_at)
                # Same cadence out of the Trash is a plain restore — the run is whatever time made it.
                reset = to != r.cadence
                if reset:
                    r.cadence, r.streak, r.last_done = to, 0, None
                r.trashed_at = None
                r.save(update_fields=["cadence", "streak", "last_done", "trashed_at"])
                return Response({"moved": "restored" if restored and not reset else "cadence",
                                "streak_reset": reset and bool(lost), "lost_streak": lost if reset else 0,
                                "routine": _routine_dict(r)})
            if to == "task":
                if open_tasks(request.user).count() >= limits["active_tasks"]:
                    return Response({"detail": f"{limits['active_tasks']} open tasks is this tier's ceiling. "
                                               "Finish or delete one first.", "at_limit": True},
                                    status=status.HTTP_402_PAYMENT_REQUIRED)
                bucket = d.get("bucket") if d.get("bucket") in _BUCKET_KEYS and d.get("bucket") != "logbook" else "today"
                lost = r.streak
                t = LilithTask.objects.create(
                    user=request.user, title=r.title, note=r.note or "", kind="standard", bucket=bucket,
                    source="platform" if r.app_key else "self", app_key=r.app_key, target=r.target,
                    action=r.action, goal=r.goal or 1)
                r.delete()
                return Response({"moved": "task", "lost_streak": lost, "task": _task_dict(t)},
                                status=status.HTTP_201_CREATED)
            return Response({"detail": "Move it to another cadence, or to a task."}, status=400)

        return Response({"detail": "Say whether it is a task or a routine."}, status=400)


class LilithTrashView(APIView):
    """DELETE /api/economy/lilith/trash/ — empty the Trash for good (tasks and routines).

    Anything older than TRASH_DAYS goes on its own; this is the member doing it sooner. Irreversible,
    so the screen asks first and the response says how many went."""
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        t, _ = LilithTask.objects.filter(user=request.user, bucket="trash").delete()
        r, _ = LilithRoutine.objects.filter(user=request.user, trashed_at__isnull=False).delete()
        return Response({"deleted": {"tasks": t, "routines": r}})


# ------------------------------------------- ticked for you, whether or not you opened Lilith

def _what_they_did(item):
    """One sentence on WHY it was ticked: the action the platform saw, from the platform's own catalogue."""
    from . import lilith_actions as A
    spec = A.specs().get(item.action) or {}
    label = spec.get("label") or "the action you set"
    goal = max(1, item.goal or 1)
    return f"{label}" + (f" ({goal} {spec.get('unit', 'time')}{'s' if goal != 1 else ''})" if goal > 1 else "")


def _earned_text(kind, item, res):
    got = []
    sp = res.get("spinaz") or (res.get("milestone") or {}).get("spinaz") or 0
    en = res.get("energy") or (res.get("milestone") or {}).get("energy") or 0
    if sp:
        got.append(f"+{sp} \U0001F365")
    if en:
        got.append(f"+{en} \u26a1")
    if res.get("xp"):
        got.append(f"+{res['xp']} \u2B50")
    head = f"Lilith ticked \u201c{item.title[:70]}\u201d" if kind == "task" else f"Lilith kept your routine \u201c{item.title[:70]}\u201d"
    why = f"You did it: {_what_they_did(item)}."
    return f"{head}. {why} {' '.join(got)}".strip()[:280]


def sweep_for_everyone():
    """Hourly: tick every verified task and routine the platform's records prove, for every member with one open, and TELL them.

    The board read does the same sweep when somebody opens Lilith; this is the part that does not wait for that, so an action
    is rewarded the hour it happened. Idempotent (the tick is one conditional update), and it never raises for one member.
    Returns how many members were told."""
    from django.contrib.auth import get_user_model
    from .models import Notification
    User = get_user_model()
    users = set(LilithTask.objects.filter(done_at__isnull=True).exclude(action="").exclude(bucket="trash").values_list("user_id", flat=True))
    users |= set(LilithRoutine.objects.filter(trashed_at__isnull=True).exclude(action="").values_list("user_id", flat=True))
    from . import lilith_engage as E
    told = E.sweep_for_everyone()
    for u in User.objects.filter(pk__in=users):
        try:
            swept, _ = sweep(u)
            for it in swept:
                row = (LilithTask if it["kind"] == "task" else LilithRoutine).objects.filter(pk=it["id"]).first()
                if row is None:
                    continue
                if it["kind"] == "routine" and not (it.get("milestone")):
                    continue            # a streak kept with no reward is not a popup: the board shows it
                Notification.objects.create(user=u, kind="lilith_done", text=_earned_text(it["kind"], row, it), item_id=f"lilith:{it['kind']}:{it['id']}")
                told += 1
        except Exception:                                      # pragma: no cover
            import logging
            logging.getLogger(__name__).exception("lilith sweep_for_everyone failed for %s", u.pk)
    return told


def _engage_state(user):
    """The standing daily rewards, with where the member stands, for the board. Never raises: the board must open."""
    try:
        from . import lilith_engage as E
        E.sweep(user)                       # opening Lilith pays what is already owed, so the screen is never behind the popup
        return E.state(user)
    except Exception:                       # pragma: no cover
        import logging
        logging.getLogger(__name__).exception("engage state failed")
        return None
