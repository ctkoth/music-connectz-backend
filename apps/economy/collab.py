"""CollabZ escrow deals — the trust primitive.

A paid collab no longer transfers money instantly (pay-and-pray). Instead each
payer's share is HELD by the deal until the payer approves release (or it
auto-releases after ESCROW_AUTO_RELEASE_DAYS so recipients aren't stuck), and is
refundable while a dispute is open. Using CollabZ is free; an optional refundable
SpinAZ good-faith stake deters flakes. Deals settle in real money OR SpinAZ.

All money moves run inside a single transaction with the wallets locked
(select_for_update), so a multi-party settlement can never half-apply.
"""
from datetime import timedelta

from django.conf import settings

from .gates import clean_gates, describe, failing_gate, member_metrics, refusal
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .thoroughz import marks_by_username, marks_for_deals
from .models import (
    RATING_SPLIT_MIN_RATERS,
    Battle,
    CollabDeal,
    ItemRating,
    Post,
    RoyaltyEntry,
    Transaction,
    Wallet,
    badge_effects,
    can_view_post,
    collab_settlement,
    contributor_item_key,
    membership_for,
    notify,
    profile_for,
    wallet_for,
)
from .postz import charge_skill_energy, skills_from, undeclared_refusal
from .views import is_owner

User = get_user_model()


def _origin_for(user):
    """Distance origin for the gate check — the deal starter's shared location."""
    p = profile_for(user)
    return (p.lat, p.lng) if (p.share_location and p.lat is not None) else (None, None)


def _clean_items(raw):
    """Album entries, sanitized exactly as PostZ sanitizes its own."""
    out = []
    for it in (raw if isinstance(raw, list) else [])[:50]:
        if not isinstance(it, dict):
            continue
        out.append({
            "url": str(it.get("url", ""))[:500],
            "type": str(it.get("type", ""))[:24],
            "title": str(it.get("title", ""))[:160],
            "lyrics": str(it.get("lyrics", ""))[:8000],
        })
    return out


def _locked_wallet(user):
    """Wallet row locked FOR UPDATE (create first if missing, since you can't
    lock a row that doesn't exist yet)."""
    Wallet.objects.get_or_create(user=user)
    return Wallet.objects.select_for_update().get(user=user)


def stake_for(deal, user):
    """The good-faith stake THIS member puts up to fund their share.

    Straight Shooter waives it ("your record is the stake") — the badge said so
    from the day it shipped and the fund view took the full stake anyway. Read
    here so the card and the Fund button state the same number the fund takes."""
    stake = int(deal.stake_spinaz or 0)
    if stake and user is not None and badge_effects(user).get("stake_waived"):
        return 0
    return stake


def credit_split(deal):
    """[{username, pct}] — each participant's share of what the deal pays out, in whole percents that
    add to exactly 100 (largest remainder), for the deal card. It is the settlement's own figure:
    what each side receives (`receives_cents`), else what each put a worth on (`worth_cents`), else an
    equal split — never a number a screen works out for itself. Empty for a deal with nobody in it."""
    rows = [p for p in (deal.participants or []) if isinstance(p, dict) and p.get("username")]
    if not rows:
        return []
    for key in ("receives_cents", "worth_cents"):
        weights = [max(0, int(p.get(key) or 0)) for p in rows]
        if sum(weights) > 0:
            break
    else:
        weights = [1] * len(rows)
    total = sum(weights)
    raw = [w * 100 / total for w in weights]
    pcts = [int(r) for r in raw]
    for i in sorted(range(len(rows)), key=lambda i: raw[i] - pcts[i], reverse=True)[:100 - sum(pcts)]:
        pcts[i] += 1
    return [{"username": p["username"], "pct": pct} for p, pct in zip(rows, pcts)]


def deal_dict(deal, me=None, days_cache=None, marks=None):
    # Thorough marks by name (thoroughz.py). A list hands in one batch; without
    # one, they are remembered in the same shared cache the escrow window uses
    # (under ("thorough", name), which no username key can collide with), so a
    # caller walking a list card by card asks once per new name, not per card.
    if marks is None:
        names = {deal.initiator.username, *[c.get("username") for c in (deal.participants or [])
                                            if isinstance(c, dict) and c.get("username")]}
        store = days_cache if days_cache is not None else {}
        missing = [n for n in names if ("thorough", n) not in store]
        if missing:
            found = marks_by_username(missing)
            store.update({("thorough", n): found.get(n) for n in missing})
        marks = {n: store[("thorough", n)] for n in names if store[("thorough", n)]}
    return {
        "marks": {u: marks[u] for u in
                  {deal.initiator.username, *[c.get("username") for c in (deal.participants or [])
                                              if isinstance(c, dict)]} if u in marks},
        "id": deal.id,
        "title": deal.title,
        "currency": deal.currency,
        "status": deal.status,
        "stake_spinaz": deal.stake_spinaz,
        # What the viewer would put up — 0 for a Straight Shooter — and why.
        **({"my_stake": stake_for(deal, me),
            "stake_waived": bool(deal.stake_spinaz) and stake_for(deal, me) == 0}
           if me is not None and any(p.get("username") == me.username for p in (deal.participants or [])) else {}),
        "gates": deal.gates or {},
        # The work itself, in the PostZ format.
        "description": deal.description,
        "media_type": deal.media_type,
        "media_url": deal.media_url,
        "image_url": deal.image_url,
        "lyrics": deal.lyrics,
        "items": deal.items or [],
        "split_mode": deal.split_mode,
        "split_snapshot": deal.split_snapshot or {},
        "credit_split": credit_split(deal),
        # Where each contributor is rated — the same item space RateZ serves.
        "rating_keys": {p.get("username"): contributor_item_key(deal.id, p.get("username"))
                        for p in deal.participants},
        "rating_min_raters": RATING_SPLIT_MIN_RATERS,
        # Where it came from. A deal that can't point back at the post it grew
        # out of is a dead end in the direction people actually travel.
        "source_post": ({
            "id": deal.source_post_id,
            "title": deal.source_post.title,
            "author": deal.source_post.author.username,
            "open_in": "social:post",
            "url": f"/p/{deal.source_post_id}" if deal.source_post.visibility == "public" else "",
        } if deal.source_post_id and deal.source_post else None),
        "initiator": deal.initiator.username,
        "mine": bool(me and deal.initiator_id == me.id),
        "participants": deal.participants,
        "held_cents": deal.held_cents,
        "held_spinaz": deal.held_spinaz,
        "created_at": deal.created_at.isoformat(),
        "delivered_at": deal.delivered_at.isoformat() if deal.delivered_at else None,
        "auto_release_at": deal.auto_release_at.isoformat() if deal.auto_release_at else None,
        # Stated before anyone funds, not discovered when the money moves. On a
        # deal that isn't funded yet this is the window that WILL apply, which
        # is the only version of it worth showing a payer.
        "auto_release_days": escrow_release_days(deal, days_cache),
        "partnered": deal.partnered or [],
        "auto_release_default_days": settings.ESCROW_AUTO_RELEASE_DAYS,
        # A shortened window with no reason on it reads as a bug. Naming the
        # thing that shortened it is the gain half of the cost/gain rule: the
        # benefit is only worth earning if somebody can see it arrive.
        "auto_release_partnerz": _all_payers_partner_every_payee(deal, days_cache),
        "advance": advance_options(deal, me),
        "i_am_participant": bool(me and any(p.get("username") == me.username for p in deal.participants)),
        "i_am_payer": bool(me and any(p.get("username") == me.username and int(p.get("pays_cents") or 0) > 0 for p in deal.participants)),
    }


