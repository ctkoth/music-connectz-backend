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

A COMMENT IS HELD, THEN PAID IF IT STANDS (the answer to "people will type nonsense to farm")
---------------------------------------------------------------------------------------------
A listen is measured by the wall clock, so it pays at once. A comment is only text, so it pays after a
HOLD_MINUTES wait and only if it still stands: its budget is reserved out of `left` straight away (the
promoter cannot spend it twice and the member cannot lose the place), and it is paid to the member when
the hold ends. It never pays if
* it is not a comment at all — fewer than COMMENT_MIN_WORDS words or fewer than COMMENT_MIN_DISTINCT different
  characters ("aaaaaaaaaaaaaaaaaaaa", "asdf asdf asdf"), or the member already wrote exactly that elsewhere;
* it was removed before the hold ended;
* the promoter DECLINED it (`flag`) — it is their 🍥, so the call is theirs, and the count of what they declined
  is on the card for the next member to see, so declining everything to take the budget back is visible.
No model is involved and nothing is charged: AI judging every comment would cost money per comment and is the
check a farmer defeats first (a plausible sentence is trivial to generate); what is hard to fake cheaply is
time, repetition and an owner with money at stake. A declined or removed comment is NOT deleted from the post.
Held 🍥 are paid, or returned, by `release_due` (the hourly cron, and whenever somebody opens a promoz screen).

THE PRICE IS ON THE BUTTON
--------------------------
`GET postz/<id>/promote/` says what a budget buys before it is spent; a listener sees what a post
pays on its own card (`promo` on the post) before they press play. A refused start costs nothing.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Sum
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
HOLD_MINUTES = 10          # a comment's 🍥 are held this long, then paid if the comment still stands
COMMENT_MIN_WORDS = 3
COMMENT_MIN_DISTINCT = 8   # different characters: "aaaaaaaaaaaaaaaaaaaa" is not a comment

NOTE = ("A budget of 🍥 you put in, paid out to members who listen for 30 seconds or leave a real comment on this post. "
        "Nothing is created: they earn what you put in, and what is not spent comes back to you. "
        "Ratings are never paid, so the score on your track stays honest.")

# The same rule, worded for the member who EARNS from a campaign (the open list reads this, not NOTE).
EARN_NOTE = ("Promoters put a budget of 🍥 behind a track; you are paid out of it when you listen for 30 seconds or leave a "
             f"real comment, once each per track. A listen pays at once; a comment is held {HOLD_MINUTES} minutes and paid if it "
             "still stands — and the promoter may decline one that isn't a real comment. Nothing is created from thin air, "
             "and ratings are never paid.")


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
    """Paid and held both count toward the day's ceiling; a void one never paid."""
    return PromoPayout.objects.filter(user=user, created_at__gte=_now() - timedelta(hours=24)).exclude(
        state="void").aggregate(n=Sum("amount"))["n"] or 0


