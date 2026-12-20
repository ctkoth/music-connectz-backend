"""VenueZ — CollabZ when everyone is in the same room.

The whole app is one rule, stated once here so no screen has to restate it:

    Whoever RECEIVES the skill pays for it,
    and the price comes from whoever PROVIDES it.

    performance  the visitor came for the host      → visitor pays, host's rates
    session 🤝   the host wanted the room full      → host pays, visitor's rates
    free         nobody pays

Both directions read the same way, which is the point: a jam session is not a
different economy from a booking, it is the same economy with the arrow turned
round. That is why `quote_for` takes a side rather than branching on kind at
every call site.

The rate is ALWAYS the provider's own PersonaZ number, never a figure the
other side typed into a form — the same rule `post_cost_cents` follows, and
for the same reason: a price the counterparty can set is not a price.
"""
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .thoroughz import marks_by_username
from .models import VenueBooking, VenueEvent, award_spinaz, spend_spinaz, wallet_for
from .postz import (
    charge_skill_energy, post_cost_cents, skill_price_units, skill_prices, skills_from, undeclared_refusal,
)
from .gates import clean_gates, describe, failing_gate, member_metrics, refusal


def provider_for(event, visitor):
    """The user whose rates price this booking, or None when it is free."""
    side = event.provider_side()
    if side == "host":
        return event.host
    if side == "visitor":
        return visitor
    return None


def quote_for(event, visitor, skills=None, hours=None):
    """What this booking costs, who pays it, and the line items behind it.

    Quoted BEFORE anybody commits, and returned whole so the button can state
    the price rather than the result revealing it. A skill the provider has
    not priced contributes 0 and is still listed — a silent omission reads as
    a discount and then surprises somebody at the door.
    """
    hours = max(1, int(hours or event.hours or 1))
    names = [s for s in (skills if skills is not None else event.skills) or []
             if isinstance(s, str)][:40]

    if event.kind == VenueEvent.KIND_SPINAZ:
        # Flat entry, not skill-priced: the room's price is the room's, and it
        # is the same for every visitor and every number of hours.
        return {
            "kind": event.kind, "free": False, "amount_cents": 0,
            "spinaz": event.spinaz_price,
            "payer": "visitor", "payee": "host", "payer_is_host": False,
            "hours": hours, "basis": event.basis, "lines": [], "unpriced": [],
        }

    provider = provider_for(event, visitor)
    if provider is None:
        return {
            "kind": event.kind, "free": True, "amount_cents": 0,
            "payer": "", "payee": "", "hours": hours, "basis": event.basis,
            "lines": [], "unpriced": [],
        }

    rates = skill_prices(provider)
    units = skill_price_units(provider)
    lines, subtotal, per_work, unpriced = [], 0, 0, []
    for name in names:
        cents = rates.get(name.strip(), 0)
        if not cents:
            unpriced.append(name.strip())
        unit = units.get(name.strip(), "hour")
        lines.append({"skill": name.strip(), "cents": cents, **({"unit": unit} if cents else {})})
        if unit == "work" and cents:
            per_work += cents          # a price per finished work is charged once, not per hour
        else:
            subtotal += cents

    # An hourly event multiplies the hourly prices by the hours; a price set PER WORK is charged
    # once however long the room runs. An agreed total is the total either way.
    if event.basis == VenueEvent.BASIS_HOUR:
        amount = subtotal * hours + per_work
    else:
        amount = subtotal + per_work

    host_pays = event.kind == VenueEvent.KIND_SESSION
    return {
        "kind": event.kind,
        "free": False,
        "amount_cents": amount,
        "hourly_cents": subtotal,
        "work_cents": per_work,
        "hours": hours,
        "basis": event.basis,
        # Said as sides, not usernames, so the client can render it before a
        # visitor is even chosen.
        "payer": "host" if host_pays else "visitor",
        "payee": "visitor" if host_pays else "host",
        "payer_is_host": host_pays,
        "lines": lines,
        # Named rather than dropped: "you listed 3 skills, 2 of them are
        # priced" is a fact the provider can act on by pricing the third.
        "unpriced": unpriced,
    }


FOR_CONDITION_MIN_AGE = 18
FOR_CONDITION_NOTE = ("This room is for people who share this. It's a theme, not a check: any adult can come, "
                      "and the host sees nothing about you beyond your booking.")


def _for_condition(d):
    return str(d.get("for_condition") or "").strip()[:80]


def age_ok(user, event):
    """Whether this member clears the room's age rule.

    Unknown age fails a restricted room. An IRL door is the one place where
    "we could not tell" must not resolve to "come in" — the read path already
    re-applies the age gate for explicit voice, and this is the same rule
    where the consequence is physical rather than textual.
    """
    if not event.min_age:
        return True, ""
    # profile_age parses the stored "YYYY-MM-DD" string and answers None when
    # it cannot. Reused rather than reimplemented: `birthday` is a CharField,
    # and a second parser beside the first is how one of them ends up wrong.
    from .models import profile_age, profile_for
    age = profile_age(profile_for(user))
    if age is None:
        return False, ("This one is %d+ and your birthday isn't on your "
                       "profile yet." % event.min_age)
    if age < event.min_age:
        return False, "This one is %d+." % event.min_age
    return True, ""


