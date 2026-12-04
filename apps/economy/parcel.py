"""Parcel Primate — a creator's newsletter to the people who follow them.

A campaign is composed like a post (subject + body) and sent to your audience
through up to three doors:
  • post    — one public PostZ from you, in the feed
  • message — a DM to each recipient, with an in-app notification
  • email   — an email to each recipient who ASKED for campaign email

The audience is your own follow graph — followers, fans or friends — never the
whole platform, and anybody blocked in either direction is left out.

What changed before this got a screen, because each was a way to turn a
newsletter into spam with our domain's name on it:

* **Email is opt-in, per recipient.** It used to email every follower's private
  address. Following somebody is consent to see their posts, not to get their
  mail, and the follower never gave the sender that address. So email goes
  only to members with `UserPreferences.campaign_email` on (default OFF) and
  notifications not switched off. The send screen states how many that is
  BEFORE you press send, so nobody discovers it on the receipt.
* **Every campaign email can be stopped from the email.** A signed one-click
  link (and List-Unsubscribe headers) turns it off without signing in. A mail
  with no way out is the definition of the thing spam filters exist for, and
  one sender doing it costs every member's mail its inbox.
* **How often is a ladder.** `catalog.PARCEL_PER_WEEK` — Free 1, Premium 7,
  StatZ 12 per rolling week — served with the form. Nothing capped it before:
  a member could DM 5,000 people in a loop.
* **The body answers to the tier's character limit**, like every other
  member-authored field.
* **Every send is kept** (`ParcelCampaign`), so the sender has a history, and
  the post it made is a link rather than a fact.

WAVE 1 — what Mailchimp has that this did not (scheduling, drafts, templates, a preview, results), and the
lines each one is held to:

* **A draft costs nothing.** Saving one never touches the weekly count. A SCHEDULED campaign holds its place in
  the count from the moment it is scheduled, so a member can never schedule more than their week allows and find
  out when it silently fails to go. `sent_at` is when it actually went; the count reads it.
* **"Scheduled" says how late it can be.** The send runs on the hourly cron (`send_scheduled_parcels`) and when the
  sender opens Parcel Primate after the time, so it goes out up to an hour after the time picked. The screen says
  that before the button, rather than promising a minute it cannot keep.
* **Results are clicks by PEOPLE, never opens.** An "open rate" needs a hidden tracking image in the email, which
  the privacy policy would have to disclose, and mail apps that block images or pre-load them make the number
  wrong either way. Links in the DMs and emails go through `parcel/c/<token>/`, which counts one click per person
  per link per door and redirects to the link the CAMPAIGN stored (the token is signed and names a row, so it can
  never be pointed somewhere else). The sender sees numbers, never who. Links in the public POST are left as
  typed and not counted: a redirect through our API host on a public post reads as spam, and the post has its own
  views in ViewZ. Mail security scanners can open email links before a person does; the screen says email clicks
  can read high for that reason.
* **Templates are the tier's count** (`TIER_LIMITS["parcel_templates"]`: 3 / 6 / 12). Over it a member keeps every
  template; only a new one is refused.
* **The preview is the server's own text**, built by the same functions the send uses, so what is previewed is
  what goes.

WAVE 2 — segments and an A/B subject line:

* **A segment is always a slice of your FOLLOWERS.** New followers (the last 30 days), followers who commented on
  your posts (the last 30 days), followers you have made a collab deal with. Following is the consent a campaign
  rests on, so a commenter or collaborator who does not follow you is not in any segment. Nothing is segmented by
  who clicked an earlier campaign: the sender would then be messaging exactly the people a click revealed, which is
  "who clicked" with an extra step, and the results promise numbers, never who.
* **A/B splits the DMs and emails, never the post.** Each recipient gets subject A or B by a hash of the campaign
  and their id (`variant_of`), so the split is about half and half, the same at send and at results time, and no
  per-person row is stored. The public post carries subject A. Free at every tier: it costs nothing to send.
* **The result never names a winner it cannot back.** People who clicked are counted per subject; a subject is
  called ahead only when each went to at least `AB_MIN_EACH` people and the difference clears a two-proportion test
  at 95% (`ab_verdict`). Otherwise it says "too few to tell" or "no clear difference", which is what those numbers
  are. Nothing is sent to the "winner" automatically.

WAVE 4 — merge fields and groups of followers:

* **A merge field is a fact the reader already shows.** `{username}` (their @handle), `{following_since}` (the month
  they followed you) and `{sender}` (your handle). Nothing else is offered, on purpose: a first name or a location is
  something a member shows under a visibility setting, and a sender who follows them has not been given leave to put
  it in a message with their name on. A field is filled in per reader at send time by `merge`, in DMs, emails and
  sequences, and the preview fills it in with a real reader so it is the send.
* **A public post has no single reader**, so a field that names one (`{username}`, `{following_since}`) cannot go
  in a campaign that includes the post — refused with the reason, never filled in with something made up.
  `{sender}` is fine there.
* **A field this does not know is refused at send, not sent as typed.** `{first_name}` reaching five thousand people
  with its braces on is the one mistake a merge field exists to prevent; a draft may hold it, a send may not.
* **A group is a list the sender picks by hand** (`ParcelGroup`, the tier's count: 3 / 6 / 12). It is a label only
  they see and the person is not told. It is an AUDIENCE and never a way round consent: only a current follower can
  be put in one, and a person is reached through it only while they still follow and no block stands, so it can
  only ever be narrower than "followers". Held and reachable are both shown, so a group that quietly shrank says so.
  Over the tier's count every group stays; only a new one is refused.
"""
import hashlib
import math
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import EmailMessage, get_connection
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.html import escape
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import PARCEL_PER_WEEK, TIER_LIMITS, over_char_limit
from .models import (
    CollabParticipant, Follow, Message, Notification, ParcelCampaign, ParcelClick, ParcelGroup, ParcelGroupMember,
    ParcelLink, ParcelSequence, ParcelTemplate, Post, SocialComment, UserPreferences, blocked_user_ids, membership_for,
)

User = get_user_model()

MAX_RECIPIENTS = 5000
AUDIENCES = ("followers", "fans", "friends", "new", "commenters", "collaborators")
SEGMENT_DAYS = 30
AUDIENCE_INFO = {
    "followers": ("Followers", "Everyone who follows you."),
    "fans": ("Fans", "Followers you don't follow back."),
    "friends": ("Friends", "Followers you follow back."),
    "new": ("New followers", f"Followers who started following you in the last {SEGMENT_DAYS} days."),
    "commenters": ("Commenters", f"Followers who commented on your posts in the last {SEGMENT_DAYS} days."),
    "collaborators": ("Collaborators", "Followers you've been on a collab deal with (any deal not cancelled)."),
}
AB_MIN_EACH = 30             # people each subject went to before a verdict is even tried
AB_NOTE = ("Half your DMs and emails get subject A, half get subject B (decided per person, at random but fixed). "
           "The public post carries subject A. Results count people who clicked a link for each — so put a link in. "
           f"A subject is only called ahead once each went to at least {AB_MIN_EACH} people and the gap is bigger "
           "than chance; nothing is sent to the winner for you.")
