"""Make sure somebody answers.

People join, put something up, hear nothing and don't come back. Every post was already announced in the bell, which nobody sees unless the
app is open. This watches what members put out (a post, a thread, a job) and does three things until one person has answered:

- **Asks the few who fit.** Within the hour, up to `PER_WAVE` members are asked by name, on their phone if they allow it: same skill
  first, then whoever was here last. Nobody yet after `WAVE_GAP_HOURS`? `PER_WAVE` others, and that is all (`MAX_WAVES`).
- **Nobody is asked twice in a day** (`REST_HOURS`), in their quiet hours, across a block or the age wall, or after switching it off. New
  members' work goes first. One post, one thread and one job a person a day are watched, the newest, so thirty imported tracks are not thirty asks.
- **Tells the platform's owner** once when a day has gone by with no answer.
- **Brings them back**: the first answer to somebody in their first `BACK_DAYS` who hasn't been seen since is also an email, where mail is
  set up and they haven't stopped it. Once an ask.

An answer is a rating, a comment, a reply or putting yourself forward, from somebody else who isn't credited. A like or a mood is not.
Nothing here pays or costs; what it names is what rating and welcoming already pay. The owner's own posts and anonymous ones aren't watched.
"""
import statistics
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Min
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AskWatch, BoardPost, ItemRating, Membership, Notification, Opportunity, OpportunityAnswer, Post, PostContributor, Profile,
    SocialComment, UserPreferences, blocked_user_ids, is_minor, minor_user_ids, notify,
)

KIND = "ask"
PER_WAVE, MAX_WAVES, WAVE_GAP_HOURS, REST_HOURS = 3, 2, 6, 20
NEW_HOURS = 72          # older than this when first seen: not an ask any more
WATCH_DAYS = 7
OWNER_HOURS = 24
BACK_DAYS = 30
HERE_DAYS = 30          # somebody gone for a month won't be the one who answers today
SCAN = 500


# ---- What is waiting, and whether it still is ----
def _ids(keys, what):
    return [int(k.split(":")[1]) for k in keys if k.startswith(what + ":")]


def _post_skills(p):
    from .opportunitiez import skills_of
    return skills_of(s.get("name") for s in (p.skills_used or []) if isinstance(s, dict) and s.get("name"))


def open_asks(keys):
    """{key: {user, title, at, skills, needs}} for the ones still up and public. Three queries however many."""
    from .opportunitiez import live
    out = {}
    for p in Post.objects.filter(pk__in=_ids(keys, "post"), visibility="public", not_mine=False).select_related("author"):
        out[f"post:{p.pk}"] = {"user": p.author, "title": p.title, "at": p.created_at, "skills": _post_skills(p), "needs": False}
    for t in (BoardPost.objects.filter(pk__in=_ids(keys, "board"), parent__isnull=True, deleted_at__isnull=True, locked=False)
              .select_related("user")):
        out[f"board:{t.pk}"] = {"user": t.user, "title": t.title, "at": t.created_at, "skills": set(), "needs": False}
    for o in live().filter(pk__in=_ids(keys, "job")).select_related("owner"):
        known = o.skill != "other"
        out[f"job:{o.pk}"] = {"user": o.owner, "title": o.title, "at": o.created_at, "skills": {o.skill} if known else set(), "needs": known}
    return out


def credited(keys):
    """{key: {user ids on that post}}"""
    out = {}
    for pid, uid in PostContributor.objects.filter(post_id__in=_ids(keys, "post")).values_list("post_id", "user_id"):
        out.setdefault(f"post:{pid}", set()).add(uid)
    return out


def first_answers(asks, crew=None):
    """{key: when somebody else first answered}"""
    crew, out = credited(asks) if crew is None else crew, {}

    def take(key, uid, at):
        if at and key in asks and uid != asks[key]["user"].pk and uid not in crew.get(key, ()) and (key not in out or at < out[key]):
            out[key] = at
    posts = [k for k in asks if k.startswith("post:")]
    for model in (ItemRating, SocialComment):
        for key, uid, at in model.objects.filter(item_id__in=posts).values_list("item_id", "user_id").annotate(at=Min("created_at")):
            take(key, uid, at)
    for tid, uid, at in (BoardPost.objects.filter(parent_id__in=_ids(asks, "board"), deleted_at__isnull=True)
                         .values_list("parent_id", "user_id").annotate(at=Min("created_at"))):
        take(f"board:{tid}", uid, at)
    for oid, uid, at in (OpportunityAnswer.objects.filter(opportunity_id__in=_ids(asks, "job")).exclude(status="back")
                         .values_list("opportunity_id", "user_id", "created_at")):
        take(f"job:{oid}", uid, at)
    return out