def _entry_for(deal, username):
    return next((p for p in deal.participants if p.get("username") == username), None)


def escrow_release_days(deal, cache=None):
    """How many days the pot sits before it releases itself.

    The Patron badge shortens this, and the rule for applying it is narrow on
    purpose: the window is each PAYER's own last chance to open a dispute
    before the money goes, so shortening it spends the payer's protection.
    A Patron spending their own is a Patron saying "pay them sooner, I don't
    need the extra week." A Patron spending a co-payer's would be a badge
    aimed at somebody, which is the one thing this catalogue doesn't do.

    So every payer has to hold it, and the shortest window any of them earns
    is still floored at ESCROW_MIN_RELEASE_DAYS.

    PartnerZ shortens it too, under the same rule and for the same reason. Two
    people with PARTNER_WORKS finished works between them have evidence the
    dispute window is protecting against something that has not happened, and
    it is still each PAYER'S OWN protection being spent — so every payer has to
    be a PartnerZ of every person being paid, and the floor still holds.

    That narrowness is also what makes the benefit unfarmable, which is the
    whole reason PartnerZ gets this and not a 🍥 payout: somebody running two
    accounts owns both wallets, so their own money arriving four days sooner is
    worth exactly nothing to them. See `groupz.PARTNER_ESCROW_DAYS_OFF`.

    `cache` is a username -> days-off dict shared across a list of deals, so
    rendering someone's whole DealZ tab doesn't re-read the same badges once
    per card.
    """
    base = settings.ESCROW_AUTO_RELEASE_DAYS
    names = [p.get("username") for p in deal.payers() if p.get("username")]
    if not names:
        return base
    if cache is None:
        cache = {}
    missing = [n for n in names if n not in cache]
    if missing:
        # A payer we can't resolve to an account contributes 0 — an unknown
        # payer is never assumed to have agreed to anything.
        cache.update({n: 0 for n in missing})
        for u in User.objects.filter(username__in=missing):
            cache[u.username] = int(badge_effects(u).get("escrow_days_off", 0) or 0)
    off = min(cache[n] for n in names)
    if _all_payers_partner_every_payee(deal, cache):
        from .groupz import PARTNER_ESCROW_DAYS_OFF
        off += PARTNER_ESCROW_DAYS_OFF
    return max(settings.ESCROW_MIN_RELEASE_DAYS, base - off)


def _all_payers_partner_every_payee(deal, cache=None):
    """Is every payer on this deal a PartnerZ of everybody they're paying?

    Two queries per distinct cast, memoised into the same `cache` the badge
    lookup uses (under a tuple key, so it cannot collide with a username), so
    a DealZ tab of deals between the same people costs them once.

    False the moment anybody on it can't be resolved to an account — an
    unknown participant is never assumed to be in a partnership, the same way
    an unknown payer is never assumed to hold a badge.
    """
    payers = {p.get("username") for p in deal.payers() if p.get("username")}
    payees = {p.get("username") for p in deal.participants
              if p.get("username") and int(p.get("receives_cents") or 0) > 0}
    payees -= payers          # paying yourself is not a relationship
    if not payers or not payees:
        return False
    key = ("partnerz", frozenset(payers), frozenset(payees))
    if cache is not None and key in cache:
        return cache[key]
    answer = _partner_lookup(payers, payees)
    if cache is not None:
        cache[key] = answer
    return answer


def _partner_lookup(payers, payees):
    from .groupz import partner_pairs_among
    ids = dict(User.objects.filter(username__in=payers | payees)
               .values_list("username", "id"))
    if len(ids) != len(payers | payees):
        return False
    pairs = partner_pairs_among(ids.values())
    return all(frozenset((ids[a], ids[b])) in pairs
               for a in payers for b in payees)


def maybe_auto_release(deal):
    """Lazily release a fully-funded deal whose auto-release window has passed
    and which isn't disputed — so recipients are never stuck waiting on an
    unresponsive payer. Safe to call on any read.

    Escrow is a trust, in the literal sense the word carries in two
    traditions this platform's members actually come from. Islamic law calls
    it amanah — a thing held for another that must be returned exactly as
    entrusted, on time, without the holder treating it as their own
    (Qur'an 4:58, Saheeh International translation; al-Qaradawi, 1999, on
    amanah as the basis of commercial trust). The window this function
    enforces is that promise made mechanical: the platform holds the money,
    not owns it, and `auto_release_at` is the date the trust is discharged
    whether or not anyone presses a button. The same idea runs through the
    parable of the talents — a steward is trusted with what belongs to
    someone else and is answerable for what he does with it (Matthew 25:14-30,
    ESV) — which is the same argument `EscrowWindow` makes to the payer on
    screen: the days aren't a delay, they're what "held in trust" means.
    """
    if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
        return deal
    if not deal.auto_release_at or timezone.now() < deal.auto_release_at:
        return deal
    return release_deal(deal, note="auto-release (window elapsed)")


