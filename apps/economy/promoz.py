"""Promote a post: a budget of 🍥 that moves to real listeners, only for things the platform saw happen.

RepostExchange's idea is that attention is a currency: you spend credits to have people hear your
track and earn credits by hearing theirs. What it cannot do is check that the repost happened, so its
credits are a promise. Here the same exchange runs on actions this platform records itself.

WHAT PAYS (and nothing else does)
---------------------------------
* a LISTEN: 30 seconds of real playback (`ListenProgress` for a file, `EmbedPlay.counted` for a
  SoundCloud embed, both clamped to the wall clock): 1 🍥;
* a COMMENT of at least COMMENT_MIN_CHARS characters: 2 🍥.

Once each per member per campaign. **A rating is NOT paid.** It was in the first sketch and it is out
on purpose: a median of five outside ratings moves a track's royalty by up to 50%, so paying for
ratings would let a promoter buy their own royalty factor. The 1 ⚡ a rating already earns stays.

MONEY: A TRANSFER, NEVER A MINT
-------------------------------
The promoter's budget leaves their wallet when the campaign starts (`spend_spinaz`, conditional, so
two presses cannot overspend) and every payout comes out of THAT budget, by a conditional decrement of
`left`. Nothing is created: the 🍥 a listener earns is one a promoter put in. What is not spent comes
back when the campaign ends (stopped, spent or past PROMO_DAYS), and when the post is deleted.

WHO IS PAID
-----------
Never the author or anyone credited, never somebody on the other side of the age wall
(`may_contact`), never a member outside the campaign's genres or RequirementZ (exclusive, the
`gates.py` rule). A member earns at most PROMO_DAILY_EARN_CAP 🍥 a day from campaigns, and at most
PROMO_PER_IP_DAY paid actions from one address per campaign a day (a ceiling sized for a shared
carrier address, not a one-per-address rule). Failures are swallowed by `on_action`: a listen or a
comment must succeed whether or not it paid.

THE PRICE IS ON THE BUTTON
--------------------------
`GET postz/<id>/promote/` says what a budget buys before it is spent; a listener sees what a post
pays on its own card (`promo` on the post) before they press play. A refused start costs nothing.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .clientip import client_ip
from .models import (Post, PromoCampaign, PromoPayout, award_spinaz, can_view_post, may_contact,
                     owns_post, profile_for, spend_spinaz, wallet_for)

PAY = {"listen": 1, "comment": 2}
COMMENT_MIN_CHARS = 20
PROMO_MIN_BUDGET = 100
PROMO_MAX_BUDGET = 2000
PROMO_DAYS = 14
PROMO_DAILY_EARN_CAP = 40
PROMO_PER_IP_DAY = 5
MAX_GENRES = 5

NOTE = ("A budget of 🍥 you put in, paid out to members who listen for 30 seconds or leave a real comment on this post. "
        "Nothing is created: they earn what you put in, and what is not spent comes back to you. "
        "Ratings are never paid, so the score on your track stays honest.")

# The same rule, worded for the member who EARNS from a campaign (the open list reads this, not NOTE).
EARN_NOTE = ("Promoters put a budget of 🍥 behind a track; you are paid out of it when you listen for 30 seconds or leave a "
             "real comment, once each per track. Nothing is created from thin air, and ratings are never paid.")


def _now():
    return timezone.now()


def _label(kind):
    return "listening for 30 seconds" if kind == "listen" else f"a comment of {COMMENT_MIN_CHARS}+ characters"


# ---- ending a campaign: the one place a budget comes back --------------------------------------

def close(campaign, why="stopped"):
    """End an active campaign and hand back what is left. Idempotent: only the press that flips the
    status refunds, and a payout racing it fails its own conditional update, so nothing is paid out
    after a refund and nothing is refunded twice. Returns the 🍥 returned (0 if it was already over)."""
    flipped = PromoCampaign.objects.filter(pk=campaign.pk, status=PromoCampaign.ACTIVE).update(
        status=why, ended_at=_now())
    if not flipped:
        return 0
    left = PromoCampaign.objects.values_list("left", flat=True).get(pk=campaign.pk)
    if left:
        PromoCampaign.objects.filter(pk=campaign.pk).update(left=0)
        try:
            award_spinaz(campaign.owner, left, f"Promote: unspent budget back ({campaign.post_title()[:60]})",
                         app_key="postz", target=f"post:{campaign.post_id}")
        except Exception:
            pass
    return left


def _expired(c):
    return c.status == PromoCampaign.ACTIVE and c.ends_at <= _now()


def sweep(owner):
    """Close the owner's campaigns that ran out of days. Called when they look, so there is no cron."""
    for c in PromoCampaign.objects.filter(owner=owner, status=PromoCampaign.ACTIVE, ends_at__lte=_now()):
        close(c, PromoCampaign.ENDED)


