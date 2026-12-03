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
"""
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import EmailMessage, get_connection
from django.db.models import Count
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
    Follow, Message, Notification, ParcelCampaign, ParcelClick, ParcelLink, ParcelTemplate, Post,
    UserPreferences, blocked_user_ids, membership_for,
)

User = get_user_model()

MAX_RECIPIENTS = 5000
AUDIENCES = ("followers", "fans", "friends")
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


def _email_ready():
    return bool(getattr(settings, "EMAIL_HOST", ""))


def _base(request=None):
    """The address links in a campaign point at. A request knows its own host; the cron does not, so it reads the
    setting the rest of the platform uses for public API links."""
    if request is not None:
        return request.build_absolute_uri("/").rstrip("/")
    return getattr(settings, "API_PUBLIC_URL", "https://admin.musicconnectz.net").rstrip("/")


def _audience_ids(user, audience):
    following = set(Follow.objects.filter(follower=user).values_list("following_id", flat=True))
    followers = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True))
    ids = {"followers": followers, "fans": followers - following,
           "friends": followers & following}.get(audience, set())
    return ids - blocked_user_ids(user) - {user.id}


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
    channels = [x for x in CHANNELS if x in (c.channels or [])]
    out = {"recipients": len(recipients), "posted": 0, "messaged": 0, "emailed": 0, "email_ready": _email_ready()}
    rows = [ParcelLink.objects.create(campaign=c, idx=i, url=u) for i, u in enumerate(links_in(c.body))]

    if "post" in channels:
        c.post = Post.objects.create(author=me, title=c.subject, description=c.body,
                                     media_type="campaign", visibility="public")
        out["posted"] = 1
        out["post"] = {"id": c.post.id, "url": f"/p/{c.post.id}"}

    if "message" in channels and recipients:
        text = dm_text(c.subject, c.body)
        Message.objects.bulk_create([Message(sender=me, recipient=r, body=tracked(text, rows, r.id, "message", base))
                                     for r in recipients])
        # One insert for every notification rather than one per recipient.
        Notification.objects.bulk_create([
            Notification(user=r, actor=me, kind="message", text=f"📣 {c.subject}"[:280]) for r in recipients
        ])
        out["messaged"] = len(recipients)

    if "email" in channels:
        targets = [r for r in recipients if _wants_email(r)]
        out["email_eligible"] = len(targets)
        if not _email_ready():
            out["email_note"] = "Email isn't switched on for the platform yet. Your post and DMs still went out."
        elif targets:
            out["emailed"] = _send_emails(request, me, c.subject, c.body, targets, rows, base)

    c.recipients, c.messaged, c.emailed = len(recipients), out["messaged"], out["emailed"]
    c.status, c.sent_at, c.fail_note = "sent", timezone.now(), ""
    c.save()
    return out


def _send_emails(request, sender, subject, body, targets, rows=(), base=None):
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None)
    base = base or _base(request)
    sent = 0
    try:
        conn = get_connection(fail_silently=True)
        msgs = []
        for r in targets:
            unsub = unsubscribe_url(request, r)
            text = tracked(email_text(sender, subject, body, unsub), rows, r.id, "email", base)
            msgs.append(EmailMessage(subject=subject, body=text, from_email=from_email, to=[r.email],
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
    out = {}
    for cid in ids:
        mine = [x for x in clicks if x[0] == cid]
        out[cid] = {
            "people": len({x[2] for x in mine}),
            "via": {v: len({x[2] for x in mine if x[3] == v}) for v in ("message", "email")},
            "links": [{"url": l.url, "people": len({x[2] for x in mine if x[1] == l.id})} for l in links.get(cid, [])],
        }
    return out


def _campaign_dict(c, results=None):
    d = {
        "id": c.id, "subject": c.subject, "body": c.body, "audience": c.audience,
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
        audiences = {}
        for a in AUDIENCES:
            ids = _audience_ids(me, a)
            n = min(len(ids), MAX_RECIPIENTS)
            audiences[a] = n
        reach = {a: {"people": audiences[a],
                     "email": _email_count(list(_audience_ids(me, a))[:MAX_RECIPIENTS])}
                 for a in AUDIENCES}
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
        row = None
        if d.get("id"):
            row = ParcelCampaign.objects.filter(id=d.get("id"), sender=me, status__in=("draft", "scheduled")).first()
            if row is None:
                return Response({"detail": "That campaign isn't a draft or scheduled send of yours any more."},
                                status=status.HTTP_404_NOT_FOUND)
        if audience not in AUDIENCES:
            return _bad(f"audience must be one of {list(AUDIENCES)}")

        if action == "draft":
            if not (subject or body):
                return _bad("Write a subject or some words first — an empty draft isn't worth keeping.")
            if row is None and ParcelCampaign.objects.filter(sender=me, status="draft").count() >= MAX_DRAFTS:
                return _bad(f"You have {MAX_DRAFTS} drafts. Send or delete one to keep another.")
            row = row or ParcelCampaign(sender=me)
            row.subject, row.body, row.audience, row.channels = subject, body, audience, channels or ["post"]
            row.status, row.send_at, row.sent_at = "draft", None, None
            row.save()
            return Response({"campaign": _campaign_dict(row), "quota": quota_for(me)}, status=status.HTTP_201_CREATED)

        if not subject:
            return _bad("subject required")
        if not channels:
            return _bad("pick at least one channel: post | message | email")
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
        row.fail_note = ""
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
        cap = over_char_limit(body, membership_for(me).tier)
        out = {"channels": channels, "links": links_in(body),
               "char_limit": cap or None,
               "people": min(len(_audience_ids(me, audience)), MAX_RECIPIENTS) if audience in AUDIENCES else 0}
        if "post" in channels:
            out["post"] = {"title": subject, "description": body}
        if "message" in channels:
            out["message"] = dm_text(subject, body)
        if "email" in channels:
            out["email"] = {"subject": subject,
                            "text": email_text(me, subject, body, "(a one-click stop link, unique to each reader)")}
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
