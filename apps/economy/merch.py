"""MerchZ: a shop for every member. This file is the shelf, a seller's listings and the Buy button.

Until January 2027 a buyer paid and nothing else happened: no file, no address, no list of what they had bought, and the seller
was paid on the spot. Every listing now says how it reaches the buyer, and that decides the money:

- **Download**: the seller's files open for the buyer the moment they pay (`merch_files.py`), and the seller is paid then.
- **Shipped**: the money is held until it arrives (`merch_orders.py`). Known under-18s neither buy nor sell these: a home address
  changes hands.
- **A listing that doesn't say is not on sale.** Old ones stay in their seller's shop, marked, until they finish them.
- **The price paid is the price on the button**, shipping in it. If it moved, nothing is taken.
- **Anything sold once is taken off sale, never deleted**, so what people bought keeps opening.
- The platform's part comes off the price and never off the shipping, which the seller doesn't keep.

Legal goods only. Beats with licenses belong in BeatZ.
"""
import json

from django.db import transaction
from django.db.models import Avg, Count, Exists, F, OuterRef, Q
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .merch_files import files_of, photo_urls
from .merch_orders import ADDRESS_MAX, RULE, hold, order_dict
from .models import MerchFile, MerchItem, MerchPurchase, blocked_user_ids, is_minor, minor_user_ids, notify, pay_between, wallet_for
from .serializers import WalletSerializer

MIN_PRICE = 100        # $1
MAX_PRICE = 5_000_00   # $5,000
MAX_SHIPPING = 500_00
MAX_OPTIONS = 12       # the page's bound, not a plan's
MAX_STOCK = 100_000
PAGE = 24
SORTS = {"new": ("-created_at",), "low": ("price_cents", "-created_at"), "high": ("-price_cents", "-created_at"),
         "popular": ("-sold", "-created_at")}
NO_MINORS = "Shipped things are for members 18 and over, because a home address changes hands. Downloads are open to you."
UNFINISHED = "Say how buyers get this one, and it goes back on sale."


def on_sale():
    goods = MerchFile.objects.filter(item=OuterRef("pk"), photo=False)
    return (MerchItem.objects.filter(active=True, taken_down=False, seller__is_active=True)
            .filter(Q(delivery="ship") | Q(delivery="file") & Exists(goods)))


def _counted(rows):
    return rows.select_related("seller").prefetch_related("files").annotate(
        sold=Count("purchases", filter=~Q(purchases__state="refunded"), distinct=True),
        stars=Avg("purchases__rating", filter=Q(purchases__state="done")), rated=Count("purchases__rating", filter=Q(purchases__state="done")))


def dicts(rows, request):
    """The listings as a screen draws them. The same number of queries for one or for a page of them."""
    rows = list(rows)
    me = request.user if request.user.is_authenticated else None
    got = set(MerchPurchase.objects.filter(buyer=me, item__in=rows).exclude(state="refunded").values_list("item_id", flat=True)) if me else set()
    out = []
    for it in rows:
        goods, mine, photos = files_of(it), bool(me and it.seller_id == me.id), photo_urls(it, request)
        row = {"id": it.id, "title": it.title, "description": it.description, "category": it.category, "price_cents": it.price_cents,
               "shipping_cents": it.shipping_cents, "total_cents": it.price_cents + it.shipping_cents, "delivery": it.delivery,
               "ships_to": it.ships_to, "left": it.stock, "options": it.options or [], "seller": it.seller.username, "mine": mine,
               "image_url": photos[0]["url"] if photos else None, "photos": photos, "sold": it.sold, "bought": it.id in got,
               "rating": round(it.stars, 1) if it.rated else None, "rated": it.rated, "created_at": it.created_at,
               "gets": [{"name": f.name, "size_bytes": f.size_bytes} for f in goods]}
        if mine:
            row.update(active=it.active and not it.taken_down, taken_down=it.taken_down, needs=needs(it, goods),
                       files=[{"id": f.id, "name": f.name, "size_bytes": f.size_bytes} for f in goods])
        out.append(row)
    return out


def one(pk, request):
    return dicts(_counted(MerchItem.objects.filter(pk=pk)), request)[0]


def needs(it, goods=None):
    """What is missing before this can go on sale, in words, or ""."""
    if it.taken_down:
        return "The platform took this one down, so it can't go back on sale."
    if not it.delivery:
        return UNFINISHED
    if it.delivery == "file" and not (files_of(it) if goods is None else goods):
        return "Add the file buyers get."
    return ""


def shelf(params, rows):
    q = " ".join(str(params.get("q") or "").split())[:80]
    for word in q.split():
        rows = rows.filter(Q(title__icontains=word) | Q(description__icontains=word) | Q(seller__username__icontains=word))
    if params.get("category") in MerchItem.CATEGORIES:
        rows = rows.filter(category=params["category"])
    if params.get("by"):
        rows = rows.filter(seller__username__iexact=str(params["by"])[:150])
    if params.get("delivery") in ("file", "ship"):
        rows = rows.filter(delivery=params["delivery"])
    return _counted(rows).order_by(*SORTS.get(params.get("sort"), SORTS["new"]), "-id")


