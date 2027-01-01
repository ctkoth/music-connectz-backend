"""Reminders for members who joined and have not yet found their feet.

The largest leak in FunnelZ is not the front door, it is people who join and then do not know what to do. So an account in its first
two weeks that has not finished getting started gets, at most, one in-app (and push, if they allowed it) reminder every 12 hours at most, naming the
next real step in the order OnboardZ shows it: persona, a first score, a first post, three ratings, then one "come back" note.

Rules, each one there so a reminder is a favour and not a nag:
- **A step is read from the rows it leaves**, never from the screen: personas on the profile, a `TakeScore`, a `Post`, `ItemRating`s.
- **Each step is said at most twice** (`item_id` = `welcome:<step>:<tab>`, the second no sooner than 48 hours later), and never two
  within 12 hours, so a member hears at most a handful of things in their first two weeks and nothing after day 14.
- **Not while they are here**: a member seen in the last `ACTIVE_HOURS` is skipped (they are already looking), and nobody gets one in
  their first `QUIET_HOURS` (the welcome is the app itself).
- **A persona reminder outlasts the rest** (`PERSONA_DAYS`, six months, one a fortnight after week two): it is what the suggested apps and everything else are chosen from, so a member
  who never added one is still told, and nothing else is repeated after day 14.
- **Everyone is told when somebody joins** (`tell_members_of_new_members`, bell only, once per new member, with a Say-hi button) and the owner is
  reminded a day later to write to anybody who has done nothing yet (`remind_owner_to_greet`, a Message button).
- **The owner is told when somebody joins** (`tell_owner_of_new_members`), with a button to FunnelZ's per-member path.
- **After the basics, the optional parts of a profile** (`ASPECTS`: PersonaliteZ, languages, nationalities, birthday, religion, politics,
  preferences, substances, HealthZ; the last three sensitive ones are adult-only and never emailed), one at a time, each said ONCE, a day apart, up to day 30, and only for what is still empty. Optional is said out loud, and a
  sensitive one never claims a privacy setting the code does not have. Skipping is a complete answer: it is never asked twice.
- **Email, in addition to the bell** (`_emit`): the same reminder by email where mail is set up, the member has an address and has not
  stopped it (`welcome_email`, one-click link in every message). Religion, politics and health are never emailed.
- **It never pays and never costs.** It only points (`item_id` is the tab). A member who has finished onboarding gets nothing.
- Muting is the member's: the push kind is in `push.KINDS`, so Notification settings can switch it off, and push respects quiet hours.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

KIND = "welcome"
WINDOW_DAYS = 14          # the getting-started steps
PROFILE_DAYS = 30         # the optional profile aspects, said once each and more gently (a day apart)
ASPECT_GAP_HOURS = 24
PERSONA_DAYS = 183       # a member with no persona is reminded of it for six months (Corey), not two weeks: everything else is built on it
PERSONA_EVERY_DAYS = 14  # after the first two weeks, no more than one persona reminder per fortnight
PERSONA_MAX = 14
QUIET_HOURS = 20
ACTIVE_HOURS = 3
GAP_HOURS = 12           # was a day; frequent enough to bring people back, with the push kind mutable
MAX_PER_STEP = 2         # a step is said at most twice, the second time no sooner than REPEAT_HOURS later
REPEAT_HOURS = 48

# (step, text, tab the reminder points at). The order is OnboardZ's: persona first.
STEPS = (
    ("persona", "Pick your PersonaZ — it is how people find you, and we will suggest the apps that fit what you play.", "profilez"),
    ("score", "Get your first score: record or upload 8–15 seconds and the AI coach tells you what worked and what to fix. Free.", "singz"),
    ("post", "Put something up: a post gets ratings from real members, and every rating you give earns ⚡.", "postz"),
    ("rate", "Rate three posts — it is the quickest way to be noticed back, and it earns ⚡.", "postz"),
    ("return", "Still here? Open OnboardZ for a short list of what to do next — each step names its price and its payoff first.", "onboardz"),
)


# Optional aspects of a profile, asked after the getting-started steps and each said ONCE. Sensitive ones say plainly that they are optional,
# and never claim a privacy setting the code does not have (religion is members-visible by default; politics is private by default).
ASPECTS = (
    ("personality", "Optional: set your PersonalitieZ — four letters, neither side better. It is how people who think like you can find you.", "profilez"),
    ("languages", "Optional: add your LanguageZ — the languages you speak — so people you can actually talk to can find you.", "profilez"),
    ("nationalities", "Optional: add your NationalitieZ — where you are from. It is one of the filters people search by.", "profilez"),
    ("sign", "Optional: set your birthday. It sets your ZodiacZ, and each sign has bonus 🍥 waiting on an action you already do.", "profilez"),
    ("religion", "Optional: pick your ReligionZ, if you want to. You choose what to pick and who sees it (Who can see what, in ProfileZ). Leave it blank and nothing changes.", "profilez"),
    ("politics", "Optional: pick your PoliticZ stance, if you want to. It is private until you choose who may see it, and a search cannot reveal it.", "profilez"),
    ("preferences", "Optional: set your PreferenceZ — who you are attracted to — if you want to. It only ever filters who you see and who can find you, you choose who sees it, and it is shown to adults only.", "profilez"),
    ("substances", "Optional: set your SubstanceZ — how often you use anything, or that you are sober by choice — if you want to. You choose who sees it, and it is shown to adults only. It never moves a rating.", "profilez"),
    ("health", "Optional: open HealthZ to see what it tracks (sleep, conditions) before adding anything. Nothing there is a score.", "healthz"),
)


# ---- Email, in addition to the bell ------------------------------------------------------------------------------------------------
# Corey: email members as well. It follows the same rules as the notification (the same step, the same cadence, nothing extra) and adds:
#  - only where mail is really set up (EMAIL_HOST, like every other email here) and the member has an address;
#  - `UserPreferences.welcome_email` (ON by default, getting-started messages from the service itself) with a one-click unsubscribe link
#    and List-Unsubscribe headers in every message; GET on the link asks, POST stops (mail scanners open links);
#  - the sensitive aspects (religion, politics, health) are NEVER emailed: an inbox is shared, forwarded and synced in ways a bell is not.
NO_EMAIL = {"religion", "politics", "health", "preferences", "substances"}
ADULT_ONLY = {"preferences", "substances"}      # the platform shows these to adults only, so a known minor is never even asked
_SALT = "welcome-stop"


def stop_token(user):
    from django.core import signing
    return signing.dumps({"u": user.pk}, salt=_SALT)


def stop_user(token):
    from django.core import signing
    try:
        uid = signing.loads(token or "", salt=_SALT)["u"]
    except (signing.BadSignature, KeyError, TypeError):
        return None
    return get_user_model().objects.filter(pk=uid).first()


def stop_url(user):
    from django.conf import settings
    base = (getattr(settings, "API_PUBLIC_URL", "") or getattr(settings, "FRONTEND_URL", "")).rstrip("/")
    return f"{base}/api/economy/welcome/stop/?t={stop_token(user)}"


def email_ready():
    from django.conf import settings
    return bool(getattr(settings, "EMAIL_HOST", ""))


def email_for(user, step_key, text, tab):
    """Build the email for one reminder: (subject, body, headers). The body is plain text with one link to where the step is done."""
    from django.conf import settings
    base = getattr(settings, "FRONTEND_URL", "https://musicconnectz.net").rstrip("/")
    path = "/" + tab.rstrip("z") if tab.endswith("z") else "/" + tab
    unsub = stop_url(user)
    body = (f"Hi {user.username},\n\n{text}\n\nOpen it: {base}{path}\n\n—\nMusic ConnectZ\n\n"
            f"These are the getting-started reminders for new members. Stop them: {unsub}\n")
    return text.split(" — ")[0].split(":")[0][:80], body, {"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def _emit(u, step, key):
    """The bell notification, and the email beside it where allowed. Returns True (a notification was made)."""
    from .models import Notification, UserPreferences
    Notification.objects.create(user=u, kind=KIND, text=step[1], item_id=f"{key}:{step[2]}")
    try:
        name = key.split(":")[1]
        if name in NO_EMAIL or not u.email or not email_ready():
            return True
        prefs = UserPreferences.objects.filter(user=u).first()
        if prefs is not None and not prefs.welcome_email:
            return True
        from django.core.mail import EmailMessage
        subject, body, headers = email_for(u, name, step[1], step[2])
        EmailMessage(subject, body, to=[u.email], headers=headers).send(fail_silently=True)
    except Exception:
        pass                      # a failed email never undoes the notification
    return True


LABELS = {"personality": "PersonalitieZ", "languages": "LanguageZ", "nationalities": "NationalitieZ", "sign": "Birthday (ZodiacZ)",
          "religion": "ReligionZ", "politics": "PoliticZ", "preferences": "PreferenceZ", "substances": "SubstanceZ", "health": "HealthZ"}


# The rest of ProfileZ, for the checklist and OnboardZ's steps only. These are never sent as reminders: ASPECTS above are.
BASICS = (
    ("photo", "Profile picture", "Add a photo or a logo, so people know it's you."),
    ("bio", "Bio", "Say what you make and who you want to work with."),
    ("details", "Headline, genres and gear", "A few lines people search by. Fill in any of them."),
    ("links", "Links", "Add where else people can hear or see your work."),
    ("seeking", "What I Need", "Say what help you're looking for, and it shows on your profile."),
)


def checklist(user):
    """Every optional profile aspect with whether it is filled, read from the profile's own columns. A known minor is not shown the adult-only
    ones at all. Nothing here is a score or required: `done` is a fact, and the text says what each is and that it is optional."""
    from .healthz import has_condition
    from .models import is_minor, profile_for
    p = profile_for(user)
    have = {
        "personality": bool(p.personality), "languages": bool(p.languages), "nationalities": bool(p.nationalities),
        "sign": bool(p.sign), "religion": bool(p.religion), "politics": bool(p.politics),
        "preferences": bool(p.attracted_to) or bool(p.asexual), "substances": bool(p.substances) or bool(p.sober),
        "health": has_condition(user),
    }
    minor = is_minor(user)
    rows = [{"key": k, "label": LABELS[k], "done": have[k], "text": t.replace("Optional: ", "", 1), "tab": tab}
            for k, t, tab in ASPECTS if not (k in ADULT_ONLY and minor)]
    basics = {"photo": bool(p.avatar), "bio": bool((p.bio or "").strip()), "links": bool(p.links), "seeking": bool((p.seeking or {}).get("active")),
              "details": bool(p.headline or p.genres or p.influences or p.gear)}
    rows = [{"key": k, "label": label, "done": basics[k], "text": t, "tab": "profilez"} for k, label, t in BASICS] + rows
    return {"items": rows, "done": sum(r["done"] for r in rows), "total": len(rows),
            "note": "All optional. Each says who can see it, and none of it is a score."}


def next_aspect(user, said=()):
    """The first optional profile aspect not filled in and not already mentioned, or None. Read from the profile's own columns."""
    from .healthz import has_condition
    from .models import profile_for
    p = profile_for(user)
    have = {
        "personality": bool(p.personality), "languages": bool(p.languages), "nationalities": bool(p.nationalities),
        "sign": bool(p.sign), "religion": bool(p.religion), "politics": bool(p.politics),
        "preferences": bool(p.attracted_to) or bool(p.asexual), "substances": bool(p.substances) or bool(p.sober),
        "health": has_condition(user),
    }
    from .models import is_minor
    minor = is_minor(user)
    for a in ASPECTS:
        if a[0] in ADULT_ONLY and minor:
            continue
        if not have[a[0]] and f"welcome:{a[0]}:" not in {x[:len(f"welcome:{a[0]}:")] for x in said}:
            return a
    return None


