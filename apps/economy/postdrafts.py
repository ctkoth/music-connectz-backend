"""Drafts and scheduled posts for PostZ.

* **It is not a post until it goes out.** A draft is a row of its own (`PostDraft`), so no feed, search or share card
  can show one early. It goes out through `postz.create_post`: the same price, daily cap, checks and notices as
  pressing Post, at the moment it goes out. Nothing is charged for keeping or scheduling one, and the screen says so.
* **When.** The feed itself sends whatever is due (it is read every 30 seconds by every open tab), and the hourly job
  covers a quiet hour, so it can be up to an hour late and never early.
* **It is never lost.** If it can't go out (the day's posts are used, a skill is no longer on the profile) it comes back
  to the drafts with the reason, and the member is told. Nothing is charged.
* **Once.** The row is locked, posted and deleted in one transaction, so two sweeps can't post it twice.
* **How many may wait is the plan's** (`scheduled_posts`), counting only the ones with a time; a plan that ends takes
  none away. Drafts are the engine's bound (`MAX_DRAFTS`).
* A coach's read is not kept in a draft: its token belongs to the moment. Attach it when posting.
"""
import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog
from .boardz import clean_poll
from .models import PostDraft, membership_for, notify

KEEP = ("title", "description", "genre", "freestyle", "visibility", "moods", "not_mine", "anonymous", "gates",
        "skills_used", "derived", "media_type", "media_url", "items", "is_album", "poll", "allow_in_playlists")
MAX_DRAFTS = 50
MAX_BYTES = 400_000
MIN_MINUTES, MAX_DAYS = 5, 90
NOTE = ("Free to keep and to schedule. It goes out within the hour of the time you pick, usually within a minute. What "
        "posting costs, and one of that day's posts, is taken when it goes out. If it can't go out it comes back to "
        "your drafts, you're told why, and nothing is charged.")


def _bad(detail, code=status.HTTP_400_BAD_REQUEST, **more):
    return Response({"detail": detail, **more}, status=code)


def limit_for(tier):
    return catalog.limits_for(tier)["scheduled_posts"]


def row(d):
    return {"id": d.id, "payload": d.payload, "title": d.payload.get("title") or "", "note": d.note,
            "post_at": d.post_at.isoformat() if d.post_at else None, "updated_at": d.updated_at.isoformat()}


def state(user):
    tier = membership_for(user).tier
    rows = list(PostDraft.objects.filter(user=user))
    waiting = sorted((r for r in rows if r.post_at), key=lambda r: r.post_at)
    return {"scheduled": [row(r) for r in waiting], "drafts": [row(r) for r in rows if not r.post_at],
            "limit": limit_for(tier), "used": len(waiting), "max_drafts": MAX_DRAFTS, "note": NOTE,
            "next": catalog.higher_tiers_keep(limit_for, tier, "keeps", " waiting"),
            "window": {"min_minutes": MIN_MINUTES, "max_days": MAX_DAYS}}


def clean_payload(user, raw):
    """(payload, problem). Shape only: what may be posted is `create_post`'s to decide when it goes out."""
    if not isinstance(raw, dict):
        return None, "There's nothing to keep yet."
    d = {k: raw[k] for k in KEEP if raw.get(k) not in (None, "", [], {}, False)}
    if raw.get("allow_in_playlists") is False:
        d["allow_in_playlists"] = False
    d["title"] = str(raw.get("title") or "").strip()[:160]
    d["description"] = str(raw.get("description") or "")
    if d.get("poll"):
        _, bad = clean_poll(d["poll"])
        if bad:
            return None, bad
    if any(str(u or "").startswith("blob:") for u in [d.get("media_url"),
           *[i.get("url") for i in d.get("items") or [] if isinstance(i, dict)]]):
        return None, "That file hasn't finished uploading. Try again."
    if not (d["title"] or d["description"].strip() or d.get("media_url") or d.get("items") or d.get("poll")):
        return None, "There's nothing to keep yet."
    cap = catalog.over_char_limit(d["description"], membership_for(user).tier)
    if cap:
        return None, f"Posts on your plan are up to {cap:,} characters."
    if len(d["description"]) <= MAX_BYTES and len(json.dumps(d, default=str)) - len(d["description"]) > MAX_BYTES:
        return None, "That's too much for one draft."
    return d, None


def clean_time(raw, now=None):
    """(datetime or None, problem)."""
    if raw in (None, ""):
        return None, None
    now = now or timezone.now()
    try:
        t = parse_datetime(str(raw))
    except ValueError:
        t = None
    if t is None or timezone.is_naive(t):
        return None, "Pick a day and a time."
    if t < now + timedelta(minutes=MIN_MINUTES):
        return None, f"Pick a time at least {MIN_MINUTES} minutes from now, or post it now."
    if t > now + timedelta(days=MAX_DAYS):
        return None, f"A post can be scheduled up to {MAX_DAYS} days ahead."
    return t, None


