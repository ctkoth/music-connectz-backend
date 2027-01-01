"""Recorded lessons: parts in order, a price or free, and a student who pays once and keeps it.

Making one takes the ID check and a teaching rating. Watching one takes only an account, under-18s included: it is recorded, and
there is nobody on the other end of it.

- **A lesson is a draft until it has a part**, and goes up when the teacher publishes it.
- **Unlocking really pays** (`pay_between`, in the same transaction as the unlock), at the price the student was shown or not at
  all. It used to write a row, take nothing, and tell both sides it had. Lessons unlocked that way stay unlocked.
- **Taking a lesson down stops new students, never the ones who paid.** They keep it in My lessons.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .files import part_dict
from .models import (
    MIN_TEACH_RATING, VISIBILITY_CHOICES, VIS_PUBLIC, LessonPartDone, LessonPost, LessonPostPurchase, get_skill_rating,
)
from .reviews import summary
from .skills import key_of, label_of, names_for, standing
from .views import _Gate, _int


def opened_by(post, user):
    return bool(user and user.is_authenticated and (post.teacher_id == user.id
                or LessonPostPurchase.objects.filter(post=post, student=user).exists()))


def cover_url(post, request):
    """The picture on it: one of the teacher's own uploads, by the address that lasts."""
    from apps.economy.media import stable_media_url
    from apps.economy.models import Upload
    u = Upload.objects.filter(pk=_int(post.preview_ref), user_id=post.teacher_id).first() if _int(post.preview_ref) else None
    return stable_media_url(u, request) if u else None


def posts_out(posts, request, full=False):
    me, ids = request.user, [p.id for p in posts]
    known = me.is_authenticated
    bought = set(LessonPostPurchase.objects.filter(post_id__in=ids, student=me).values_list("post_id", flat=True)) if known else set()
    said = summary([f"post:{i}" for i in ids])
    done = set(LessonPartDone.objects.filter(part__post_id__in=ids, student=me).values_list("part_id", flat=True)) if known else set()
    sold = {}
    if any(p.teacher_id == me.id for p in posts):
        for i in LessonPostPurchase.objects.filter(post_id__in=ids).values_list("post_id", flat=True):
            sold[i] = sold.get(i, 0) + 1
    out = []
    for p in posts:
        mine, parts = p.teacher_id == me.id, list(p.parts.all())
        opened = mine or p.id in bought
        out.append({
            "id": p.id, "teacher_username": p.teacher.username, "skill": key_of(p.skill), "title": p.title,
            "description": p.description, "price": str(p.price), "price_cents": int(p.price * 100), "currency": p.currency,
            "visibility": p.visibility, "rating_snapshot": p.rating_snapshot, "is_active": p.is_active, "created_at": p.created_at,
            "cover": cover_url(p, request) if p.preview_ref else None, "preview_ref": p.preview_ref, "mine": mine, "unlocked": opened,
            "reviews": said.get(f"post:{p.id}"), "seconds": sum(x.seconds for x in parts), "parts_n": len(parts),
            "free_n": sum(x.free for x in parts), "done_n": sum(x.id in done for x in parts), "students": sold.get(p.id, 0) if mine else None,
            "parts": [part_dict(x, request, opened, done) for x in parts] if full else None,
        })
    return out


def post_dict(post, request):
    return posts_out([LessonPost.objects.select_related("teacher").prefetch_related("parts").get(pk=post.pk)], request, full=True)[0]


def _price(raw):
    """(Decimal, None), or (None, what is wrong with it). 0 is a free lesson."""
    try:
        price = Decimal(str(raw)).quantize(Decimal("0.01"))
    except Exception:
        return None, "The price has to be a number."
    if not price.is_finite() or price < 0 or price > 5000:
        return None, "The price goes from $0 (free) to $5,000."
    if 0 < price < Decimal("0.50"):
        return None, "Make it free, or at least 50 cents."
    return price, None