def rating_split(deal):
    """Re-cut the pot by what the community thought each contributor did.

    Returns (participants, snapshot). The snapshot always explains itself —
    including when the split did NOT happen, because "why did I get the agreed
    amount and not the rated one" has to be answerable without reading code.

    Only ratings from people NOT on the deal count. Below
    RATING_SPLIT_MIN_RATERS distinct raters it falls back to the agreed worth:
    two opinions are not a mandate to move somebody's money.
    """
    members = {p.get("username") for p in deal.participants}
    keys = {p.get("username"): contributor_item_key(deal.id, p.get("username"))
            for p in deal.participants}
    rows = (ItemRating.objects
            .filter(item_id__in=list(keys.values()))
            .exclude(user__username__in=members)
            .select_related("user"))

    scores, raters = {}, set()
    for r in rows:
        scores.setdefault(r.item_id, []).append(r.score)
        raters.add(r.user_id)

    def median(values):
        if not values:
            return None
        v = sorted(values)
        n = len(v)
        return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

    medians = {u: median(scores.get(k, [])) for u, k in keys.items()}
    snapshot = {
        "mode": deal.split_mode,
        "raters": len(raters),
        "min_raters": RATING_SPLIT_MIN_RATERS,
        "ratings": {u: m for u, m in medians.items()},
        "at": timezone.now().isoformat(),
    }

    pot = sum(int(p.get("receives_cents") or 0) for p in deal.participants)
    rated = {u: m for u, m in medians.items() if m}
    if len(raters) < RATING_SPLIT_MIN_RATERS or not rated or not pot:
        snapshot["applied"] = False
        snapshot["reason"] = (
            f"Fewer than {RATING_SPLIT_MIN_RATERS} people outside the deal rated it — "
            "paid on the agreed worth instead."
            if len(raters) < RATING_SPLIT_MIN_RATERS else
            "Nothing to re-cut — paid on the agreed worth."
        )
        return deal.participants, snapshot

    total = sum(rated.values())
    out, handed = [], 0
    # Largest share last, so the rounding remainder lands there rather than
    # being lost — the pot must come out exactly, to the cent.
    order = sorted(deal.participants,
                   key=lambda p: rated.get(p.get("username")) or 0)
    for i, p in enumerate(order):
        entry = dict(p)
        who = entry.get("username")
        if who in rated:
            if i == len(order) - 1:
                share = pot - handed
            else:
                share = int(pot * (rated[who] / total))
                handed += share
            entry["receives_cents"] = share
        else:
            # Unrated on a rated split gets nothing from the re-cut — the whole
            # point is that the pot follows what people judged was contributed.
            entry["receives_cents"] = 0
        out.append(entry)

    by_name = {e["username"]: e for e in out}
    snapshot["applied"] = True
    snapshot["reason"] = f"Split by contribution rating across {len(raters)} raters."
    snapshot["before"] = {p["username"]: int(p.get("receives_cents") or 0)
                          for p in deal.participants}
    snapshot["after"] = {u: int(e.get("receives_cents") or 0) for u, e in by_name.items()}
    # Preserve the original participant order — the client renders it.
    return [by_name[p["username"]] for p in deal.participants], snapshot


ADVANCE_NOTE = ("An advance is paid out of your held share to this person right now and cannot be taken back. "
                "It counts toward what they are owed, so they receive that much less at release; if the deal is refunded, "
                "you get back only what is still held.")


def advance_left(deal, payer_entry, payee_entry):
    """Cents `payer` may still advance to `payee`: bounded by what the payer still holds in escrow, what the payee is
    still owed, and what the deal holds. All three, so the settlement arithmetic can never go negative."""
    held_by_payer = int(payer_entry.get("pays_cents") or 0) - int(payer_entry.get("advanced_out_cents") or 0)
    owed_to_payee = int(payee_entry.get("receives_cents") or 0) - int(payee_entry.get("advanced_in_cents") or 0)
    return max(0, min(held_by_payer, owed_to_payee, int(deal.held_cents or 0)))


def _skill_price_for(deal, user):
    """What the payee's OWN priced skills that this deal is looking for come to: [{skill, cents, unit}] and the total.
    Their rates, read from their profile — never the request's, never a guess. A deal that names no matching skill gets
    no suggestion (the member types an amount), because a made-up default is not a price."""
    from .postz import skill_price_units, skill_prices
    wanted = {str(n.get("skill") or "").strip() for n in (deal.needs or []) if isinstance(n, dict)}
    prices, units = skill_prices(user), skill_price_units(user)
    lines = [{"skill": k, "cents": v, "unit": units.get(k, "hour")} for k, v in prices.items() if k in wanted]
    return lines, sum(l["cents"] for l in lines)


def _label_for(deal, payer, payee_user):
    """LabelZ: the payer's label that the payee is signed to, if any — `{contract_id, label}` — whether or not the
    payee is on a label at all is just None, and the advance works the same either way."""
    from .models import LabelContract
    c = (LabelContract.objects.filter(label__owner=payer, artist=payee_user, status=LabelContract.STATUS_SIGNED)
         .select_related("label").order_by("-signed_at").first())
    return {"contract_id": c.id, "label": c.label.name} if c else None


def advance_options(deal, me, detail=False):
    """For a funded, money, worth-split deal: who the viewer may advance to and the most they may. {} otherwise.
    The LIST carries only names and caps (no query per card — a feed of deals re-polls); `detail=True`, asked for by
    the one deal being paid on, adds the payee's skill prices and the label link."""
    if me is None or deal.currency != CollabDeal.CURRENCY_MONEY or deal.split_mode == CollabDeal.SPLIT_RATING:
        return {}
    if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
        return {}
    mine = next((p for p in deal.participants if p.get("username") == me.username), None)
    if not mine or int(mine.get("pays_cents") or 0) <= 0 or not mine.get("funded"):
        return {}
    to = []
    for p in deal.participants:
        if p.get("username") == me.username or not _accepted(deal, p):
            continue
        cap = advance_left(deal, mine, p)
        if cap > 0:
            row = {"username": p["username"], "max_cents": cap}
            if detail:
                who = User.objects.filter(username=p["username"]).first()
                lines, price = _skill_price_for(deal, who) if who else ([], 0)
                row.update(skill_price_cents=min(price, cap) if price else None, skill_lines=lines,
                           label=_label_for(deal, me, who) if who else None)
            to.append(row)
    return {"to": to, "note": ADVANCE_NOTE} if to else {}


