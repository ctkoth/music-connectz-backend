"""ReWardZ: a treat a member promises themselves for finishing tasks — a Lilith child.

"Finish 15 tasks and I get the pedal." The member sets the goal and the prize; Lilith keeps count. Nothing here is
paid by the platform, and that one fact is what lets it exist:

  * **It pays nothing.** No 🍥, no ⚡, no ⭐, no PromptZ: the prize is the member's own (usually a wish on their WishlistZ)
    and the platform adds nothing to it. A reward that paid would be worth faking, and typed tasks are one press each;
    a reward that only the member is promised by the member has nothing to fake. (A typed task already pays its own
    token coin under Lilith's daily cap — that is unchanged, and counting a task toward a reward does not pay it again.)
  * **Progress is counted, never stored.** `done` is the number of finished tasks since the reward was made, read from
    the task rows in one aggregate query, so it cannot drift and nobody can backdate a habit: only tasks finished AFTER
    `created_at` count. `earned_at` is stamped the first time the count reaches the goal and is never taken back
    (a conditional update, so two presses stamp once). `only_verified` narrows the count to the tasks Lilith verified from
    the platform's own records, for the member who wants the treat to mean the real thing happened.
  * **Whose tasks count.** Tasks the member added themselves and ones they took from Lilith's starters (`self`, `platform`).
    Tasks Lilith added on her own (`auto`, StatZ) do not: an automation must not be able to earn a member's prize for them.
  * **How many open at once is the rung** (Free 3, Premium 6, StatZ 12, owner unlimited), like every count of things a member
    makes. Claiming one makes room. Only a NEW reward is refused; a member over the number keeps every one.
  * **The tier buys who CHOOSES, never whether.** Free: you set every goal and prize. Premium (SuggestionZ — "proposes, you
    decide"): for each wish with no reward, Lilith proposes a goal sized to its price and to your own pace, with the reason.
    StatZ (AutomationZ — "performs without asking, tells you afterwards"): she makes those rewards herself, up to `PER_DAY`
    a day and never past the ceiling, and a reward you delete is never made again for that wish. Both sizes come from one
    rule (`suggest_goal`) that is stated, so the proposal can be argued with; the member may change any number.
  * **Nothing buys anything.** Earning a reward opens its wish's shop links (Premium) and says whether BudgetZ has the month
    for it (`budgetz.afford`, a read — nothing is spent or reserved). No shop lets another app check out without the member's
    card and login, and this platform holds neither; see wishlistz.py.
"""
import math
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog as C
from .features import can_use
from .models import LilithAuto, LilithReward, LilithTask, WishItem, membership_for, notify

LIMITS = {"free": 3, "premium": 6, "statz": 12}
GOAL_MAX = 365
TITLE_MAX = 80
NOTE_MAX = 200
PER_DAY = 2
NOTE_PREFIX = "Lilith made this: "
COUNTED = ("self", "platform")
NOT_YOURS = "No such reward."

NOTE = ("A reward is a treat you promise yourself for finishing tasks. It pays nothing and costs nothing: the prize is yours "
        "and the platform adds no 🍥, ⚡ or ⭐ to it.")
COUNT_NOTE = ("It counts the tasks you finish after you make the reward — ones you added yourself or took from Lilith's "
              "starters. Tasks you finished before don't count, and neither do tasks Lilith added on her own.")
VERIFIED_NOTE = "Only count tasks Lilith checked against what you actually did on the platform (a take, a post, a workout…)."
SUGGEST_LOCKED = ("Suggested rewards are a Premium feature: Lilith proposes a goal for each of your wishes, sized to its price "
                  "and your own pace, and you decide whether to add it. Making your own rewards is free.")
AUTO_LOCKED = ("Automatic rewards are a StatZ feature — Lilith still suggests them on Premium, for you to add. "
               "Making your own is free at every tier.")