def seats_left(event):
    taken = event.bookings.filter(status__in=[
        VenueBooking.STATUS_ACCEPTED, VenueBooking.STATUS_ATTENDED,
    ]).count()
    return max(0, event.capacity - taken)


def gate_fail(user, event):
    """The range this member is outside of, or None. Distance is measured from
    the host's shared location, the way BattleZ measures it."""
    if not event.gates:
        return None
    from .models import profile_for
    hp = profile_for(event.host)
    origin = (hp.lat, hp.lng) if (hp.share_location and hp.lat is not None) else (None, None)
    return failing_gate(member_metrics(profile_for(user), origin), event.gates)


def can_book(user, event):
    """(ok, reason). Every refusal is a sentence somebody can act on."""
    if event.host_id == user.id:
        return False, "It's your own venue."
    if event.status == VenueEvent.STATUS_CANCELLED:
        return False, "That venue was cancelled."
    if event.status == VenueEvent.STATUS_DONE or event.starts_at < timezone.now():
        return False, "That one has already happened."
    if not seats_left(event):
        return False, "It's full."
    ok, why = age_ok(user, event)
    if not ok:
        return False, why
    failed = gate_fail(user, event)
    if failed:
        return False, refusal(failed, event.gates)["detail"]
    return True, ""


def _venue_target(event):
    return {"app_key": "venuez", "target": f"venuez:{event.id}"}


def refund_spinaz(b, why):
    """Give a held entry back to the visitor. Safe to call twice."""
    if b.spinaz_held and not b.spinaz_settled:
        award_spinaz(b.visitor, b.spinaz_held, f"VenueZ refund — {why}: {b.event.title}",
                     **_venue_target(b.event))
        b.spinaz_settled = True
        b.save(update_fields=["spinaz_settled"])


def settle_spinaz(event):
    """Pay held entries to the host once the event has started.

    Lazy, on read: nothing in this app runs on a timer, and the host is the
    one who looks at their own past rooms. Before the start nothing has been
    paid to anybody, so a cancel is a clean refund rather than a claw-back.
    """
    if event.kind != VenueEvent.KIND_SPINAZ or event.starts_at > timezone.now():
        return
    due = event.bookings.filter(status=VenueBooking.STATUS_ACCEPTED,
                                spinaz_held__gt=0, spinaz_settled=False)
    for b in due.select_related("visitor"):
        award_spinaz(event.host, b.spinaz_held,
                     f"VenueZ entry from {b.visitor.username}: {event.title}",
                     **_venue_target(event))
        b.spinaz_settled = True
        b.save(update_fields=["spinaz_settled"])


def address_for(event, user):
    """The doorstep, and only for somebody entitled to stand on it.

    The host always sees it. A visitor sees it once their booking is ACCEPTED
    — not when they request one, because a request nobody approved should not
    hand out an address, and not on the public listing, because a listing that
    pairs an address with the hours its owner will be busy is a different
    product from the one this is meant to be.
    """
    if not event.address:
        return ""
    if event.host_id == user.id:
        return event.address
    booked = event.bookings.filter(
        visitor=user,
        status__in=[VenueBooking.STATUS_ACCEPTED, VenueBooking.STATUS_ATTENDED],
    ).exists()
    return event.address if booked else ""


# ---- API -------------------------------------------------------------------
from django.db import transaction                       # noqa: E402
from rest_framework import status                       # noqa: E402
from rest_framework.permissions import IsAuthenticated  # noqa: E402
from rest_framework.response import Response            # noqa: E402
from rest_framework.views import APIView                # noqa: E402


# ---- Money for skill-priced rooms ------------------------------------------
# A quote that nothing ever charged is a price nobody is paid. The money goes
# through CollabZ's escrow — the same deal, window, release and dispute every
# collab has — rather than a second place cash can sit.
#
#   performance  the visitor's money is held when they ASK (asking at the
#                stated price is their agreement)
#   session      the host's money is held when they ACCEPT
#
# Declining, cancelling before the start, or the host calling the room off
# refunds it. Otherwise it releases to the provider after the room has run
# plus the normal CollabZ dispute window, or sooner if the payer releases it.