def _owner():
    from .views import platform_owner
    return platform_owner()


def watch_new(owner, now):
    """Start watching each member's newest post, thread and job, at most one of each a day."""
    since = now - timedelta(hours=NEW_HOURS)
    found = [(u, at, f"post:{pk}") for pk, u, at in
             Post.objects.filter(created_at__gte=since, visibility="public", not_mine=False).values_list("pk", "author_id", "created_at")]
    found += [(u, at, f"board:{pk}") for pk, u, at in
              BoardPost.objects.filter(created_at__gte=since, parent__isnull=True, deleted_at__isnull=True, locked=False)
              .values_list("pk", "user_id", "created_at")]
    found += [(u, at, f"job:{pk}") for pk, u, at in
              Opportunity.objects.filter(created_at__gte=since, status="open", taken_down=False).values_list("pk", "owner_id", "created_at")]
    busy = {(u, k.split(":")[0]) for u, k in AskWatch.objects.filter(created_at__gt=now - timedelta(hours=REST_HOURS)).values_list("user_id", "key")}
    seen = set(AskWatch.objects.filter(key__in=[k for _, _, k in found]).values_list("key", flat=True))
    for uid, at, key in sorted(found, key=lambda f: f[1], reverse=True):
        one = (uid, key.split(":")[0])
        if one not in busy and key not in seen and not (owner and uid == owner.pk):
            busy.add(one)
            AskWatch.objects.get_or_create(key=key, defaults={"user_id": uid, "posted_at": at, "created_at": now})


# ---- Who to ask ----
def _people(now):
    """Members who were here lately and may be asked now: [(user id, last seen, skills, has a phone)], the last seen first."""
    from .models import PushSubscription
    from .opportunitiez import skills_of
    from .personaz import personas_of
    from .push import _quiet_now, is_on
    seen = dict(Membership.objects.filter(last_seen__gte=now - timedelta(days=HERE_DAYS), user__is_active=True)
                .order_by("-last_seen").values_list("user_id", "last_seen")[:SCAN])
    rested = set(Notification.objects.filter(kind=KIND, user_id__in=seen, created_at__gte=now - timedelta(hours=REST_HOURS))
                 .values_list("user_id", flat=True))
    prefs = {p.user_id: p for p in UserPreferences.objects.filter(user_id__in=seen)}
    phones = set(PushSubscription.objects.filter(user_id__in=seen).values_list("user_id", flat=True))
    skills = {p.user_id: skills_of(s.get("name") for per in personas_of(p) for s in (per.get("skills") or [])
                                   if isinstance(s, dict) and s.get("name"))
              for p in Profile.objects.filter(user_id__in=seen)}
    out = []
    for uid, at in seen.items():
        p = prefs.get(uid) or UserPreferences(user_id=uid)
        if uid not in rested and p.notifications_enabled and is_on(p, KIND) and not _quiet_now(p, now):
            out.append((uid, at, skills.get(uid, set()), uid in phones))
    return out


def who_fits(key, ask, people, crew=(), already=()):
    """Up to PER_WAVE of `people` to ask about this, best first."""
    author = ask["user"]
    out = {author.pk, *crew, *already}
    out |= set(blocked_user_ids(author))
    can = [p for p in people if p[0] not in out and (not ask["needs"] or p[2] & ask["skills"])]
    minors, mine = minor_user_ids(p[0] for p in can), is_minor(author)
    can = [p for p in can if (p[0] in minors) == mine]
    can.sort(key=lambda p: (bool(p[2] & ask["skills"]), p[3], p[1]), reverse=True)
    return can[:PER_WAVE]


def words(key, ask, fits=False):
    who, title = f"@{ask['user'].username}", (ask["title"] or "").strip()[:80]
    called = f": {title}" if title else ""
    if key.startswith("job:"):
        return f"🙋 {who} needs somebody and nobody has answered yet{called}"
    if key.startswith("board:"):
        return f"🙋 {who} asked something and nobody has answered yet{called}"
    return f"🙋 {who} is waiting for a first opinion{called}" + (". You do this too." if fits else "")


