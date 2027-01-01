"""What happens after somebody buys in MerchZ: the order, and where its money is.

A download is paid at once and has nothing to wait for. Something shipped is held here, in nobody's wallet, until it has arrived:

- **Back in full** when the seller can't send it, or hasn't within `SHIP_DAYS`, or the buyer cancels before it was sent.
- **To the seller** when the buyer says it arrived, or by itself `ARRIVE_DAYS` after it was sent.
- **"Something's wrong" stops the clock.** The seller can give it all back, the buyer can say it's sorted, and the platform's owner
  can decide.
- **Every move is claimed on the order first** (`_claim`), so two presses, or a press and the hourly run, move it once.
- **Only that seller sees the address, and only while the order is open.** It is wiped when the money moves.
- **A rating comes from somebody who has the thing**: one each, 1 to 10. It is about the goods and never touches a skill.
- After the seller has been paid, giving it back costs them the whole price (Corey: the seller eats the fee).
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.db.models.signals import pre_delete
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (MerchItem, MerchPurchase, Notification, Transaction, Wallet, membership_for, notify, refund_cents, split_cents,
                     wallet_for)
from .serializers import WalletSerializer

SHIP_DAYS = 7
ARRIVE_DAYS = 14
ADDRESS_MAX = 400
RULE = (f"Something shipped isn't paid for yet: your money is held here. The seller gets it when you say it arrived, or "
        f"{ARRIVE_DAYS} days after it was sent. All of it comes back if it isn't sent within {SHIP_DAYS} days, or if you cancel "
        f"before then. If something's wrong, say so and the money stays held until it's sorted out.")
ORDERS = 200


def _line(user, kind, cents, fee, note):
    Transaction.objects.create(user=user, kind=kind, amount_cents=cents, dev_tax_cents=fee, note=note[:200], app_key="merchz",
                               target="merchz-orders")


def _give(user, kind, cents, fee, note):
    wallet_for(user)
    Wallet.objects.filter(user=user).update(money_cents=F("money_cents") + cents, updated_at=timezone.now())
    _line(user, kind, cents, fee, note)


def hold(order):
    """Take the price from the buyer and open the order. False when they don't have it, and then nothing moved."""
    cents = order.price_cents
    wallet_for(order.buyer)
    if not Wallet.objects.filter(user=order.buyer, money_cents__gte=cents).update(money_cents=F("money_cents") - cents, updated_at=timezone.now()):
        return False
    order.dev_tax_cents = split_cents(cents - order.shipping_cents, membership_for(order.buyer).dev_tax_rate)[0]
    order.state = "to_ship"
    order.save()
    _line(order.buyer, Transaction.KIND_SPEND, -cents, 0, f"MerchZ, held until it arrives: {order.title}")
    return True


def _claim(order, was, **fields):
    if not MerchPurchase.objects.filter(pk=order.pk, state__in=was).update(**fields):
        return False
    for k, v in fields.items():
        setattr(order, k, v)
    return True


def _restock(order):
    MerchItem.objects.filter(pk=order.item_id, stock__isnull=False).update(stock=F("stock") + 1)


@transaction.atomic
def pay(order):
    """The seller gets it. False if it had already gone somewhere."""
    if not order.seller or not _claim(order, ("sent",), state="done", closed_at=timezone.now(), address=""):
        return False
    _give(order.seller, Transaction.KIND_REWARD, order.price_cents - order.dev_tax_cents, order.dev_tax_cents, f"MerchZ: {order.title}")
    return True


@transaction.atomic
def give_back(order, reason=""):
    """The buyer gets all of what was held. False if it had already gone somewhere."""
    unsent, now = order.state == "to_ship", timezone.now()
    if not _claim(order, (order.state,) if order.state in order.OPEN else (), state="refunded", closed_at=now, address="", refunded=True,
                  refunded_at=now, refund_reason=reason[:200]):
        return False
    if unsent:
        _restock(order)
    _give(order.buyer, Transaction.KIND_REFUND, order.price_cents, 0, f"MerchZ, back to you: {order.title}")
    return True