def _offset(params):
    raw = str(params.get("offset") or "0")
    return int(raw) if raw.isdigit() and len(raw) < 7 else 0


def page(rows, request):
    at = _offset(request.query_params)
    got = list(rows[at:at + PAGE + 1])
    return got[:PAGE], at + PAGE if len(got) > PAGE else None


def _cents(v, lo, hi, what):
    """(cents, problem)"""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0, f"Set the {what}."
    return (n, "") if lo <= n <= hi else (0, f"The {what} can be ${lo / 100:g} to ${hi / 100:,.0f}.")


def read_form(d, it=None):
    """({field: value}, problem) from a request. Only what it names, except for a new listing, which needs a title and a price."""
    out = {}
    if it is None or "title" in d:
        out["title"] = " ".join(str(d.get("title") or "").split())[:120]
        if not out["title"]:
            return None, "Give it a title."
    if "description" in d:
        text = str(d.get("description") or "").strip()
        if len(text) > 500:
            return None, f"The description can be 500 characters. This is {len(text)}."
        out["description"] = text
    if it is None or "price_cents" in d:
        out["price_cents"], bad = _cents(d.get("price_cents"), MIN_PRICE, MAX_PRICE, "price")
        if bad:
            return None, bad
    if "category" in d:
        out["category"] = d["category"] if d["category"] in MerchItem.CATEGORIES else "apparel"
    if "delivery" in d:
        if d["delivery"] not in ("file", "ship"):
            return None, "Say how buyers get it: a download, or shipped."
        out["delivery"] = d["delivery"]
    if "shipping_cents" in d:
        out["shipping_cents"], bad = _cents(d["shipping_cents"] or 0, 0, MAX_SHIPPING, "shipping price")
        if bad:
            return None, bad
    if "ships_to" in d:
        out["ships_to"] = " ".join(str(d["ships_to"] or "").split())[:80]
    if "stock" in d:
        raw = str(d["stock"] if d["stock"] is not None else "").strip()
        if raw and not (raw.isdigit() and int(raw) <= MAX_STOCK):
            return None, "How many you have is a whole number. Leave it empty for no limit."
        out["stock"] = int(raw) if raw else None
    if "options" in d:
        raw = d["options"]
        if isinstance(raw, str):
            try:
                raw = json.loads(raw) if raw.startswith("[") else raw.split(",")
            except ValueError:
                raw = []
        names = [" ".join(str(x).split())[:30] for x in raw] if isinstance(raw, list) else []
        out["options"] = list(dict.fromkeys(x for x in names if x))
        if len(out["options"]) > MAX_OPTIONS:
            return None, f"Up to {MAX_OPTIONS} choices, like sizes or colours."
    if (out.get("delivery") or getattr(it, "delivery", "")) == "file":
        out.update(shipping_cents=0, stock=None, options=[], ships_to="")      # a download has none of these
    return out, ""


class MerchView(APIView):
    """GET the shelf ?q= &category= &by= &delivery= &sort= &offset=, or ?mine=1 or ?id= · POST a new listing, which goes on sale
    once it has what a buyer gets."""
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        p = request.query_params
        if p.get("mine"):
            return Response({"items": dicts(_counted(MerchItem.objects.filter(seller=request.user)).order_by("-created_at"), request)})
        rows = on_sale().exclude(seller_id__in=blocked_user_ids(request.user))
        if p.get("id"):
            rows = rows.filter(pk=int(p["id"])) if str(p["id"]).isdigit() and len(p["id"]) < 12 else rows.none()
        got, more = page(shelf({k: v for k, v in p.items() if k != "id"}, rows), request)
        return Response({"items": dicts(got, request), "next_offset": more, "rule": RULE, "can_ship": not is_minor(request.user),
                         "no_minors": NO_MINORS, "address_max": ADDRESS_MAX, "max_options": MAX_OPTIONS})

    def post(self, request):
        fields, bad = read_form(request.data)
        if bad:
            return Response({"detail": bad}, status=400)
        if fields.get("delivery") == "ship" and is_minor(request.user):
            return Response({"detail": NO_MINORS}, status=403)
        it = MerchItem(seller=request.user, image=request.FILES.get("image"), **fields)
        it.active = not needs(it, [])
        it.save()
        return Response({"item": one(it.pk, request)}, status=201)