# ---- The hourly pass ----
def run_due(now=None):
    """{asked, owner, back}: members asked, notes to the owner, emails to askers. Safe to run as often as you like."""
    now = now or timezone.now()
    owner = _owner()
    watch_new(owner, now)
    done = {"asked": 0, "owner": 0, "back": 0}
    rows = list(AskWatch.objects.filter(answered_at__isnull=True, closed=False, posted_at__gte=now - timedelta(days=WATCH_DAYS))
                .select_related("user").order_by("-user__date_joined", "-posted_at")[:SCAN])
    asks = open_asks([w.key for w in rows])
    crew = credited(asks)
    answers = first_answers(asks, crew)
    people = _people(now) if rows else []
    people = [p for p in people if not owner or p[0] != owner.pk]       # the owner hears after a day, not as one of the few
    users = get_user_model().objects.in_bulk([p[0] for p in people])
    for w in rows:
        ask = asks.get(w.key)
        if ask is None:                                                # taken down, made private, filled
            AskWatch.objects.filter(pk=w.pk).update(closed=True)
            continue
        if w.key in answers:
            AskWatch.objects.filter(pk=w.pk).update(answered_at=answers[w.key])
            continue
        if w.waves < MAX_WAVES and (w.last_wave_at is None or w.last_wave_at <= now - timedelta(hours=WAVE_GAP_HOURS)):
            told = set(Notification.objects.filter(kind=KIND, item_id=target(w.key)).values_list("user_id", flat=True))
            pick = who_fits(w.key, ask, people, crew.get(w.key, ()), told)
            # Claimed before anybody is told, so two passes at once ask once.
            if pick and AskWatch.objects.filter(pk=w.pk, waves=w.waves).update(waves=w.waves + 1, last_wave_at=now):
                for uid, _, skills, _ in pick:
                    notify(users[uid], KIND, words(w.key, ask, bool(skills & ask["skills"])), actor=ask["user"], item_id=target(w.key))
                AskWatch.objects.filter(pk=w.pk).update(asked=w.asked + len(pick))
                done["asked"] += len(pick)
                gone = {p[0] for p in pick}
                people = [p for p in people if p[0] not in gone]
        if owner and w.posted_at <= now - timedelta(hours=OWNER_HOURS) and AskWatch.objects.filter(
                pk=w.pk, owner_told_at__isnull=True).update(owner_told_at=now):
            # A thread or a job of a minor's isn't the owner's to open; a public post is.
            may = w.key.startswith("post:") or not is_minor(ask["user"])
            title = (ask["title"] or "").strip()[:80]
            notify(owner, KIND, f"⏰ A day and nobody has answered @{ask['user'].username}" + (f": {title}" if title else ""),
                   actor=ask["user"], item_id=target(w.key) if may else "answers:waiting")
            done["owner"] += 1
    done["back"] = bring_back(now)
    return done


def target(key):
    """What the bell and the phone open. A thread's target names its own first post."""
    return f"{key}:{key.split(':')[1]}" if key.startswith("board:") else key