def order_link(a, b):
    """An order between them: they have to be able to ask each other about it."""
    return MerchPurchase.objects.filter(Q(buyer=a, seller=b) | Q(buyer=b, seller=a)).exclude(state="refunded").exists()


def _due(o):
    if o.state == "to_ship":
        return o.created_at + timedelta(days=SHIP_DAYS)
    return o.sent_at + timedelta(days=ARRIVE_DAYS) if o.state == "sent" and not o.problem else None


def can(o, me, judge=False):
    """The buttons, and the check behind them."""
    if judge:
        return ["pay", "refund"] if o.state == "sent" and o.problem else []
    if o.seller_id == me.id:
        return {"to_ship": ["sent", "refund"], "sent": ["refund", "tracking"], "done": ["refund"]}.get(o.state, [])
    if o.buyer_id == me.id:
        return {"to_ship": ["cancel"], "sent": ["arrived"] + ([] if o.problem else ["problem"]), "done": ["rate"]}.get(o.state, [])
    return []


def order_dict(o, me, request, judge=False):
    from .merch_files import links, photo_urls
    selling = o.seller_id == me.id
    photos = photo_urls(o.item, request) if o.item else []
    return {"id": o.id, "item_id": o.item_id, "title": o.title, "image_url": photos[0]["url"] if photos else None,
            "selling": selling, "seller": o.seller.username if o.seller else "", "buyer": o.buyer.username, "option": o.option,
            "delivery": o.delivery, "price_cents": o.price_cents, "shipping_cents": o.shipping_cents, "dev_tax_cents": o.dev_tax_cents,
            "net_received_cents": o.price_cents - o.dev_tax_cents, "state": o.state, "tracking": o.tracking, "problem": o.problem,
            "sent_at": o.sent_at, "due_at": _due(o), "address": o.address if selling or o.buyer_id == me.id else "", "rating": o.rating,
            "files": links(o.item, request) if o.item and o.buyer_id == me.id and o.state == "done" else [],
            "refund_reason": o.refund_reason, "created_at": o.created_at, "can": can(o, me, judge)}


def _rows(**where):
    return MerchPurchase.objects.filter(**where).select_related("seller", "buyer", "item").prefetch_related("item__files")


