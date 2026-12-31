"""LessonZ, live lessons: listing one, finding one, booking one. Recorded lessons are in `posts.py`."""
import math
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import money, times
from .models import (
    METHOD_CALLZ, METHOD_CHOICES, METHOD_IN_PERSON, METHOD_REMOTE, MIN_TEACH_RATING, MODE_CHOICES,
    MODE_HOUR, STATUS_ACCEPTED, STATUS_CANCELLED, STATUS_COMPLETED, STATUS_DECLINED,
    STATUS_REQUESTED, TOP, LessonBooking, LessonOffer, LessonPayment,
    get_skill_rating, get_user_tier,
)
from .reviews import summary
from .serializers import LessonBookingSerializer, LessonOfferSerializer
from .skills import key_of, label_of, names_for, served, standing


class AdultVerifiedOnly(BasePermission):
    """LessonZ arranges paid 1:1 contact, so it answers to the same real gate
    BattleZ money-betting and LookmaxZ use: `Profile.verified_18plus` —
    Stripe Identity, never a self-reported birthday.

    This used to be `from apps.common.gates import AdultVerifiedOnly`, with a
    second fallback import of the same name from `apps.common.tiergate`, both
    inside bare `except Exception: pass`. Neither module has ever existed in
    this codebase — there is no `apps/common` directory at all — so both
    imports always raised ImportError and `_Gate` was plain `IsAuthenticated`
    the entire time. Every claim in this module's own docstring ("LessonZ is
    AGE-GATED... paid 1:1 contact between users is adult-verified only") was
    false: any signed-in member, minor or unverified adult, could publish an
    offer, book one, or act on a booking. That's the platform's own ScoutZ
    rule (no adult-to-minor contact) broken on the one surface that pays for
    1:1 contact by the hour.
    """

    message = ("LessonZ is 18+ ID-verified only — live 1:1 paid lessons need Stripe "
               "Identity verification on your profile before you can teach or book one.")

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        from apps.economy.models import profile_for

        return bool(profile_for(request.user).verified_18plus)


_Gate = AdultVerifiedOnly


class NotKnownMinor(BasePermission):
    """Looking is open to everybody but members we know are under 18: a live lesson is one adult meeting another. Booking and
    teaching still take the ID check above."""

    message = "Live lessons are for adults. Recorded lessons are open to you, and so is every coach in SkillZ."

    def has_permission(self, request, view):
        from apps.economy.models import is_minor
        return bool(request.user and request.user.is_authenticated and not is_minor(request.user))


def _haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class EligibilityView(APIView):
    """GET ?skill=mimez -> can this user teach that skill?"""

    permission_classes = [_Gate]

    def get(self, request):
        skill = (request.query_params.get("skill") or "").strip().lower()
        if not skill:
            return Response({"detail": "skill query param required."}, status=400)
        now = standing(request.user, skill)
        return Response({**now, "rating": int(now["rating"]), "min_required": MIN_TEACH_RATING,
                         "can_teach": int(now["rating"]) >= MIN_TEACH_RATING})