# One rule for both the suggestion and the automation: the bigger the buy, the more you finish first. The member sees it,
# can argue with it and may change the number. (price ceiling in cents, goal in finished tasks)
BANDS = [(2500, 5), (10000, 15), (30000, 30), (100000, 60)]
TOP_GOAL = 100
NO_PRICE_GOAL = 10
RULE = ("A wish of $25 or less asks for 5 finished tasks, up to $100 for 15, up to $300 for 30, up to $1,000 for 60 and above "
        "that 100. With no price it asks for 10. It is a starting point: change the number if that's too easy or too hard.")


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def open_count(user):
    return LilithReward.objects.filter(user=user, claimed_at__isnull=True).count()


def full(user, tier):
    cap = limit_for(tier)
    if cap is not None and open_count(user) >= cap:
        more = C.higher_tiers_keep(limit_for, tier, "keeps", " open rewards")
        return (f"{cap} open rewards is the most your plan keeps at once. Every one you have stays; claim or delete one to "
                f"make room." + (f" {more}." if more else ""))
    return None


# ------------------------------------------------------------------ counting

def progress(user, rewards):
    """{reward id: tasks finished since it was made} for the unclaimed ones — one query however many there are."""
    rows = [r for r in rewards if not r.claimed_at]
    if not rows:
        return {}
    aggs = {}
    for r in rows:
        f = Q(done_at__gte=r.created_at)
        if r.only_verified:
            f &= ~Q(action="")
        aggs[f"r{r.pk}"] = Count("pk", filter=f)
    got = LilithTask.objects.filter(user=user, done_at__isnull=False, source__in=COUNTED).aggregate(**aggs)
    return {r.pk: got[f"r{r.pk}"] for r in rows}


def state_of(r):
    return "claimed" if r.claimed_at else ("earned" if r.earned_at else "building")


def sweep(user, rewards, done):
    """Stamp every reward whose count has reached its goal. Returns the ones newly earned (and tells the member once each).

    The stamp is a conditional update, so two requests racing stamp it once and only the winner notifies."""
    newly = []
    now = timezone.now()
    for r in rewards:
        if r.claimed_at or r.earned_at or done.get(r.pk, 0) < r.goal:
            continue
        if LilithReward.objects.filter(pk=r.pk, earned_at__isnull=True).update(earned_at=now):
            r.earned_at = now
            newly.append(r)
            try:
                notify(user, "system", f"🎁 You earned it: {r.title} — {r.goal} tasks finished.", item_id="rewardz")
            except Exception:                 # telling is a courtesy; the stamp has happened
                pass
    return newly


def after_tick(user):
    """Called when a task is ticked: stamp anything that just reached its goal. Never raises into the tick."""
    try:
        rows = list(LilithReward.objects.filter(user=user, claimed_at__isnull=True, earned_at__isnull=True))
        if not rows:
            return []
        return [{"id": r.pk, "title": r.title} for r in sweep(user, rows, progress(user, rows))]
    except Exception:
        return []


def open_by_wish(user, wish_ids):
    """{wish id: the member's open reward for it, with its count} — what WishlistZ shows under a wish."""
    if not wish_ids:
        return {}
    rows = list(LilithReward.objects.filter(user=user, wish_id__in=wish_ids, claimed_at__isnull=True))
    done = progress(user, rows)
    out = {}
    for r in rows:
        out[r.wish_id] = {"id": r.pk, "title": r.title, "goal": r.goal, "done": done.get(r.pk, 0), "state": state_of(r)}
    return out


# ------------------------------------------------------------ the one rule

def suggest_goal(price_cents):
    if price_cents is None:
        return NO_PRICE_GOAL
    for ceiling, goal in BANDS:
        if price_cents <= ceiling:
            return goal
    return TOP_GOAL


def pace_per_week(user):
    """Tasks finished a week over the last four, counting what a reward counts. 0.0 with none."""
    since = timezone.now() - timedelta(days=28)
    n = LilithTask.objects.filter(user=user, done_at__gte=since, source__in=COUNTED).count()
    return round(n / 4, 1)


def _why(w, goal, pace):
    price = f"a ${w.price_cents / 100:,.2f} wish" if w.price_cents is not None else "a wish with no price"
    s = f"{price[0].upper()}{price[1:]} asks for {goal} finished tasks: the bigger the buy, the more you finish first."
    if pace > 0:
        weeks = max(1, math.ceil(goal / pace))
        s += f" At your pace ({pace:g} a week over the last four) that is about {weeks} week{'s' if weeks != 1 else ''}."
    else:
        s += " You haven't finished any tasks in the last four weeks, so there's no pace to size it against yet."
    return s


