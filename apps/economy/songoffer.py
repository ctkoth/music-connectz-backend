"""The report offer: 30% off the first StatZ payment, for 8 hours, once per member (Corey's numbers).

It starts when a Free member first sees a song report with something locked in it, or first turns down an upgrade
prompt, and never starts again: a clock that
came back with every song would be a deadline that doesn't end. The end is one stored time, so a reload cannot move it,
and the checkout reads that same time. A screen that still shows the price after the end gets a 409 and the real price,
never a quiet full charge.

Only the FIRST payment is cheaper (a Stripe coupon with `duration="once"`), and every line that states the price says what
comes after it. It only starts where a card can be taken, because an offer nobody can buy is not one.

StatZ, not Premium (Corey). Premium opens the same report at its usual price and the screen says so. While founding seats
are left they sell StatZ at the same 30% off for good, which is the better deal, so the offer names them and counts them.
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import FOUNDING_DISCOUNT, STATZ_PLANS

PERCENT_OFF = 30
HOURS = 8
PLANS = {k: p for k, p in STATZ_PLANS.items() if p["interval"]}      # lifetime has no "first payment"
COUPON = f"mcz-song-report-{PERCENT_OFF}-once"
ENDED = "That offer has ended, and nothing was charged. StatZ is at its usual price."


def state(user):
    """The member's live offer, or None: {percent_off, ends_at, plans: {month|year: {cents, was_cents}}, note}."""
    from .models import founding_status, membership_for
    m = membership_for(user)
    if m.tier != "free" or not m.report_offer_ends or m.report_offer_ends <= timezone.now():
        return None
    seats = founding_status()["remaining"] if round(FOUNDING_DISCOUNT * 100) >= PERCENT_OFF else 0
    return {"tier": "statz", "percent_off": PERCENT_OFF, "ends_at": m.report_offer_ends.isoformat(),
            "plans": {k: {"cents": round(p["cents"] * (100 - PERCENT_OFF) / 100), "was_cents": p["cents"]}
                      for k, p in PLANS.items()},
            "note": f"{PERCENT_OFF}% off the first payment, then the usual price. One time only.",
            "founding": {"left": seats, "note": (f"{seats} founding seat{'' if seats == 1 else 's'} left: the same "
                                                 "discount, and it stays for good.")} if seats else None}


def start(user):
    """Start the clock the first time a Free member meets a locked report. Returns the live offer, or None."""
    from .models import Membership, membership_for
    if settings.STRIPE_SECRET_KEY and membership_for(user).tier == "free":
        # Conditional, so two requests at once start one clock.
        Membership.objects.filter(user=user, report_offer_ends__isnull=True).update(
            report_offer_ends=timezone.now() + timedelta(hours=HOURS))
    return state(user)


def checkout_args(stripe, offer):
    """What a Stripe Checkout needs to charge the offer's price."""
    from datetime import datetime
    try:
        stripe.Coupon.create(id=COUPON, percent_off=PERCENT_OFF, duration="once", name=f"Song report: {PERCENT_OFF}% off")
    except stripe.InvalidRequestError as e:
        if getattr(e, "code", "") != "resource_already_exists":
            raise
    # Stripe's shortest checkout is 30 minutes, so one opened in the last half hour can be finished shortly after the end.
    ends = max(datetime.fromisoformat(offer["ends_at"]), timezone.now() + timedelta(minutes=31))
    return {"discounts": [{"coupon": COUPON}], "expires_at": int(ends.timestamp())}


def decline(user):
    """The member said no to the offer itself: end it now, for good. It cannot start again (`start` only fills a null)."""
    from .models import Membership
    now = timezone.now()
    Membership.objects.filter(user=user, report_offer_ends__gt=now).update(report_offer_ends=now)


class SongOfferView(APIView):
    """/api/songz/offer/ — my live offer, or null.

    GET never starts one. POST {"answer": "not_now"} is a Free member turning down an upgrade prompt: it starts the same
    one clock, if it never ran. POST {"answer": "no"} turns the offer itself down and ends it. `now` is the server's
    clock, so a phone set to the wrong time still counts down to the real end."""
    permission_classes = [IsAuthenticated]

    def _reply(self, user):
        return Response({"offer": state(user), "now": timezone.now().isoformat()})

    def get(self, request):
        return self._reply(request.user)

    def post(self, request):
        answer = request.data.get("answer")
        if answer == "not_now":
            start(request.user)
        elif answer == "no":
            decline(request.user)
        else:
            return Response({"detail": "answer must be not_now or no"}, status=400)
        return self._reply(request.user)