class MerchOrdersView(APIView):
    """GET merch/orders/: what I bought and what I sold, open ones first. The platform's owner also gets the ones with a problem."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .views import is_owner
        me = request.user
        settle(MerchPurchase.objects.filter(Q(buyer=me) | Q(seller=me)))
        rows = list(_rows().filter(Q(buyer=me) | Q(seller=me)).order_by("-created_at")[:ORDERS])
        rows.sort(key=lambda o: o.state not in o.OPEN)
        out = {"orders": [order_dict(o, me, request) for o in rows], "rule": RULE, "ship_days": SHIP_DAYS,
               "waiting": sum(o.seller_id == me.id and o.state == "to_ship" for o in rows)}
        if is_owner(me):
            stuck = _rows(state="sent").exclude(problem="").exclude(buyer=me).exclude(seller=me)
            out["problems"] = [order_dict(o, me, request, judge=True) for o in stuck[:ORDERS]]
        return Response(out)


class MerchOrderView(APIView):
    """POST merch/orders/<id>/ {do, ...}
    Seller: sent {tracking?} · tracking {tracking} · refund {reason?}. Buyer: cancel · arrived · problem {problem} · rate {rating}.
    The platform's owner, on one with a problem: pay · refund."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from .views import is_owner
        me, d, do = request.user, request.data, str(request.data.get("do") or "")
        o = _rows(pk=pk).first()
        judge = bool(o and is_owner(me) and me.id not in (o.buyer_id, o.seller_id))
        if not o or not (judge or me.id in (o.buyer_id, o.seller_id)):
            return Response({"detail": "Not yours, or not here."}, status=404)
        if do not in can(o, me, judge):
            return Response({"detail": "That order has moved on since you opened it.", "order": order_dict(o, me, request, judge)}, status=409)
        late = Response({"detail": "That order moved while you were pressing. Open it again."}, status=409)

        def tell(who, text):
            notify(who, "order", f"{o.title[:80]}: {text}", actor=me, item_id=f"order:{o.id}")

        if do in ("sent", "tracking"):
            track = " ".join(str(d.get("tracking") or "").split())[:160]
            fields = {"state": "sent", "sent_at": timezone.now()} if do == "sent" else {}
            if not _claim(o, ("to_ship",) if do == "sent" else ("sent",), tracking=track, **fields):
                return late
            tell(o.buyer, ("it's on its way. " if do == "sent" else "tracking added. ") + (f"Tracking: {track}" if track else "Say when it arrives."))
        elif do in ("arrived", "pay"):
            if not pay(o):
                return late
            tell(o.seller, f"{'it arrived' if do == 'arrived' else 'decided by the platform'}. ${(o.price_cents - o.dev_tax_cents) / 100:.2f} "
                           "is in your wallet.")
            if do == "pay":
                tell(o.buyer, "the platform looked at it and paid the seller.")
        elif do == "problem":
            text = " ".join(str(d.get("problem") or "").split())[:500]
            if len(text) < 5:
                return Response({"detail": "Say what's wrong, so the seller can put it right."}, status=400)
            if not _claim(o, ("sent",), problem=text):
                return late
            tell(o.seller, f"something's wrong: {text[:120]}. The money stays held until it's sorted out.")
        elif do == "rate":
            n = str(d.get("rating") or "")
            if not (n.isdigit() and 1 <= int(n) <= 10):
                return Response({"detail": "Rate it 1 to 10."}, status=400)
            MerchPurchase.objects.filter(pk=o.pk).update(rating=int(n))
            o.rating = int(n)
        elif o.state == "done":                                     # the seller already has the money
            bad = _take_back(o, str(d.get("reason") or ""))
            if bad:
                return bad
            tell(o.buyer, f"${o.price_cents / 100:.2f} is back in your wallet.")
        else:                                                       # cancel, or a refund of what is held
            if not give_back(o, str(d.get("reason") or "")):
                return late
            if do == "cancel":
                tell(o.seller, "the buyer cancelled before it was sent. Don't send it.")
            else:
                tell(o.buyer, f"${o.price_cents / 100:.2f} is back in your wallet.")
                if judge:
                    tell(o.seller, "the platform looked at it and gave the buyer their money back.")
        o.refresh_from_db()
        return Response({"order": order_dict(o, me, request, judge), "wallet": WalletSerializer(wallet_for(me)).data})


def _take_back(o, reason):
    """Money the seller already has goes back to the buyer: all of it, fee included. A response when it can't."""
    with transaction.atomic():
        now = timezone.now()
        if not o.seller or not _claim(o, ("done",), state="refunded", closed_at=now, refunded=True, refunded_at=now, refund_reason=reason[:200]):
            return Response({"detail": "Already refunded."}, status=400)
        if refund_cents(o.seller, o.buyer, o.price_cents, note=f"MerchZ refund: {o.title}") is None:
            transaction.set_rollback(True)
            net = o.price_cents - o.dev_tax_cents
            return Response({"detail": f"You got ${net / 100:.2f} for this, and giving it back costs the full ${o.price_cents / 100:.2f}: the "
                                       "platform's part isn't returned on a refund. Your balance doesn't cover that right now."}, status=402)
    return None