def _pay_dict(c, user, ctx, earned_kinds, judged=None):
    ok, why = _eligibility(c, user, *ctx) if ctx else (False, "")
    judged = judged or {}
    return {
        "hold_minutes": HOLD_MINUTES,
        "comments_declined": judged.get("void", 0),
        "comments_total": sum(judged.values()),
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
        for cid, kind in (PromoPayout.objects.filter(user=user, campaign__in=camps).exclude(state="void")
                          .values_list("campaign_id", "kind")):
            earned.setdefault(cid, set()).add(kind)
    return {c.post_id: _pay_dict(c, user, ctx, earned.get(c.id, set()), _judged(camps).get(c.id)) for c in camps}


def _judged(camps):
    """{campaign_id: {state: n}} for the comments on these campaigns — how many were paid, held or declined.
    One query. Shown on the card so a promoter who declines everything is visible to the next commenter."""
    out = {}
    for cid, st, n in (PromoPayout.objects.filter(campaign__in=camps, kind="comment")
                       .values_list("campaign_id", "state").annotate(n=Count("id"))):
        out.setdefault(cid, {})[st] = n
    return out


# ---- paying ------------------------------------------------------------------------------------

def on_action(user, item, kind, ip="", chars=0, body=None, ref=None):
    """A verified listen or comment happened on `item` ("post:<id>"). Returns the 🍥 paid NOW (a listen pays at
    once; a comment is held, so it returns 0 — see `on_action_result` for what was held)."""
    return on_action_result(user, item, kind, ip, chars, body, ref)["paid"]


def on_action_result(user, item, kind, ip="", chars=0, body=None, ref=None):
    """{"paid", "held", "why"} — never raises: the action it follows must succeed regardless. `held` is the 🍥
    reserved for a comment until the hold ends; `why` is a sentence only when a comment was refused for not
    being a real comment (after the campaign and the member were already fine), so the screen can say so."""
    try:
        return _pay(user, str(item or ""), kind, ip or "", int(chars or 0), body, ref)
    except Exception:
        return {"paid": 0, "held": 0, "why": ""}


def comment_problem(user, body, ref=None):
    """A sentence when `body` is not a comment worth paying for, else "". `None` body = not checked."""
    text = " ".join(str(body or "").split())
    if len(text.split()) < COMMENT_MIN_WORDS:
        return f"A paid comment is at least {COMMENT_MIN_WORDS} words."
    if len(set(text.lower().replace(" ", ""))) < COMMENT_MIN_DISTINCT:
        return "That reads as filler, not a comment."
    from .models import SocialComment
    if SocialComment.objects.filter(user=user, body__iexact=text).exclude(pk=ref or 0).exists():
        return "You've already posted exactly that — a paid comment says something new."
    return ""


def _pay(user, item, kind, ip, chars, body=None, ref=None):
    none = {"paid": 0, "held": 0, "why": ""}
    if kind not in PAY or not item.startswith("post:"):
        return none
    if kind == "comment" and chars < COMMENT_MIN_CHARS:
        return none
    try:
        post_id = int(item.split(":", 1)[1])
    except ValueError:
        return none
    c = (PromoCampaign.objects.filter(post_id=post_id, status=PromoCampaign.ACTIVE)
         .select_related("post", "owner").order_by("-id").first())
    if not c:
        return none
    if _expired(c):
        close(c, PromoCampaign.ENDED)
        return none
    ok, _why = _eligibility(c, user, *_viewer_context(user))
    if not ok:
        return none
    if kind == "comment" and body is not None:
        problem = comment_problem(user, body, ref)
        if problem:
            return {**none, "why": problem + " No 🍥 were reserved for it."}
    amount = min(PAY[kind], c.left)
    if amount <= 0:
        return none
    if _earned_today(user) + amount > PROMO_DAILY_EARN_CAP:
        return none
    since = _now() - timedelta(hours=24)
    if ip and PromoPayout.objects.filter(campaign=c, ip=ip, created_at__gte=since).count() >= PROMO_PER_IP_DAY:
        return none
    hold = kind == "comment"
    try:
        with transaction.atomic():
            if PromoPayout.objects.filter(campaign=c, user=user, kind=kind).exists():
                return none
            moved = PromoCampaign.objects.filter(pk=c.pk, status=PromoCampaign.ACTIVE, left__gte=amount).update(
                left=F("left") - amount)
            if not moved:
                return none
            PromoPayout.objects.create(
                campaign=c, user=user, kind=kind, amount=amount, ip=ip or None,
                state="held" if hold else "paid",
                release_at=_now() + timedelta(minutes=HOLD_MINUTES) if hold else None,
                comment_id=ref if hold else None)
            if not hold:
                award_spinaz(user, amount, f"Promoted track: {c.post_title()[:60]} ({_label(kind)})",
                             app_key="postz", target=item)
    except IntegrityError:
        return none
    if PromoCampaign.objects.filter(pk=c.pk, left__lt=min(PAY.values())).exists():
        close(c, PromoCampaign.SPENT)
    return {"paid": 0, "held": amount, "why": ""} if hold else {"paid": amount, "held": 0, "why": ""}


# ---- the hold: paid if it stands, returned if not -----------------------------------------------

def _give_back(payout):
    """A reserved amount that will not be paid goes back to where it came from: the campaign's budget while it is
    still running, else straight to the promoter (a closed campaign has already handed back its `left`)."""
    c = payout.campaign
    back = PromoCampaign.objects.filter(pk=c.pk, status=PromoCampaign.ACTIVE).update(left=F("left") + payout.amount)
    if not back:
        award_spinaz(c.owner, payout.amount, f"Promote: a declined comment's budget back ({c.post_title()[:60]})",
                     app_key="postz", target=f"post:{c.post_id}")


def _settle(payout, to):
    """Move one HELD payout to `paid` or `void`. Only the press that flips it acts, so two sweeps (or a sweep and
    a decline) cannot pay or refund it twice. Returns True if this call settled it."""
    with transaction.atomic():
        flipped = PromoPayout.objects.filter(pk=payout.pk, state="held").update(state=to)
        if not flipped:
            return False
        if to == "paid":
            award_spinaz(payout.user, payout.amount,
                         f"Promoted track: {payout.campaign.post_title()[:60]} ({_label(payout.kind)})",
                         app_key="postz", target=f"post:{payout.campaign.post_id}")
        else:
            _give_back(payout)
    return True


def _stands(payout):
    """A held comment pays only if the member's comment is still there."""
    if payout.comment_id is None:
        return True
    from .models import SocialComment
    return SocialComment.objects.filter(pk=payout.comment_id, user_id=payout.user_id).exists()


def release_due(limit=200):
    """Pay (or return) every held payout whose hold has ended. Cheap when there is nothing due, safe to call from
    anywhere and repeatedly; the hourly cron and every promoz screen call it, so there is no state only a
    schedule can move. Returns the number settled."""
    rows = list(PromoPayout.objects.filter(state="held", release_at__lte=_now())
                .select_related("campaign", "campaign__post", "campaign__owner", "user")[:limit])
    n = 0
    for r in rows:
        try:
            n += 1 if _settle(r, "paid" if _stands(r) else "void") else 0
        except Exception:
            continue
    return n


def void_held(campaign):
    """A campaign (or its post) is going away: every payout still held goes back to the promoter."""
    for r in PromoPayout.objects.filter(campaign=campaign, state="held").select_related("campaign", "campaign__owner"):
        try:
            _settle(r, "void")
        except Exception:
            pass


def decline(owner, post, payout_id):
    """The promoter declines one held comment. (ok, sentence). Only the post's author, only while it is held."""
    r = (PromoPayout.objects.filter(pk=payout_id, state="held", kind="comment", campaign__post=post,
                                    campaign__owner=owner).select_related("campaign", "campaign__owner", "user").first())
    if not r:
        return False, "That comment is no longer held — it was paid, declined or removed already."
    if not _settle(r, "void"):
        return False, "That comment is no longer held — it was paid, declined or removed already."
    return True, f"Declined. {r.amount} 🍥 went back to your campaign. The comment itself stays on the post."


# ---- the promoter's side -----------------------------------------------------------------------

def _stats(c):
    rows = list(c.payouts.values_list("kind").annotate(n=Sum("amount")))
    by = {k: n for k, n in rows}
    people = c.payouts.exclude(state="void").values("user").distinct().count()
    held = c.payouts.filter(state="held").aggregate(n=Sum("amount"))["n"] or 0
    return {"listens": c.payouts.filter(kind="listen").count(),
            "comments": c.payouts.filter(kind="comment").exclude(state="void").count(),
            "declined": c.payouts.filter(state="void").count(),
            # budget - left counts what is held too (reserved), so `paid` says only what has actually reached members
            "paid": c.budget - c.left - held, "held": held, "people": people, "by_kind": by}


def _campaign_dict(c):
    return {"id": c.id, "post": c.post_id, "budget": c.budget, "left": c.left, "status": c.status,
            "genres": c.genres, "gates": c.gates or {}, "ends_at": c.ends_at.isoformat(),
            "created_at": c.created_at.isoformat(), **_stats(c)}


def _held_list(c):
    """The promoter's view of comments waiting out their hold: who, what they said, how much, until when."""
    from .models import SocialComment
    rows = list(c.payouts.filter(state="held", kind="comment").select_related("user").order_by("release_at")[:30])
    bodies = dict(SocialComment.objects.filter(pk__in=[r.comment_id for r in rows if r.comment_id]).values_list("pk", "body"))
    return [{"id": r.id, "user": r.user.username, "amount": r.amount,
             "release_at": r.release_at.isoformat() if r.release_at else None,
             "body": " ".join(str(bodies.get(r.comment_id, "")).split())[:240]} for r in rows]


def _state(post, user):
    release_due()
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
        "held_comments": _held_list(active) if active and post.author_id == user.id else [],
        "hold_note": (f"A comment's 🍥 are held {HOLD_MINUTES} minutes, then paid if it still stands. Decline one that "
                      "isn't a real comment and its 🍥 go back to your campaign; the comment stays on the post, and the "
                      "number you decline is shown on the card."),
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


class PromoDeclineView(APIView):
    """POST postz/<id>/promote/decline/ {payout} — the promoter declines a held comment (their 🍥, their call)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        post = Post.objects.filter(pk=pk, author=request.user).first()
        if not post:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            pid = int((request.data or {}).get("payout"))
        except (TypeError, ValueError):
            return Response({"detail": "Which comment?"}, status=status.HTTP_400_BAD_REQUEST)
        ok, sentence = decline(request.user, post, pid)
        return Response({**_state(post, request.user), "detail": sentence},
                        status=status.HTTP_200_OK if ok else status.HTTP_409_CONFLICT)


class PromoOpenView(APIView):
    """GET promoz/open/ — the promoted tracks this member can earn from, and their own campaigns."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        release_due()
        sweep(user)
        ctx = _viewer_context(user)
        camps = (PromoCampaign.objects.filter(status=PromoCampaign.ACTIVE, ends_at__gt=_now(), left__gt=0)
                 .exclude(owner=user).select_related("post", "post__author", "owner").order_by("-created_at")[:120])
        earned = {}
        for cid, kind in (PromoPayout.objects.filter(user=user, campaign__in=list(camps)).exclude(state="void")
                          .values_list("campaign_id", "kind")):
            earned.setdefault(cid, set()).add(kind)
        judged = _judged(list(camps))
        rows = []
        for c in camps:
            if c.post.visibility != "public":
                continue
            ok, why = _eligibility(c, user, *ctx)
            if not ok:
                continue
            row = _pay_dict(c, user, None, earned.get(c.id, set()), judged.get(c.id))
            row.update({"eligible": True, "why": "", "post": c.post_id, "title": c.post.title, "genre": c.post.genre,
                        "author": c.post.author.username, "open_in": {"tab": "postz", "target": f"post:{c.post_id}"}})
            rows.append(row)
        rows = rows[:40]
        mine = [_campaign_dict(c) for c in PromoCampaign.objects.filter(owner=user).order_by("-created_at")[:10]]
        return Response({"open": rows, "mine": mine, "earned_today": _earned_today(user),
                         "daily_cap": PROMO_DAILY_EARN_CAP, "pays": PAY, "note": NOTE, "earn_note": EARN_NOTE})