# ---- who may earn ----------------------------------------------------------------------------

def _eligibility(c, user, genres, metrics):
    """(ok, why) for this member on this campaign. `why` is a sentence the screen shows as it is."""
    from . import gates
    if not user or not user.is_authenticated:
        return False, "Sign in to earn from this."
    if c.owner_id == user.id or owns_post(c.post, user):
        return False, "It's your own track."
    if not can_view_post(c.post, user):
        return False, "You can't see this post."
    if not may_contact(c.owner, user):
        return False, "Promoted tracks reach your own age group."
    if c.genres and not (set(c.genres) & genres):
        return False, "It's aimed at " + ", ".join(c.genres) + " — add a matching genre to your profile to earn from it."
    if c.gates:
        key = gates.failing_gate(metrics, c.gates)
        if key:
            return False, gates.refusal(key, c.gates)["detail"]
    return True, ""


def _viewer_context(user):
    from .gates import member_metrics
    from .social import member_genres
    p = profile_for(user)
    return member_genres(p), member_metrics(p)


def _earned_today(user):
    return PromoPayout.objects.filter(user=user, created_at__gte=_now() - timedelta(hours=24)).aggregate(
        n=Sum("amount"))["n"] or 0


def _pay_dict(c, user, ctx, earned_kinds):
    ok, why = _eligibility(c, user, *ctx) if ctx else (False, "")
    return {
        "id": c.id, "listen": PAY["listen"], "comment": PAY["comment"], "comment_min_chars": COMMENT_MIN_CHARS,
        "left": c.left, "ends_at": c.ends_at.isoformat(), "genres": c.genres,
        "mine": c.owner_id == getattr(user, "id", None),
        "eligible": ok, "why": why, "earned": sorted(earned_kinds),
        "note": "Paid from the promoter's own 🍥, once each, only for what the platform sees happen.",
    }


def promos_for(posts, user):
    """{post_id: promo dict} for the posts that have an active campaign — ONE query when none do, and
    two more only when some do. The feed calls this once for the whole page."""
    ids = [p.id for p in posts]
    if not ids:
        return {}
    camps = list(PromoCampaign.objects.filter(post_id__in=ids, status=PromoCampaign.ACTIVE, ends_at__gt=_now(), left__gt=0)
                 .select_related("post", "owner"))
    if not camps:
        return {}
    authed = bool(user and user.is_authenticated)
    ctx = _viewer_context(user) if authed else None
    earned = {}
    if authed:
        for cid, kind in PromoPayout.objects.filter(user=user, campaign__in=camps).values_list("campaign_id", "kind"):
            earned.setdefault(cid, set()).add(kind)
    return {c.post_id: _pay_dict(c, user, ctx, earned.get(c.id, set())) for c in camps}


# ---- paying ------------------------------------------------------------------------------------

def on_action(user, item, kind, ip="", chars=0):
    """A verified listen or comment happened on `item` ("post:<id>"). Pay it from the campaign if one is
    running and this member may earn. Never raises: the action it follows must succeed regardless.
    Returns the 🍥 paid (0 for nothing)."""
    try:
        return _pay(user, str(item or ""), kind, ip or "", int(chars or 0))
    except Exception:
        return 0