def open_escrow(b, payer, payee):
    """Hold the frozen quote from `payer` in a CollabDeal for `payee`.
    Returns None, or the shortfall in cents when the payer can't cover it."""
    from datetime import timedelta
    from .collab import _locked_wallet, escrow_release_days
    from .models import CollabDeal, Transaction, membership_for
    cents = int(b.quoted_cents or 0)
    if cents <= 0 or b.deal_id:
        return None
    w = _locked_wallet(payer)
    if w.money_cents < cents:
        return cents - w.money_cents
    w.money_cents -= cents
    w.save(update_fields=["money_cents", "updated_at"])
    title = f"VenueZ: {b.event.title}"[:160]
    Transaction.objects.create(user=payer, kind=Transaction.KIND_SPEND, amount_cents=-cents,
                               dev_tax_cents=0, note=f"VenueZ escrow hold: {b.event.title}"[:200])
    deal = CollabDeal.objects.create(
        initiator=b.event.host, title=title, currency=CollabDeal.CURRENCY_MONEY,
        status=CollabDeal.STATUS_FUNDED, held_cents=cents,
        participants=[
            {"username": payer.username, "tier": membership_for(payer).tier, "worth_cents": 0,
             "pays_cents": cents, "receives_cents": 0, "funded": True, "stake_paid": 0},
            {"username": payee.username, "tier": membership_for(payee).tier, "worth_cents": cents,
             "pays_cents": 0, "receives_cents": cents, "funded": False, "stake_paid": 0},
        ],
    )
    # The window starts when the room ENDS, not when it was booked — a room
    # three weeks out must not pay out before anybody has stood in it.
    ends = b.event.starts_at + timedelta(hours=b.hours or b.event.hours or 1)
    deal.auto_release_at = max(ends, timezone.now()) + timedelta(days=escrow_release_days(deal))
    deal.save(update_fields=["auto_release_at"])
    b.deal = deal
    b.save(update_fields=["deal"])
    return None


def refund_escrow(b):
    from .collab import refund_deal
    from .models import CollabDeal
    if b.deal_id and b.deal.status in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED,
                                       CollabDeal.STATUS_DISPUTED):
        refund_deal(b.deal)


def booking_dict(b, viewer):
    return {
        "id": b.id,
        "event": b.event_id,
        "visitor": b.visitor.username,
        "status": b.status,
        "skills": b.skills,
        "hours": b.hours,
        # The quote FROZEN at the moment both sides could see it. A PersonaZ
        # rate edited afterwards cannot move what was agreed, which is the
        # difference between a price and a bill.
        "quoted_cents": b.quoted_cents,
        "payer_is_host": b.payer_is_host,
        "spinaz_held": b.spinaz_held,
        # Where the money is: the CollabZ deal holding it, so either side can
        # release, dispute or just see when it pays.
        "escrow": ({"deal": b.deal_id, "status": b.deal.status,
                    "auto_release_at": b.deal.auto_release_at} if b.deal_id else None),
        "spinaz_settled": b.spinaz_settled,
        "mine": b.visitor_id == viewer.id,
        "created_at": b.created_at,
    }


def event_dict(event, viewer, marks=None):
    """One venue, and everything a member needs BEFORE committing to it."""
    settle_spinaz(event)
    if event.starts_at <= timezone.now():
        from .collab import maybe_auto_release
        for bk in event.bookings.filter(deal__isnull=False).select_related("deal"):
            maybe_auto_release(bk.deal)
    q = quote_for(event, viewer)
    ok, why = can_book(viewer, event)
    mine = event.host_id == viewer.id
    my = event.bookings.filter(visitor=viewer).first()
    if marks is None:
        marks = marks_by_username([event.host.username])
    return {
        "id": event.id,
        "host": event.host.username,
        "host_mark": marks.get(event.host.username),
        "mine": mine,
        "kind": event.kind,
        "category": event.category,
        "gates": event.gates,
        "spinaz_price": event.spinaz_price,
        "title": event.title,
        "description": event.description,
        "area": event.area,
        # Empty until a booking is ACCEPTED. Asking is not being let in.
        "address": address_for(event, viewer),
        "starts_at": event.starts_at,
        "hours": event.hours,
        "basis": event.basis,
        "skills": event.skills,
        "capacity": event.capacity,
        "seats_left": seats_left(event),
        "min_age": event.min_age,
        "for_condition": event.for_condition,
        "for_condition_note": FOR_CONDITION_NOTE if event.for_condition else "",
        "status": event.status,
        # The price, stated before the button that agrees to it — and stated
        # in BOTH directions, because on a session the host is the one paying
        # and a screen that only ever renders "what this costs you" would be
        # wrong half the time.
        "quote": q,
        "can_book": ok,
        "why_not": why,
        "my_booking": booking_dict(my, viewer) if my else None,
        # Who was there is who may judge it — see the note above VENUE_ITEM.
        "rating": venue_rating_state(event, viewer),
        "bookings": ([booking_dict(b, viewer) for b in
                      event.bookings.select_related("visitor")[:100]]
                     if mine else []),
        # Nothing is a dead end: a venue is a room full of people who could
        # work together, so it opens into the app that handles that.
        "open_in": [{
            "app": "collabz", "target": "collabz-deals",
            "label": "Start a collab from this",
            "what": "Turn who turned up into a deal with the worth written down.",
        }],
    }


def _int(d, key, default, lo, hi):
    try:
        return max(lo, min(hi, int(d.get(key, default))))
    except (TypeError, ValueError):
        return default