class MerchSalesView(APIView):
    """GET merch/sales/: kept for screens from before orders."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"sales": [_sale(p) for p in MerchPurchase.objects.filter(seller=request.user).select_related("buyer")[:ORDERS]]})


def _sale(p):
    return {"id": p.id, "item_id": p.item_id, "item_title": p.title, "buyer": p.buyer.username, "price_cents": p.price_cents,
            "dev_tax_cents": p.dev_tax_cents, "net_received_cents": p.price_cents - p.dev_tax_cents, "refunded": p.refunded,
            "refunded_at": p.refunded_at, "refund_reason": p.refund_reason, "created_at": p.created_at}


class MerchRefundView(APIView):
    """GET what refunding costs the seller, before anything is pressed · POST it {reason}. Staff may do it for them."""
    permission_classes = [IsAuthenticated]

    def _mine(self, request, pk):
        p = _rows(pk=pk).first()
        return p if p and (p.seller_id == request.user.id or request.user.is_staff or request.user.is_superuser) else None

    def get(self, request, pk):
        p = self._mine(request, pk)
        return Response(_sale(p)) if p else Response({"detail": "Not yours, or not here."}, status=404)

    def post(self, request, pk):
        p, reason = self._mine(request, pk), str(request.data.get("reason") or "")
        if not p:
            return Response({"detail": "Not yours, or not here."}, status=404)
        if p.state in p.OPEN:
            bad = None if give_back(p, reason) else Response({"detail": "Already refunded."}, status=400)
        else:
            bad = _take_back(p, reason)
        return bad or Response({"purchase": _sale(p), "wallet": WalletSerializer(wallet_for(request.user)).data})


def settle(rows, now=None):
    """Give back what was never sent and pay what is due. Returns (given back, paid)."""
    now, back, paid = now or timezone.now(), 0, 0
    rows = rows.select_related("buyer", "seller")
    for o in rows.filter(state="to_ship", created_at__lte=now - timedelta(days=SHIP_DAYS)):
        if give_back(o, "Not sent in time"):
            back += 1
            notify(o.buyer, "order", f"{o.title[:80]}: it wasn't sent in time, so ${o.price_cents / 100:.2f} is back in your wallet.", item_id=f"order:{o.id}")
            notify(o.seller, "order", f"{o.title[:80]}: it wasn't marked sent within {SHIP_DAYS} days, so the buyer has their money back.", item_id=f"order:{o.id}")
    for o in rows.filter(state="sent", problem="", sent_at__lte=now - timedelta(days=ARRIVE_DAYS)):
        if pay(o):
            paid += 1
            notify(o.seller, "order", f"{o.title[:80]}: ${(o.price_cents - o.dev_tax_cents) / 100:.2f} is in your wallet.", item_id=f"order:{o.id}")
    return back, paid


def run():
    """Hourly (`run_merchz`)."""
    from .merch import UNFINISHED
    back, paid = settle(MerchPurchase.objects.all())
    asked = 0
    for it in MerchItem.objects.filter(active=True, taken_down=False, delivery="").select_related("seller"):
        if not Notification.objects.filter(user=it.seller, kind="order", item_id=f"merch:{it.id}").exists():     # once each
            notify(it.seller, "order", f"{it.title[:80]}: {UNFINISHED}", item_id=f"merch:{it.id}")
            asked += 1
    return {"given back": back, "paid": paid, "asked to finish": asked}


def someone_left(sender, instance, **kw):
    """An account is closing with orders open. What is held goes to the one who is staying."""
    for o in MerchPurchase.objects.filter(seller=instance, state__in=MerchPurchase.OPEN).select_related("buyer"):
        if give_back(o, "The seller closed their account"):
            notify(o.buyer, "order", f"{o.title[:80]}: the seller closed their account, so ${o.price_cents / 100:.2f} is back in your wallet.")
    for o in MerchPurchase.objects.filter(buyer=instance, state__in=MerchPurchase.OPEN).select_related("seller"):
        if o.state == "sent" and pay(o):
            notify(o.seller, "order", f"{o.title[:80]}: the buyer closed their account, so you've been paid.")
        elif o.state == "to_ship" and _claim(o, ("to_ship",), state="refunded", closed_at=timezone.now(), address=""):
            # Their wallet closes with them, so there is nothing to put it back into. Writing a line for them here would outlive them.
            _restock(o)
            notify(o.seller, "order", f"{o.title[:80]}: the buyer closed their account. Don't send it.")


def connect():
    pre_delete.connect(someone_left, sender=settings.AUTH_USER_MODEL, dispatch_uid="merchz-someone-left")