def candidates(user, include_declined=False):
    """Wishes still wanted that have no reward at all (open or claimed), newest first."""
    rewarded = set(LilithReward.objects.filter(user=user, wish__isnull=False).values_list("wish_id", flat=True))
    qs = WishItem.objects.filter(user=user, got_at__isnull=True).order_by("-created_at", "-id")
    return [w for w in qs if w.pk not in rewarded and (include_declined or not w.no_auto)]


def suggestions(user, limit=6):
    pace = pace_per_week(user)
    out = []
    for w in candidates(user)[:limit]:
        g = suggest_goal(w.price_cents)
        out.append({"wish": {"id": w.pk, "name": w.name, "kind": w.kind, "price_cents": w.price_cents},
                    "goal": g, "why": _why(w, g, pace)})
    return out


# ------------------------------------------------------------ the automation

def auto_allowed(user):
    from .statz_trial import has_statz
    return has_statz(user)


def auto_on(user):
    row = LilithAuto.objects.filter(user=user).first()
    return True if row is None else row.rewards_on


def recent_auto(user):
    since = timezone.now() - timedelta(hours=24)
    return [{"id": r.pk, "title": r.title, "goal": r.goal,
             "why": (r.note[len(NOTE_PREFIX):] if r.note.startswith(NOTE_PREFIX) else "")}
            for r in LilithReward.objects.filter(user=user, source="auto", created_at__gte=since, claimed_at__isnull=True)]


def auto_state(user):
    ok = auto_allowed(user)
    return {
        "allowed": ok, "on": auto_on(user), "per_day": PER_DAY, "added": recent_auto(user) if ok else [],
        "what": (f"Lilith makes up to {PER_DAY} rewards a day by herself, one for each wish you haven't set one for, sized to "
                 "its price and your pace, with the reason on it. Delete one and she won't make another for that wish. She "
                 "can't buy anything: no shop lets another app check out without your card and login."),
        "locked": "" if ok else AUTO_LOCKED,
    }


def run_auto(user):
    """Make today's automatic rewards. Returns the list of what was made (often nothing). Never raises."""
    try:
        if not auto_allowed(user) or not auto_on(user):
            return []
        tier = membership_for(user).tier
        now = timezone.now()
        budget = PER_DAY - LilithReward.objects.filter(user=user, source="auto", created_at__gte=now - timedelta(hours=24)).count()
        cap = limit_for(tier)
        if cap is not None:
            budget = min(budget, cap - open_count(user))
        if budget <= 0:
            return []
        pace = pace_per_week(user)
        made = []
        for w in candidates(user):
            if len(made) >= budget:
                break
            g = suggest_goal(w.price_cents)
            why = _why(w, g, pace)
            r = LilithReward.objects.create(user=user, title=w.name[:TITLE_MAX], wish=w, goal=g, source="auto",
                                            note=(NOTE_PREFIX + why)[:NOTE_MAX])
            made.append({"id": r.pk, "title": r.title, "goal": g, "why": why})
        return made
    except Exception:
        return []


# ----------------------------------------------------------------- serving

def _wish_dict(w, buy_allowed):
    from .wishlistz import where_to_buy
    return {"id": w.pk, "name": w.name, "kind": w.kind, "price_cents": w.price_cents, "link": w.link, "got": bool(w.got_at),
            "where_to_buy": where_to_buy(w.name, w.kind) if buy_allowed else []}


def reward_dict(r, done, buy_allowed, verdict=None):
    st = state_of(r)
    return {
        "id": r.pk, "title": r.title, "note": r.note, "goal": r.goal, "done": r.goal if st == "claimed" else done,
        "left": max(r.goal - done, 0) if st == "building" else 0, "state": st, "only_verified": r.only_verified,
        "source": r.source, "created_at": r.created_at.isoformat(),
        "earned_at": r.earned_at.isoformat() if r.earned_at else None,
        "claimed_at": r.claimed_at.isoformat() if r.claimed_at else None,
        "wish": _wish_dict(r.wish, buy_allowed) if r.wish_id else None,
        # BudgetZ's read, only for an earned one with a price: is the month able to cover it? Nothing is spent or reserved.
        "budget": verdict,
        "open_in": {"tab": "wishlistz", "target": "wishlistz-list"} if r.wish_id else None,
    }


