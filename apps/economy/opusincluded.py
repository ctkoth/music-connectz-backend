"""Opus-written coach takes included in a plan, a few a month.

Opus costs the platform about 4.8¢ a take and is otherwise paid for in PromptZ (`ENGINE_PROMPTZ`: Opus 3); the free daily prompts never cover it. A
plan that says "you can pick Opus" and then charges for every use has a capability the member cannot afford to try, so Premium includes
5 a month and StatZ 12 (`TIER_LIMITS["coach_opus_monthly"]`, a rolling 30 days, so no calendar-day cliff). Worst case to us is the count
times ~4.8¢ — about 24¢ and 58¢ — and it is capped by the count, not by anyone's behaviour.

* **Counted only when Opus really wrote the answer.** The take is billed on the engine that WROTE it (`think.engine`), so a take that fell
  back to a plain run, or failed, is neither charged nor counted.
* **It covers the PromptZ price, not the ⚡.** The run's energy is still taken (it is a game resource, not a bill) and shown beside the price.
* **Stated before the press** (`state()` is on the coach GET and in `coach_price`): "5 of 5 included this month".
* **Only Opus.** Fable is dearer (~9.6¢) and stays paid; Haiku and Sonnet are already covered by the daily prompts.
"""
from datetime import timedelta

from django.utils import timezone

from .catalog import limits_for
from .models import CoachOpusUse, membership_for

KEY = "coach_opus_monthly"
WINDOW_DAYS = 30
ENGINE = "opus"


def cap_for(user):
    return limits_for(membership_for(user).tier).get(KEY)


def used(user, now=None):
    now = now or timezone.now()
    return CoachOpusUse.objects.filter(user=user, at__gte=now - timedelta(days=WINDOW_DAYS)).count()


def left(user):
    """How many are left: an int, or None for unlimited."""
    cap = cap_for(user)
    return None if cap is None else max(0, cap - used(user))


def state(user):
    cap, n = cap_for(user), used(user)
    return {"limit": cap, "used": n, "left": None if cap is None else max(0, cap - n), "unlimited": cap is None, "window_days": WINDOW_DAYS,
            "note": "Opus-written coach takes your plan includes — no PromptZ for them. Only counted when Opus really wrote the answer."}


def covers(user, engine):
    """True when this take, written by `engine`, is covered by the plan's inclusion."""
    if str(engine or "").lower() != ENGINE or not getattr(user, "is_authenticated", False):
        return False
    lf = left(user)
    return lf is None or lf > 0


def record(user):
    CoachOpusUse.objects.create(user=user)