class MetaView(APIView):
    """GET meta/: what the screen needs before anything else, so no list or number is typed into it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.economy.models import is_minor, profile_for
        minor = is_minor(request.user)
        return Response({
            "skills": served(), "lengths": list(times.LENGTHS), "min_rating": MIN_TEACH_RATING, "minor": minor,
            "verified": bool(profile_for(request.user).verified_18plus) and not minor,
            "callz": get_user_tier(request.user) in TOP, "money_rule": money.RULE, "lead_hours": times.LEAD_HOURS,
            "furthest_days": times.FURTHEST_DAYS,
            "teach_rule": f"Teaching opens at {MIN_TEACH_RATING} out of 10 in the skill: the middle of your last takes with the AI "
                          "coach, or of what other members gave your work.",
        })


class OfferListCreateView(APIView):
    """GET: browse/search offers (distance, skill, price, mode, remote).
    POST: publish an offer (rating >= 6 enforced, snapshotted)."""

    def get_permissions(self):
        return [NotKnownMinor()] if self.request.method == "GET" else [_Gate()]

    def get(self, request):
        from apps.economy.models import blocked_user_ids
        qp = request.query_params
        # ?mine=1 is the teacher's own "my offers" panel — it has to show
        # UNPUBLISHED ones too (is_active=False), or unpublishing an offer
        # would make it invisible to the one person who's allowed to edit
        # it back. Everyone else only ever sees what's actually live.
        mine = qp.get("mine") in ("1", "true")
        qs = LessonOffer.objects.select_related("teacher")
        if mine:
            qs = qs.filter(teacher=request.user)
        else:
            qs = qs.filter(is_active=True, teacher__is_active=True).exclude(teacher_id__in=blocked_user_ids(request.user))

        if qp.get("skill"):
            qs = qs.filter(skill__in=names_for(qp["skill"]))
        for word in str(qp.get("q") or "").split()[:6]:
            w = word.lstrip("@")
            qs = qs.filter(Q(title__icontains=w) | Q(description__icontains=w) | Q(teacher__username__icontains=w)
                           | Q(city__icontains=w) | Q(skill__in=names_for(w)))
        if qp.get("teacher"):
            qs = qs.filter(teacher__username__iexact=qp["teacher"].strip().lstrip("@"))
        if qp.get("mode") in (MODE_HOUR, "per_lesson"):
            qs = qs.filter(pricing_mode=qp["mode"])
        if qp.get("max_price"):
            try:
                qs = qs.filter(price__lte=Decimal(qp["max_price"]))
            except Exception:
                pass
        if qp.get("remote") in ("1", "true"):
            qs = qs.filter(remote_ok=True)
        if qp.get("city"):
            qs = qs.filter(city__icontains=qp["city"].strip())

        rows = list(qs[:200])

        # Distance filter/sort like CollabZ: ?lat=&lng=&max_km=
        lat, lng = qp.get("lat"), qp.get("lng")
        if lat and lng:
            try:
                lat, lng = float(lat), float(lng)
                max_km = float(qp.get("max_km", 0) or 0)
                out = []
                for o in rows:
                    if o.latitude is None or o.longitude is None:
                        if o.remote_ok:
                            o.distance_km = None
                            out.append(o)
                        continue
                    d = round(_haversine_km(lat, lng, o.latitude, o.longitude), 1)
                    if max_km and d > max_km and not o.remote_ok:
                        continue
                    if max_km and d > max_km and o.remote_ok:
                        o.distance_km = d
                        out.append(o)
                        continue
                    o.distance_km = d
                    out.append(o)
                rows = sorted(out, key=lambda x: (x.distance_km is None, x.distance_km or 0))
            except ValueError:
                pass

        out = offers_out(rows, request.user)
        if qp.get("sort") == "rated":
            # Best reviewed first, and more people saying it settles a tie. One nobody reviewed is after them, never a 0.
            out.sort(key=lambda o: (-(o["reviews"] or {}).get("score", 0), -(o["reviews"] or {}).get("n", 0)))
        elif qp.get("sort") == "price":
            out.sort(key=lambda o: o["lesson_cents"])
        return Response(out)

    def post(self, request):
        data = request.data or {}
        skill = key_of(data.get("skill"))
        rating = get_skill_rating(request.user, skill) if skill else 0
        if rating < MIN_TEACH_RATING:
            return Response(
                {
                    "detail": (
                        f"You need a rating of {MIN_TEACH_RATING}+ in '{skill}' to teach it "
                        f"(yours: {rating}). {standing(request.user, skill)['next'] if skill else 'Pick a skill.'}"
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if str(data.get("callz_ok")).lower() in ("1", "true") and get_user_tier(request.user) not in TOP:
            return Response(
                {"detail": "Offering lessons over CallZ is StatZ-exclusive. "
                           "Publish without CallZ, or upgrade to StatZ."},
                status=status.HTTP_403_FORBIDDEN,
            )
        from apps.economy.gates import clean_gates
        ser = LessonOfferSerializer(data={**{k: data[k] for k in data}, "skill": skill})
        ser.is_valid(raise_exception=True)
        when, no = _when(data)
        if no:
            return no
        offer = ser.save(teacher=request.user, skill=skill, rating_snapshot=rating, gates=clean_gates(data.get("gates")), **when)
        return Response(offers_out([offer], request.user)[0], status=status.HTTP_201_CREATED)


def _when(data):
    """({minutes, weekly, tz} from a request, None), or (None, the refusal)."""
    out = {}
    if "minutes" in data:
        if str(data["minutes"]) not in {str(n) for n in times.LENGTHS}:
            return None, Response({"detail": "A lesson is 30, 45, 60, 90 or 120 minutes."}, status=400)
        out["minutes"] = int(data["minutes"])
    if "tz" in data:
        if data["tz"] and not times.zone(data["tz"]):
            return None, Response({"detail": "We don't know that time zone."}, status=400)
        out["tz"] = str(data["tz"] or "")
    if "weekly" in data:
        try:
            out["weekly"] = times.clean_weekly(data["weekly"])
        except ValueError as e:
            return None, Response({"detail": str(e)}, status=400)
        if out["weekly"] and not times.zone(data.get("tz")):
            return None, Response({"detail": "Those hours need a time zone."}, status=400)
    return out, None


def total_of(offer):
    """The price of one lesson, in cents. Always from the listing: never from what a request says."""
    each = offer.price * offer.minutes / 60 if offer.pricing_mode == MODE_HOUR else offer.price
    return int((each * 100).to_integral_value())


def offers_out(offers, user):
    said = summary([f"offer:{o.id}" for o in offers])
    out = []
    for o, row in zip(offers, LessonOfferSerializer(offers, many=True).data):
        out.append({**row, "mine": o.teacher_id == user.id, "lesson_cents": total_of(o), "reviews": said.get(f"offer:{o.id}")})
    return out


class OfferPublicView(APIView):
    """GET /api/lessonz/offers/<pk>/public/ — a lesson listing as a stranger may see it,
    for the shared /l/<id> link.

    Published listings only. Never the latitude and longitude — those exist so the
    member search can measure distance, and a stranger gets the city. A listing whose
    teacher is a known minor is not served here at all: a page that invites anybody on
    the internet to book an under-18 member is the contact the age groups exist to
    stop. Booking needs an account, so this is read-only.
    """
    from rest_framework.permissions import AllowAny
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk):
        from apps.economy.models import is_minor
        o = LessonOffer.objects.select_related("teacher__mcz_profile").filter(pk=pk, is_active=True).first()
        if not o or is_minor(o.teacher):
            return Response({"detail": "That lesson isn't available."}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "id": o.id, "teacher_username": o.teacher.username, "skill": o.skill,
            "title": o.title, "description": o.description,
            "pricing_mode": o.pricing_mode, "price": str(o.price), "currency": o.currency,
            "city": o.city, "remote_ok": o.remote_ok, "in_person_ok": o.in_person_ok,
            "callz_ok": o.callz_ok, "rating_snapshot": o.rating_snapshot, "minutes": o.minutes, "lesson_cents": total_of(o), "skill_label": label_of(o.skill),
        })


class OfferDetailView(APIView):
    """A teacher could publish an offer and never see it again — no detail
    route existed at all, so a price typo or wanting to raise a rate meant
    nothing could be done short of a database edit by hand. Not even a
    read: the teacher had no way to confirm what they'd actually published.

    PATCH: fix it in place. Each booking already froze its own
    `agreed_total` at `compute_total()` time, so editing the offer
    afterward never touches what a student already agreed to pay — same
    reasoning as VenueZ's listing edit. `skill` is locked: the rating that
    was checked at publish time was checked for THIS skill, and changing it
    afterward would leave a rating-gated listing nobody re-checked.

    DELETE: unpublish, never a hard delete. `LessonBooking.offer` is
    CASCADE, so deleting an offer with real bookings on it would destroy
    every one of those students' booking history along with the listing —
    the same mistake flagged for MerchZ (`MerchPurchase.item` is CASCADE
    too). Unpublishing just stops new bookings; it can be turned back on.
    """

    def get_permissions(self):
        return [NotKnownMinor()] if self.request.method == "GET" else [_Gate()]

    def get(self, request, pk):
        """One listing with every time still open on it."""
        from apps.economy.models import blocked_user_ids
        o = LessonOffer.objects.select_related("teacher").filter(pk=pk).first()
        if not o or (not o.is_active and o.teacher_id != request.user.id) or o.teacher_id in blocked_user_ids(request.user):
            return Response({"detail": "That lesson isn't here any more."}, status=404)
        return Response({**offers_out([o], request.user)[0], "times": [t.isoformat() for t in times.open_times(o)],
                         "money_rule": money.RULE})

    def _mine(self, request, pk):
        try:
            return LessonOffer.objects.get(pk=pk, teacher=request.user)
        except LessonOffer.DoesNotExist:
            return None

    def patch(self, request, pk):
        offer = self._mine(request, pk)
        if not offer:
            return Response({"detail": "Not yours, or not here."}, status=status.HTTP_404_NOT_FOUND)

        d = request.data or {}
        if "skill" in d and key_of(d["skill"]) != key_of(offer.skill):
            return Response(
                {"detail": "Can't change what skill this teaches — your rating was checked "
                            "for this one. Unpublish this and make a new offer for a "
                            "different skill instead."},
                status=status.HTTP_409_CONFLICT,
            )
        if str(d.get("callz_ok")).lower() in ("1", "true") and get_user_tier(request.user) not in TOP:
            return Response(
                {"detail": "Offering lessons over CallZ is StatZ-exclusive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        when, no = _when(d)
        if no:
            return no
        fields = list(when)
        for k, v in when.items():
            setattr(offer, k, v)
        if "title" in d:
            title = str(d["title"]).strip()
            if not title:
                return Response({"detail": "Title is required."}, status=status.HTTP_400_BAD_REQUEST)
            if len(title) > 140:
                return Response({"detail": "Title must be 140 characters or less."},
                                status=status.HTTP_400_BAD_REQUEST)
            offer.title = title
            fields.append("title")
        if "description" in d:
            offer.description = str(d["description"] or "")
            fields.append("description")
        if "pricing_mode" in d and d["pricing_mode"] in dict(MODE_CHOICES):
            offer.pricing_mode = d["pricing_mode"]
            fields.append("pricing_mode")
        if "price" in d:
            try:
                price = Decimal(str(d["price"]))
            except Exception:
                return Response({"detail": "price must be a number."}, status=status.HTTP_400_BAD_REQUEST)
            if price <= Decimal("0"):
                return Response({"detail": "Price must be greater than $0."}, status=status.HTTP_400_BAD_REQUEST)
            offer.price = price
            fields.append("price")
        if "currency" in d:
            offer.currency = str(d["currency"] or "USD")[:8]
            fields.append("currency")
        if "city" in d:
            offer.city = str(d["city"] or "")[:80]
            fields.append("city")
        if "latitude" in d:
            offer.latitude = near(d["latitude"])
            fields.append("latitude")
        if "longitude" in d:
            offer.longitude = near(d["longitude"])
            fields.append("longitude")
        if "remote_ok" in d:
            offer.remote_ok = bool(d["remote_ok"])
            fields.append("remote_ok")
        if "in_person_ok" in d:
            offer.in_person_ok = bool(d["in_person_ok"])
            fields.append("in_person_ok")
        if "callz_ok" in d:
            offer.callz_ok = bool(d["callz_ok"])
            fields.append("callz_ok")
        if "gates" in d:
            from apps.economy.gates import clean_gates
            offer.gates = clean_gates(d["gates"])
            fields.append("gates")
        if "is_active" in d:
            offer.is_active = bool(d["is_active"])
            fields.append("is_active")

        if not offer.remote_ok and not offer.in_person_ok:
            return Response({"detail": "A lesson has to be offered some way — remote or in person."},
                            status=status.HTTP_400_BAD_REQUEST)
        if not fields:
            return Response({"detail": "Nothing to change."}, status=status.HTTP_400_BAD_REQUEST)
        offer.save(update_fields=fields)
        return Response(offers_out([offer], request.user)[0])

    def delete(self, request, pk):
        offer = self._mine(request, pk)
        if not offer:
            return Response({"detail": "Not yours, or not here."}, status=status.HTTP_404_NOT_FOUND)
        if not offer.is_active:
            return Response({"detail": "Already unpublished."}, status=status.HTTP_400_BAD_REQUEST)
        offer.is_active = False
        offer.save(update_fields=["is_active"])
        return Response(offers_out([offer], request.user)[0])


def booking_dict(b, me, zone=""):
    teacher = b.offer.teacher_id == me.id
    now = timezone.now()
    row = LessonBookingSerializer(b).data
    open_ = b.status in (STATUS_REQUESTED, STATUS_ACCEPTED)
    over = bool(b.ends_at and b.ends_at <= now)
    return {**row, "teacher": teacher, "with": b.student.username if teacher else b.offer.teacher.username,
            "starts_at": b.starts_at, "ends_at": b.ends_at, "minutes": b.minutes, "money": b.money, "held_cents": b.held_cents,
            "you_get_cents": b.held_cents - b.fee_cents if teacher else None, "where": b.where if b.status != STATUS_REQUESTED else "",
            "problem": b.problem, "lesson_notes": b.lesson_notes, "over": over,
            "answer_by": money.answer_by(b) if b.status == STATUS_REQUESTED and b.money == "held" else None,
            "pays_at": money.pays_at(b) if b.money == "held" and b.status == STATUS_ACCEPTED and not b.problem else None,
            "cancel_pays_teacher": not teacher and b.status == STATUS_ACCEPTED and money.late(b, now), "can": can(b, teacher, open_, over), "ref": f"offer:{b.offer_id}"}


def can(b, teacher, open_, over):
    """What this person may press. The endpoint asks the same question, so a button that shows is one that works."""
    held = b.money == "held"
    out = []
    if teacher:
        if b.status == STATUS_REQUESTED:
            out += ["accept", "decline"]
        if b.status == STATUS_ACCEPTED:
            out += ["where"]
            if held and not over:
                out += ["cancel"]
            if held and over:
                out += ["refund"]
            if not held:
                out += ["complete"]     # booked before money was held: charged now, as it always was
        if b.status in (STATUS_ACCEPTED, STATUS_COMPLETED):
            out += ["notes"]
    elif open_:
        if not over:
            out += ["cancel"]
            if b.starts_at and not money.late(b):
                out += ["move"]
        elif b.status == STATUS_ACCEPTED and held:
            out += ["paid"] + ([] if b.problem else ["problem"])
    return out


def _tell(user, by, booking, text):
    from apps.economy.models import notify
    notify(user, "lesson", text, actor=by, item_id=f"lesson:{booking.id}")


class BookingListCreateView(APIView):
    """GET: my lessons, as a student and as a teacher. POST {offer, starts_at, method, note, price_cents}: ask for one. The money is
    taken and held here (`money.py`)."""

    permission_classes = [_Gate]

    def get(self, request):
        from .sweep import tidy
        mine = LessonBooking.objects.filter(Q(student=request.user) | Q(offer__teacher=request.user))
        tidy(mine)
        rows = [booking_dict(b, request.user) for b in mine.select_related("offer__teacher", "student").order_by("-created_at")[:400]]
        return Response({"as_student": [r for r in rows if not r["teacher"]], "as_teacher": [r for r in rows if r["teacher"]],
                         "money_rule": money.RULE})

    @transaction.atomic
    def post(self, request):
        from apps.economy.models import blocked_user_ids, wallet_for
        data = request.data or {}
        offer = LessonOffer.objects.select_related("teacher").filter(pk=_int(data.get("offer")), is_active=True).first()
        if not offer or offer.teacher_id in blocked_user_ids(request.user):
            return Response({"detail": "That lesson isn't here any more."}, status=404)
        if offer.teacher_id == request.user.id:
            return Response({"detail": "You can't book your own lesson."}, status=400)
        if offer.gates:
            from apps.economy.gates import failing_gate, member_metrics, refusal
            from apps.economy.models import profile_for
            origin = (offer.latitude, offer.longitude) if offer.latitude is not None else (None, None)
            failed = failing_gate(member_metrics(profile_for(request.user), origin), offer.gates)
            if failed:
                return Response(refusal(failed, offer.gates), status=403)

        method = str(data.get("method") or METHOD_IN_PERSON).strip()
        if method not in dict(METHOD_CHOICES):
            return Response({"detail": "Pick how the lesson happens."}, status=400)
        if method == METHOD_IN_PERSON and not offer.in_person_ok:
            return Response({"detail": "This teacher doesn't offer in-person lessons."}, status=400)
        if method == METHOD_REMOTE and not offer.remote_ok:
            return Response({"detail": "This teacher doesn't offer remote lessons."}, status=400)
        if method == METHOD_CALLZ:
            if not offer.callz_ok:
                return Response({"detail": "This teacher doesn't offer CallZ lessons."}, status=400)
            if get_user_tier(request.user) not in TOP:
                return Response(
                    {"detail": "CallZ lessons are StatZ-exclusive. Upgrade to StatZ to book over CallZ."},
                    status=403,
                )
        cents = total_of(offer)
        if data.get("price_cents") is not None and data["price_cents"] != cents:
            return Response({"detail": f"The price changed to ${cents / 100:.2f} while you were looking. Nothing was taken.",
                             "price_cents": cents}, status=409)

        # One booking at a time for a teacher, so two students can't both be told an hour is theirs.
        get_user_model().objects.select_for_update().get(pk=offer.teacher_id)
        at = times.parse(data.get("starts_at"))
        no = times.why_not(offer, request.user, at)
        if no:
            return Response({"detail": no}, status=409 if at else 400)
        booking = LessonBooking.objects.create(
            student=request.user, offer=offer, pricing_mode=offer.pricing_mode, currency=offer.currency, method=method,
            hours=(Decimal(offer.minutes) / 60).quantize(Decimal("0.01")), agreed_total=Decimal(cents) / 100, starts_at=at,
            minutes=offer.minutes, note=" ".join(str(data.get("note") or "").split())[:280])
        if not money.hold(booking, cents):
            booking.delete()
            have = wallet_for(request.user).money_cents
            return Response({"detail": f"This lesson is ${cents / 100:.2f} and your wallet has ${have / 100:.2f}. Nothing was taken.",
                             "short_cents": cents - have}, status=402)
        _tell(offer.teacher, request.user, booking, f"@{request.user.username} asked for {offer.title[:80]}. The money is held here. "
                                                    "Say yes or no.")
        return Response(booking_dict(booking, request.user), status=201)


def _int(v):
    return int(v) if str(v or "").isdigit() and len(str(v)) < 15 else None


def near(v):
    """A place to about a kilometre. The exact one is somebody's home, and nobody needs it to see how far a lesson is."""
    try:
        v = round(float(v), 2)
    except (TypeError, ValueError):
        return None
    return v if abs(v) <= 180 else None