CHANNELS = ("post", "message", "email")
_SALT = "parcel-unsubscribe"
_CLICK_SALT = "parcel-click"
MAX_DRAFTS = 50              # not a tier number: a bound on rows, said when it is hit
MAX_LINKS = 20               # links counted per campaign; any after these are left as typed
MAX_BODY = 50_000            # what a draft may hold before the tier's limit is applied at send
SCHEDULE_MIN_MINUTES = 5
SCHEDULE_MAX_DAYS = 30
SCHEDULE_NOTE = ("Scheduled campaigns go out at the platform's hourly check after the time you pick — up to an hour "
                 "later — or as soon as you open Parcel Primate after it. A scheduled campaign holds its place in "
                 "this week's count from the moment you schedule it; a draft holds nothing.")
CLICKS_NOTE = ("Results count PEOPLE who clicked a link in your DM or email — once each, never who. Links in the "
               "public post aren't counted (it has views in ViewZ). Email security scanners can open links before "
               "a person does, so email clicks can read high. There is no open rate: that needs a hidden tracking "
               "image, and we don't put one in anybody's mail.")
URL_RE = re.compile(r"https?://[^\s<>\"'()\[\]]+[^\s<>\"'()\[\].,;:!?]")
_VIA = {"m": "message", "e": "email"}

MAX_GROUP_MEMBERS = 500      # the engine's bound on one list, not a tier number
MAX_GROUP_NAME = 40
FIELD_RE = re.compile(r"\{([a-z_]+)\}")
MERGE_FIELDS = {
    # key: (what it becomes, names one reader?)
    "username": ("The reader's @handle, as it is on their public profile.", True),
    "following_since": ("The month they started following you, e.g. March 2026.", True),
    "sender": ("Your own @handle.", False),
}
MERGE_NOTE = ("Fields are filled in for each reader when it goes out, in DMs and emails. Only these three are offered: "
              "a name or a place is something a member shows under their own settings, so it isn't ours to hand a "
              "sender. A public post has no single reader, so only {sender} works there.")
GROUPS_NOTE = ("A group is a list you pick by hand from your followers. Only you see it and nobody is told they're "
               "in one. It only ever reaches people who still follow you and haven't blocked either way, so it can "
               "be smaller than the list you built, and the screen says by how much.")


def _email_ready():
    return bool(getattr(settings, "EMAIL_HOST", ""))


def _base(request=None):
    """The address links in a campaign point at. A request knows its own host; the cron does not, so it reads the
    setting the rest of the platform uses for public API links."""
    if request is not None:
        return request.build_absolute_uri("/").rstrip("/")
    return getattr(settings, "API_PUBLIC_URL", "https://admin.musicconnectz.net").rstrip("/")


def _segments(user, only=None):
    """{audience: set of ids}. Every segment is a slice of the sender's followers, less anybody blocked either way.
    `only` names the audiences wanted, so a send reads one segment rather than all six."""
    want = set(only or AUDIENCES)
    following = set(Follow.objects.filter(follower=user).values_list("following_id", flat=True))
    since = timezone.now() - timedelta(days=SEGMENT_DAYS)
    rows = list(Follow.objects.filter(following=user).values_list("follower_id", "created_at"))
    followers = {f for f, _ in rows}
    out = {}
    if "followers" in want:
        out["followers"] = set(followers)
    if "fans" in want:
        out["fans"] = followers - following
    if "friends" in want:
        out["friends"] = followers & following
    if "new" in want:
        out["new"] = {f for f, at in rows if at and at >= since}
    if "commenters" in want:
        mine = set(Post.objects.filter(author=user).values_list("id", flat=True))
        who = set()
        if mine and followers:
            for uid, item in (SocialComment.objects.filter(created_at__gte=since, user_id__in=followers,
                                                           item_id__startswith="post:")
                              .values_list("user_id", "item_id")):
                try:
                    if int(item.split(":", 1)[1]) in mine:
                        who.add(uid)
                except (ValueError, IndexError):
                    continue
        out["commenters"] = who
    if "collaborators" in want:
        deals = CollabParticipant.objects.filter(user=user).exclude(deal__status="cancelled").values("deal_id")
        out["collaborators"] = set(CollabParticipant.objects.filter(deal_id__in=deals, user_id__in=followers)
                                   .values_list("user_id", flat=True)) if followers else set()
    drop = blocked_user_ids(user) | {user.id}
    return {k: v - drop for k, v in out.items()}


def _group_of(user, audience):
    """The sender's own group named by "group:<id>", or None. Another member's group is never found."""
    if not str(audience).startswith("group:"):
        return None
    try:
        gid = int(str(audience).split(":", 1)[1])
    except ValueError:
        return None
    return ParcelGroup.objects.filter(id=gid, user=user).first()


def valid_audience(user, audience):
    return audience in AUDIENCES or _group_of(user, audience) is not None


def _group_ids(user, group, followers=None):
    """Who a group reaches NOW: its members who still follow the owner, less anybody blocked either way."""
    held = set(ParcelGroupMember.objects.filter(group=group).values_list("member_id", flat=True))
    if followers is None:
        followers = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True))
    return (held & followers) - blocked_user_ids(user) - {user.id}


def _audience_ids(user, audience):
    if audience in AUDIENCES:
        return _segments(user, [audience])[audience]
    g = _group_of(user, audience)
    return _group_ids(user, g) if g else set()


def variant_of(campaign_id, uid):
    """"a" or "b" for this person on this campaign: a hash, so about half each, fixed, and nothing stored."""
    return "b" if hashlib.sha256(f"parcel-ab:{campaign_id}:{uid}".encode()).digest()[0] & 1 else "a"


def ab_verdict(sent_a, clicked_a, sent_b, clicked_b):
    """What the two subjects' numbers can honestly say. Two-proportion z-test, two-sided, 95%."""
    if min(sent_a, sent_b) < AB_MIN_EACH:
        return {"leader": None, "verdict": "too_few",
                "text": f"Too few to tell — each subject needs at least {AB_MIN_EACH} people."}
    pa, pb = clicked_a / sent_a, clicked_b / sent_b
    pool = (clicked_a + clicked_b) / (sent_a + sent_b)
    se = math.sqrt(pool * (1 - pool) * (1 / sent_a + 1 / sent_b)) if 0 < pool < 1 else 0
    if not se or abs(pa - pb) / se < 1.96:
        return {"leader": None, "verdict": "no_clear_difference",
                "text": "No clear difference — the gap is the size chance would make."}
    lead = "a" if pa > pb else "b"
    return {"leader": lead, "verdict": "ahead",
            "text": f"Subject {lead.upper()} is ahead, by more than chance would explain."}


def _audience_users(user, audience):
    return list(User.objects.filter(id__in=_audience_ids(user, audience))
                .select_related("onboarding_preferences")[:MAX_RECIPIENTS])


def _wants_email(u):
    """Asked for campaign email, hasn't silenced notifications, has an address."""
    if not (getattr(u, "email", "") or "").strip():
        return False
    try:
        p = u.onboarding_preferences
    except UserPreferences.DoesNotExist:
        return False
    return bool(p.campaign_email and p.notifications_enabled)


def _email_count(ids):
    return (UserPreferences.objects.filter(user_id__in=ids, campaign_email=True, notifications_enabled=True)
            .exclude(user__email="").count())