def serve(user, made=()):
    tier = membership_for(user).tier
    auto_made = run_auto(user)
    rows = list(LilithReward.objects.filter(user=user).select_related("wish"))
    done = progress(user, rows)
    newly = sweep(user, rows, done)
    buy = can_use(tier, "wishlist_buy")
    suggest = can_use(tier, "reward_suggest")

    verdicts = {}
    priced = [r for r in rows if r.earned_at and not r.claimed_at and r.wish_id and r.wish.price_cents]
    if priced:
        try:
            from . import budgetz
            month = budgetz.summary(user, budgetz._month(None))
            for r in priced:
                from .wishlistz import category_of
                verdicts[r.pk] = budgetz.afford(user, r.wish.price_cents, category_of(r.wish), month_data=month)
        except Exception:
            verdicts = {}

    claimed = [r for r in rows if r.claimed_at][:20]
    live = [r for r in rows if not r.claimed_at]
    live.sort(key=lambda r: (r.earned_at is None, -(done.get(r.pk, 0) / max(r.goal, 1)), r.pk))
    cap = limit_for(tier)
    return {
        "rewards": [reward_dict(r, done.get(r.pk, 0), buy, verdicts.get(r.pk)) for r in live + claimed],
        "limit": cap, "used": len(live), "next": C.higher_tiers_keep(limit_for, tier, "keeps", " open rewards"),
        "goal_max": GOAL_MAX, "note": NOTE, "count_note": COUNT_NOTE, "verified_note": VERIFIED_NOTE,
        "cost": "Free — pays nothing and costs nothing. A reward you delete or never finish costs nothing either.",
        "newly_earned": [{"id": r.pk, "title": r.title} for r in newly],
        "wishes": [{"id": w.pk, "name": w.name, "price_cents": w.price_cents}
                   for w in WishItem.objects.filter(user=user, got_at__isnull=True)],
        "suggest": {"allowed": suggest, "rule": RULE, "items": suggestions(user) if suggest else [],
                    "locked": "" if suggest else SUGGEST_LOCKED},
        "auto": {**auto_state(user), "made_now": auto_made},
        "tasks_tab": {"tab": "lilith", "target": ""},
        "wishlist_tab": {"tab": "wishlistz", "target": "wishlistz-list"},
    }


def _own(request, pk):
    return LilithReward.objects.filter(pk=pk, user=request.user).select_related("wish").first()


def _clean(d, r, user):
    out = {}
    if r is None or "title" in d:
        title = " ".join(str(d.get("title") or "").split())
        out["title"] = title
        if len(title) > TITLE_MAX:
            raise ValueError(f"A reward is {TITLE_MAX} characters at most.")
    if "note" in d:
        note = " ".join(str(d.get("note") or "").split())
        if len(note) > NOTE_MAX:
            raise ValueError(f"A note is {NOTE_MAX} characters at most.")
        out["note"] = note
    if r is None or "goal" in d:
        raw = d.get("goal", NO_PRICE_GOAL)
        if isinstance(raw, bool) or not isinstance(raw, (int, str)):
            raise ValueError(f"A goal is a whole number of tasks, 1 to {GOAL_MAX}.")
        try:
            g = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"A goal is a whole number of tasks, 1 to {GOAL_MAX}.")
        if not 1 <= g <= GOAL_MAX:
            raise ValueError(f"A goal is a whole number of tasks, 1 to {GOAL_MAX}.")
        out["goal"] = g
    if "only_verified" in d:
        out["only_verified"] = d["only_verified"] in (True, "true", "1", 1)
    if "wish" in d:
        if d["wish"] in (None, "", 0, "0"):
            out["wish"] = None
        else:
            try:
                pk = int(d["wish"])
            except (TypeError, ValueError):
                raise ValueError("No such wish.")
            w = WishItem.objects.filter(pk=pk, user=user, got_at__isnull=True).first()
            if not w:
                raise ValueError("No such wish.")
            clash = LilithReward.objects.filter(user=user, wish=w, claimed_at__isnull=True)
            if r is not None:
                clash = clash.exclude(pk=r.pk)
            if clash.exists():
                raise ValueError("That wish already has a reward going.")
            out["wish"] = w
            if not out.get("title") and (r is None or not r.title):
                out["title"] = w.name[:TITLE_MAX]
    if "title" in out and not out["title"]:
        raise ValueError("Say what you get.")
    return out