def _accepted(deal, entry):
    """Naming somebody on a deal is not consent: the starter has accepted by starting, everyone else presses accept."""
    return bool(entry.get("accepted_at")) or entry.get("username") == deal.initiator.username


@transaction.atomic
def release_deal(deal, note="collab release"):
    """Pay each recipient their net share from escrow, keep the platform tax
    (whatever's left after payouts), and return every stake. Idempotent-ish:
    guarded on status."""
    deal = CollabDeal.objects.select_for_update().get(pk=deal.pk)
    if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
        return deal
    # Freeze the split HERE, at the moment the money moves. Reading ratings
    # later would mean somebody's share kept changing after they agreed to it.
    if deal.split_mode == CollabDeal.SPLIT_RATING:
        deal.participants, deal.split_snapshot = rating_split(deal)

    # Lilith reads "still new" off released deals, so who was new has to be
    # read HERE, before the status flips two dozen lines down — afterwards
    # everybody in this deal has a released deal and nobody is new. The
    # payout itself happens after the money moves.
    from .lilith_taskz import beginners_among, settle_together
    people = [u for u in (
        [deal.initiator] + [User.objects.filter(username=e.get("username")).first()
                            for e in deal.participants]) if u is not None]
    was_beginner = beginners_among(people)

    # Read BEFORE the zeroing twenty lines down. PartnerZ counts a deal that
    # actually held something: an empty deal costs nothing to make, funds
    # itself (`payers()` is empty, so `all_funded()` is `all([])`) and
    # auto-releases on its own, so counting one would make the list free.
    moved = bool(deal.held_cents or deal.held_spinaz or deal.held_stake_spinaz)

    from .intelligence_royalty import cut_of, pay_owner_money, pay_owner_spinaz, record_paid
    owed = []  # (user, cut, pct) — paid to the owner after every wallet here is saved
    paid_out = 0
    for entry in deal.participants:
        user = User.objects.filter(username=entry.get("username")).first()
        if not user:
            continue
        # What was already paid early as an advance comes off what is paid now; the held money fell by the same amount.
        recv = max(0, int(entry.get("receives_cents") or 0) - int(entry.get("advanced_in_cents") or 0))
        stake = int(entry.get("stake_paid") or 0)
        # K-Oth's IntelligenceZ royalty comes out of THIS member's share only,
        # and only if they attached a piece to this deal themselves.
        cut, pct = cut_of(user, "collab", deal.pk, recv)
        net = recv - cut
        tag = f" · −{pct:g}% IntelligenceZ royalty" if cut else ""
        if cut:
            owed.append((user, cut, pct))
        w = _locked_wallet(user)
        if deal.currency == CollabDeal.CURRENCY_MONEY:
            if recv:
                w.money_cents += net
                paid_out += recv
                Transaction.objects.create(user=user, kind=Transaction.KIND_REWARD, amount_cents=net, dev_tax_cents=0, note=f"CollabZ escrow: {deal.title}{tag}"[:200])
                # Record royalty split accrual
                RoyaltyEntry.objects.create(
                    user=user,
                    kind=RoyaltyEntry.KIND_ACCRUAL,
                    amount_cents=net,
                    source=f"CollabZ: {deal.title}"[:200],
                )
        else:
            if recv:
                w.spinaz += net
        w.spinaz += stake  # good-faith stake returned
        w.save(update_fields=["money_cents", "spinaz", "updated_at"])
    for user, cut, pct in owed:
        note = f"IntelligenceZ royalty {pct:g}% from @{user.username} — CollabZ: {deal.title}"
        if deal.currency == CollabDeal.CURRENCY_MONEY:
            pay_owner_money(cut, note)
            record_paid(user, "collab", deal.pk, cut, "money")
        else:
            pay_owner_spinaz(cut, note)
            record_paid(user, "collab", deal.pk, cut, "spinaz")
    # Platform keeps the residual held money as developer tax on the deal.
    if deal.currency == CollabDeal.CURRENCY_MONEY:
        platform_tax = max(0, deal.held_cents - paid_out)
        if platform_tax:
            Transaction.objects.create(user=deal.initiator, kind=Transaction.KIND_SPEND, amount_cents=0, dev_tax_cents=platform_tax, note=f"CollabZ platform fee: {deal.title}"[:200])
    deal.held_cents = 0
    deal.held_spinaz = 0
    deal.held_stake_spinaz = 0
    deal.status = CollabDeal.STATUS_RELEASED
    deal.auto_release_at = None
    deal.save(update_fields=["held_cents", "held_spinaz", "held_stake_spinaz", "status",
                             "auto_release_at", "participants", "split_snapshot", "updated_at"])
    # A finished collab is the graduation this platform actually wants, so it
    # is where the helping gets paid. Swallowed inside settle_together — the
    # escrow release must land whether or not a bonus does.
    settle_together(people, was_beginner)

    # PartnerZ. Swallowed for the same reason: the money has already moved and
    # a tally must never be able to undo that.
    if moved:
        try:
            from .groupz import announce_partners, note_work
            crossed = note_work([u.pk for u in people], collabs=1)
            if crossed:
                deal.partnered = announce_partners(crossed, "collab", deal.title or "this deal",
                                                   item_id=f"collab:{deal.pk}")
                deal.save(update_fields=["partnered"])
        except Exception:
            pass
    return deal


@transaction.atomic
def refund_deal(deal, new_status=CollabDeal.STATUS_REFUNDED):
    """Return every funded participant's held payment AND stake to their wallet.
    Used to cancel before delivery or to resolve a dispute for the payer."""
    deal = CollabDeal.objects.select_for_update().get(pk=deal.pk)
    if deal.status in (CollabDeal.STATUS_RELEASED, CollabDeal.STATUS_REFUNDED, CollabDeal.STATUS_CANCELLED):
        return deal
    for entry in deal.participants:
        if not entry.get("funded"):
            continue
        user = User.objects.filter(username=entry.get("username")).first()
        if not user:
            continue
        pays = max(0, int(entry.get("pays_cents") or 0) - int(entry.get("advanced_out_cents") or 0))   # advances are gone
        stake = int(entry.get("stake_paid") or 0)
        w = _locked_wallet(user)
        if deal.currency == CollabDeal.CURRENCY_MONEY:
            w.money_cents += pays
        else:
            w.spinaz += pays
        w.spinaz += stake
        w.save(update_fields=["money_cents", "spinaz", "updated_at"])
        entry["funded"] = False
    deal.held_cents = 0
    deal.held_spinaz = 0
    deal.held_stake_spinaz = 0
    deal.status = new_status
    deal.auto_release_at = None
    deal.save(update_fields=["held_cents", "held_spinaz", "held_stake_spinaz", "status", "auto_release_at", "participants", "updated_at"])
    return deal