class PostListCreateView(APIView):
    """GET posts/?skill=&q=&sort=&mine=1&bought=1 · POST {skill, title, ...}: a new one, as a draft."""

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [_Gate()]

    def get(self, request):
        from apps.economy.models import blocked_user_ids
        qp = request.query_params
        qs = LessonPost.objects.select_related("teacher").prefetch_related("parts")
        if qp.get("mine") in ("1", "true"):
            qs = qs.filter(teacher=request.user)
        elif qp.get("bought") in ("1", "true"):
            qs = qs.filter(purchases__student=request.user).order_by("-purchases__created_at")
        else:
            qs = qs.filter(is_active=True, teacher__is_active=True).exclude(teacher_id__in=blocked_user_ids(request.user))
        if qp.get("skill"):
            qs = qs.filter(skill__in=names_for(qp["skill"]))
        for w in str(qp.get("q") or "").split()[:6]:
            w = w.lstrip("@")
            qs = qs.filter(Q(title__icontains=w) | Q(description__icontains=w) | Q(teacher__username__icontains=w) | Q(skill__in=names_for(w)))
        rows = [p for p in qs[:300] if qp.get("bought") or p.visible_to(request.user)]
        if not qp.get("mine"):
            # One made before lessons had files has nothing in it to open.
            rows = [p for p in rows if p.parts.all()]
        out = posts_out(rows, request)
        if qp.get("sort") == "rated":
            out.sort(key=lambda o: (-(o["reviews"] or {}).get("score", 0), -(o["reviews"] or {}).get("n", 0)))
        elif qp.get("sort") == "price":
            out.sort(key=lambda o: o["price_cents"])
        return Response(out)

    def post(self, request):
        d, skill = request.data or {}, key_of((request.data or {}).get("skill"))
        rating = get_skill_rating(request.user, skill) if skill else 0
        if rating < MIN_TEACH_RATING:
            return Response({"detail": f"You need a rating of {MIN_TEACH_RATING}+ in '{skill}' to post lessons (yours: {rating}). "
                                       + (standing(request.user, skill)["next"] if skill else "Pick a skill.")},
                            status=status.HTTP_403_FORBIDDEN)
        title = " ".join(str(d.get("title") or "").split())
        if not title or len(title) > 140:
            return Response({"detail": "Give it a title, up to 140 characters."}, status=400)
        price, no = _price(d.get("price", "0"))
        if no:
            return Response({"detail": no}, status=400)
        vis = d.get("visibility") if d.get("visibility") in dict(VISIBILITY_CHOICES) else VIS_PUBLIC
        post = LessonPost.objects.create(teacher=request.user, skill=skill, title=title, description=str(d.get("description") or "")[:5000],
                                         price=price, visibility=vis, rating_snapshot=rating, is_active=False)
        return Response(post_dict(post, request), status=status.HTTP_201_CREATED)


class PostUnlockView(APIView):
    """POST posts/<id>/unlock/ {price_cents}: pay once, keep it. Under-18s may: it is recorded, with nobody on the other end."""

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        from apps.economy.models import blocked_user_ids, notify, pay_between, wallet_for
        post = LessonPost.objects.select_related("teacher").filter(pk=pk).first()
        if not post or not post.is_active or post.teacher_id in blocked_user_ids(request.user):
            return Response({"detail": "That lesson isn't here any more."}, status=404)
        if post.teacher_id == request.user.id:
            return Response({"detail": "You own this lesson."}, status=400)
        if not post.visible_to(request.user):
            return Response({"detail": "This lesson isn't available to you."}, status=403)
        if not post.parts.exists():
            return Response({"detail": "There's nothing in this lesson yet."}, status=409)
        cents, shown = int(post.price * 100), request.data.get("price_cents")
        # The row is made first and is unique, so two presses at once pay once.
        purchase, made = LessonPostPurchase.objects.get_or_create(post=post, student=request.user,
                                                                  defaults={"amount": post.price, "currency": post.currency, "settled": True})
        if not made:
            return Response(post_dict(post, request))
        if cents and shown != cents:
            transaction.set_rollback(True)
            return Response({"detail": f"This lesson is ${cents / 100:.2f}. Nothing was taken: open it again to see the price.",
                             "price_cents": cents}, status=409)
        if pay_between(request.user, post.teacher, cents, note=f"LessonZ: {post.title}") is None:
            have = wallet_for(request.user).money_cents
            transaction.set_rollback(True)
            return Response({"detail": f"This lesson is ${cents / 100:.2f} and your wallet has ${have / 100:.2f}. Nothing was taken.",
                             "short_cents": cents - have}, status=402)
        notify(post.teacher, "pay" if cents else "lesson", f"@{request.user.username} unlocked {post.title[:80]}"
               + (f" for ${cents / 100:.2f}." if cents else "."), actor=request.user, item_id="lessonz:teach")
        return Response(post_dict(post, request), status=201)


