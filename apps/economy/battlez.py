"""BattleZ — a challenge, its entries, and the same door everything else has.

BattleZ has been in the tab bar since the app was written and has never had a
single row behind it, which made "BattleZ carries the range gates" a promise
with nothing to enforce. This is the smallest honest version:

* the challenge carries the WORK in the PostZ format — record or upload
  audio/video, an image, and the lyrics or script;
* entering carries the same;
* who may enter is decided by the same five exclusive ranges search, VenueZ and
  CollabZ use, from one spec, so what a host advertises and what the door
  enforces cannot diverge;
* judging is not reimplemented — a battle and every entry live in the item space
  RateZ already serves, so they get ratings and a comment thread for free.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import BATTLE_CALLOUT_ENERGY, BATTLE_HOST_ENERGY, over_char_limit
from .gates import clean_gates, describe, failing_gate, member_metrics, refusal
from .models import (
    BATTLE_MIN_RATINGS,
    BATTLE_WINDOW_HOURS,
    Battle,
    BattleEntry,
    BattleWager,
    MoneyBattleVote,
    award_energy,
    award_spinaz,
    spend_energy,
    spend_spinaz,
    blocked_user_ids,
    item_rating_median,
    item_rating_medians,
    membership_for,
    notify,
    profile_for,
    wallet_for,
)
from .postz import charge_skill_energy, skills_from, undeclared_refusal

User = get_user_model()


def _media(d, prefix=""):
    return {
        "media_type": str(d.get(f"{prefix}media_type", "") or "")[:24],
        "media_url": str(d.get(f"{prefix}media_url", "") or "")[:500],
        "image_url": str(d.get(f"{prefix}image_url", "") or "")[:500],
        "lyrics": str(d.get(f"{prefix}lyrics", "") or ""),
    }


def entry_dict(e, request=None, credits=None):
    user = getattr(request, "user", None)
    return {
        "id": e.id,
        "user": e.user.username,
        "mine": bool(user and getattr(user, "is_authenticated", False) and e.user_id == user.id),
        "title": e.title,
        "media_type": e.media_type,
        "media_url": e.media_url,
        "image_url": e.image_url,
        "lyrics": e.lyrics,
        # Judged through the shared item space, not a second rating system.
        "item_key": e.item_key,
        "rating": item_rating_median(e.item_key),
        "created_at": e.created_at.isoformat(),
        # Who made it, as THEY confirmed (partcredit). Absent when nobody did: a credit the member did not answer is not shown.
        "credits": (credits or {}).get(str(e.id), []),
    }


def battle_dict(b, request=None, with_entries=True, batched=None):
    user = getattr(request, "user", None)
    me = bool(user and getattr(user, "is_authenticated", False))
    out = {
        "id": b.id,
        "host": b.host.username,
        "mine": bool(me and b.host_id == user.id),
        "title": b.title,
        "description": b.description,
        "genre": b.genre,
        "media_type": b.media_type,
        "media_url": b.media_url,
        "image_url": b.image_url,
        "lyrics": b.lyrics,
        "gates": b.gates or {},
        "entry_spinaz": b.entry_spinaz,
        "status": b.status,
        "item_key": b.item_key,
        # `batched` is the whole list's numbers, fetched once by BattlesView.
        # Without it each card was three queries of its own — the rating
        # median, the entry count, and the "have I entered" exists() below —
        # so a 40-battle list cost 123 queries. None falls through to the
        # per-battle reads, which is right for the detail view: one card's
        # three queries is not worth a batching call site.
        "rating": ((batched or {}).get("ratings", {}).get(b.item_key)
                   if batched else item_rating_median(b.item_key)),
        "entry_count": ((batched or {}).get("entries", {}).get(b.id, 0)
                        if batched else b.entries.count()),
        "mode": b.mode,
        "kind": b.kind,
        "instrumental_url": b.instrumental_url,
        "instrumental_title": b.instrumental_title,
        "same_instrumental": bool(b.instrumental_url),
        "source_item": b.source_item,
        "opponent": b.opponent.username if b.opponent else "",
        "accepted_at": b.accepted_at.isoformat() if b.accepted_at else None,
        "ends_at": b.ends_at.isoformat() if b.ends_at else None,
        "winner": b.winner.username if b.winner else "",
        "partnered": b.partnered or [],
        "settled_at": b.settled_at.isoformat() if b.settled_at else None,
        "min_ratings": BATTLE_MIN_RATINGS,
        "created_at": b.created_at.isoformat(),
    }
    if b.mode == Battle.MODE_1V1 and b.opponent_id:
        out["scoreboard"] = scoreboard(b)
        out["pools"] = pools(b)
        out["pool_total"] = sum(pools(b).values())
        if me:
            mine = b.wagers.filter(user=user).first()
            out["my_side"] = side_of(b, user)
            out["my_wager"] = ({"side": mine.side, "amount": mine.amount,
                                "paid_out": mine.paid_out} if mine else None)
            out["i_am_contestant"] = bool(out["my_side"])
    if me:
        out["entered"] = (b.id in batched["mine"] if batched
                          else b.entries.filter(user=user).exists())
    if with_entries:
        entries = list(b.entries.select_related("user"))
        # Best-judged first — a battle with no leaderboard is just a thread.
        entries.sort(key=lambda e: (item_rating_median(e.item_key) or 0), reverse=True)
        from .partcredit import credits_for_items
        creds = credits_for_items("battlez", [e.id for e in entries], getattr(request, "user", None))
        out["entries"] = [entry_dict(e, request, creds) for e in entries]
    return out


class BattlesView(APIView):
    """GET the open battles; POST hosts one."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = (Battle.objects.select_related("host", "opponent")
              .exclude(host_id__in=blocked_user_ids(request.user))[:200])
        qs = [maybe_auto_settle(b) for b in qs]
        # The three per-card reads, in three queries for the whole list rather
        # than three per battle. Measured at 123 queries for 40 battles before
        # this; the same shape the feed and the member search had.
        ids = [b.id for b in qs]
        batched = {
            "ratings": item_rating_medians([b.item_key for b in qs]),
            "entries": dict(BattleEntry.objects.filter(battle_id__in=ids)
                            .values_list("battle_id").annotate(n=Count("id"))),
            # A set rather than a per-card exists(): "have I entered" is one
            # question about this member, asked once.
            "mine": set(BattleEntry.objects.filter(battle_id__in=ids, user=request.user)
                        .values_list("battle_id", flat=True)),
        }
        return Response({"challenge_cost_energy": BATTLE_CALLOUT_ENERGY, "host_cost_energy": BATTLE_HOST_ENERGY,
                         "battles": [battle_dict(b, request, with_entries=False,
                                                 batched=batched) for b in qs]})

    def post(self, request):
        d = request.data or {}
        title = str(d.get("title", "")).strip()
        if not title:
            return Response({"detail": "Give the battle a name."},
                            status=status.HTTP_400_BAD_REQUEST)
        description = str(d.get("description", "") or "")
        cap = over_char_limit(description, membership_for(request.user).tier)
        if cap:
            return Response(
                {"detail": f"That's over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                 "char_limit": cap},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            entry_spinaz = max(0, int(d.get("entry_spinaz") or 0))
        except (TypeError, ValueError):
            entry_spinaz = 0
        with transaction.atomic():
            if BATTLE_HOST_ENERGY and spend_energy(request.user, BATTLE_HOST_ENERGY, f"Host battle: {title[:60]}",
                            app_key="battlez", target="battlez:host") is None:
                have = max(0, wallet_for(request.user).energy or 0)
                return Response({
                    "detail": f"Hosting an open battle costs {BATTLE_HOST_ENERGY} ⚡ and you have {have}. "
                              "Nothing was posted or charged.",
                    "insufficient": True, "resource": "energy",
                    "cost": {"resource": "energy", "amount": BATTLE_HOST_ENERGY},
                }, status=status.HTTP_402_PAYMENT_REQUIRED)
            b = Battle.objects.create(
                host=request.user, title=title[:160], description=description,
                genre=str(d.get("genre", "") or "")[:40],
                gates=clean_gates(d.get("gates")), entry_spinaz=entry_spinaz,
                **_media(d),
            )
        from .newpost_notify import announce_item
        announce_item(request.user, f"@{request.user.username} is hosting a battle: {b.title[:60]}", f"battle:{b.pk}",
                      own_text=f"Your battle is open: {b.title[:60]}")
        return Response(battle_dict(b, request), status=status.HTTP_201_CREATED)


class BattlePublicView(APIView):
    """GET /api/economy/battlez/<pk>/public/ — a battle as a stranger may see it.

    Battles are open to every age inside the app, and stay so. This read is for the
    shared link, where the viewer is anybody on the internet: an under-18 member's
    take, name and win are left out of it entirely — not blurred, not counted — so the
    page cannot be used to find them. Unknown ages count as adults, the same rule
    `is_minor` follows everywhere. Read-only; entering and rating need an account.
    """
    from rest_framework.permissions import AllowAny
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk):
        from .models import is_minor
        b = Battle.objects.select_related("host__mcz_profile", "winner__mcz_profile").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        host_ok = not is_minor(b.host)
        entries = []
        for e in b.entries.select_related("user__mcz_profile").order_by("created_at"):
            if is_minor(e.user):
                continue
            entries.append({"username": e.user.username, "title": e.title,
                            "media_type": e.media_type, "media_url": e.media_url,
                            "image_url": e.image_url, "created_at": e.created_at.isoformat()})
        winner = b.winner.username if b.winner_id and not is_minor(b.winner) else ""
        return Response({
            "id": b.id, "title": b.title, "kind": b.kind or "1v1", "mode": b.mode,
            "genre": b.genre, "status": b.status,
            "ends_at": b.ends_at.isoformat() if b.ends_at else None,
            "host": b.host.username if host_ok else "",
            "description": b.description if host_ok else "",
            "media_type": b.media_type if host_ok else "", "media_url": b.media_url if host_ok else "",
            "image_url": b.image_url if host_ok else "",
            "entries": entries, "winner": winner,
        })


class BattleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        b = Battle.objects.select_related("host", "opponent").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        # Settle on read: otherwise a finished battle's pool sits held forever
        # because nobody happened to press a button.
        return Response(battle_dict(maybe_auto_settle(b), request))

    def patch(self, request, pk):
        """The host closes it. Closing is the only edit — a challenge whose
        terms change after people have entered isn't a challenge."""
        b = Battle.objects.filter(pk=pk, host=request.user).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        if str((request.data or {}).get("status", "")).lower() == Battle.STATUS_CLOSED:
            b.status = Battle.STATUS_CLOSED
            b.save(update_fields=["status", "updated_at"])
        return Response(battle_dict(b, request))


class BattleEnterView(APIView):
    """POST enters the battle — gated, priced, and in the PostZ format."""

    permission_classes = [IsAuthenticated]

    # Atomic because the ⚡ charge locks the wallet, and a lock outside a
    # transaction is not one: two entries sent at once would otherwise both
    # read the same balance and both be allowed to spend it.
    @transaction.atomic
    def post(self, request, pk):
        b = Battle.objects.select_related("host").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        b = maybe_auto_settle(b)
        if b.status != Battle.STATUS_OPEN:
            return Response({"detail": f"This battle is {b.status}."},
                            status=status.HTTP_409_CONFLICT)

        # In a 1v1 the two contestants are the only entrants, and the host is
        # one of them — the open-challenge rule ("not your own battle") would
        # lock a challenger out of the battle they started.
        if b.mode == Battle.MODE_1V1 and b.opponent_id:
            if not side_of(b, request.user):
                return Response({"detail": "This is a 1v1 — only the two contestants put takes up."},
                                status=status.HTTP_403_FORBIDDEN)
        elif b.host_id == request.user.id and b.kind != "weekly":
            # The Weekly Open is hosted by the platform account, which is a
            # person too — they enter like anybody else.
            return Response({"detail": "You can't enter your own battle."},
                            status=status.HTTP_400_BAD_REQUEST)

        if b.entries.filter(user=request.user).exists():
            return Response({"detail": "You're already in this one."},
                            status=status.HTTP_409_CONFLICT)

        # The same five ranges, evaluated exactly as search evaluates them.
        # A contestant already passed them when they were challenged.
        if b.gates and not (b.mode == Battle.MODE_1V1 and b.opponent_id):
            host_p = profile_for(b.host)
            origin = ((host_p.lat, host_p.lng)
                      if (host_p.share_location and host_p.lat is not None) else (None, None))
            failed = failing_gate(member_metrics(profile_for(request.user), origin), b.gates)
            if failed:
                return Response(refusal(failed, b.gates), status=status.HTTP_403_FORBIDDEN)

        w = wallet_for(request.user)
        if b.mode == Battle.MODE_1V1 and b.opponent_id:
            b.entry_spinaz = 0      # a 1v1 has no gate fee; the wager is the stake
        if b.entry_spinaz and (w.spinaz or 0) < b.entry_spinaz:
            return Response(
                {"detail": f"Entry costs {b.entry_spinaz} SpinaZ and you have {w.spinaz or 0}.",
                 "entry_spinaz": b.entry_spinaz},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )

        d = request.data or {}
        # The take costs ⚡ equal to the combined price of the skills that went
        # into it, from the entrant's OWN rates — the same rule, and the same
        # code, that prices a post.
        # NOT named `refusal` — that is the gates helper imported at module
        # level and called above, and a local of the same name would shadow it
        # for the whole method.
        refused = undeclared_refusal(request.user, skills_from(d))
        if refused:
            return Response(refused[0], status=refused[1])
        energy, denied = charge_skill_energy(request.user, skills_from(d))
        if denied:
            body, code = denied
            body["detail"] = f"Entering costs {body['energy_needed']} ⚡ and you have {body['energy_available']}."
            return Response(body, status=code)

        # ZodiacZ, read BEFORE the entry exists — afterwards there is always
        # at least one, so "was anyone here already" is unanswerable.
        others_already = b.entries.exists()
        was_challenged = bool(b.mode == Battle.MODE_1V1 and b.opponent_id == request.user.id)

        # Lilith, read BEFORE the entry exists for the same reason: entering a
        # battle is itself a graduation, so afterwards this entrant is no
        # longer new and the payout for helping them would be silently zero.
        from .lilith_taskz import beginners_among, settle_together
        _people = [request.user] + [e.user for e in b.entries.select_related("user")]
        _was_beginner = beginners_among(_people)

        entry = BattleEntry.objects.create(
            battle=b, user=request.user, title=str(d.get("title", "") or "")[:160], **_media(d),
        )
        from .signbonus import try_award
        if not others_already:
            # Aries — first blood. The stretch is the same action done FAST:
            # first take up inside the hour the battle opened. "First" and
            # "first while it's empty" would have been the same thing twice,
            # which is a stretch nobody can miss and therefore not one.
            within_hour = (timezone.now() - b.created_at) <= timedelta(hours=1)
            try_award(request.user, "battle_first_in", stretch=within_hour)
        # Leo — never alone on stage. A named opponent counts as somebody
        # already there even before they have posted their take: being
        # challenged by name is exactly the thing.
        if others_already or was_challenged:
            try_award(request.user, "battle_joins_others", stretch=was_challenged)
        if b.entry_spinaz:
            # Entry goes to the host. Stated on the button before it's pressed.
            # Same reason as the wager below: one statement, so the entry fee
            # cannot be paid twice out of a balance that only covers it once.
            if spend_spinaz(request.user, b.entry_spinaz,
                            f"BattleZ entry: {b.title}", app_key="battlez") is None:
                return Response(
                    {"detail": f"That's {b.entry_spinaz} SpinaZ and you don't have it any more.",
                     "spinaz": (wallet_for(request.user).spinaz or 0)},
                    status=status.HTTP_402_PAYMENT_REQUIRED)
            award_spinaz(b.host, b.entry_spinaz, f"BattleZ entry from @{request.user.username}", app_key="battlez")
        settle_together(_people, _was_beginner)
        if b.kind != "weekly":      # the weekly host would be told of every entrant
            notify(b.host, "join", f"@{request.user.username} entered '{b.title}' ⚔️",
                   actor=request.user, item_id=b.item_key)
        return Response({"entry": entry_dict(entry, request),
                         "battle": battle_dict(b, request), **energy},
                        status=status.HTTP_201_CREATED)

    def delete(self, request, pk):
        """Withdraw. The entry fee is NOT returned — it was paid to the host for
        their time the moment it was accepted, and refunding on withdrawal would
        make the fee meaningless."""
        b = Battle.objects.filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        b.entries.filter(user=request.user).delete()
        return Response(battle_dict(b, request))


# ---- 1v1: the scoreboard, the pool, and the settlement ----

def side_of(battle, user):
    if user and battle.host_id == user.id:
        return BattleWager.SIDE_HOST
    if user and battle.opponent_id and battle.opponent_id == user.id:
        return BattleWager.SIDE_OPPONENT
    return None


def scoreboard(battle):
    """Each contestant's median and how many people have judged them.

    A side with fewer than BATTLE_MIN_RATINGS judges does not qualify — one
    friend rating you a 10 is not a win, and paying a pool out on it would make
    the whole thing worthless.
    """
    out = {}
    for key, user in (("host", battle.host), ("opponent", battle.opponent)):
        if not user:
            out[key] = None
            continue
        entry = battle.entries.filter(user=user).first()
        if not entry:
            out[key] = {"username": user.username, "median": None, "count": 0,
                        "qualified": False, "submitted": False}
            continue
        from .models import ItemRating
        scores = list(ItemRating.objects.filter(item_id=entry.item_key)
                      .values_list("score", flat=True))
        median = item_rating_median(entry.item_key)
        # Opt-in: the AI coach's reading joins the judges' scores. Qualifying stays on the HUMAN
        # judge count, so a coach can never stand in for the room.
        from .royaltyfactor import battle_coach_reading, blend_with_coach
        coach = battle_coach_reading(user, battle)
        if coach and scores:
            median = blend_with_coach(scores, coach["median"])
        out[key] = {
            "coach": coach if (coach and scores) else None,
            "username": user.username,
            "median": median,
            "count": len(scores),
            "qualified": len(scores) >= BATTLE_MIN_RATINGS,
            "submitted": True,
            "entry_id": entry.id,
            "item_key": entry.item_key,
        }
    return out


def pools(battle):
    totals = {BattleWager.SIDE_HOST: 0, BattleWager.SIDE_OPPONENT: 0}
    for w in battle.wagers.all():
        totals[w.side] = totals.get(w.side, 0) + w.amount
    return totals


@transaction.atomic
def settle_battle(battle):
    """Decide the winner and pay the pool. Idempotent — guarded on status.

    Winners split the WHOLE pool in proportion to what they staked, so backing
    the right side pays more the more you risked. No house cut: SpinaZ carries
    no developer tax anywhere else in this app and a battle is not the place to
    invent one.

    If nobody qualifies, or it's a draw, every stake goes back. A pool that
    can't be decided is not the spectators' problem.
    """
    battle = Battle.objects.select_for_update().get(pk=battle.pk)
    if battle.status not in (Battle.STATUS_OPEN,):
        return battle

    board = scoreboard(battle)
    host, opp = board.get("host"), board.get("opponent")
    qualified = [s for s in (host, opp) if s and s["qualified"]]

    winner_side = None
    if len(qualified) == 2 and host["median"] != opp["median"]:
        winner_side = (BattleWager.SIDE_HOST if host["median"] > opp["median"]
                       else BattleWager.SIDE_OPPONENT)
    elif len(qualified) == 1:
        # One side never got judged — the judged one takes it, but only if they
        # actually put a take up. A walkover on an empty entry is not a win.
        only = qualified[0]
        winner_side = (BattleWager.SIDE_HOST if only is host else BattleWager.SIDE_OPPONENT)

    wagers = list(battle.wagers.select_related("user"))
    if winner_side is None:
        # Draw, or nobody qualified — hand every stake back untouched.
        for w in wagers:
            award_spinaz(w.user, w.amount, f"BattleZ refund: {battle.title}", app_key="battlez")
            w.paid_out = w.amount
            w.save(update_fields=["paid_out"])
        battle.winner = None
    else:
        winners = [w for w in wagers if w.side == winner_side]
        pot = sum(w.amount for w in wagers)
        staked = sum(w.amount for w in winners)
        if winners and staked:
            from .intelligence_royalty import cut_of, pay_owner_spinaz, record_paid
            handed = 0
            # Biggest stake last so the rounding remainder lands there and the
            # pot comes out exactly — nothing evaporates.
            for i, w in enumerate(sorted(winners, key=lambda x: x.amount)):
                share = pot - handed if i == len(winners) - 1 else int(pot * w.amount / staked)
                handed += 0 if i == len(winners) - 1 else share
                # Only a contestant who attached an IntelligenceZ piece to this
                # battle owes K-Oth a share, and only of their own winnings.
                cut, pct = cut_of(w.user, "battle", battle.pk, share)
                tag = f" · −{pct:g}% IntelligenceZ royalty" if cut else ""
                award_spinaz(w.user, share - cut, f"BattleZ win: {battle.title}{tag}", app_key="battlez")
                if cut:
                    pay_owner_spinaz(cut, f"IntelligenceZ royalty {pct:g}% from @{w.user.username} — BattleZ: {battle.title}")
                    record_paid(w.user, "battle", battle.pk, cut, "spinaz")
                w.paid_out = share - cut
                w.save(update_fields=["paid_out"])
        else:
            # Nobody backed the winner — the losers' stakes go back rather than
            # being pocketed by the house. We didn't earn them.
            for w in wagers:
                award_spinaz(w.user, w.amount, f"BattleZ refund: {battle.title}", app_key="battlez")
                w.paid_out = w.amount
                w.save(update_fields=["paid_out"])
        battle.winner = (battle.host if winner_side == BattleWager.SIDE_HOST
                         else battle.opponent)

    battle.held_wager_spinaz = 0
    battle.status = Battle.STATUS_SETTLED
    battle.settled_at = timezone.now()
    battle.save(update_fields=["winner", "status", "settled_at", "held_wager_spinaz", "updated_at"])
    for user in battle.contestants:
        if user:
            notify(user, "system",
                   (f"'{battle.title}' is settled — 👑 @{battle.winner.username} takes it"
                    if battle.winner else f"'{battle.title}' ended in a draw — every wager refunded"),
                   item_id=battle.item_key)

    # PartnerZ counts a battle the ROOM decided. A winner means at least one
    # side cleared BATTLE_MIN_RATINGS judges, which two accounts cannot
    # manufacture between themselves; a draw means nobody rated it, and a
    # battle nobody watched is not work two people finished together.
    # Swallowed — the pool has already paid out.
    if battle.winner_id:
        try:
            from .groupz import announce_partners, note_work
            crossed = note_work(list(battle.entries.values_list("user_id", flat=True)), battles=1)
            if crossed:
                battle.partnered = announce_partners(crossed, "battle", battle.title, item_id=battle.item_key)
                battle.save(update_fields=["partnered"])
        except Exception:
            pass
    return battle


def maybe_auto_settle(battle):
    """Settle a live battle whose window has passed. Safe to call on any read —
    otherwise a pool sits held forever because nobody pressed a button."""
    if battle.status == Battle.STATUS_OPEN and battle.ends_at and timezone.now() >= battle.ends_at:
        return settle_battle(battle)
    return battle


def open_battle(b):
    """Start a pending 1v1: the clock begins on ACCEPTANCE, not on the challenge,
    otherwise a slow reply eats the window the contestants actually get. One
    function so a manual accept and an auto-accept cannot diverge."""
    b.status = Battle.STATUS_OPEN
    b.accepted_at = timezone.now()
    b.ends_at = b.accepted_at + timedelta(hours=BATTLE_WINDOW_HOURS)
    b.save(update_fields=["status", "accepted_at", "ends_at", "updated_at"])
    return b


class BattleChallengeView(APIView):
    """POST /api/economy/battlez/challenge/ — name somebody and throw down.

    A 1v1 starts PENDING. Nothing is live, and no wager can be placed, until
    the other person accepts — a battle somebody was entered into without
    agreeing is not a battle.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        d = request.data or {}
        title = str(d.get("title", "")).strip()
        opponent_name = str(d.get("opponent", "")).strip()
        # A challenge can start from a PostZ post: the post's author is the
        # opponent, and the battle remembers the post so it can be opened again.
        source_item = ""
        post = None
        if d.get("post_id"):
            from .models import Post
            post = Post.objects.select_related("author").filter(pk=d.get("post_id")).first()
            if not post:
                return Response({"detail": "That post isn't there any more."},
                                status=status.HTTP_404_NOT_FOUND)
            opponent_name = post.author.username
            source_item = f"post:{post.id}"
        opponent = User.objects.filter(username__iexact=opponent_name).first()
        if not opponent:
            return Response({"detail": f"No member called '{opponent_name}'."},
                            status=status.HTTP_400_BAD_REQUEST)
        if opponent.id == request.user.id:
            return Response({"detail": "You can't battle yourself."},
                            status=status.HTTP_400_BAD_REQUEST)
        if opponent.id in blocked_user_ids(request.user):
            return Response({"detail": "You can't battle that member."},
                            status=status.HTTP_403_FORBIDDEN)

        gates = clean_gates(d.get("gates"))
        if gates:
            # The ranges apply to who you're allowed to CALL OUT, so a battle
            # advertised as "rating 8+" can't be aimed at somebody below it.
            me_p = profile_for(request.user)
            origin = ((me_p.lat, me_p.lng)
                      if (me_p.share_location and me_p.lat is not None) else (None, None))
            failed = failing_gate(member_metrics(profile_for(opponent), origin), gates)
            if failed:
                body = refusal(failed, gates)
                body["detail"] = f"@{opponent.username} is outside this battle's RequirementZ — {describe(failed, gates)}."
                return Response(body, status=status.HTTP_403_FORBIDDEN)

        genre = str(d.get("genre", "") or "")[:40] or (post.genre if post else "")
        # The defender's ChallengeZ filters run BEFORE anything is charged, so a
        # refusal at the door is free and says why.
        from .callouts import auto_accepts, door_check
        refused = door_check(opponent, request.user, genre)
        if refused:
            return Response({"detail": refused[1] + " Nothing was sent or charged.",
                             "filtered": refused[0]}, status=status.HTTP_403_FORBIDDEN)

        kind = str(d.get("kind", "1v1")).lower()
        # Charged with the create in one unit, so a failed call-out is free.
        with transaction.atomic():
            if BATTLE_CALLOUT_ENERGY and spend_energy(request.user, BATTLE_CALLOUT_ENERGY,
                            f"Challenge to @{opponent.username}",
                            app_key="battlez", target="battlez:challenge") is None:
                have = max(0, wallet_for(request.user).energy or 0)
                return Response({
                    "detail": f"Calling someone out costs {BATTLE_CALLOUT_ENERGY} ⚡ and you have {have}. "
                              "Nothing was sent or charged. It is refunded if they decline.",
                    "insufficient": True, "resource": "energy",
                    "cost": {"resource": "energy", "amount": BATTLE_CALLOUT_ENERGY},
                    "energy_needed": BATTLE_CALLOUT_ENERGY, "energy_available": have,
                    "energy_short": BATTLE_CALLOUT_ENERGY - have,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)
            b = Battle.objects.create(
                host=request.user, opponent=opponent,
                title=(title or f"@{request.user.username} vs @{opponent.username}")[:160],
                description=str(d.get("description", "") or ""),
                genre=genre, source_item=source_item,
                instrumental_url=str(d.get("instrumental_url", "") or "")[:500],
                instrumental_title=str(d.get("instrumental_title", "") or "")[:160],
                mode=Battle.MODE_1V1,
                kind=kind if kind in ("1v1", "freestyle", "cypher") else "1v1",
                gates=gates, status=Battle.STATUS_PENDING, **_media(d),
            )
        notify(opponent, "system",
               f"@{request.user.username} challenged you to '{b.title}' ⚔️",
               actor=request.user, item_id=b.item_key)
        # A defender who set auto-accept has already said yes to anything that
        # cleared their filters, and it just did.
        if auto_accepts(opponent):
            open_battle(b)
            notify(request.user, "system",
                   f"@{opponent.username} is taking all comers — '{b.title}' is on ⚔️",
                   actor=opponent, item_id=b.item_key)
        return Response(battle_dict(b, request), status=status.HTTP_201_CREATED)


class BattleRespondView(APIView):
    """POST /api/economy/battlez/<pk>/respond/ {accept: true|false}."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        b = Battle.objects.select_related("host", "opponent").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        if b.opponent_id != request.user.id:
            return Response({"detail": "Only the person challenged can answer."},
                            status=status.HTTP_403_FORBIDDEN)
        if b.status != Battle.STATUS_PENDING:
            return Response({"detail": f"That challenge is already {b.status}."},
                            status=status.HTTP_409_CONFLICT)

        if not bool((request.data or {}).get("accept", True)):
            b.status = Battle.STATUS_DECLINED
            b.save(update_fields=["status", "updated_at"])
            if b.mode == Battle.MODE_1V1:
                award_energy(b.host, BATTLE_CALLOUT_ENERGY, f"Refund: @{request.user.username} declined",
                             app_key="battlez", target="battlez:challenge")
            notify(b.host, "system", f"@{request.user.username} declined '{b.title}'.",
                   actor=request.user, item_id=b.item_key)
            return Response(battle_dict(b, request))

        open_battle(b)
        notify(b.host, "system", f"@{request.user.username} accepted '{b.title}' — it's on ⚔️",
               actor=request.user, item_id=b.item_key)
        return Response(battle_dict(b, request))


class BattleWagerView(APIView):
    """POST /api/economy/battlez/<pk>/wager/ {side, amount} — spectators only."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        b = Battle.objects.select_related("host", "opponent").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        b = maybe_auto_settle(b)
        if b.status != Battle.STATUS_OPEN:
            return Response({"detail": f"You can't wager on a {b.status} battle."},
                            status=status.HTTP_409_CONFLICT)
        if side_of(b, request.user):
            # A contestant betting on themselves is not a spectator, and betting
            # against themselves is a reason to lose on purpose.
            return Response({"detail": "You're in this battle — you can't wager on it."},
                            status=status.HTTP_403_FORBIDDEN)
        if b.wagers.filter(user=request.user).exists():
            return Response({"detail": "You've already got a wager on this one."},
                            status=status.HTTP_409_CONFLICT)

        d = request.data or {}
        side = str(d.get("side", "")).lower()
        if side not in (BattleWager.SIDE_HOST, BattleWager.SIDE_OPPONENT):
            return Response({"detail": "Pick a side."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            amount = int(d.get("amount") or 0)
        except (TypeError, ValueError):
            amount = 0
        if amount <= 0:
            return Response({"detail": "Stake some SpinaZ."}, status=status.HTTP_400_BAD_REQUEST)

        w = wallet_for(request.user)
        if (w.spinaz or 0) < amount:
            return Response(
                {"detail": f"That's {amount} SpinaZ and you have {w.spinaz or 0}.",
                 "spinaz": w.spinaz or 0},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )

        with transaction.atomic():
            # Held by the battle, not spent — a battle that never settles has to
            # be able to give every stake back.
            # Conditional: the balance check above is a separate statement, and
            # a member is not obliged to wait between the two. `spend_spinaz`
            # does the check and the move in one, so a second wager racing the
            # first is REFUSED rather than overdrawing — `award_spinaz(-n)` had
            # no floor at all, and spending 500 from a balance of 10 left -490.
            if spend_spinaz(request.user, amount,
                            f"BattleZ wager: {b.title}", app_key="battlez") is None:
                return Response(
                    {"detail": f"That's {amount} SpinaZ and you don't have it any more.",
                     "spinaz": (wallet_for(request.user).spinaz or 0)},
                    status=status.HTTP_402_PAYMENT_REQUIRED)
            BattleWager.objects.create(battle=b, user=request.user, side=side, amount=amount)
            Battle.objects.filter(pk=b.pk).update(
                held_wager_spinaz=models.F("held_wager_spinaz") + amount)
        # ZodiacZ — the Tiger commits. Read off the stake that was actually
        # held, not what was asked for. Imported here rather than relying on
        # the one in BattleEnterView.post — a local import is local to its
        # method, and a NameError on a wager is a member's stake refused.
        from .signbonus import try_award
        try_award(request.user, "wager", stretch=amount >= 100)

        b.refresh_from_db()
        return Response(battle_dict(b, request), status=status.HTTP_201_CREATED)


class BattleSettleView(APIView):
    """POST /api/economy/battlez/<pk>/settle/ — close it and pay the pool.

    Either contestant may settle once the window has passed. Before that only
    the clock can, so nobody ends it the moment they happen to be ahead.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        b = Battle.objects.select_related("host", "opponent").filter(pk=pk).first()
        if not b:
            return Response({"detail": "battle not found"}, status=status.HTTP_404_NOT_FOUND)
        if b.status != Battle.STATUS_OPEN:
            return Response({"detail": f"That battle is {b.status}."},
                            status=status.HTTP_409_CONFLICT)
        if not side_of(b, request.user):
            return Response({"detail": "Only a contestant can settle it."},
                            status=status.HTTP_403_FORBIDDEN)
        if b.ends_at and timezone.now() < b.ends_at:
            left = int((b.ends_at - timezone.now()).total_seconds() // 60) + 1
            return Response(
                {"detail": f"The window is still open — {left} minutes to go. "
                           "It settles itself when it closes.",
                 "minutes_left": left, "ends_at": b.ends_at.isoformat()},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(battle_dict(settle_battle(b), request))


class MoneyBattleVoteView(APIView):
    """GET the tally; POST toggles my vote.

    Real-money wagering is regulated gambling in most jurisdictions, so this
    counts demand rather than switching anything on. Shipping it on a show of
    hands would be reckless; pretending nobody asked would be dishonest.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            "votes": MoneyBattleVote.objects.count(),
            "my_vote": MoneyBattleVote.objects.filter(user=request.user).exists(),
            "note": "SpinaZ battles are live. Real-money battles need legal clearance first.",
        })

    def post(self, request):
        existing = MoneyBattleVote.objects.filter(user=request.user).first()
        if existing:
            existing.delete()
        else:
            MoneyBattleVote.objects.create(user=request.user)
        return self.get(request)