class CollabDealsView(APIView):
    """GET my deals (as initiator or participant); POST creates a draft deal."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = request.user
        # ONE indexed query for both halves — the deals I started and the deals
        # somebody put me in.
        #
        # This used to fetch the 300 most recent deals PLATFORM-WIDE and filter
        # them in Python, so a deal you were a participant in **silently
        # vanished from your screen** once 300 newer deals existed anywhere on
        # the platform. The row stayed in the database. On an escrow surface
        # that is somebody's funded deal disappearing with their money still
        # held by it, and it gets worse the better the platform does.
        #
        # `CollabParticipant` is the index that makes this answerable — see its
        # docstring for why a `participants__contains` lookup was not the fix.
        deals = (CollabDeal.objects
                 .filter(Q(initiator=me) | Q(participant_rows__user=me))
                 .select_related("initiator")
                 .distinct()
                 .order_by("-created_at")[:200])
        days = {}   # one badge read per payer across the whole list, not per card
        deals = list(deals)
        marks = marks_for_deals(deals)
        out = [deal_dict(maybe_auto_release(d), me, days, marks) for d in deals]
        return Response({"deals": out})

    # Atomic because the ⚡ charge locks the wallet, and select_for_update
    # outside a transaction locks nothing.
    @transaction.atomic
    def post(self, request):
        d = request.data or {}
        title = str(d.get("title", "")).strip()[:160]
        currency = str(d.get("currency", "money")).lower()

        # PostZ → CollabZ. A post is a showcase; this is the move from "I heard
        # it" to "let's make something". The post seeds the title and puts its
        # author in the room, so the handoff is one call rather than a form the
        # member has to retype from the thing they were just looking at.
        source_post = None
        if d.get("from_post"):
            source_post = Post.objects.select_related("author").filter(pk=d["from_post"]).first()
            if not source_post:
                return Response({"detail": "That post doesn't exist."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not can_view_post(source_post, request.user):
                return Response({"detail": "You can't start a collab from a post you can't view."},
                                status=status.HTTP_403_FORBIDDEN)
            if not title:
                title = f"Collab on '{source_post.title}'"[:160]
        if currency not in (CollabDeal.CURRENCY_MONEY, CollabDeal.CURRENCY_SPINAZ):
            return Response({"detail": "currency must be money|spinaz"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            stake = max(0, int(d.get("stake_spinaz", settings.COLLAB_DEFAULT_STAKE_SPINAZ) or 0))
        except (TypeError, ValueError):
            stake = 0
        raw = list(d.get("participants") or [])
        # Seeded from a post: the author is in the room by definition, and the
        # initiator too — otherwise "start a collab on this" would refuse for
        # want of the two people it obviously means.
        if source_post:
            named = {str((x or {}).get("username", "")).lower() for x in raw}
            for who in (source_post.author.username, request.user.username):
                if who.lower() not in named:
                    raw.append({"username": who, "worth_cents": 0})
                    named.add(who.lower())
        # Resolve every participant to a real member — escrow needs real wallets.
        parts = []
        for p in raw:
            uname = str((p or {}).get("username", "")).strip()
            user = User.objects.filter(username__iexact=uname).first()
            if not user:
                return Response({"detail": f"unknown member '{uname}'"}, status=status.HTTP_400_BAD_REQUEST)
            try:
                worth = max(0, int(round(float((p or {}).get("worth_cents", 0)))))
            except (TypeError, ValueError):
                worth = 0
            parts.append({"username": user.username, "tier": membership_for(user).tier, "worth_cents": worth})
        if len(parts) < 2:
            return Response({"detail": "a deal needs at least 2 members"}, status=status.HTTP_400_BAD_REQUEST)
        if not any(p["username"] == request.user.username for p in parts):
            return Response({"detail": "you must be one of the collaborators"}, status=status.HTTP_400_BAD_REQUEST)

        # The gates a deal advertises now decide who may be ON it. Storing them
        # and checking nothing made "CollabZ carries the range gates" a label.
        gates = clean_gates(d.get("gates"))
        if gates:
            origin = _origin_for(request.user)
            for entry in parts:
                who = User.objects.filter(username=entry["username"]).first()
                failed = failing_gate(member_metrics(profile_for(who), origin), gates)
                if failed:
                    body = refusal(failed, gates)
                    body["detail"] = f"@{who.username} is outside this deal's RequirementZ — {describe(failed, gates)}."
                    body["username"] = who.username
                    return Response(body, status=status.HTTP_403_FORBIDDEN)

        settled = collab_settlement(parts, currency=currency)
        for entry in settled:
            entry["funded"] = False
            entry["stake_paid"] = 0
            # Starting a deal is saying yes to it; everybody else has to say so themselves.
            if entry.get("username") == request.user.username:
                entry["accepted_at"] = timezone.now().isoformat()

        # Starting the deal costs ⚡ equal to the combined price of the skills
        # the starter says they are bringing, from their own rates.
        # NOT named `refusal` — that is the gates helper imported at module
        # level and called above, and a local of the same name would shadow it
        # for the whole method.
        refused = undeclared_refusal(request.user, skills_from(d))
        if refused:
            return Response(refused[0], status=refused[1])
        energy, denied = charge_skill_energy(request.user, skills_from(d))
        if denied:
            body, code = denied
            body["detail"] = (f"Starting this costs {body['energy_needed']} ⚡ "
                              f"and you have {body['energy_available']}.")
            return Response(body, status=code)

        deal = CollabDeal.objects.create(
            initiator=request.user, title=title, currency=currency,
            stake_spinaz=stake, participants=settled, status=CollabDeal.STATUS_DRAFT,
            gates=gates, source_post=source_post,
            description=str(d.get("description", "") or ""),
            media_type=str(d.get("media_type", "") or "")[:24],
            media_url=str(d.get("media_url", "") or "")[:500],
            image_url=str(d.get("image_url", "") or "")[:500],
            lyrics=str(d.get("lyrics", "") or ""),
            items=_clean_items(d.get("items")),
            # Rating by default: everyone's cut follows what they were judged to
            # contribute, falling back to agreed worth until enough outsiders rate.
            split_mode=(CollabDeal.SPLIT_WORTH
                        if str(d.get("split_mode", "")).lower() == CollabDeal.SPLIT_WORTH
                        else CollabDeal.SPLIT_RATING),
        )
        # "My plan covers this collab's files", ticked on the form. It never stops the deal being made.
        if d.get("cover_files") is True:
            from .collabspace import start_cover
            start_cover(deal, request.user)
        # ZodiacZ — Aquarius thinks in groups. `parts` includes the initiator,
        # so "two or more OTHER people" is three on the deal and the stretch is
        # five. Fired on the starter: they are the one who assembled the room.
        # A deal needs two people minimum, and two is a pair — the sign is
        # nudged at the crowd, so the base does not fire on the minimum.
        if len(parts) >= 3:
            from .signbonus import try_award
            try_award(request.user, "collab_crowd", stretch=len(parts) >= 5)

        # A deal holds money, so it is told to the members NAMED on it (with the button to the deal), never to the platform.
        from django.contrib.auth import get_user_model
        from .newpost_notify import announce_item
        named = list(get_user_model().objects.filter(username__in=[p.get("username") for p in settled if p.get("username")]))
        announce_item(request.user, f"@{request.user.username} started a collab with you: {deal.title[:60]}", f"collab:{deal.pk}",
                      own_text=f"Your collab is started: {deal.title[:60]}", to=named)
        if source_post and source_post.author_id != request.user.id:
            notify(source_post.author, "system",
                   f"@{request.user.username} started a CollabZ deal on '{source_post.title}' 🤝",
                   actor=request.user, item_id=f"post:{source_post.id}")
        return Response({**deal_dict(deal, request.user), **energy},
                        status=status.HTTP_201_CREATED)


class CollabDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        deal = CollabDeal.objects.filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        deal = maybe_auto_release(deal)
        return Response(deal_dict(deal, request.user))

    @transaction.atomic
    def patch(self, request, pk):
        """The deal's own starter can fix a typo'd title, description or
        worth split — but only while it is still a DRAFT, nobody but them
        has funded anything, and nobody but them has accepted. Past that
        point somebody else has put real money or real consent behind the
        numbers as they stand, and changing them underneath that is exactly
        what the escrow exists to prevent. There is no edit for WHO is on a
        deal or for anything once it is funded — that is a different deal,
        and the way to make one is to cancel this draft and start it."""
        deal = CollabDeal.objects.select_for_update().filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        if deal.initiator_id != request.user.id:
            return Response({"detail": "Only the deal's own starter can edit it."},
                            status=status.HTTP_403_FORBIDDEN)
        if deal.status != CollabDeal.STATUS_DRAFT:
            return Response({"detail": f"Can't edit a {deal.status} deal — nothing moves once it's funded."},
                            status=status.HTTP_409_CONFLICT)
        others = [p for p in deal.participants if p.get("username") != request.user.username]
        if any(p.get("accepted_at") for p in others):
            return Response({"detail": "Somebody else has already accepted this deal — "
                                       "the numbers they agreed to can't move under them now."},
                            status=status.HTTP_409_CONFLICT)
        if any(p.get("funded") for p in deal.participants):
            return Response({"detail": "Somebody has already funded their share — "
                                       "the split can't change once real money is behind it."},
                            status=status.HTTP_409_CONFLICT)

        d = request.data or {}
        fields = []
        if "title" in d:
            deal.title = str(d["title"]).strip()[:160]
            fields.append("title")
        if "description" in d:
            deal.description = str(d["description"] or "")
            fields.append("description")
        if isinstance(d.get("worths"), dict):
            parts = [dict(p) for p in deal.participants]
            changed = False
            for p in parts:
                raw = d["worths"].get(p.get("username"))
                if raw is None:
                    continue
                try:
                    worth = max(0, int(round(float(raw))))
                except (TypeError, ValueError):
                    continue
                p["worth_cents"] = worth
                changed = True
            if changed:
                settled = {s["username"]: s for s in collab_settlement(parts, currency=deal.currency)}
                for p in parts:
                    s = settled.get(p.get("username"))
                    if s:
                        p["pays_cents"] = s["pays_cents"]
                        p["receives_cents"] = s["receives_cents"]
                        p["tax_cents"] = s["tax_cents"]
                deal.participants = parts
                fields.append("participants")
        if not fields:
            return Response({"detail": "Nothing to change."}, status=status.HTTP_400_BAD_REQUEST)
        fields.append("updated_at")
        deal.save(update_fields=fields)
        return Response(deal_dict(deal, request.user))


class CollabFundView(APIView):
    """The calling participant funds their share (+ optional stake) into escrow."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            deal = CollabDeal.objects.select_for_update().filter(pk=pk).first()
            if not deal:
                return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
            if deal.status not in (CollabDeal.STATUS_DRAFT, CollabDeal.STATUS_FUNDED):
                return Response({"detail": f"can't fund a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
            entry = _entry_for(deal, request.user.username)
            if not entry:
                return Response({"detail": "you're not on this deal"}, status=status.HTTP_403_FORBIDDEN)
            if entry.get("funded"):
                return Response(deal_dict(deal, request.user))  # idempotent
            pays = int(entry.get("pays_cents") or 0)
            stake = stake_for(deal, request.user)
            w = _locked_wallet(request.user)
            if deal.currency == CollabDeal.CURRENCY_MONEY:
                if w.money_cents < pays:
                    return Response({"detail": "Not enough balance to fund your share.", "need_cents": pays}, status=status.HTTP_402_PAYMENT_REQUIRED)
                if w.spinaz < stake:
                    return Response({"detail": "Not enough SpinaZ 🍥 for the stake.", "need_spinaz": stake}, status=status.HTTP_402_PAYMENT_REQUIRED)
                w.money_cents -= pays
                w.spinaz -= stake
                deal.held_cents += pays
                if pays:
                    Transaction.objects.create(user=request.user, kind=Transaction.KIND_SPEND, amount_cents=-pays, dev_tax_cents=0, note=f"CollabZ escrow hold: {deal.title}"[:200])
            else:
                if w.spinaz < pays + stake:
                    return Response({"detail": "Not enough SpinaZ 🍥 to fund your share + stake.", "need_spinaz": pays + stake}, status=status.HTTP_402_PAYMENT_REQUIRED)
                w.spinaz -= (pays + stake)
                deal.held_spinaz += pays
            w.save(update_fields=["money_cents", "spinaz", "updated_at"])
            deal.held_stake_spinaz += stake
            entry["funded"] = True
            entry["stake_paid"] = stake
            if deal.all_funded():
                deal.status = CollabDeal.STATUS_FUNDED
                deal.auto_release_at = timezone.now() + timedelta(days=escrow_release_days(deal))
            deal.save(update_fields=["held_cents", "held_spinaz", "held_stake_spinaz", "participants", "status", "auto_release_at", "updated_at"])

            # ZodiacZ — the Pig pays the table. The stretch is a deal where
            # somebody else is owed more than you are: generosity is measured
            # against what you get back, not against what you put in.
            mine_worth = int(entry.get("worth_cents") or 0)
            most_owed = max((int(p.get("worth_cents") or 0) for p in deal.participants
                             if p.get("username") != request.user.username), default=0)
            from .signbonus import try_award
            try_award(request.user, "collab_fund", stretch=most_owed > mine_worth)

            return Response(deal_dict(deal, request.user))


class CollabAdvanceView(APIView):
    """GET: who you may advance to, with their skill prices and any label link (the list carries names and caps only).
    POST: pay it."""
    """A paying collaborator advances part of their held share to somebody on the deal, now. Real money, so it is
    narrow: money deals only, funded and not disputed, a payee who has accepted, never more than the payer still holds
    or the payee is still owed, and never while the split is by rating (the shares are not frozen until release)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        deal = CollabDeal.objects.select_related("initiator").filter(pk=pk).first()
        if not deal or not _entry_for(deal, request.user.username):
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(advance_options(deal, request.user, detail=True))

    def post(self, request, pk):
        try:
            cents = int(round(float((request.data or {}).get("amount")) * 100))
        except (TypeError, ValueError):
            cents = 0
        if cents <= 0:
            return Response({"detail": "Enter an amount above zero."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            deal = CollabDeal.objects.select_for_update().filter(pk=pk).first()
            if not deal:
                return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
            payer = _entry_for(deal, request.user.username)
            if not payer or int(payer.get("pays_cents") or 0) <= 0 or not payer.get("funded"):
                return Response({"detail": "Only a collaborator who has funded their share can pay an advance."}, status=status.HTTP_403_FORBIDDEN)
            if deal.currency != CollabDeal.CURRENCY_MONEY:
                return Response({"detail": "Advances are for money deals."}, status=status.HTTP_409_CONFLICT)
            if deal.split_mode == CollabDeal.SPLIT_RATING:
                return Response({"detail": "This deal splits by contribution rating, which isn't fixed until release, so an advance can't be counted against it."}, status=status.HTTP_409_CONFLICT)
            if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
                return Response({"detail": f"can't advance on a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
            payee = _entry_for(deal, str((request.data or {}).get("to", "")))
            if not payee or payee.get("username") == request.user.username:
                return Response({"detail": "Pick someone else on this deal."}, status=status.HTTP_400_BAD_REQUEST)
            if not _accepted(deal, payee):
                return Response({"detail": "They haven't accepted this deal yet."}, status=status.HTTP_409_CONFLICT)
            who = User.objects.filter(username=payee["username"]).first()
            from .intelligence_royalty import pct_for
            if not who or pct_for(who, "collab", deal.pk):
                return Response({"detail": "They attached a piece with an IntelligenceZ royalty, so pay them at release."}, status=status.HTTP_409_CONFLICT)
            cap = advance_left(deal, payer, payee)
            if cents > cap:
                return Response({"detail": f"The most you can advance them is ${cap / 100:,.2f}.", "max_cents": cap}, status=status.HTTP_400_BAD_REQUEST)
            w = _locked_wallet(who)
            w.money_cents += cents
            w.save(update_fields=["money_cents", "updated_at"])
            payer["advanced_out_cents"] = int(payer.get("advanced_out_cents") or 0) + cents
            payee["advanced_in_cents"] = int(payee.get("advanced_in_cents") or 0) + cents
            deal.held_cents -= cents
            deal.save(update_fields=["held_cents", "participants", "updated_at"])
            note = f"CollabZ advance from @{request.user.username}: {deal.title}"[:200]
            # LabelZ: if they're signed to this payer's label, the advance can also go on their AdvanceZ record — as a
            # line THEY confirm (the money has moved, but a record is only shared once both sides say it's right).
            label = _label_for(deal, request.user, who)
            if label and (request.data or {}).get("record_in_labelz"):
                import datetime as _dt
                from .models import LabelAdvance
                LabelAdvance.objects.create(contract_id=label["contract_id"], kind=LabelAdvance.KIND_ADVANCE, amount_cents=cents,
                                            on=_dt.date.today(), note=f"CollabZ: {deal.title}"[:160])
            Transaction.objects.create(user=who, kind=Transaction.KIND_REWARD, amount_cents=cents, dev_tax_cents=0, note=note)
            RoyaltyEntry.objects.create(user=who, kind=RoyaltyEntry.KIND_ACCRUAL, amount_cents=cents, source=f"CollabZ: {deal.title}"[:200])
        notify(who, "collab", f"💵 @{request.user.username} advanced you ${cents / 100:,.2f} on {deal.title or 'a collab'}.", actor=request.user)
        return Response(deal_dict(deal, request.user))


class CollabDeliverView(APIView):
    """A participant marks the work delivered (confirms the approval clock)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        deal = CollabDeal.objects.filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        if not _entry_for(deal, request.user.username):
            return Response({"detail": "you're not on this deal"}, status=status.HTTP_403_FORBIDDEN)
        if deal.status != CollabDeal.STATUS_FUNDED:
            return Response({"detail": f"can't deliver a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
        deal.status = CollabDeal.STATUS_DELIVERED
        deal.delivered_at = timezone.now()
        deal.save(update_fields=["status", "delivered_at", "updated_at"])

        # ZodiacZ — the Ox finishes. The stretch is delivering on a deal you
        # did not start, which is the same work with none of the glory.
        from .signbonus import try_award
        try_award(request.user, "collab_deliver",
                  stretch=deal.initiator_id != request.user.id)

        return Response(deal_dict(deal, request.user))


class CollabReleaseView(APIView):
    """Payer (or owner) approves → escrow releases to recipients, stakes returned."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        deal = CollabDeal.objects.filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        entry = _entry_for(deal, request.user.username)
        is_payer = bool(entry and int(entry.get("pays_cents") or 0) > 0)
        if not (is_payer or is_owner(request.user)):
            return Response({"detail": "only a paying collaborator can release the funds"}, status=status.HTTP_403_FORBIDDEN)
        if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
            return Response({"detail": f"can't release a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
        deal = release_deal(deal)
        return Response(deal_dict(deal, request.user))


class CollabDisputeView(APIView):
    """Any participant opens a dispute within the window — freezes auto-release."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        deal = CollabDeal.objects.filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        if not _entry_for(deal, request.user.username):
            return Response({"detail": "you're not on this deal"}, status=status.HTTP_403_FORBIDDEN)
        if deal.status not in (CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED):
            return Response({"detail": f"can't dispute a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
        deal.status = CollabDeal.STATUS_DISPUTED
        deal.auto_release_at = None
        deal.save(update_fields=["status", "auto_release_at", "updated_at"])
        return Response(deal_dict(deal, request.user))


class CollabRefundView(APIView):
    """Cancel-before-delivery by a payer, or owner-mediated dispute resolution →
    return held money + stakes to the payers."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        deal = CollabDeal.objects.filter(pk=pk).first()
        if not deal:
            return Response({"detail": "not found"}, status=status.HTTP_404_NOT_FOUND)
        entry = _entry_for(deal, request.user.username)
        is_payer = bool(entry and int(entry.get("pays_cents") or 0) > 0)
        owner = is_owner(request.user)
        # The deal's own starter can withdraw it while it's still a DRAFT, even
        # if they are not a payer (they might be the one being paid). Nothing
        # is held yet on a draft, so there is nothing at risk — unlike a funded
        # deal, where only a payer getting their OWN money back (or the
        # platform) may refund it, for the same reason `escrow_release_days`
        # never lets anyone but a payer spend a payer's own protection.
        initiator_withdrawing_draft = (deal.initiator_id == request.user.id
                                       and deal.status == CollabDeal.STATUS_DRAFT)
        if not (is_payer or owner or initiator_withdrawing_draft):
            return Response({"detail": "only a paying collaborator, the deal's own starter "
                                       "(while it's still a draft), or the platform can refund"},
                            status=status.HTTP_403_FORBIDDEN)
        # A payer can self-serve a refund only before delivery or during a dispute;
        # once delivered, resolution is owner-mediated.
        if not owner and deal.status == CollabDeal.STATUS_DELIVERED:
            return Response({"detail": "work is delivered — open a dispute; the platform will mediate"}, status=status.HTTP_409_CONFLICT)
        if deal.status not in (CollabDeal.STATUS_DRAFT, CollabDeal.STATUS_FUNDED, CollabDeal.STATUS_DELIVERED, CollabDeal.STATUS_DISPUTED):
            return Response({"detail": f"can't refund a {deal.status} deal"}, status=status.HTTP_409_CONFLICT)
        new_status = CollabDeal.STATUS_CANCELLED if deal.status in (CollabDeal.STATUS_DRAFT, CollabDeal.STATUS_FUNDED) and not deal.delivered_at else CollabDeal.STATUS_REFUNDED
        deal = refund_deal(deal, new_status=new_status)
        return Response(deal_dict(deal, request.user))


class PostCollabsView(APIView):
    """GET /api/economy/postz/<pk>/collabs/ — the deals this post started.

    The other direction of the same seam. A post card can say "3 collabs came
    from this"; this is how you open them, so the count is a door rather than a
    statistic.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        post = Post.objects.filter(pk=pk).first()
        if not post or not can_view_post(post, request.user):
            return Response({"detail": "post not found"}, status=status.HTTP_404_NOT_FOUND)
        deals = (CollabDeal.objects
                 .filter(source_post=post)
                 .select_related("initiator", "source_post", "source_post__author")
                 .order_by("-created_at")[:100])
        me = request.user
        # A draft deal is somebody's private working-out. Only the people in it
        # need to see it; everyone else sees the ones that actually happened.
        visible = [d for d in deals
                   if d.status != CollabDeal.STATUS_DRAFT
                   or d.initiator_id == me.id
                   or any(p.get("username") == me.username for p in d.participants)]
        days = {}
        marks = marks_for_deals(visible)
        return Response({
            "post": post.title,
            "post_id": post.id,
            "deals": [deal_dict(d, me, days, marks) for d in visible],
        })


class CollabAcceptView(APIView):
    """POST /api/economy/collab/<id>/accept/ {accept: true|false} — say yes (or take it back)
    to being on a deal somebody else put you on.

    Naming a member on a deal needs nobody's consent, so on its own it proves nothing. This is
    the consent. It is what lets a collab carry messages between an adult and a minor
    (`models.collab_link`): both have to have accepted, and either can withdraw at any time to
    close the channel. The person who started the deal has accepted by starting it and cannot
    withdraw from their own deal here (that is cancelling it)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        accept = request.data.get("accept", True)
        accept = accept not in (False, "false", "0", 0, "no")
        # Locked read-modify-write: fund/deliver/release rewrite this same JSON column, and an
        # unlocked save here could put back a stale copy and un-fund somebody's stake.
        with transaction.atomic():
            deal = CollabDeal.objects.select_for_update().filter(pk=pk).first()
            if not deal:
                return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
            if deal.initiator_id == request.user.id:
                return Response({"detail": "You started this deal, so you are already on it."},
                                status=status.HTTP_400_BAD_REQUEST)
            parts = list(deal.participants or [])
            mine = next((p for p in parts if str(p.get("username", "")).lower() == request.user.username.lower()), None)
            if not mine:
                return Response({"detail": "You are not on this deal."}, status=status.HTTP_403_FORBIDDEN)
            if accept:
                mine["accepted_at"] = mine.get("accepted_at") or timezone.now().isoformat()
            else:
                mine.pop("accepted_at", None)
            deal.participants = parts
            deal.save(update_fields=["participants", "updated_at"])
        return Response({"accepted": bool(mine.get("accepted_at")), "deal": deal_dict(deal, request.user)})