def quota_for(user):
    """Sends in the last seven days by when they WENT, plus every campaign waiting to go (it holds its place)."""
    tier = membership_for(user).tier
    per_week = PARCEL_PER_WEEK.get(tier, PARCEL_PER_WEEK["free"])
    since = timezone.now() - timedelta(days=7)
    sent = list(ParcelCampaign.objects.filter(sender=user, status="sent", sent_at__gte=since)
                .order_by("sent_at").values_list("sent_at", flat=True))
    waiting = ParcelCampaign.objects.filter(sender=user, status__in=("scheduled", "sending")).count()
    used = len(sent) + waiting
    left = max(0, per_week - used)
    # When the oldest send in the window ages out, one more opens up — said as
    # a time so "0 left" is never a dead end without a date on it.
    next_at = (sent[0] + timedelta(days=7)).isoformat() if not left and sent else None
    return {"tier": tier, "per_week": per_week, "used": used, "left": left, "next_at": next_at,
            "scheduled": waiting}


def template_limit(user):
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("parcel_templates")


def unsubscribe_token(user):
    return signing.dumps({"u": user.id}, salt=_SALT)


def unsubscribe_url(request, user):
    return f"{_base(request)}/api/economy/parcel/unsubscribe/?t={unsubscribe_token(user)}"


# ---- Merge fields -----------------------------------------------------------------------------------------------

def merge(text, sender, recipient=None, since=None):
    """`text` with each known field filled in. Fields that name a reader stay as typed when there is no reader
    (the public post), and a field this doesn't know is never touched."""
    def sub(m):
        k = m.group(1)
        if k == "sender":
            return sender.username
        if recipient is not None and k == "username":
            return recipient.username
        if recipient is not None and k == "following_since":
            return since.strftime("%B %Y") if since else "some time ago"
        return m.group(0)
    return FIELD_RE.sub(sub, text or "")


def merge_problem(subject, subject_b, body, channels):
    """A sentence for what stops a SEND, or None. Drafts are allowed to hold anything."""
    names = set(FIELD_RE.findall(" ".join((subject or "", subject_b or "", body or ""))))
    unknown = sorted(n for n in names if n not in MERGE_FIELDS)
    if unknown:
        return (f"{{{unknown[0]}}} isn't a field. The fields are "
                + ", ".join("{" + k + "}" for k in MERGE_FIELDS) + " — fix it or take the braces out.")
    personal = sorted(n for n in names if MERGE_FIELDS[n][1])
    if personal and "post" in (channels or []):
        return (f"{{{personal[0]}}} names one reader, and a public post has none. Untick the post to send it as DMs "
                "and emails, or take the field out.")
    return None


def sample_reader(user, audience):
    """A real reader of this audience to show the preview with, else a stand-in. Returns (reader, since, is_example)."""
    ids = sorted(_audience_ids(user, audience))[:1] if valid_audience(user, audience) else []
    if ids:
        r = User.objects.filter(id=ids[0]).first()
        if r is not None:
            f = Follow.objects.filter(follower=r, following=user).first()
            return r, (f.created_at if f else None), False
    from types import SimpleNamespace
    return SimpleNamespace(username="sam"), timezone.now(), True


# ---- The text each door sends: one place, so the preview is the send -------------------------------------------

def dm_text(subject, body):
    return f"📣 {subject}\n\n{body}".strip()


def email_text(sender, subject, body, unsub):
    return (f"{body or subject}\n\n"
            f"— @{sender.username}, on Music ConnectZ\n\n"
            f"You're getting this because you follow @{sender.username} and turned on "
            f"campaign email. Stop all campaign email with one click: {unsub}")


def links_in(body):
    """The distinct http(s) links in a body, in order, at most MAX_LINKS."""
    out = []
    for m in URL_RE.finditer(body or ""):
        u = m.group(0)
        if "{" in u:        # a link with a field in it is different for every reader, so there is nothing to count
            continue
        if u not in out and len(u) <= 2000:
            out.append(u)
        if len(out) >= MAX_LINKS:
            break
    return out


def click_token(link_id, uid, via):
    return signing.Signer(salt=_CLICK_SALT).sign(f"{link_id}.{uid}.{via[0]}")


def tracked(text, rows, uid, via, base):
    """`text` with each counted link swapped for its click address for this recipient and door."""
    by_url = {r.url: r for r in rows}
    if not by_url:
        return text

    def swap(m):
        r = by_url.get(m.group(0))
        return f"{base}/api/economy/parcel/c/{click_token(r.id, uid, via)}/" if r else m.group(0)
    return URL_RE.sub(swap, text)


# ---- Sending ------------------------------------------------------------------------------------------------------

def deliver(c, request=None):
    """Send a campaign row through its doors. The row's subject, body, audience and channels are what go."""
    me = c.sender
    base = _base(request)
    recipients = _audience_users(me, c.audience)
    since = dict(Follow.objects.filter(following=me, follower_id__in=[r.id for r in recipients])
                 .values_list("follower_id", "created_at"))
    channels = [x for x in CHANNELS if x in (c.channels or [])]
    out = {"recipients": len(recipients), "posted": 0, "messaged": 0, "emailed": 0, "email_ready": _email_ready()}
    rows = [ParcelLink.objects.create(campaign=c, idx=i, url=u) for i, u in enumerate(links_in(c.body))]

    if "post" in channels:
        c.post = Post.objects.create(author=me, title=merge(c.subject, me), description=merge(c.body, me),
                                     media_type="campaign", visibility="public")
        out["posted"] = 1
        out["post"] = {"id": c.post.id, "url": f"/p/{c.post.id}"}

    ab = bool(c.subject_b) and ("message" in channels or "email" in channels)
    subj = (lambda uid: c.subject_b if variant_of(c.id, uid) == "b" else c.subject) if ab else (lambda uid: c.subject)
    if ab:
        c.variant_counts = {"a": sum(1 for r in recipients if variant_of(c.id, r.id) == "a"),
                            "b": sum(1 for r in recipients if variant_of(c.id, r.id) == "b")}
        out["variant_counts"] = c.variant_counts

    if "message" in channels and recipients:
        Message.objects.bulk_create([
            Message(sender=me, recipient=r, body=tracked(
                dm_text(merge(subj(r.id), me, r, since.get(r.id)), merge(c.body, me, r, since.get(r.id))),
                rows, r.id, "message", base))
            for r in recipients])
        # One insert for every notification rather than one per recipient.
        Notification.objects.bulk_create([
            Notification(user=r, actor=me, kind="message",
                         text=f"📣 {merge(subj(r.id), me, r, since.get(r.id))}"[:280]) for r in recipients
        ])
        out["messaged"] = len(recipients)

    if "email" in channels:
        targets = [r for r in recipients if _wants_email(r)]
        out["email_eligible"] = len(targets)
        if not _email_ready():
            out["email_note"] = "Email isn't switched on for the platform yet. Your post and DMs still went out."
        elif targets:
            out["emailed"] = _send_emails(request, me, subj, c.body, targets, rows, base, since)

    c.recipients, c.messaged, c.emailed = len(recipients), out["messaged"], out["emailed"]
    c.status, c.sent_at, c.fail_note = "sent", timezone.now(), ""
    c.save()
    return out