def next_step(user):
    """The first step this member has not done, or None when they are set. Read from rows, in OnboardZ's order."""
    from .models import ItemRating, Post, onboarding_progress, profile_for
    p = profile_for(user)
    if not (p.personas or []):
        return STEPS[0]
    prog = onboarding_progress(user)
    if not prog["score"]:
        return STEPS[1]
    if not prog["post"]:
        return STEPS[2]
    if prog["ratings"] < prog["ratings_needed"]:
        return STEPS[3]
    return None


def run_due(now=None):
    """Send what is due. Returns how many reminders were made. Idempotent: a second run the same hour finds the gap taken."""
    from .models import Membership, Notification, profile_for
    now = now or timezone.now()
    User = get_user_model()
    qs = User.objects.filter(date_joined__lte=now - timedelta(hours=QUIET_HOURS),
                             date_joined__gte=now - timedelta(days=PERSONA_DAYS), is_active=True)
    sent = 0
    for u in qs:
        p = profile_for(u)
        m = Membership.objects.filter(user=u).first()
        if m and m.last_seen and m.last_seen >= now - timedelta(hours=ACTIVE_HOURS):
            continue
        mine = Notification.objects.filter(user=u, kind=KIND)
        if mine.filter(created_at__gte=now - timedelta(hours=GAP_HOURS)).exists():
            continue
        age_days = (now - u.date_joined).days
        said = list(mine.values_list("item_id", flat=True))
        times = lambda k: sum(1 for x in said if x.startswith(f"welcome:{k}:"))
        if age_days > WINDOW_DAYS:
            # Past the getting-started fortnight only the persona is still asked for (and the optional aspects until PROFILE_DAYS).
            if not (p.personas or []):
                said_p = mine.filter(item_id__startswith="welcome:persona:")
                last_p = said_p.order_by("-created_at").first()
                if said_p.count() < PERSONA_MAX and (not last_p or last_p.created_at <= now - timedelta(days=PERSONA_EVERY_DAYS)):
                    _emit(u, STEPS[0], "welcome:persona")
                    sent += 1
                continue
            step = None
        else:
            step = next_step(u)
        aspect = False
        if step is None or (step[0] == "return" and age_days < 4):
            if age_days > PROFILE_DAYS:
                continue
            # Getting started is done (or has been said enough): gently ask about the optional parts of a profile, one at a time.
            last = mine.order_by("-created_at").first()
            if last and last.created_at >= now - timedelta(hours=ASPECT_GAP_HOURS):
                continue
            step = next_aspect(u, said)
            aspect = True
            if step is None:
                continue
        if not aspect:
            n = times(step[0])
            if n >= 1:
                last = mine.filter(item_id__startswith=f"welcome:{step[0]}:").order_by("-created_at").first().created_at
                again = n < MAX_PER_STEP and last <= now - timedelta(hours=REPEAT_HOURS)
                if not again:
                    nxt = [x for x in STEPS if STEPS.index(x) > STEPS.index(step) and x[0] != "return" and times(x[0]) == 0]
                    if not nxt:
                        continue
                    step = nxt[0]
        key = f"welcome:{step[0]}"
        _emit(u, step, key)
        sent += 1
    return sent