class MerchDetailView(APIView):
    """PATCH merch/<id>/ {any field, active} · DELETE: gone if nobody bought it, off sale if somebody did."""
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def patch(self, request, pk):
        it = request.user.merch_items.filter(pk=pk).first()
        if not it:
            return Response({"detail": "Not yours, or not here."}, status=404)
        fields, bad = read_form(request.data, it)
        if bad:
            return Response({"detail": bad}, status=400)
        if fields.get("delivery", it.delivery) == "ship" and is_minor(request.user):
            return Response({"detail": NO_MINORS}, status=403)
        for k, v in fields.items():
            setattr(it, k, v)
        want = str(request.data["active"]).lower() in ("1", "true") if "active" in request.data else it.active
        missing = needs(it)
        if want and missing and "active" in request.data:
            return Response({"detail": missing}, status=409)
        it.active = want and not missing
        it.save(update_fields=[*fields, "active"])
        return Response({"item": one(it.pk, request)})

    def delete(self, request, pk):
        it = request.user.merch_items.filter(pk=pk).first()
        if not it:
            return Response({"detail": "Not yours, or not here."}, status=404)
        if it.purchases.exists():
            MerchItem.objects.filter(pk=pk).update(active=False)
            return Response({"off_sale": pk, "detail": "It's off sale. People already bought it, so it stays in your shop for them."})
        from apps.accounts.erasure import purge_files
        stored = [(f.file.storage, f.file.name) for f in it.files.all()] + ([(it.image.storage, it.image.name)] if it.image else [])
        it.delete()
        purge_files(stored)
        return Response({"deleted": pk})


class MerchBuyView(APIView):
    """POST merch/<id>/buy/ {price_cents (what the button said), option?, address?}"""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, d = request.user, request.data
        it = on_sale().select_related("seller").filter(pk=pk).first()
        if not it or it.seller_id in blocked_user_ids(me):
            return Response({"detail": "That isn't on sale. Nothing was charged."}, status=404)
        if it.seller_id == me.id:
            return Response({"detail": "That's your own listing."}, status=400)
        total = it.price_cents + it.shipping_cents
        if "price_cents" in d and str(d["price_cents"]) != str(total):
            return Response({"detail": f"The price changed to ${total / 100:.2f} while you were looking. Nothing was charged."}, status=409)
        option, address = " ".join(str(d.get("option") or "").split()), str(d.get("address") or "").strip()
        if it.options and option not in it.options:
            return Response({"detail": f"Pick one: {', '.join(it.options)}. Nothing was charged."}, status=400)
        if it.delivery == "file" and MerchPurchase.objects.filter(item=it, buyer=me).exclude(state="refunded").exists():
            return Response({"detail": "You already have this one. It's under Orders. Nothing was charged."}, status=409)
        if it.delivery == "ship":
            if is_minor(me) or is_minor(it.seller):
                return Response({"detail": NO_MINORS + " Nothing was charged."}, status=403)
            if len(address) < 10 or len(address) > ADDRESS_MAX:
                return Response({"detail": "Write the name and the full address it should go to. Nothing was charged."}, status=400)
        broke = Response({"detail": "Your balance doesn't cover that. Nothing was charged."}, status=402)
        if wallet_for(me).money_cents < total:
            return broke
        with transaction.atomic():
            if it.stock is not None and not MerchItem.objects.filter(pk=it.pk, stock__gt=0).update(stock=F("stock") - 1):
                return Response({"detail": "That was the last one, and somebody just bought it. Nothing was charged."}, status=409)
            order = MerchPurchase(buyer=me, seller=it.seller, item=it, title=it.title, delivery=it.delivery, price_cents=total,
                                  shipping_cents=it.shipping_cents, option=option if it.options else "")
            if it.delivery == "ship":
                order.address = address
                if not hold(order):
                    transaction.set_rollback(True)
                    return broke
            else:
                moved = pay_between(me, it.seller, total, note=f"MerchZ: {it.title}")
                if moved is None:
                    return broke
                order.dev_tax_cents = moved[0]
                order.save()
        notify(it.seller, "order", f"@{me.username} bought {it.title[:80]}. " + ("Send it from your orders." if it.delivery == "ship" else
               f"${(total - order.dev_tax_cents) / 100:.2f} is in your wallet."), actor=me, item_id=f"order:{order.id}")
        return Response({"wallet": WalletSerializer(wallet_for(me)).data, "item_id": it.id, "dev_tax_cents": order.dev_tax_cents,
                         "order": order_dict(order, me, request)})


class MerchPublicView(APIView):
    """GET merch/public/ [?id= | ?by= and the shelf's filters]: the same shelf with no account. A seller known to be under 18 is
    reached by a link and never by browsing, as everywhere."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        p, rows = request.query_params, on_sale()
        pk = str(p.get("id") or "")
        if pk:
            rows = rows.filter(pk=int(pk)) if pk.isdigit() and len(pk) < 12 else rows.none()
        got, more = page(shelf({k: v for k, v in p.items() if k != "id"}, rows), request)
        if not pk and not p.get("by"):
            young = minor_user_ids({i.seller_id for i in got})
            got = [i for i in got if i.seller_id not in young]
        return Response({"items": dicts(got, request), "next_offset": more, "rule": RULE})