def _send_emails(request, sender, subject, body, targets, rows=(), base=None, since=None):
    """`subject` is the subject line, or a function of the recipient's id when the campaign has an A/B subject."""
    subject_for = subject if callable(subject) else (lambda uid: subject)
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None)
    base = base or _base(request)
    sent = 0
    try:
        conn = get_connection(fail_silently=True)
        msgs = []
        for r in targets:
            unsub = unsubscribe_url(request, r)
            at = (since or {}).get(r.id)
            s = merge(subject_for(r.id), sender, r, at)
            text = tracked(email_text(sender, s, merge(body, sender, r, at), unsub), rows, r.id, "email", base)
            msgs.append(EmailMessage(subject=s, body=text, from_email=from_email, to=[r.email],
                                     headers={"List-Unsubscribe": f"<{unsub}>",
                                              "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}))
        sent = conn.send_messages(msgs) or 0
    except Exception:
        sent = 0
    return sent


def send_due(user=None, now=None):
    """Send every scheduled campaign whose time has come. Claimed with a conditional update so the cron and a
    sender's own page load can never send one twice. A send that throws goes back to a draft and says so."""
    now = now or timezone.now()
    qs = ParcelCampaign.objects.filter(status="scheduled", send_at__lte=now)
    if user is not None:
        qs = qs.filter(sender=user)
    done = 0
    for cid in list(qs.values_list("id", flat=True)[:200]):
        if not ParcelCampaign.objects.filter(id=cid, status="scheduled").update(status="sending"):
            continue
        c = ParcelCampaign.objects.select_related("sender").get(id=cid)
        try:
            deliver(c)
            done += 1
        except Exception as e:  # noqa: BLE001 — one bad send must not stop the others
            ParcelCampaign.objects.filter(id=cid).update(
                status="draft", fail_note=(f"It didn't go out at its time ({type(e).__name__}). Nothing was sent; "
                                           "it's back in your drafts — send it or schedule it again.")[:200])
            Notification.objects.create(user=c.sender, kind="message",
                                        text=f"📣 “{c.subject}” didn't go out at its time — it's back in your drafts."[:280])
    return done


# ---- What a campaign looks like on screen --------------------------------------------------------------------------

def results_for(campaigns):
    """{campaign id: {people, via, links}} for SENT campaigns, in two queries however many."""
    ids = [c.id for c in campaigns if c.status == "sent"]
    if not ids:
        return {}
    links = {}
    for l in ParcelLink.objects.filter(campaign_id__in=ids):
        links.setdefault(l.campaign_id, []).append(l)
    clicks = list(ParcelClick.objects.filter(link__campaign_id__in=ids)
                  .values_list("link__campaign_id", "link_id", "recipient_id", "via"))
    by_id = {c.id: c for c in campaigns}
    out = {}
    for cid in ids:
        mine = [x for x in clicks if x[0] == cid]
        out[cid] = {
            "people": len({x[2] for x in mine}),
            "via": {v: len({x[2] for x in mine if x[3] == v}) for v in ("message", "email")},
            "links": [{"url": l.url, "people": len({x[2] for x in mine if x[1] == l.id})} for l in links.get(cid, [])],
        }
        c = by_id[cid]
        vc = c.variant_counts or {}
        if c.subject_b and vc:
            clicked = {"a": set(), "b": set()}
            for x in mine:
                clicked[variant_of(cid, x[2])].add(x[2])
            sent = {k: int(vc.get(k) or 0) for k in ("a", "b")}
            out[cid]["ab"] = {
                "variants": [{"key": k, "subject": c.subject if k == "a" else c.subject_b, "sent": sent[k],
                              "people": len(clicked[k]),
                              "pct": round(100 * len(clicked[k]) / sent[k], 1) if sent[k] else None}
                             for k in ("a", "b")],
                **ab_verdict(sent["a"], len(clicked["a"]), sent["b"], len(clicked["b"])),
            }
    return out


def _campaign_dict(c, results=None):
    d = {
        "id": c.id, "subject": c.subject, "subject_b": c.subject_b, "body": c.body, "audience": c.audience,
        "channels": c.channels, "recipients": c.recipients, "messaged": c.messaged,
        "emailed": c.emailed, "created_at": c.created_at,
        "post": {"id": c.post_id, "url": f"/p/{c.post_id}"} if c.post_id else None,
        "status": c.status, "send_at": c.send_at, "sent_at": c.sent_at, "fail_note": c.fail_note,
    }
    if c.status == "sent":
        d["results"] = (results or {}).get(c.id, {"people": 0, "via": {"message": 0, "email": 0}, "links": []})
    return d


def _template_dict(t):
    return {"id": t.id, "name": t.name, "subject": t.subject, "body": t.body, "updated_at": t.updated_at}


def _subject_b(d, subject):
    """The B subject, or "" — one that only repeats A is not a test."""
    b = str(d.get("subject_b", "") or "").strip()[:160]
    return "" if b == subject else b


def _fields(d):
    """Subject, body, audience and channels from a request, cleaned the same way for every action."""
    subject = str(d.get("subject", "")).strip()[:160]
    body = str(d.get("body", "")).strip()[:MAX_BODY]
    audience = str(d.get("audience", "followers")).lower()
    channels = d.get("channels") or ["post"]
    if not isinstance(channels, (list, tuple)):
        channels = [channels]
    return subject, body, audience, [c for c in CHANNELS if c in channels]


def _bad(msg, **extra):
    return Response({"detail": msg, **extra}, status=status.HTTP_400_BAD_REQUEST)


class ParcelCampaignView(APIView):
    """GET: who each audience reaches and through which door, the weekly count, drafts, scheduled sends, past sends
    with their results, templates. POST: send now (default), save a draft, or schedule one — new, or an existing
    draft / scheduled campaign named by `id`."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        send_due(user=me)
        segs = _segments(me)
        audiences = {a: min(len(segs[a]), MAX_RECIPIENTS) for a in AUDIENCES}
        reach = {a: {"people": audiences[a],
                     "email": _email_count(sorted(segs[a])[:MAX_RECIPIENTS])}
                 for a in AUDIENCES}
        groups = groups_payload(me, followers=segs["followers"])
        for g in groups:
            audiences[g["key"]] = g["reachable"]
            reach[g["key"]] = {"people": g["reachable"], "email": g["email"]}
        history = list(ParcelCampaign.objects.filter(sender=me, status="sent").order_by("-sent_at")[:20])
        res = results_for(history)
        waiting = ParcelCampaign.objects.filter(sender=me, status__in=("scheduled", "sending")).order_by("send_at")
        drafts = ParcelCampaign.objects.filter(sender=me, status="draft").order_by("-created_at")[:MAX_DRAFTS]
        templates = ParcelTemplate.objects.filter(user=me)
        return Response({
            # `audiences` keeps the shape it shipped with; `reach` is the
            # per-door breakdown the send screen states before you press it.
            "audiences": audiences,
            "reach": reach,
            "audience_info": [{"key": a, "label": AUDIENCE_INFO[a][0], "what": AUDIENCE_INFO[a][1]} for a in AUDIENCES],
            "ab_note": AB_NOTE,
            "groups": groups,
            "group_limit": group_limit(me),
            "groups_note": GROUPS_NOTE,
            "merge_fields": merge_fields_info(),
            "merge_note": MERGE_NOTE,
            "email_ready": _email_ready(),
            "max_recipients": MAX_RECIPIENTS,
            "quota": quota_for(me),
            "history": [_campaign_dict(c, res) for c in history],
            "scheduled": [_campaign_dict(c) for c in waiting],
            "drafts": [_campaign_dict(c) for c in drafts],
            "templates": [_template_dict(t) for t in templates],
            "template_limit": template_limit(me),
            "schedule_note": SCHEDULE_NOTE,
            "schedule_window": {"min_minutes": SCHEDULE_MIN_MINUTES, "max_days": SCHEDULE_MAX_DAYS},
            "clicks_note": CLICKS_NOTE,
            "email_rule": "Email only reaches followers who turned on campaign email "
                          "in their settings. Everyone else gets your post and DM.",
        })

    def post(self, request):
        me = request.user
        d = request.data or {}
        action = str(d.get("action", "send")).lower()
        if action not in ("send", "draft", "schedule"):
            return _bad("action must be send, draft or schedule")
        subject, body, audience, channels = _fields(d)
        subject_b = _subject_b(d, subject)
        row = None
        if d.get("id"):
            row = ParcelCampaign.objects.filter(id=d.get("id"), sender=me, status__in=("draft", "scheduled")).first()
            if row is None:
                return Response({"detail": "That campaign isn't a draft or scheduled send of yours any more."},
                                status=status.HTTP_404_NOT_FOUND)
        if not valid_audience(me, audience):
            return _bad(f"audience must be one of {list(AUDIENCES)}, or one of your groups")

        if action == "draft":
            if not (subject or body):
                return _bad("Write a subject or some words first — an empty draft isn't worth keeping.")
            if row is None and ParcelCampaign.objects.filter(sender=me, status="draft").count() >= MAX_DRAFTS:
                return _bad(f"You have {MAX_DRAFTS} drafts. Send or delete one to keep another.")
            row = row or ParcelCampaign(sender=me)
            row.subject, row.body, row.audience, row.channels = subject, body, audience, channels or ["post"]
            row.subject_b = subject_b
            row.status, row.send_at, row.sent_at = "draft", None, None
            row.save()
            return Response({"campaign": _campaign_dict(row), "quota": quota_for(me)}, status=status.HTTP_201_CREATED)

        if not subject:
            return _bad("subject required")
        if not channels:
            return _bad("pick at least one channel: post | message | email")
        if subject_b and not ({"message", "email"} & set(channels)):
            return _bad("An A/B subject splits the DMs and emails — the post has one title. Add DM or email, or "
                        "clear subject B.")
        problem = merge_problem(subject, subject_b, body, channels)
        if problem:
            return _bad(problem)
        tier = membership_for(me).tier
        cap = over_char_limit(body, tier)
        if cap:
            return _bad(f"That campaign is over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                        char_limit=cap)

        send_at = None
        if action == "schedule":
            send_at = parse_datetime(str(d.get("send_at", "")))
            if send_at is None or timezone.is_naive(send_at):
                return _bad("Pick a date and time to send it (with your time zone).")
            now = timezone.now()
            if send_at < now + timedelta(minutes=SCHEDULE_MIN_MINUTES):
                return _bad(f"Pick a time at least {SCHEDULE_MIN_MINUTES} minutes from now — or send it now.")
            if send_at > now + timedelta(days=SCHEDULE_MAX_DAYS):
                return _bad(f"A campaign can be scheduled up to {SCHEDULE_MAX_DAYS} days ahead.")

        # A row already scheduled holds its own place in the count, so moving it doesn't need a second one.
        q = quota_for(me)
        holds_place = row is not None and row.status == "scheduled"
        if q["left"] <= 0 and not holds_place:
            return Response({
                "detail": f"You've used {q['used']} of your {q['per_week']} campaign{'s' if q['per_week'] != 1 else ''} "
                          f"this week{' (scheduled ones count)' if q['scheduled'] else ''}. Save it as a draft — "
                          "a draft holds nothing.",
                "quota": q,
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)

        row = row or ParcelCampaign(sender=me)
        row.subject, row.body, row.audience, row.channels = subject, body, audience, channels
        row.subject_b, row.fail_note = subject_b, ""
        if action == "schedule":
            row.status, row.send_at = "scheduled", send_at
            row.save()
            return Response({"campaign": _campaign_dict(row), "quota": quota_for(me), "schedule_note": SCHEDULE_NOTE},
                            status=status.HTTP_201_CREATED)

        row.status, row.send_at = "sending", None
        row.save()
        try:
            out = deliver(row, request)
        except Exception:  # noqa: BLE001 — never leave a row "sending" and holding a place in the count
            ParcelCampaign.objects.filter(id=row.id).update(
                status="draft", fail_note="It didn't finish sending. It's in your drafts — check who got it before sending again.")
            return Response({"detail": "Something went wrong while sending. It's saved in your drafts.",
                             "quota": quota_for(me)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        out["campaign"] = _campaign_dict(row, results_for([row]))
        out["quota"] = quota_for(me)
        return Response(out, status=status.HTTP_201_CREATED)


class ParcelCampaignDetailView(APIView):
    """DELETE a draft or a scheduled send (a scheduled one is cancelled and frees its place). POST
    {action: "unschedule"} puts a scheduled send back in the drafts. A sent campaign is history and stays."""

    permission_classes = [IsAuthenticated]

    def _row(self, request, pk):
        return ParcelCampaign.objects.filter(id=pk, sender=request.user, status__in=("draft", "scheduled")).first()

    def delete(self, request, pk):
        row = self._row(request, pk)
        if row is None:
            return Response({"detail": "Only a draft or a scheduled send can be deleted."}, status=status.HTTP_404_NOT_FOUND)
        row.delete()
        return Response({"quota": quota_for(request.user)})

    def post(self, request, pk):
        row = self._row(request, pk)
        if row is None or (request.data or {}).get("action") != "unschedule" or row.status != "scheduled":
            return Response({"detail": "Only a scheduled send can go back to the drafts."}, status=status.HTTP_400_BAD_REQUEST)
        ParcelCampaign.objects.filter(id=row.id, status="scheduled").update(status="draft", send_at=None)
        row.refresh_from_db()
        return Response({"campaign": _campaign_dict(row), "quota": quota_for(request.user)})


class ParcelPreviewView(APIView):
    """POST: exactly what each door would send, built by the functions the send uses. Free; nothing is kept."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        me = request.user
        subject, body, audience, channels = _fields(request.data or {})
        subject = subject or "(no subject yet)"
        subject_b = _subject_b(request.data or {}, subject)
        cap = over_char_limit(body, membership_for(me).tier)
        reader, since, example = sample_reader(me, audience)
        fill = lambda t: merge(t, me, reader, since)  # noqa: E731
        out = {"channels": channels, "links": links_in(body),
               "char_limit": cap or None,
               "people": min(len(_audience_ids(me, audience)), MAX_RECIPIENTS) if valid_audience(me, audience) else 0,
               "reader": {"username": reader.username, "example": example}}
        problem = merge_problem(subject, subject_b, body, channels)
        if problem:
            out["problem"] = problem
        if "post" in channels:
            out["post"] = {"title": merge(subject, me), "description": merge(body, me)}
        if "message" in channels:
            out["message"] = dm_text(fill(subject), fill(body))
            if subject_b:
                out["message_b"] = dm_text(fill(subject_b), fill(body))
        if "email" in channels:
            out["email"] = {"subject": fill(subject),
                            "text": email_text(me, fill(subject), fill(body), "(a one-click stop link, unique to each reader)")}
            if subject_b:
                out["email_b"] = {"subject": fill(subject_b),
                                  "text": email_text(me, fill(subject_b), fill(body),
                                                     "(a one-click stop link, unique to each reader)")}
        if subject_b:
            out["ab"] = {"subject_b": subject_b, "note": AB_NOTE}
        if out["links"]:
            out["links_note"] = (f"{len(out['links'])} link{'s' if len(out['links']) != 1 else ''} will be counted in the "
                                 "DMs and emails (each one goes through our address, then straight on to yours).")
        return Response(out)


class ParcelTemplateView(APIView):
    """GET your templates and how many you may keep; POST {name, subject, body} saves (the same name updates it);
    DELETE ?id= removes one."""

    permission_classes = [IsAuthenticated]

    def _payload(self, user, **extra):
        return {"templates": [_template_dict(t) for t in ParcelTemplate.objects.filter(user=user)],
                "template_limit": template_limit(user), **extra}

    def get(self, request):
        return Response(self._payload(request.user))

    def post(self, request):
        me = request.user
        d = request.data or {}
        name = str(d.get("name", "")).strip()[:60]
        subject = str(d.get("subject", "")).strip()[:160]
        body = str(d.get("body", "")).strip()[:MAX_BODY]
        if not name:
            return _bad("Give the template a name.")
        if not (subject or body):
            return _bad("A template needs a subject or some words.")
        existing = ParcelTemplate.objects.filter(user=me, name=name).first()
        limit = template_limit(me)
        if existing is None and limit is not None and ParcelTemplate.objects.filter(user=me).count() >= limit:
            return Response({"detail": f"Your plan keeps {limit} template{'s' if limit != 1 else ''}. Save over one of "
                                       "them, delete one, or upgrade in MembershipZ for more.",
                             "template_limit": limit}, status=status.HTTP_403_FORBIDDEN)
        t = existing or ParcelTemplate(user=me, name=name)
        t.subject, t.body = subject, body
        t.save()
        return Response(self._payload(me, saved=_template_dict(t), updated=existing is not None),
                        status=status.HTTP_201_CREATED)

    def delete(self, request):
        ParcelTemplate.objects.filter(user=request.user, id=request.query_params.get("id") or 0).delete()
        return Response(self._payload(request.user))


def group_limit(user):
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("parcel_groups")


def merge_fields_info():
    return [{"key": k, "token": "{" + k + "}", "what": v[0], "names_a_reader": v[1]} for k, v in MERGE_FIELDS.items()]


def groups_payload(user, followers=None):
    """Every group of the sender's, with how many it HOLDS and how many it reaches now (still following, no block)."""
    groups = list(ParcelGroup.objects.filter(user=user))
    if not groups:
        return []
    if followers is None:
        followers = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True))
    drop = blocked_user_ids(user) | {user.id}
    held = {}
    for gid, mid in ParcelGroupMember.objects.filter(group__in=groups).values_list("group_id", "member_id"):
        held.setdefault(gid, set()).add(mid)
    out = []
    for g in groups:
        h = held.get(g.id, set())
        reach = (h & followers) - drop
        out.append({"id": g.id, "key": f"group:{g.id}", "name": g.name, "held": len(h), "reachable": len(reach),
                    "email": _email_count(sorted(reach)[:MAX_RECIPIENTS]) if reach else 0})
    return out


def _group_dict(user, g):
    followers = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True))
    drop = blocked_user_ids(user) | {user.id}
    rows = list(ParcelGroupMember.objects.filter(group=g).select_related("member").order_by("member__username"))
    members = [{"username": r.member.username, "reachable": r.member_id in followers and r.member_id not in drop}
               for r in rows]
    return {"id": g.id, "key": f"group:{g.id}", "name": g.name, "held": len(members),
            "reachable": sum(1 for m in members if m["reachable"]), "members": members}