def bring_back(now):
    """One email to a newer member whose first answer came while they were away."""
    from django.conf import settings
    from django.core.mail import EmailMessage

    from .push import path_for
    from .welcome_nudges import email_ready, stop_url
    if not email_ready():
        return 0
    sent, base = 0, getattr(settings, "FRONTEND_URL", "https://musicconnectz.net").rstrip("/")
    rows = AskWatch.objects.filter(answered_at__gte=now - timedelta(hours=48), answered_at__lte=now - timedelta(hours=1), closed=False,
                                   back_at__isnull=True, user__date_joined__gte=now - timedelta(days=BACK_DAYS)).select_related("user")
    for w in rows[:SCAN]:
        u = w.user
        if not AskWatch.objects.filter(pk=w.pk, back_at__isnull=True).update(back_at=now):
            continue
        seen = Membership.objects.filter(user=u).values_list("last_seen", flat=True).first()
        prefs = UserPreferences.objects.filter(user=u).first()
        ask = open_asks([w.key]).get(w.key)
        if not ask or not u.email or (seen and seen >= w.answered_at) or (prefs and not prefs.welcome_email):
            continue
        unsub, title = stop_url(u), (ask["title"] or "").strip()[:80]
        body = (f"Hi {u.username},\n\nSomebody answered you" + (f" on \"{title}\"" if title else "") + f". See what they said: {base}{path_for(target(w.key))}"
                f"\n\n—\nMusic ConnectZ\n\nThese are the getting-started emails for new members. Stop them: {unsub}\n")
        try:
            EmailMessage("Somebody answered you", body, to=[u.email],
                         headers={"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}).send(fail_silently=True)
            sent += 1
        except Exception:   # noqa: BLE001 - one bad address never stops the rest
            pass
    return sent


# ---- On the screen ----
class WaitingForMeView(APIView):
    """GET /api/economy/answers/next/ — who could use a first answer from you, best fit first. Empty until you've done something yourself:
    a brand new member has one thing to do, and it isn't this."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .opportunitiez import my_skills
        from .ratez import rating_reward
        from .welcome_reward import REWARD, _eligible
        me, now = request.user, timezone.now()
        if not (Post.everything.filter(author=me).exists() or me.take_scores.exists() or ItemRating.objects.filter(user=me).exists()):
            return Response({"waiting": []})
        keys = (AskWatch.objects.filter(answered_at__isnull=True, closed=False, posted_at__gte=now - timedelta(days=WATCH_DAYS))
                .exclude(user=me).exclude(user_id__in=blocked_user_ids(me)).order_by("-posted_at").values_list("key", flat=True)[:100])
        asks = open_asks(keys)
        minors, mine = minor_user_ids({a["user"].pk for a in asks.values()}), is_minor(me)
        crew, skills = credited(asks), my_skills(me)
        answered = first_answers(asks, crew)
        fit = [(k, a) for k, a in asks.items()
               if k not in answered and me.pk not in crew.get(k, ()) and (a["user"].pk in minors) == mine and (not a["needs"] or a["skills"] & skills)]
        new = now - timedelta(days=7)
        # Same skill, then new members, then whoever has waited longest.
        fit.sort(key=lambda f: (not (f[1]["skills"] & skills), f[1]["user"].date_joined < new, f[1]["at"]))
        rate = rating_reward(me)["amount"] if fit else 0
        out = []
        for k, a in fit[:5]:
            post = k.startswith("post:")
            out.append({"item": target(k), "username": a["user"].username, "title": (a["title"] or "")[:120], "kind": k.split(":")[0],
                        "new": a["user"].date_joined >= new, "since": a["at"],
                        "pays": {"energy": rate if post else 0, "spinaz": REWARD if post and _eligible(me, a["user"]) else 0}})
        return Response({"waiting": out})


class AnswersView(APIView):
    """GET /api/economy/answers/?days= — the owner's: does anybody answer, how fast, and who is still waiting."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner sees this."}, status=403)
        now = timezone.now()
        try:
            days = min(max(int(request.query_params.get("days") or 30), 1), 90)
        except ValueError:
            days = 30
        rows = list(AskWatch.objects.filter(posted_at__gte=now - timedelta(days=days), closed=False).select_related("user").order_by("posted_at"))
        asks = open_asks([w.key for w in rows])
        late = first_answers({k: asks[k] for k in (w.key for w in rows if not w.answered_at) if k in asks})
        when = {w.key: w.answered_at or late.get(w.key) for w in rows}
        day_old = [w for w in rows if w.posted_at <= now - timedelta(hours=OWNER_HOURS)]
        in_a_day = sum(1 for w in day_old if when[w.key] and when[w.key] <= w.posted_at + timedelta(hours=OWNER_HOURS))
        hours = [max(0.0, (when[w.key] - w.posted_at).total_seconds() / 3600) for w in rows if when[w.key]]
        return Response({
            "days": days, "asks": len(rows), "answered": len(hours), "median_hours": round(statistics.median(hours), 1) if hours else None,
            "day_old": len(day_old), "in_a_day": in_a_day, "pct": round(100 * in_a_day / len(day_old)) if day_old else None,
            "waiting": [{"item": target(w.key), "username": w.user.username, "title": (asks[w.key]["title"] or "")[:120], "asked": w.asked,
                         "hours": int((now - w.posted_at).total_seconds() // 3600)} for w in rows if not when[w.key] and w.key in asks][:20],
            "note": "Each member's newest post, thread and job, one of each a day. An answer is a rating, a comment, a reply or somebody putting "
                    "themselves forward. Your own aren't counted.",
        })