def tell_owner_of_new_members(now=None):
    """The owner is told when somebody joins, with a button to where that member goes (FunnelZ). One note an hour at most, naming up to five.
    Returns how many notes were made."""
    from .models import Notification
    from .views import platform_owner
    now = now or timezone.now()
    owner = platform_owner()
    if not owner:
        return 0
    User = get_user_model()
    new = list(User.objects.filter(date_joined__gte=now - timedelta(hours=1), date_joined__lt=now).exclude(pk=owner.pk).order_by("date_joined"))
    if not new:
        return 0
    key = "funnel:" + str(max(u.pk for u in new))
    if Notification.objects.filter(user=owner, kind=KIND, item_id=key).exists():
        return 0
    names = ", ".join(f"@{u.username}" for u in new[:5]) + (f" +{len(new) - 5} more" if len(new) > 5 else "")
    Notification.objects.create(user=owner, kind=KIND, text=f"{len(new)} new member{'s' if len(new) != 1 else ''}: {names}. See where they go.", item_id=key)
    return 1


def tell_members_of_new_members(now=None):
    """Tell the members already here that somebody new has joined, with the button to say hi (Corey: notifications for new joins, with
    reminders to communicate with them). In the bell only (push for this kind is off by default), once per new member, batched so a busy hour is
    one line per recipient naming up to three, never across the age wall or a block (`recipients`). Returns how many notes were made."""
    from .models import Notification
    from .newpost_notify import recipients
    now = now or timezone.now()
    User = get_user_model()
    new = [u for u in User.objects.filter(date_joined__gte=now - timedelta(hours=24), date_joined__lte=now - timedelta(minutes=10), is_active=True)
           .order_by("date_joined") if not Notification.objects.filter(kind=KIND, item_id=f"member:{u.username}").exists()]
    made = 0
    for u in new:
        text = f"@{u.username} just joined — say hi, a welcome is the best reason to stay."
        rows = [Notification(user_id=i, actor=u, kind=KIND, text=text, item_id=f"member:{u.username}") for i in recipients(u)]
        Notification.objects.bulk_create(rows, batch_size=200)
        made += len(rows)
        if not rows:   # nobody to tell: still mark it done, or every run would try again
            Notification.objects.create(user=u, actor=u, kind=KIND, text="Welcome to Music ConnectZ.", item_id=f"member:{u.username}", read=True)
    return made


def remind_owner_to_greet(now=None):
    """The owner is reminded, a day after somebody joins, to write to those who have done nothing yet: no score, no post. One note per member."""
    from .models import Notification, Post
    from .views import platform_owner
    now = now or timezone.now()
    owner = platform_owner()
    if not owner:
        return 0
    User = get_user_model()
    made = 0
    for u in User.objects.filter(date_joined__gte=now - timedelta(hours=48), date_joined__lte=now - timedelta(hours=20), is_active=True).exclude(pk=owner.pk):
        if Notification.objects.filter(user=owner, kind=KIND, item_id=f"dm:{u.username}").exists():
            continue
        if u.take_scores.exists() or Post.objects.filter(author=u).exists():
            continue
        Notification.objects.create(user=owner, actor=u, kind=KIND, item_id=f"dm:{u.username}",
                                    text=f"@{u.username} joined yesterday and has not done anything yet — a message from you may be what gets them started.")
        made += 1
    return made