def _names(raw):
    out = []
    for x in raw if isinstance(raw, (list, tuple)) else []:
        x = str(x).strip().lstrip("@")[:150]
        if x and x.lower() not in [y.lower() for y in out]:
            out.append(x)
    return out[:1000]    # a bound on one request's work; what a group may HOLD is MAX_GROUP_MEMBERS, said when hit


class ParcelFollowersView(APIView):
    """GET ?q= — your own followers, to pick from for a group. Only followers are ever offered, so a group can never
    be built from somebody who has not chosen to follow you."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        q = str(request.query_params.get("q", "")).strip().lstrip("@")[:40]
        ids = set(Follow.objects.filter(following=me).values_list("follower_id", flat=True)) - blocked_user_ids(me)
        qs = User.objects.filter(id__in=ids)
        if q:
            qs = qs.filter(username__icontains=q)
        return Response({"followers": list(qs.order_by("username").values_list("username", flat=True)[:20]),
                         "total": len(ids)})


class ParcelGroupView(APIView):
    """GET your groups and the plan's count; POST {name, add: [usernames]} makes one."""
    permission_classes = [IsAuthenticated]

    def _payload(self, user, **extra):
        return {"groups": groups_payload(user), "group_limit": group_limit(user), "groups_note": GROUPS_NOTE,
                "max_members": MAX_GROUP_MEMBERS, **extra}

    def get(self, request):
        return Response(self._payload(request.user))

    def post(self, request):
        me, d = request.user, request.data or {}
        name = str(d.get("name", "")).strip()[:MAX_GROUP_NAME]
        if not name:
            return _bad("Give the group a name.")
        if ParcelGroup.objects.filter(user=me, name=name).exists():
            return _bad("You already have a group with that name.")
        limit = group_limit(me)
        if limit is not None and ParcelGroup.objects.filter(user=me).count() >= limit:
            return Response({"detail": f"Your plan keeps {limit} group{'s' if limit != 1 else ''}. Delete one, or upgrade "
                                       "in MembershipZ for more — every group you have stays.",
                             "group_limit": limit}, status=status.HTTP_403_FORBIDDEN)
        g = ParcelGroup.objects.create(user=me, name=name)
        refused = _add_members(me, g, _names(d.get("add")))
        return Response(self._payload(me, group=_group_dict(me, g), refused=refused), status=status.HTTP_201_CREATED)


