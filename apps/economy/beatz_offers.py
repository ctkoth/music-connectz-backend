"""An artist names a price for one license, and the producer says yes, no, or another number.

An offer is an AMOUNT and never a message, so it can't be used to write to somebody who hasn't asked to be written to. Nothing
is held or charged while it waits, and a yes charges nothing either: the artist then buys at the agreed price, inside
`BUY_DAYS`, through the ordinary purchase with the ordinary quote. The producer turns offers on license by license.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .beatz import BEAT_PRICE_MIN_CENTS, options_of, refusal, shelf, tell
from .beatz_terms import OPTIONS, money
from .models import BeatOffer, BeatPurchase, BeatZ, blocked_user_ids

ANSWER_DAYS = 7
BUY_DAYS = 3
LIVE_MAX = 20            # waiting at once, per artist
A_DAY = 3                # per beat, per artist: a no is a no, not an opening
LIVE = (BeatOffer.OPEN, BeatOffer.COUNTERED, BeatOffer.ACCEPTED)
NOTE = (f"Nothing is held or charged by an offer. The producer has {ANSWER_DAYS} days to answer, and an agreed price is yours to buy at "
        f"for {BUY_DAYS} days.")


def offer_dict(o, user):
    over = o.state in LIVE and o.ends_at <= timezone.now()
    mine = o.buyer_id == user.id
    state = "ended" if over else o.state
    return {
        "id": o.id, "beat_id": o.beat_id, "title": o.beat.title, "option": o.option, "label": OPTIONS[o.option]["label"],
        "amount_cents": o.amount_cents, "asked_cents": o.asked_cents, "state": state, "ends_at": o.ends_at, "created_at": o.created_at,
        "mine": mine, "with": o.beat.producer.username if mine else o.buyer.username,
        # What this person can press now, so no screen works it out.
        "can": {("open", False): ["accept", "counter", "decline"], ("open", True): ["withdraw"], ("countered", True): ["accept", "decline"],
                ("countered", False): ["withdraw"], ("accepted", True): ["buy", "withdraw"]}.get((state, mine), []),
    }


def _amount(value, asked):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError("Say an amount.")
    if not BEAT_PRICE_MIN_CENTS <= n < asked:
        raise ValueError(f"An offer is from {money(BEAT_PRICE_MIN_CENTS)} up to just under the {money(asked)} it is listed at.")
    return n


class BeatOfferView(APIView):
    """POST beatz/<id>/offer/ {option, amount_cents}"""
    permission_classes = [IsAuthenticated]

    def post(self, request, beat_id):
        beat = shelf().filter(pk=beat_id).exclude(producer_id__in=blocked_user_ids(request.user)).first()
        opt = next((o for o in options_of(beat) if o["kind"] == request.data.get("option")), None) if beat else None
        if not opt:
            return Response({"detail": "Beat not found"}, status=status.HTTP_404_NOT_FOUND)
        if not opt["offers"]:
            return Response({"detail": "The producer isn't taking offers on that license."}, status=status.HTTP_400_BAD_REQUEST)
        held = BeatPurchase.objects.filter(beat=beat, buyer=request.user).values_list("option", flat=True)
        why = refusal(beat, opt, files=list(beat.files.all()), user=request.user, held=held)
        if why:
            return Response({"detail": why}, status=status.HTTP_400_BAD_REQUEST)
        try:
            n = _amount(request.data.get("amount_cents"), opt["price_cents"])
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        now = timezone.now()
        with transaction.atomic():
            BeatZ.objects.select_for_update().filter(pk=beat.pk).first()
            mine = BeatOffer.objects.filter(buyer=request.user)
            live = mine.filter(state__in=LIVE, ends_at__gt=now)
            if live.filter(beat=beat, option=opt["kind"]).exists():
                return Response({"detail": "You already have an offer on that license. Withdraw it to make another."}, status=status.HTTP_409_CONFLICT)
            if live.count() >= LIVE_MAX:
                return Response({"detail": f"You have {LIVE_MAX} offers waiting. Withdraw one first."}, status=status.HTTP_409_CONFLICT)
            if mine.filter(beat=beat, created_at__gt=now - timedelta(days=1)).count() >= A_DAY:
                return Response({"detail": f"That's {A_DAY} offers on this beat today. Try again tomorrow."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            o = BeatOffer.objects.create(beat=beat, buyer=request.user, option=opt["kind"], amount_cents=n, asked_cents=opt["price_cents"],
                                         ends_at=now + timedelta(days=ANSWER_DAYS))
        tell(beat.producer, f"@{request.user.username} offers {money(n)} for “{beat.title}” ({OPTIONS[opt['kind']]['label']}, listed at "
                            f"{money(opt['price_cents'])}).", "beatz:offers")
        return Response(offer_dict(o, request.user), status=status.HTTP_201_CREATED)


class BeatOffersView(APIView):
    """GET beatz/offers/: made and received. POST beatz/offers/<id>/ {do, amount_cents} answers one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = BeatOffer.objects.select_related("beat__producer", "buyer")
        return Response({"received": [offer_dict(o, request.user) for o in rows.filter(beat__producer=request.user)[:100]],
                         "made": [offer_dict(o, request.user) for o in rows.filter(buyer=request.user)[:100]], "note": NOTE})

    def post(self, request, offer_id):
        do = request.data.get("do")
        with transaction.atomic():
            o = BeatOffer.objects.select_for_update().filter(pk=offer_id).first()
            if not o or request.user.id not in (o.buyer_id, o.beat.producer_id):
                return Response({"detail": "Offer not found"}, status=status.HTTP_404_NOT_FOUND)
            if do == "buy" or do not in offer_dict(o, request.user)["can"]:
                return Response({"detail": "That offer has moved on. Look at it again.", "offer": offer_dict(o, request.user)}, status=status.HTTP_409_CONFLICT)
            now, mine = timezone.now(), o.buyer_id == request.user.id
            if do == "accept":
                o.state, o.ends_at = BeatOffer.ACCEPTED, now + timedelta(days=BUY_DAYS)
                text = f"@{request.user.username} said yes to {money(o.amount_cents)} for “{o.beat.title}”."
                text += "" if mine else f" It's yours to buy at that price for {BUY_DAYS} days."
            elif do == "counter":
                try:
                    o.amount_cents = _amount(request.data.get("amount_cents"), o.asked_cents)
                except ValueError as e:
                    return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
                o.state, o.ends_at = BeatOffer.COUNTERED, now + timedelta(days=ANSWER_DAYS)
                text = f"@{request.user.username} can do {money(o.amount_cents)} for “{o.beat.title}”."
            else:
                o.state = BeatOffer.DECLINED if do == "decline" else BeatOffer.WITHDRAWN
                text = f"@{request.user.username} {'said no to' if do == 'decline' else 'withdrew'} the offer on “{o.beat.title}”."
            o.save(update_fields=["state", "ends_at", "amount_cents"])
        tell(o.beat.producer if mine else o.buyer, text, "beatz:offers")
        return Response(offer_dict(o, request.user))