def _pay(user, item, kind, ip, chars):
    if kind not in PAY or not item.startswith("post:"):
        return 0
    if kind == "comment" and chars < COMMENT_MIN_CHARS:
        return 0
    try:
        post_id = int(item.split(":", 1)[1])
    except ValueError:
        return 0
    c = (PromoCampaign.objects.filter(post_id=post_id, status=PromoCampaign.ACTIVE)
         .select_related("post", "owner").order_by("-id").first())
    if not c:
        return 0
    if _expired(c):
        close(c, PromoCampaign.ENDED)
        return 0
    ok, _why = _eligibility(c, user, *_viewer_context(user))
    if not ok:
        return 0
    amount = min(PAY[kind], c.left)
    if amount <= 0:
        return 0
    if _earned_today(user) + amount > PROMO_DAILY_EARN_CAP:
        return 0
    since = _now() - timedelta(hours=24)
    if ip and PromoPayout.objects.filter(campaign=c, ip=ip, created_at__gte=since).count() >= PROMO_PER_IP_DAY:
        return 0
    try:
        with transaction.atomic():
            if PromoPayout.objects.filter(campaign=c, user=user, kind=kind).exists():
                return 0
            moved = PromoCampaign.objects.filter(pk=c.pk, status=PromoCampaign.ACTIVE, left__gte=amount).update(
                left=F("left") - amount)
            if not moved:
                return 0
            PromoPayout.objects.create(campaign=c, user=user, kind=kind, amount=amount, ip=ip or None)
            award_spinaz(user, amount, f"Promoted track: {c.post_title()[:60]} ({_label(kind)})",
                         app_key="postz", target=item)
    except IntegrityError:
        return 0
    if PromoCampaign.objects.filter(pk=c.pk, left__lt=min(PAY.values())).exists():
        close(c, PromoCampaign.SPENT)
    return amount


# ---- the promoter's side -----------------------------------------------------------------------

def _stats(c):
    rows = list(c.payouts.values_list("kind").annotate(n=Sum("amount")))
    by = {k: n for k, n in rows}
    people = c.payouts.values("user").distinct().count()
    return {"listens": c.payouts.filter(kind="listen").count(), "comments": c.payouts.filter(kind="comment").count(),
            "paid": c.budget - c.left, "people": people, "by_kind": by}


def _campaign_dict(c):
    return {"id": c.id, "post": c.post_id, "budget": c.budget, "left": c.left, "status": c.status,
            "genres": c.genres, "gates": c.gates or {}, "ends_at": c.ends_at.isoformat(),
            "created_at": c.created_at.isoformat(), **_stats(c)}


def _state(post, user):
    if user.id == post.author_id:
        sweep(user)
    active = PromoCampaign.objects.filter(post=post, status=PromoCampaign.ACTIVE).order_by("-id").first()
    why = ""
    if post.author_id != user.id:
        why = "Only the author can promote a post."
    elif post.visibility != "public":
        why = "Only a public post can be promoted: a private or members-only post is not in the open."
    elif active:
        why = "This post already has a campaign running."
    return {
        "can": not why, "why": why,
        "min": PROMO_MIN_BUDGET, "max": PROMO_MAX_BUDGET, "days": PROMO_DAYS,
        "pays": {"listen": PAY["listen"], "comment": PAY["comment"], "comment_min_chars": COMMENT_MIN_CHARS},
        "daily_cap_each": PROMO_DAILY_EARN_CAP,
        "cost": {"resource": "spinaz", "per": "the budget you choose, taken now"},
        "gain": f"Up to one paid listen per 🍥 of budget, from members who actually play it for 30 seconds. "
                f"What is left after {PROMO_DAYS} days, or when you stop it, comes back. A start that is refused costs nothing.",
        "note": NOTE, "campaign": _campaign_dict(active) if active else None,
        "balance": wallet_for(user).spinaz or 0,
    }