def _add_members(user, group, names):
    """Add followers by username. Returns the names that could not be added; a non-follower and a blocked person
    read the same."""
    if not names:
        return []
    followers = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True)) - blocked_user_ids(user)
    q = Q()
    for n in names:
        q |= Q(username__iexact=n)
    found = {u.username.lower(): u for u in User.objects.filter(id__in=followers).filter(q)}
    have = ParcelGroupMember.objects.filter(group=group).count()
    refused = []
    for n in names:
        u = found.get(n.lower())
        if u is None:
            refused.append(n)
            continue
        if ParcelGroupMember.objects.filter(group=group, member=u).exists():
            continue
        if have >= MAX_GROUP_MEMBERS:
            refused.append(n)
            continue
        ParcelGroupMember.objects.create(group=group, member=u)
        have += 1
    return refused


class ParcelGroupDetailView(APIView):
    """GET one group with its members; PATCH {name?, add?: [...], remove?: [...]}; DELETE it."""
    permission_classes = [IsAuthenticated]

    def _row(self, request, pk):
        return ParcelGroup.objects.filter(id=pk, user=request.user).first()

    def get(self, request, pk):
        g = self._row(request, pk)
        if g is None:
            return Response({"detail": "That isn't one of your groups."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"group": _group_dict(request.user, g), "max_members": MAX_GROUP_MEMBERS})

    def patch(self, request, pk):
        me, d = request.user, request.data or {}
        g = self._row(request, pk)
        if g is None:
            return Response({"detail": "That isn't one of your groups."}, status=status.HTTP_404_NOT_FOUND)
        if "name" in d:
            name = str(d.get("name", "")).strip()[:MAX_GROUP_NAME]
            if not name:
                return _bad("Give the group a name.")
            if ParcelGroup.objects.filter(user=me, name=name).exclude(id=g.id).exists():
                return _bad("You already have a group with that name.")
            g.name = name
            g.save(update_fields=["name"])
        gone = _names(d.get("remove"))
        if gone:
            for r in ParcelGroupMember.objects.filter(group=g).select_related("member"):
                if r.member.username.lower() in {n.lower() for n in gone}:
                    r.delete()
        refused = _add_members(me, g, _names(d.get("add")))
        return Response({"group": _group_dict(me, g), "refused": refused, "groups": groups_payload(me),
                         "max_members": MAX_GROUP_MEMBERS})

    def delete(self, request, pk):
        g = self._row(request, pk)
        if g is None:
            return Response({"detail": "That isn't one of your groups."}, status=status.HTTP_404_NOT_FOUND)
        g.delete()
        return Response({"groups": groups_payload(request.user), "group_limit": group_limit(request.user)})