def _near_filter(request, events):
    """Distance from the VIEWER to each venue's HOST, for the list's "within N km".

    Both ends are positions members chose to share (ProfileZ → Share my approximate location,
    stored rounded to about 1 km), so the number is shown whole. A viewer who has not shared
    has no origin, so there is nothing to measure from: the list is NOT filtered and `note`
    says why, rather than hiding venues behind a number that cannot be computed. A host who has
    not shared cannot be measured, and under an active filter those venues are left out and
    counted in `hidden_no_location`, so the screen can say so. Your own venues always show."""
    from .models import Profile, haversine_km, profile_for
    q = request.query_params.get("max_km", "")
    try:
        max_km = float(q) if q != "" else None
    except ValueError:
        max_km = None
    if max_km is not None and not (0 < max_km <= 20000):
        max_km = None
    me = profile_for(request.user)
    origin = (me.lat, me.lng) if (me.share_location and me.lat is not None and me.lng is not None) else None
    out = {"origin": origin, "max_km": max_km, "km": {}, "hidden_far": 0, "hidden_no_location": 0, "note": ""}
    if not origin:
        if max_km is not None:
            out["note"] = ("Share your approximate location in ProfileZ to filter by distance. "
                           "Nothing is hidden until you do.")
        return out
    hosts = {p.user_id: p for p in Profile.objects.filter(user_id__in={e.host_id for e in events})}
    for e in events:
        hp = hosts.get(e.host_id)
        if hp and hp.share_location and hp.lat is not None and hp.lng is not None:
            out["km"][e.id] = round(haversine_km(origin[0], origin[1], hp.lat, hp.lng))
    return out