def _clean_genres(raw):
    out = []
    for g in (raw if isinstance(raw, list) else []):
        g = " ".join(str(g or "").split()).lower()[:40]
        if g and g not in out:
            out.append(g)
    return out[:MAX_GENRES]


class PromoteView(APIView):
    """GET postz/<id>/promote/ — what a budget buys and where the campaign stands. POST — start one."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        post = Post.objects.filter(pk=pk).first()
        if not post or not can_view_post(post, request.user):
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_state(post, request.user))

    def post(self, request, pk):
        post = Post.objects.filter(pk=pk).first()
        if not post or not can_view_post(post, request.user):
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        st = _state(post, request.user)
        if not st["can"]:
            return Response({**st, "detail": st["why"] + " Nothing was charged."}, status=status.HTTP_400_BAD_REQUEST)
        d = request.data or {}
        try:
            budget = int(d.get("budget"))
        except (TypeError, ValueError):
            budget = 0
        if not PROMO_MIN_BUDGET <= budget <= PROMO_MAX_BUDGET:
            return Response({**st, "detail": f"A budget is {PROMO_MIN_BUDGET}–{PROMO_MAX_BUDGET} 🍥. Nothing was charged."},
                            status=status.HTTP_400_BAD_REQUEST)
        from .gates import clean_gates
        gate = clean_gates(d.get("gates")) if d.get("gates") else {}
        with transaction.atomic():
            if spend_spinaz(request.user, budget, f"Promote: {post.title[:60]}", app_key="postz",
                            target=f"post:{post.id}") is None:
                return Response({**st, "detail": f"A campaign needs {budget} 🍥 and you have {st['balance']}. "
                                                 "Nothing was charged.", "insufficient": True,
                                 "cost": {"resource": "spinaz", "amount": budget}},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            PromoCampaign.objects.create(post=post, owner=request.user, budget=budget, left=budget,
                                         genres=_clean_genres(d.get("genres")), gates=gate,
                                         ends_at=_now() + timedelta(days=PROMO_DAYS))
        return Response(_state(post, request.user), status=status.HTTP_201_CREATED)

    def delete(self, request, pk):
        post = Post.objects.filter(pk=pk, author=request.user).first()
        c = post and PromoCampaign.objects.filter(post=post, status=PromoCampaign.ACTIVE).first()
        if not c:
            return Response({"detail": "There is no campaign running on this post."}, status=status.HTTP_404_NOT_FOUND)
        back = close(c, PromoCampaign.STOPPED)
        return Response({**_state(post, request.user), "returned": back})


class PromoOpenView(APIView):
    """GET promoz/open/ — the promoted tracks this member can earn from, and their own campaigns."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        sweep(user)
        ctx = _viewer_context(user)
        camps = (PromoCampaign.objects.filter(status=PromoCampaign.ACTIVE, ends_at__gt=_now(), left__gt=0)
                 .exclude(owner=user).select_related("post", "post__author", "owner").order_by("-created_at")[:120])
        earned = {}
        for cid, kind in PromoPayout.objects.filter(user=user, campaign__in=list(camps)).values_list("campaign_id", "kind"):
            earned.setdefault(cid, set()).add(kind)
        rows = []
        for c in camps:
            if c.post.visibility != "public":
                continue
            ok, why = _eligibility(c, user, *ctx)
            if not ok:
                continue
            row = _pay_dict(c, user, None, earned.get(c.id, set()))
            row.update({"eligible": True, "why": "", "post": c.post_id, "title": c.post.title, "genre": c.post.genre,
                        "author": c.post.author.username, "open_in": {"tab": "postz", "target": f"post:{c.post_id}"}})
            rows.append(row)
        rows = rows[:40]
        mine = [_campaign_dict(c) for c in PromoCampaign.objects.filter(owner=user).order_by("-created_at")[:10]]
        return Response({"open": rows, "mine": mine, "earned_today": _earned_today(user),
                         "daily_cap": PROMO_DAILY_EARN_CAP, "pays": PAY, "note": NOTE, "earn_note": EARN_NOTE})