# ---- Wave 5: reports and exports. Counts of people, never who; nothing here writes or spends. ----

REPORT_DAYS = (7, 30, 90)
REPORT_DEFAULT_DAYS = 30
REPORT_CAMPAIGN_CAP = 50        # rows listed on the screen; the export carries every one in the window up to EXPORT_CAP
EXPORT_CAP = 500
BEST_MIN_REACHED = 30           # people a campaign must have reached before it may be named "best"
REPORT_NOTE = ("These are counts of people, never who. A click is a person opening a link in your DM or email, once "
               "each. There is no open rate (that needs a hidden tracking image) and links in the public post are "
               "not counted. Dates are the server's (UTC).")
BEST_NOTE = (f"Named only from campaigns that reached at least {BEST_MIN_REACHED} people and carried a link. It is "
             "which one was clicked most, not which was best written: a link people want and a subject line people "
             "like are different things, and one send is not a trend.")
FOLLOW_NOTE = ("Gained is followers whose follow is dated in the window. Followers who left are not recorded, so "
               "nothing here is a net figure, and a new follower is never credited to a campaign.")
REPORT_COST = "Free — reading your results spends nothing and sends nothing."


def _window(raw):
    """(days or None for 'all', since datetime or None). Anything unreadable is the default."""
    if str(raw or "").lower() == "all":
        return None, None
    try:
        days = int(raw)
    except (TypeError, ValueError):
        days = REPORT_DEFAULT_DAYS
    if days not in REPORT_DAYS:
        days = REPORT_DEFAULT_DAYS
    return days, timezone.now() - timedelta(days=days)


def _reached(c):
    """People the DMs and emails reached. A DM goes to the whole audience and an email only to some of it, so the
    larger of the two is how many different people had a link put in front of them."""
    return max(c.messaged or 0, c.emailed or 0)


def _audience_names(user, campaigns):
    names = {}
    gids = {int(c.audience.split(":", 1)[1]) for c in campaigns
            if c.audience.startswith("group:") and c.audience.split(":", 1)[1].isdigit()}
    found = dict(ParcelGroup.objects.filter(user=user, id__in=gids).values_list("id", "name")) if gids else {}
    for c in campaigns:
        a = c.audience
        if a in AUDIENCE_INFO:
            names[a] = AUDIENCE_INFO[a][0]
        elif a.startswith("group:"):
            gid = int(a.split(":", 1)[1]) if a.split(":", 1)[1].isdigit() else 0
            names[a] = f"Group: {found[gid]}" if gid in found else "A group (since deleted)"
        else:
            names[a] = a
    return names


def _row(c, res, names):
    reached = _reached(c)
    links = res.get("links", [])
    tracked = bool(links) and reached > 0
    clicked = res.get("people", 0)
    doors = [d for d in CHANNELS if d in (c.channels or [])]
    return {
        "id": c.id, "subject": c.subject, "sent_at": c.sent_at, "audience": c.audience,
        "audience_label": names.get(c.audience, c.audience), "doors": doors,
        "reached": reached, "messaged": c.messaged, "emailed": c.emailed, "posted": bool(c.post_id),
        "tracked": tracked, "clicked": clicked if tracked else 0,
        # None, never 0: no link, or nobody reached, is an empty measurement and not a bad one.
        "pct": round(100 * clicked / reached, 1) if tracked else None,
        "links": [{"url": l["url"], "people": l["people"]} for l in links],
        "ab": res.get("ab"),
        "open_in": {"tab": "parcel", "target": "parcel-compose"},
    }


def _buckets(rows, days, now):
    """Daily buckets for a week, weekly for longer; oldest first, every bucket present so a quiet week is a zero
    you can see and not a gap."""
    unit = "day" if days == 7 else "week"
    step = 1 if unit == "day" else 7
    n = 7 if unit == "day" else math.ceil(days / 7)
    today = now.date()
    out = [{"start": (today - timedelta(days=step * (n - 1 - i))).isoformat(),
            "campaigns": 0, "reached": 0, "clicked": 0} for i in range(n)]
    for r in rows:
        age = (today - r["sent_at"].date()).days
        i = n - 1 - age // step
        if 0 <= i < n:
            out[i]["campaigns"] += 1
            out[i]["reached"] += r["reached"]
            out[i]["clicked"] += r["clicked"]
    return unit, out