class BookingActionView(APIView):
    """POST bookings/<id>/<action>/. What each person may press is `can`; who gets the money is `money.py`.

    Teacher: accept {where} · decline · cancel · where {where} · notes {notes} · refund · complete (booked before money was held).
    Student: cancel · move {starts_at} · paid ("it went well") · problem {problem}.
    The platform's owner, on one with a problem: paid · refund.
    """

    permission_classes = [_Gate]

    @transaction.atomic
    def post(self, request, pk, action):
        from apps.economy.views import is_owner
        me, d = request.user, request.data or {}
        booking = LessonBooking.objects.select_for_update().filter(pk=pk).first()
        if not booking:
            return Response({"detail": "Booking not found."}, status=404)
        teacher, student, title = booking.offer.teacher, booking.student, booking.offer.title[:80]
        is_teacher = teacher.id == me.id
        judge = is_owner(me) and me.id not in (teacher.id, student.id) and booking.problem and booking.money == "held"
        if not (is_teacher or student.id == me.id or judge):
            return Response({"detail": "Not your booking."}, status=403)
        now = timezone.now()
        allowed = ["paid", "refund"] if judge else can(booking, is_teacher, booking.status in (STATUS_REQUESTED, STATUS_ACCEPTED),
                                                       bool(booking.ends_at and booking.ends_at <= now))
        if action not in allowed:
            return Response({"detail": "That can't be done with this lesson now."}, status=400)
        other, usd = (student if is_teacher else teacher), f"${booking.held_cents / 100:.2f}"

        if action in ("accept", "where"):
            booking.where = " ".join(str(d.get("where") or "").split())[:300]
            if action == "accept":
                if booking.starts_at and booking.starts_at <= now:
                    return Response({"detail": "That time has passed. Decline it and the student gets their money back."}, status=409)
                booking.status = STATUS_ACCEPTED
            booking.save(update_fields=["status", "where", "updated_at"])
            _tell(student, me, booking, f"@{me.username} said yes: {title}." if action == "accept" else f"{title}: where it is was updated.")
        elif action in ("decline", "cancel"):
            end = STATUS_DECLINED if action == "decline" else STATUS_CANCELLED
            keeps = action == "cancel" and not is_teacher and booking.status == STATUS_ACCEPTED and money.late(booking, now)
            if booking.money == "held":
                money.pay(booking, end) if keeps else money.refund(booking, end)
            else:
                booking.status = end
                booking.save(update_fields=["status", "updated_at"])
            what = "said no to" if action == "decline" else "cancelled"
            if keeps:
                tail = f" It was less than {money.CANCEL_HOURS} hours away, so ${(booking.held_cents - booking.fee_cents) / 100:.2f} was paid to you."
            elif not booking.held_cents:
                tail = ""
            else:
                tail = f" {usd} is back in your wallet." if is_teacher else " Their money went back to them."
            _tell(other, me, booking, f"@{me.username} {what} {title}." + tail)
        elif action == "move":
            get_user_model().objects.select_for_update().get(pk=teacher.id)
            at = times.parse(d.get("starts_at"))
            no = times.why_not(booking.offer, student, at, skip=booking.pk)
            if no:
                return Response({"detail": no}, status=409 if at else 400)
            # The teacher agreed to the old time, not this one, so it is a question again.
            LessonBooking.objects.filter(pk=booking.pk).update(starts_at=at, status=STATUS_REQUESTED, where="", reminded="", created_at=now,
                                                               minutes=booking.offer.minutes if booking.status == STATUS_REQUESTED else booking.minutes)
            _tell(teacher, me, booking, f"@{me.username} wants another time for {title}. Say yes or no.")
        elif action == "paid":
            money.pay(booking)
            _tell(teacher, me, booking, f"{title}: ${(booking.held_cents - booking.fee_cents) / 100:.2f} is in your wallet.")
            if judge:
                _tell(student, me, booking, f"{title}: we looked at it, and the teacher was paid.")
        elif action == "refund":
            money.refund(booking, STATUS_CANCELLED)
            _tell(student, me, booking, f"{title}: {usd} is back in your wallet.")
            if judge:
                _tell(teacher, me, booking, f"{title}: we looked at it, and the student got their money back.")
        elif action == "problem":
            text = " ".join(str(d.get("problem") or "").split())
            if len(text) < 10:
                return Response({"detail": "Say what went wrong, in a sentence."}, status=400)
            booking.problem = text[:500]
            booking.save(update_fields=["problem", "updated_at"])
            _tell(teacher, me, booking, f"@{me.username} says something went wrong with {title}. The money is on hold until it's settled.")
            for boss in get_user_model().objects.filter(is_superuser=True, is_active=True)[:3]:
                if boss.id != teacher.id:
                    _tell(boss, me, booking, f"A lesson needs a decision: {title}, {usd}.")
        elif action == "notes":
            text = str(d.get("notes") or "").strip()
            if len(text) > 4000:
                return Response({"detail": "Keep the notes to 4,000 characters."}, status=400)
            booking.lesson_notes = text
            booking.save(update_fields=["lesson_notes", "updated_at"])
            if text:
                _tell(student, me, booking, f"@{me.username} wrote notes for you: {title}.")
        elif action == "complete":
            # Booked before money was held: the student is charged now, as they were told then.
            booking.status = STATUS_COMPLETED
            payment, created = LessonPayment.objects.get_or_create(
                booking=booking, defaults={"payer": student, "payee": teacher, "amount": booking.agreed_total, "currency": booking.currency})
            if created and payment.amount > 0:
                from apps.economy.models import pay_between

                amount_cents = int((payment.amount * 100).to_integral_value())
                if pay_between(student, teacher, amount_cents, note=f"LessonZ #{booking.id} · {title}"[:200]) is not None:
                    payment.settled = True
                    payment.save(update_fields=["settled"])
                    booking.money = "paid"
                # Not enough in the student's wallet: the lesson happened, so it still completes, and the payment says it is owed.
            booking.save()
        booking.refresh_from_db()
        if judge:
            return Response({"id": booking.id, "money": booking.money, "status": booking.status})
        return Response(booking_dict(booking, me))


class ProblemsView(APIView):
    """GET problems/: for the platform's owner, every lesson whose money is waiting on a decision."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.economy.views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform's owner sees these."}, status=403)
        rows = LessonBooking.objects.filter(money="held", status=STATUS_ACCEPTED).exclude(problem="").select_related("offer__teacher", "student")
        return Response({"problems": [{"id": b.id, "title": b.offer.title, "teacher": b.offer.teacher.username, "student": b.student.username,
                                       "held_cents": b.held_cents, "starts_at": b.starts_at, "problem": b.problem,
                                       "yours": request.user.id in (b.offer.teacher_id, b.student_id)} for b in rows[:100]]})