class VenueListView(APIView):
    """GET the venues worth showing; POST a new one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cat = request.query_params.get("category", "")
        rows = (VenueEvent.objects
                .filter(starts_at__gte=timezone.now())
                .exclude(status=VenueEvent.STATUS_CANCELLED))
        mine = VenueEvent.objects.filter(host=request.user)
        if cat in dict(VenueEvent.CATEGORY_CHOICES):
            rows, mine = rows.filter(category=cat), mine.filter(category=cat)
        # HealthZ: ?for=asthma — rooms a host made for people who share that. Adults only, both ways:
        # a minor's list never carries these rooms, whatever they ask for.
        from .models import adult_only_reason
        minor = bool(adult_only_reason(request.user))
        for_term = request.query_params.get("for", "").strip()[:80]
        if minor:
            rows, mine = rows.filter(for_condition=""), mine.filter(for_condition="")
        elif for_term:
            rows, mine = rows.filter(for_condition__icontains=for_term), mine.filter(for_condition__icontains=for_term)
        rows = rows.select_related("host").prefetch_related("bookings__visitor")[:100]
        mine = mine.select_related("host").prefetch_related("bookings__visitor")[:100]
        seen, out = set(), []
        everything = list(rows) + list(mine)
        marks = marks_by_username({e.host.username for e in everything})
        near = _near_filter(request, everything)
        for e in everything:
            if e.id in seen:
                continue
            seen.add(e.id)
            d = event_dict(e, request.user, marks)
            if near["origin"]:
                d["distance_km"] = near["km"].get(e.id)
                if near["max_km"] is not None and e.host_id != request.user.id:
                    km = near["km"].get(e.id)
                    if km is None:
                        near["hidden_no_location"] += 1
                        continue
                    if km > near["max_km"]:
                        near["hidden_far"] += 1
                        continue
            out.append(d)
        return Response({"venues": out, "near": {
            "viewer_shares": bool(near["origin"]),
            "max_km": near["max_km"] if near["origin"] else None,
            "hidden_far": near["hidden_far"],
            "hidden_no_location": near["hidden_no_location"],
            "note": near["note"],
            "open_in": {"tab": "profilez", "target": "location-share"},
        }})

    def post(self, request):
        d = request.data or {}
        title = str(d.get("title", "")).strip()[:160]
        area = str(d.get("area", "")).strip()[:120]
        kind = str(d.get("kind", "")).strip()
        if not title or not area:
            return Response({"detail": "A venue needs a title and an area."},
                            status=status.HTTP_400_BAD_REQUEST)
        if kind not in dict(VenueEvent.KIND_CHOICES):
            return Response({"detail": "kind must be performance|session|free|spinaz"},
                            status=status.HTTP_400_BAD_REQUEST)
        spinaz_price = _int(d, "spinaz_price", 0, 0, 100000)
        if kind == VenueEvent.KIND_SPINAZ and spinaz_price < 1:
            return Response({"detail": "A SpinaZ room needs an entry price of at least 1 🍥."},
                            status=status.HTTP_400_BAD_REQUEST)
        if kind != VenueEvent.KIND_SPINAZ:
            spinaz_price = 0
        category = d.get("category") if d.get("category") in dict(VenueEvent.CATEGORY_CHOICES) \
            else VenueEvent.CATEGORY_MUSIC

        for_condition = _for_condition(d)
        if for_condition:
            from .models import adult_only_reason
            why = adult_only_reason(request.user)
            if why:
                return Response({"detail": why, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)

        starts_at = parse_datetime(str(d.get("starts_at", "")))
        if not starts_at:
            return Response({"detail": "starts_at must be an ISO datetime."},
                            status=status.HTTP_400_BAD_REQUEST)
        if timezone.is_naive(starts_at):
            starts_at = timezone.make_aware(starts_at)
        if starts_at < timezone.now():
            return Response({"detail": "That's in the past."},
                            status=status.HTTP_400_BAD_REQUEST)

        skills = [str(s).strip()[:80] for s in (d.get("skills") or [])
                  if str(s).strip()][:40]
        basis = (d.get("basis") if d.get("basis") in dict(VenueEvent.BASIS_CHOICES)
                 else VenueEvent.BASIS_HOUR)

        event = VenueEvent.objects.create(
            host=request.user, kind=kind, title=title, area=area,
            description=str(d.get("description", ""))[:4000],
            address=str(d.get("address", "")).strip()[:300],
            starts_at=starts_at, hours=_int(d, "hours", 1, 1, 24), basis=basis,
            skills=skills, capacity=_int(d, "capacity", 1, 1, 500),
            min_age=max(_int(d, "min_age", 0, 0, 99), FOR_CONDITION_MIN_AGE if for_condition else 0),
            for_condition=for_condition,
            category=category, spinaz_price=spinaz_price,
            gates=clean_gates(d.get("gates")),
        )
        from .newpost_notify import announce_item
        announce_item(request.user, f"@{request.user.username} listed a night: {event.title[:60]}", f"venue:{event.pk}",
                      own_text=f"Your night is listed: {event.title[:60]}")
        return Response(event_dict(event, request.user),
                        status=status.HTTP_201_CREATED)


class VenueDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        event = VenueEvent.objects.select_related("host").filter(pk=pk).first()
        if not event:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(event_dict(event, request.user))

    def patch(self, request, pk):
        """Fix a listing instead of cancelling it (which refunds and closes
        every booking) and reposting. Every booking's own price is frozen at
        the moment it was made (`booking_dict`'s own comment: "a PersonaZ
        rate edited afterwards cannot move what was agreed"), so most of a
        listing can change freely under bookings that already exist without
        touching what anyone already agreed to pay:

        - title/description/area/address/category/min_age/gates/basis/
          skills/starts_at(future)/hours/spinaz_price are always editable
          by the host, while the listing isn't cancelled or done.
        - capacity may change either way, but never below the seats already
          ACCEPTED or ATTENDED — shrinking under people already in the room.
        - `kind` decides WHO pays WHOM (`quote_for`'s whole job), so it is
          locked the moment this listing has a single booking of ANY status,
          even just requested — changing it after that would leave an
          existing booking's `payer_is_host` answering a question the live
          listing no longer asks.
        """
        event = VenueEvent.objects.filter(pk=pk, host=request.user).first()
        if not event:
            return Response({"detail": "Not yours, or not here."}, status=status.HTTP_404_NOT_FOUND)
        if event.status in (VenueEvent.STATUS_CANCELLED, VenueEvent.STATUS_DONE):
            return Response({"detail": f"Can't edit a {event.status} listing."},
                            status=status.HTTP_409_CONFLICT)

        d = request.data or {}
        fields = []

        if "kind" in d:
            if event.bookings.exists():
                return Response({"detail": "Can't change what kind of room this is once "
                                           "somebody has asked for a seat."},
                                status=status.HTTP_409_CONFLICT)
            kind = str(d["kind"]).strip()
            if kind not in dict(VenueEvent.KIND_CHOICES):
                return Response({"detail": "kind must be performance|session|free|spinaz"},
                                status=status.HTTP_400_BAD_REQUEST)
            event.kind = kind
            fields.append("kind")

        if "title" in d:
            title = str(d["title"]).strip()[:160]
            if not title:
                return Response({"detail": "A venue needs a title."}, status=status.HTTP_400_BAD_REQUEST)
            event.title = title
            fields.append("title")
        if "area" in d:
            area = str(d["area"]).strip()[:120]
            if not area:
                return Response({"detail": "A venue needs an area."}, status=status.HTTP_400_BAD_REQUEST)
            event.area = area
            fields.append("area")
        if "description" in d:
            event.description = str(d["description"] or "")[:4000]
            fields.append("description")
        if "address" in d:
            event.address = str(d["address"] or "").strip()[:300]
            fields.append("address")
        if "category" in d and d["category"] in dict(VenueEvent.CATEGORY_CHOICES):
            event.category = d["category"]
            fields.append("category")
        if "basis" in d and d["basis"] in dict(VenueEvent.BASIS_CHOICES):
            event.basis = d["basis"]
            fields.append("basis")
        if "skills" in d:
            event.skills = [str(s).strip()[:80] for s in (d["skills"] or []) if str(s).strip()][:40]
            fields.append("skills")
        if "min_age" in d:
            event.min_age = _int(d, "min_age", event.min_age, 0, 99)
            fields.append("min_age")
        if "for_condition" in d:
            fc = _for_condition(d)
            if fc:
                from .models import adult_only_reason
                why = adult_only_reason(request.user)
                if why:
                    return Response({"detail": why, "adult_only": True}, status=status.HTTP_403_FORBIDDEN)
                event.min_age = max(event.min_age, FOR_CONDITION_MIN_AGE)
                if "min_age" not in fields:
                    fields.append("min_age")
            event.for_condition = fc
            fields.append("for_condition")
        if "gates" in d:
            event.gates = clean_gates(d["gates"])
            fields.append("gates")
        if "hours" in d:
            event.hours = _int(d, "hours", event.hours, 1, 24)
            fields.append("hours")
        if "starts_at" in d:
            starts_at = parse_datetime(str(d["starts_at"]))
            if not starts_at:
                return Response({"detail": "starts_at must be an ISO datetime."},
                                status=status.HTTP_400_BAD_REQUEST)
            if timezone.is_naive(starts_at):
                starts_at = timezone.make_aware(starts_at)
            if starts_at < timezone.now():
                return Response({"detail": "That's in the past."}, status=status.HTTP_400_BAD_REQUEST)
            event.starts_at = starts_at
            fields.append("starts_at")
        if "capacity" in d:
            held = event.bookings.filter(status__in=[VenueBooking.STATUS_ACCEPTED,
                                                      VenueBooking.STATUS_ATTENDED]).count()
            capacity = _int(d, "capacity", event.capacity, 1, 500)
            if capacity < held:
                return Response({"detail": f"{held} seats are already accepted — capacity can't drop below that."},
                                status=status.HTTP_409_CONFLICT)
            event.capacity = capacity
            fields.append("capacity")
        if "spinaz_price" in d:
            event.spinaz_price = _int(d, "spinaz_price", event.spinaz_price, 0, 100000)
            fields.append("spinaz_price")
        # Whatever kind the listing ends this request as — just changed, or
        # unchanged — is the one the price rule applies to.
        if event.kind == VenueEvent.KIND_SPINAZ and event.spinaz_price < 1:
            return Response({"detail": "A SpinaZ room needs an entry price of at least 1 🍥."},
                            status=status.HTTP_400_BAD_REQUEST)
        if event.kind != VenueEvent.KIND_SPINAZ and event.spinaz_price:
            event.spinaz_price = 0
            if "spinaz_price" not in fields:
                fields.append("spinaz_price")

        if not fields:
            return Response({"detail": "Nothing to change."}, status=status.HTTP_400_BAD_REQUEST)
        event.save(update_fields=fields)
        return Response(event_dict(event, request.user))

    def delete(self, request, pk):
        """The host calls it off. Bookings are told by the status, not deleted —
        somebody who was accepted needs to see that it is cancelled, not find
        an empty page where their evening was."""
        event = VenueEvent.objects.filter(pk=pk, host=request.user).first()
        if not event:
            return Response({"detail": "Not yours, or not here."},
                            status=status.HTTP_404_NOT_FOUND)
        event.status = VenueEvent.STATUS_CANCELLED
        event.save(update_fields=["status"])
        for b in event.bookings.filter(spinaz_held__gt=0, spinaz_settled=False).select_related("visitor", "event"):
            refund_spinaz(b, "the host cancelled")
        for b in event.bookings.filter(deal__isnull=False).select_related("deal"):
            refund_escrow(b)
        return Response(event_dict(event, request.user))


class VenueBookView(APIView):
    """Ask for a seat. The quote is frozen here, before the host answers."""
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        event = (VenueEvent.objects.select_for_update()
                 .select_related("host").filter(pk=pk).first())
        if not event:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)

        ok, why = can_book(request.user, event)
        if not ok:
            return Response({"detail": why}, status=status.HTTP_409_CONFLICT)
        if event.bookings.filter(visitor=request.user).exists():
            return Response({"detail": "You've already asked for this one."},
                            status=status.HTTP_409_CONFLICT)

        d = request.data or {}
        asked = skills_from(d)
        refused = undeclared_refusal(request.user, asked)
        if refused:
            return Response(refused[0], status=refused[1])
        skills = asked or list(event.skills or [])
        hours = _int(d, "hours", event.hours, 1, 24)
        q = quote_for(event, request.user, skills=skills, hours=hours)

        # ⚡ is what it costs to PUT THIS UP, so the visitor asking for the seat
        # pays it, out of their own rates — money's host/visitor direction is a
        # separate question and `quote_for` above is the one that answers it.
        # Charging the host here would have let anybody drain a host's ⚡ by
        # asking for seats they never agreed to, and told them the host's
        # balance while they did it.
        #
        # Only the skills the visitor NAMED are charged for. Falling back to the
        # room's own list would bill somebody for a line they never wrote.
        held = 0
        if event.kind == VenueEvent.KIND_SPINAZ:
            if spend_spinaz(request.user, event.spinaz_price,
                            f"VenueZ entry held: {event.title}", **_venue_target(event)) is None:
                have = max(0, wallet_for(request.user).spinaz or 0)
                return Response({"detail": f"Entry is {event.spinaz_price} 🍥 and you have {have}.",
                                 "spinaz_needed": event.spinaz_price, "spinaz_available": have},
                                status=status.HTTP_402_PAYMENT_REQUIRED)
            held = event.spinaz_price

        energy, denied = charge_skill_energy(request.user, asked)
        if denied:
            if held:
                award_spinaz(request.user, held, f"VenueZ entry returned: {event.title}",
                             **_venue_target(event))
            body, code = denied
            body["detail"] = (f"Asking for this seat costs {body['energy_needed']} ⚡ "
                              f"and you have {body['energy_available']}.")
            return Response(body, status=code)

        b = VenueBooking.objects.create(
            event=event, visitor=request.user, skills=skills, hours=hours,
            quoted_cents=q["amount_cents"], payer_is_host=q.get("payer_is_host", False),
            spinaz_held=held,
        )
        if event.kind == VenueEvent.KIND_PERFORMANCE and b.quoted_cents:
            short = open_escrow(b, request.user, event.host)
            if short:
                # Undo the booking, the ⚡ and any 🍥 in one go — nothing was asked for.
                transaction.set_rollback(True)
                return Response({
                    "detail": f"This seat is ${b.quoted_cents / 100:.2f} and you're "
                              f"${short / 100:.2f} short.",
                    "insufficient": True, "resource": "money",
                    "need_cents": b.quoted_cents, "short_cents": short,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)

        # ZodiacZ — Sagittarius goes. Every VenuZ room is a physical one, so
        # asking for a seat IS the action; the stretch is the length of the
        # booking, which is the only thing here we actually measure.
        from .signbonus import try_award
        try_award(request.user, "venue_book", stretch=hours >= 3)

        return Response({"booking": booking_dict(b, request.user),
                         "venue": event_dict(event, request.user), **energy},
                        status=status.HTTP_201_CREATED)


class VenueQuoteView(APIView):
    """GET what THIS booking costs, for the skills and hours actually asked for.

    The quote on the listing is the room's own defaults. The moment a visitor
    names their own skills or a different number of hours, that figure stops
    being the one that will be charged — and a price that no longer matches the
    button it sits above is the bill this rule exists to stop.

    So it runs the SAME `quote_for` the booking runs, and prices the ⚡ off the
    same `post_cost_cents`, rather than the screen doing arithmetic of its own.
    Money and ⚡ are quoted together because they answer different questions and
    a member is about to commit to both: money can be owed BY the host (a
    session pays the visitor), while the ⚡ is always the asker's, for the skills
    the asker named.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        event = VenueEvent.objects.select_related("host").filter(pk=pk).first()
        if not event:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)

        # A GET carries them comma-joined, the way PostCostView takes them.
        raw = request.query_params.get("skills", "")
        asked = [s for s in (x.strip()[:80] for x in raw.split(",")) if s][:40]
        skills = asked or list(event.skills or [])
        hours = _int(request.query_params, "hours", event.hours, 1, 24)

        # Only the named skills are charged in ⚡ — the rule the booking follows,
        # quoted here by the same helper so the two cannot answer differently.
        cost, lines = post_cost_cents(request.user, asked, floor=0)
        have = max(0, wallet_for(request.user).energy or 0)
        return Response({
            "quote": quote_for(event, request.user, skills=skills, hours=hours),
            "energy": {
                "cost": cost,
                "lines": lines,
                "available": have,
                "affordable": have >= cost,
                "short": max(0, cost - have),
            },
            # Which list priced it, so the screen can say whose skills these are
            # rather than implying the member chose a list they never touched.
            "skills": skills,
            "named": bool(asked),
        })


class VenueBookingRespondView(APIView):
    """The host says yes or no. Yes is what releases the address."""
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        b = (VenueBooking.objects.select_for_update()
             .select_related("event", "visitor").filter(pk=pk).first())
        if not b or b.event.host_id != request.user.id:
            return Response({"detail": "Not yours, or not here."},
                            status=status.HTTP_404_NOT_FOUND)
        if b.status != VenueBooking.STATUS_REQUESTED:
            return Response({"detail": f"That booking is already {b.status}."},
                            status=status.HTTP_409_CONFLICT)

        accept = bool((request.data or {}).get("accept"))
        if accept and not seats_left(b.event):
            return Response({"detail": "It's full."}, status=status.HTTP_409_CONFLICT)
        # The age rule is re-checked at acceptance, not only at the request.
        # A birthday can be edited in between, and the door is the moment that
        # matters.
        if accept:
            age_pass, age_why = age_ok(b.visitor, b.event)
            if not age_pass:
                return Response({"detail": age_why}, status=status.HTTP_409_CONFLICT)
            failed = gate_fail(b.visitor, b.event)
            if failed:
                return Response({"detail": f"@{b.visitor.username} is outside this room's RequirementZ now — "
                                           f"{describe(failed, b.event.gates)}."},
                                status=status.HTTP_409_CONFLICT)

        if accept and b.event.kind == VenueEvent.KIND_SESSION and b.quoted_cents:
            short = open_escrow(b, request.user, b.visitor)
            if short:
                return Response({
                    "detail": f"Accepting pays @{b.visitor.username} ${b.quoted_cents / 100:.2f} "
                              f"and you're ${short / 100:.2f} short.",
                    "insufficient": True, "resource": "money",
                    "need_cents": b.quoted_cents, "short_cents": short,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)
        b.status = (VenueBooking.STATUS_ACCEPTED if accept
                    else VenueBooking.STATUS_DECLINED)
        b.save(update_fields=["status"])
        if not accept:
            refund_spinaz(b, "declined")
            refund_escrow(b)
        return Response({"booking": booking_dict(b, request.user),
                         "venue": event_dict(b.event, request.user)})


class VenueBookingCancelView(APIView):
    """Either side can withdraw. Both are allowed for the same reason a
    dispute is: the cheap failure is somebody not turning up, and the
    expensive one is somebody turning up to a room that isn't there."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        b = (VenueBooking.objects.select_related("event", "visitor")
             .filter(pk=pk).first())
        if not b or request.user.id not in (b.visitor_id, b.event.host_id):
            return Response({"detail": "Not yours, or not here."},
                            status=status.HTTP_404_NOT_FOUND)
        if b.status in (VenueBooking.STATUS_ATTENDED, VenueBooking.STATUS_CANCELLED):
            return Response({"detail": f"That booking is already {b.status}."},
                            status=status.HTTP_409_CONFLICT)
        # Once the room has started the entry is the host's; before, it was
        # never anybody's but the visitor's, so it goes straight back.
        settle_spinaz(b.event)
        b.refresh_from_db()
        b.status = VenueBooking.STATUS_CANCELLED
        b.save(update_fields=["status"])
        refund_spinaz(b, "cancelled")
        # Before the start the money goes straight back. After it, the room
        # happened (or didn't) and that is what CollabZ's dispute is for.
        if b.event.starts_at > timezone.now():
            refund_escrow(b)
        return Response({"booking": booking_dict(b, request.user),
                         "venue": event_dict(b.event, request.user)})


# ---- Who may rate a night ---------------------------------------------------
# One rule decides it, and it lands differently in each app:
#
#     A rating needs KNOWLEDGE and no STAKE.
#
# * A collab's split is re-cut by ratings, so money follows them — and
#   `rating_split` already excludes the deal's own members for exactly that
#   reason. Outsiders can hear the finished track (knowledge) and gain nothing
#   from the split (no stake). Correct as it stands; do not open it up.
# * A battle is a public verdict on public work. Anyone can hear it, nobody is
#   paid by the outcome. Open.
# * A VENUE is the opposite of both, and that is why this exists. The thing
#   being rated is an evening in a room, which somebody who was not in the
#   room has NO knowledge of. Letting the public rate it would be rating the
#   description — a score off form completeness, which is precisely what the
#   substance rule forbids.
#
# So: attendance-gated, and two-sided, because the host and the visitor were
# both there and each knows something the other cannot report about themselves.
VENUE_ITEM = "venue:%d"
GUEST_ITEM = "venueguest:%d"


def venue_rating_state(event, viewer):
    """Whether this member may rate this night, and what it is rated so far."""
    from .models import ItemRating, item_rating_median

    happened = event.starts_at <= timezone.now()
    attended = event.bookings.filter(
        visitor=viewer,
        status__in=[VenueBooking.STATUS_ACCEPTED, VenueBooking.STATUS_ATTENDED],
    ).exists()

    why = ""
    if not happened:
        why = "You can rate it once it's happened."
    elif event.host_id == viewer.id:
        why = "You hosted it — rate the people who came instead."
    elif not attended:
        why = "Only people who were there can rate it."

    return {
        "item": VENUE_ITEM % event.id,
        "median": item_rating_median(VENUE_ITEM % event.id),
        "count": ItemRating.objects.filter(item_id=VENUE_ITEM % event.id).count(),
        "can_rate": not why,
        "why_not": why,
        "mine": (ItemRating.objects
                 .filter(item_id=VENUE_ITEM % event.id, user=viewer)
                 .values_list("score", flat=True).first()),
    }


class VenueRateView(APIView):
    """Rate the night, or rate somebody who came to it.

    The gate is attendance and it is checked HERE, not on the client: an
    outsider rating a room they were never in is the substance rule's failure
    case, and a screen that merely hides the control does not stop a POST.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from .models import ItemRating

        event = VenueEvent.objects.select_related("host").filter(pk=pk).first()
        if not event:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            score = int((request.data or {}).get("score", 0))
        except (TypeError, ValueError):
            score = 0
        if not 1 <= score <= 10:
            return Response({"detail": "score must be 1-10"},
                            status=status.HTTP_400_BAD_REQUEST)

        # The host rating a guest, or a guest rating the night.
        guest_booking_id = (request.data or {}).get("booking")
        if guest_booking_id:
            b = event.bookings.filter(pk=guest_booking_id).first()
            if event.host_id != request.user.id or not b:
                return Response({"detail": "Only the host rates who came."},
                                status=status.HTTP_403_FORBIDDEN)
            if b.status not in (VenueBooking.STATUS_ACCEPTED,
                                VenueBooking.STATUS_ATTENDED):
                return Response({"detail": "They weren't let in."},
                                status=status.HTTP_409_CONFLICT)
            if event.starts_at > timezone.now():
                return Response({"detail": "It hasn't happened yet."},
                                status=status.HTTP_409_CONFLICT)
            item = GUEST_ITEM % b.id
        else:
            state = venue_rating_state(event, request.user)
            if not state["can_rate"]:
                return Response({"detail": state["why_not"]},
                                status=status.HTTP_403_FORBIDDEN)
            item = state["item"]

        ItemRating.objects.update_or_create(
            user=request.user, item_id=item, defaults={"score": score})
        return Response({"venue": event_dict(event, request.user)})