class PostPublicView(APIView):
    """GET posts/<id>/public/: a recorded lesson as a stranger sees it from a shared link. Its free parts play; nothing else is given."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk):
        p = LessonPost.objects.select_related("teacher").prefetch_related("parts").filter(pk=pk, is_active=True, visibility=VIS_PUBLIC).first()
        if not p or not p.parts.all():
            return Response({"detail": "That lesson isn't available."}, status=404)
        d = posts_out([p], request, full=True)[0]
        return Response({k: d[k] for k in ("id", "teacher_username", "skill", "title", "description", "price", "price_cents", "cover", "reviews",
                                           "seconds", "parts_n", "free_n", "parts")} | {"skill_label": label_of(d["skill"])})


class PostDetailView(APIView):
    """GET posts/<id>/ with its parts · PATCH {title, description, price, visibility, preview_ref, is_active} · DELETE takes it down.

    The skill is locked, because the rating was checked for it. It is never deleted: students paid for it.
    """

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [_Gate()]

    def get(self, request, pk):
        from apps.economy.models import blocked_user_ids
        p = LessonPost.objects.filter(pk=pk).first()
        if not p or not (opened_by(p, request.user) or (p.visible_to(request.user) and p.teacher_id not in blocked_user_ids(request.user))):
            return Response({"detail": "That lesson isn't here any more."}, status=404)
        return Response(post_dict(p, request))

    def _mine(self, request, pk):
        return LessonPost.objects.filter(pk=pk, teacher=request.user).first()

    def patch(self, request, pk):
        post, d, fields = self._mine(request, pk), request.data or {}, []
        if not post:
            return Response({"detail": "Not yours, or not here."}, status=status.HTTP_404_NOT_FOUND)
        if "skill" in d and key_of(d["skill"]) != key_of(post.skill):
            return Response({"detail": "Can't change what skill this teaches — your rating was checked for this one."},
                            status=status.HTTP_409_CONFLICT)
        if "title" in d:
            title = " ".join(str(d["title"] or "").split())
            if not title or len(title) > 140:
                return Response({"detail": "Give it a title, up to 140 characters."}, status=status.HTTP_400_BAD_REQUEST)
            post.title = title
            fields.append("title")
        if "description" in d:
            post.description = str(d["description"] or "")[:5000]
            fields.append("description")
        if "preview_ref" in d:
            from apps.economy.models import Upload
            ref = _int(d["preview_ref"])
            if d["preview_ref"] and not Upload.objects.filter(pk=ref, user=request.user, content_type__startswith="image/").exists():
                return Response({"detail": "Pick one of your own pictures for the cover."}, status=400)
            post.preview_ref = str(ref or "")
            fields.append("preview_ref")
        if "price" in d:
            price, no = _price(d["price"])
            if no:
                return Response({"detail": no}, status=status.HTTP_400_BAD_REQUEST)
            post.price = price
            fields.append("price")
        if "visibility" in d and d["visibility"] in dict(VISIBILITY_CHOICES):
            post.visibility = d["visibility"]
            fields.append("visibility")
        if "is_active" in d:
            if d["is_active"] and not post.parts.exists():
                return Response({"detail": "Add a video, a recording or a page first. There's nothing in it yet."}, status=409)
            post.is_active = bool(d["is_active"])
            fields.append("is_active")
        if not fields:
            return Response({"detail": "Nothing to change."}, status=status.HTTP_400_BAD_REQUEST)
        post.save(update_fields=fields)
        return Response(post_dict(post, request))

    def delete(self, request, pk):
        post = self._mine(request, pk)
        if not post:
            return Response({"detail": "Not yours, or not here."}, status=status.HTTP_404_NOT_FOUND)
        if not post.is_active:
            return Response({"detail": "Already unpublished."}, status=status.HTTP_400_BAD_REQUEST)
        post.is_active = False
        post.save(update_fields=["is_active"])
        return Response(post_dict(post, request))