def _problem_now(user, d):
    """What would certainly refuse it, said while the member is still here rather than when it is due."""
    if not d["title"]:
        return "Give it a title first."
    from . import incognito
    from .postz import undeclared_refusal
    if d.get("anonymous") and incognito.refusal(user):
        return str(incognito.refusal(user).get("detail") or "Posting anonymously isn't on your plan.")
    refused = undeclared_refusal(user, [str(s) for s in d.get("skills_used") or []])
    return refused[0]["detail"] if refused else None


def publish(pk, user=None, due=False):
    """(post, info, error). Locked, posted and removed in one step. `due`: only if its time has come."""
    from .postz import create_post
    with transaction.atomic():
        q = PostDraft.objects.select_for_update().filter(pk=pk)
        if user is not None:
            q = q.filter(user=user)
        if due:
            q = q.filter(post_at__lte=timezone.now())
        d = q.first()
        if d is None:
            return None, {}, ({"detail": "That draft isn't here any more."}, 404)
        post, info, err = create_post(d.user, d.payload)
        if err:
            return None, {}, err
        d.delete()
        return post, info, None


def send_due(limit=200):
    """Post everything whose time has come. Returns how many went out."""
    n = 0
    for pk in list(PostDraft.objects.filter(post_at__lte=timezone.now()).order_by("post_at").values_list("id", flat=True)[:limit]):
        why = "Something went wrong on our side."
        try:
            post, _info, err = publish(pk, due=True)
            if post:
                n += 1
                continue
            if err[1] == 404:          # another sweep has it, or it was moved
                continue
            why = str(err[0].get("detail") or why)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("scheduled post %s failed", pk)
        d = PostDraft.objects.select_related("user").filter(pk=pk, post_at__isnull=False).first()
        if d and PostDraft.objects.filter(pk=pk, post_at=d.post_at).update(post_at=None, note=why[:240]):
            notify(d.user, "system", f"\"{(d.payload.get('title') or 'Your post')[:60]}\" didn't go out: {why} "
                                     "It's in your PostZ drafts.", item_id="postz:drafts")
    return n


def sweep(limit=2):
    """The feed's own call: a couple at a time, and never the reason a feed fails."""
    try:
        return send_due(limit)
    except Exception:
        return 0


class PostDraftsView(APIView):
    """GET postz/drafts/. POST {payload, post_at?} keeps a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(state(request.user))

    def post(self, request):
        return _save(request, PostDraft(user=request.user))


class PostDraftView(APIView):
    """PUT {payload?, post_at} changes one, DELETE throws it away, POST posts it now."""
    permission_classes = [IsAuthenticated]

    def _get(self, request, pk):
        return PostDraft.objects.filter(pk=pk, user=request.user).first()

    def put(self, request, pk):
        d = self._get(request, pk)
        return _save(request, d) if d else _bad("That draft isn't here any more.", 404)

    def delete(self, request, pk):
        d = self._get(request, pk)
        if d is None:
            return _bad("That draft isn't here any more.", 404)
        d.delete()
        return Response(state(request.user))

    def post(self, request, pk):
        from .postz import _post_dict
        post, info, err = publish(pk, user=request.user)
        if err:
            return Response(err[0], status=err[1])
        return Response({"post": {**_post_dict(post, request), **info}, **state(request.user)}, status=status.HTTP_201_CREATED)


def _save(request, d):
    user, body = request.user, request.data
    payload, bad = clean_payload(user, body["payload"] if "payload" in body else d.payload)
    if bad:
        return _bad(bad)
    when, bad = clean_time(body.get("post_at"))
    if bad:
        return _bad(bad)
    if when:
        bad = _problem_now(user, payload)
        if bad:
            return _bad(bad)
        cap = limit_for(membership_for(user).tier)
        if cap is not None and PostDraft.objects.filter(user=user, post_at__isnull=False).exclude(pk=d.pk).count() >= cap:
            more = catalog.higher_tiers_keep(limit_for, membership_for(user).tier, "keeps", " waiting")
            return _bad(f"You have {cap} posts waiting, which is what your plan keeps. They all still go out. Keep this one "
                        f"as a draft, or post it now.{' ' + more + '.' if more else ''}", status.HTTP_402_PAYMENT_REQUIRED,
                        at_limit=True)
    if d.pk is None and PostDraft.objects.filter(user=user).count() >= MAX_DRAFTS + (limit_for(membership_for(user).tier) or MAX_DRAFTS):
        return _bad(f"You have {MAX_DRAFTS} drafts. Post or delete one first.", status.HTTP_409_CONFLICT)
    d.payload, d.post_at, d.note = payload, when, ""
    d.save()
    return Response({"saved": row(d), **state(user)}, status=status.HTTP_200_OK)