class RewardListView(APIView):
    """GET / POST /api/economy/rewardz/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(serve(request.user))

    def post(self, request):
        tier = membership_for(request.user).tier
        try:
            data = _clean(request.data, None, request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        why = full(request.user, tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        r = LilithReward.objects.create(user=request.user, source="self", **data)
        return Response(reward_dict(r, 0, can_use(tier, "wishlist_buy")), status=status.HTTP_201_CREATED)


class RewardDetailView(APIView):
    """PATCH / DELETE /api/economy/rewardz/<id>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        r = _own(request, pk)
        if not r:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        if r.claimed_at:
            return Response({"detail": "That one is claimed. Make a new reward instead."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            data = _clean(request.data, r, request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if r.earned_at and ("goal" in data or "only_verified" in data):
            # An earned reward is earned: moving its goalposts afterwards would read as taking it back.
            return Response({"detail": "It's earned already — claim it, or make a new reward with a bigger goal."},
                            status=status.HTTP_400_BAD_REQUEST)
        for k, v in data.items():
            setattr(r, k, v)
        r.save()
        tier = membership_for(request.user).tier
        done = progress(request.user, [r]).get(r.pk, 0)
        sweep(request.user, [r], {r.pk: done})
        return Response(reward_dict(r, done, can_use(tier, "wishlist_buy")))

    def delete(self, request, pk):
        r = _own(request, pk)
        if not r:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        if r.wish_id and not r.claimed_at:
            # Deleting an unclaimed reward is the member saying no to it: Lilith never makes another for that wish.
            WishItem.objects.filter(pk=r.wish_id).update(no_auto=True)
        r.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RewardClaimView(APIView):
    """POST /api/economy/rewardz/<id>/claim/ {got?} — take an earned reward. `got` also marks its wish as got."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        r = _own(request, pk)
        if not r:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        if r.claimed_at:
            return Response({"detail": "Already claimed."}, status=status.HTTP_400_BAD_REQUEST)
        done = progress(request.user, [r]).get(r.pk, 0)
        sweep(request.user, [r], {r.pk: done})
        if not r.earned_at:
            left = max(r.goal - done, 0)
            return Response({"detail": f"Not yet — {left} more task{'s' if left != 1 else ''} to finish.", "left": left},
                            status=status.HTTP_409_CONFLICT)
        now = timezone.now()
        if not LilithReward.objects.filter(pk=r.pk, claimed_at__isnull=True).update(claimed_at=now):
            return Response({"detail": "Already claimed."}, status=status.HTTP_400_BAD_REQUEST)
        r.claimed_at = now
        marked = False
        if r.wish_id and (request.data or {}).get("got") in (True, "true", "1", 1):
            marked = bool(WishItem.objects.filter(pk=r.wish_id, got_at__isnull=True).update(got_at=now))
        tier = membership_for(request.user).tier
        return Response({"reward": reward_dict(r, done, can_use(tier, "wishlist_buy")), "wish_marked_got": marked})


class RewardAutoView(APIView):
    """POST /api/economy/rewardz/auto/ {on} — switch automatic rewards on or off. Off always works; on needs StatZ (or the sample)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        on = bool((request.data or {}).get("on"))
        if on and not auto_allowed(request.user):
            return Response({"detail": AUTO_LOCKED, **auto_state(request.user)}, status=status.HTTP_403_FORBIDDEN)
        LilithAuto.objects.update_or_create(user=request.user, defaults={"rewards_on": on})
        return Response(auto_state(request.user))