def _report(user, days_raw=None, now=None):
    now = now or timezone.now()
    days, since = _window(days_raw)
    qs = ParcelCampaign.objects.filter(sender=user, status="sent")
    if since is not None:
        qs = qs.filter(sent_at__gte=since)
    camps = list(qs.order_by("-sent_at")[:EXPORT_CAP])
    res = results_for(camps)
    names = _audience_names(user, camps)
    rows = [_row(c, res.get(c.id, {}), names) for c in camps]
    tracked = [r for r in rows if r["tracked"]]
    t_reached = sum(r["reached"] for r in tracked)
    t_clicked = sum(r["clicked"] for r in tracked)
    distinct = (ParcelClick.objects.filter(link__campaign__in=camps).values("recipient_id").distinct().count()
                if camps else 0)
    best = None
    eligible = [r for r in tracked if r["reached"] >= BEST_MIN_REACHED]
    if eligible:
        top = max(eligible, key=lambda r: (r["pct"], r["clicked"]))
        best = {"id": top["id"], "subject": top["subject"], "pct": top["pct"], "clicked": top["clicked"],
                "reached": top["reached"],
                "line": f"“{top['subject']}” — {top['clicked']} of {top['reached']} people clicked ({top['pct']}%)."}
    out = {
        "days": days, "options": list(REPORT_DAYS), "all": days is None, "since": since,
        "totals": {
            "campaigns": len(rows), "with_links": len(tracked),
            "messaged": sum(r["messaged"] for r in rows), "emailed": sum(r["emailed"] for r in rows),
            "posted": sum(1 for r in rows if r["posted"]),
            "reached": t_reached, "clicked": t_clicked, "distinct_clicked": distinct,
            "pct": round(100 * t_clicked / t_reached, 1) if t_reached else None,
        },
        "best": best, "best_note": BEST_NOTE,
        "campaigns": rows[:REPORT_CAMPAIGN_CAP], "more": max(0, len(rows) - REPORT_CAMPAIGN_CAP),
        "note": REPORT_NOTE, "cost": REPORT_COST,
        "exports": [{"format": "csv", "label": "Spreadsheet (.csv)"}, {"format": "json", "label": "Data (.json)"}],
        "export_note": f"One row per sent campaign in this window, up to {EXPORT_CAP}. Counts only: no names, no "
                       "addresses. Free.",
    }
    if days is not None:
        out["unit"], out["buckets"] = _buckets(rows, days, now)
        f = Follow.objects.filter(following=user, created_at__gte=since).count()
    else:
        f = None
    out["followers"] = {"now": Follow.objects.filter(following=user).count(), "gained": f, "note": FOLLOW_NOTE}
    from .parcel_sequences import stats_for  # lazy: that module imports this one
    seqs = list(ParcelSequence.objects.filter(user=user))
    st = stats_for(seqs)
    out["sequences"] = {
        "count": len(seqs), "on": sum(1 for s in seqs if s.enabled),
        "enrolled": sum(v["enrolled"] for v in st.values()),
        "sent": sum(sum(v["sent"].values()) for v in st.values()),
        "note": "All time, not just this window: a sequence runs for as long as it is on.",
    }
    return out, rows


def report_for(user, days_raw=None, now=None):
    return _report(user, days_raw, now)[0]


def export_rows(rows):
    out = []
    for r in rows:
        out.append({
            "id": r["id"], "sent_at": r["sent_at"].isoformat() if r["sent_at"] else "",
            "subject": r["subject"], "audience": r["audience_label"], "doors": " + ".join(r["doors"]),
            "reached": r["reached"], "messaged": r["messaged"], "emailed": r["emailed"],
            "people_clicked": r["clicked"] if r["tracked"] else "",
            "click_pct": "" if r["pct"] is None else r["pct"],
            "links": " | ".join(f"{l['url']} ({l['people']})" for l in r["links"]),
        })
    return out


class ParcelReportView(APIView):
    """GET your results over a window: totals, a bucket per day or week, each campaign, the one clicked most (a fact,
    not a score), followers gained and sequence counts. Free; counts of people and never who."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        send_due(user=request.user)
        return Response(report_for(request.user, request.query_params.get("days")))


class ParcelExportView(APIView):
    """GET a file of the same campaigns: {filename, content_type, text}. The screen makes the file (a plain link
    cannot carry the login header). Own campaigns only, counts only, and a cell that would run as a formula is made a
    literal."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        import csv
        import io
        import json
        from .takescorez import _csv_safe
        # `file`, not `format`: DRF reads ?format= itself and answers 404 to any renderer it does not have (csv).
        fmt = (request.query_params.get("file") or "csv").lower()
        if fmt not in ("csv", "json"):
            return _bad("Pick csv or json.")
        rep, all_rows = _report(request.user, request.query_params.get("days"))
        rows = export_rows(all_rows)
        stamp = timezone.now().strftime("%Y-%m-%d")
        span = "all" if rep["all"] else f"{rep['days']}d"
        name = f"parcel-primate-{span}-{stamp}"
        if fmt == "json":
            return Response({"filename": f"{name}.json", "content_type": "application/json", "count": len(rows),
                             "text": json.dumps(rows, indent=2, default=str)})
        cols = ["id", "sent_at", "subject", "audience", "doors", "reached", "messaged", "emailed",
                "people_clicked", "click_pct", "links"]
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: _csv_safe(r.get(k, "")) for k in cols})
        return Response({"filename": f"{name}.csv", "content_type": "text/csv", "count": len(rows),
                         "text": out.getvalue()})


class ParcelClickView(APIView):
    """A link in a campaign DM or email. Counts the click (once per person, link and door) and goes on to the link the
    campaign stored. The token is signed and names a stored row, so it cannot be made to point anywhere else."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        try:
            lid, uid, v = signing.Signer(salt=_CLICK_SALT).unsign(token).split(".")
            link = ParcelLink.objects.get(id=int(lid))
        except (signing.BadSignature, ValueError, ParcelLink.DoesNotExist):
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=404)
        try:
            if User.objects.filter(id=int(uid)).exists() and v in _VIA:
                ParcelClick.objects.get_or_create(link=link, recipient_id=int(uid), via=_VIA[v])
        except Exception:  # noqa: BLE001 — a count must never stand between somebody and the link
            pass
        return HttpResponseRedirect(link.url)


class ParcelEmailPrefView(APIView):
    """GET/POST /api/economy/parcel/email-pref/ — your own campaign-email switch."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        p, _ = UserPreferences.objects.get_or_create(user=request.user)
        return Response({"campaign_email": p.campaign_email, "has_email": bool(request.user.email)})

    def post(self, request):
        p, _ = UserPreferences.objects.get_or_create(user=request.user)
        p.campaign_email = bool(request.data.get("campaign_email"))
        p.save(update_fields=["campaign_email", "updated_at"])
        return Response({"campaign_email": p.campaign_email, "has_email": bool(request.user.email)})


_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Music ConnectZ email</title><style>body{{font-family:system-ui,sans-serif;background:#07060d;color:#eee;
display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0;padding:16px}}main{{max-width:420px}}
button{{background:#22d3ee;color:#000;border:0;border-radius:8px;padding:10px 16px;font-weight:700;cursor:pointer}}</style>
</head><body><main><h1>Music ConnectZ</h1>{body}</main></body></html>"""


class ParcelUnsubscribeView(APIView):
    """The link in every campaign email. No sign-in needed.

    GET shows a button and changes nothing — mail scanners open links, and a
    stop that fired on a scanner's visit would unsubscribe people who never
    asked to. POST (the button, or a mail client's one-click) turns it off.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def _user(self, request):
        t = request.query_params.get("t") or (request.data or {}).get("t") or ""
        try:
            uid = signing.loads(t, salt=_SALT)["u"]
        except (signing.BadSignature, KeyError, TypeError):
            return None
        return User.objects.filter(pk=uid).first()

    def get(self, request):
        u = self._user(request)
        if not u:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        t = escape(request.query_params.get("t", ""))
        return HttpResponse(_PAGE.format(body=(
            f"<p>Stop all campaign email to @{escape(u.username)}?</p>"
            f'<form method="post"><input type="hidden" name="t" value="{t}"><button type="submit">Stop campaign email</button></form>'
            "<p style='opacity:.6;font-size:13px'>Messages and notifications in the app aren't affected.</p>")))

    def post(self, request):
        u = self._user(request)
        if not u:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        p, _ = UserPreferences.objects.get_or_create(user=u)
        if p.campaign_email:
            p.campaign_email = False
            p.save(update_fields=["campaign_email", "updated_at"])
        return HttpResponse(_PAGE.format(body=(
            "<p>Done — no more campaign email. You can turn it back on in Parcel Primate any time.</p>")))
