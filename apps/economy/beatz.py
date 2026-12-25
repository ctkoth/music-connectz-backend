"""BeatZ: producers license beats to artists, in real money (💵).

What is for sale is a LICENSE, and one beat can carry several (`beatz_terms.OPTIONS`): free, MP3, WAV, stems, unlimited and
exclusive, each at the producer's own price and limits. What anybody can HEAR is a tagged preview; what is paid for is handed
over only to the producer and the artists who hold a license (`beatz_files.py`).

  * The price, the limits, the platform fee and what the producer gets are all stated before the press, and a press that names a
    price the listing has since moved off is refused rather than charged.
  * The agreement is written at the sale and copied onto the purchase with the beat's title and the producer's name, so editing
    or removing a listing, or the producer leaving, never changes or removes what somebody bought.
  * Exclusive is one artist. The beat is marked sold on the beat itself, so the buyer closing their account can't resell it.
  * A listing made before options existed has none, and is read as the one license it was (`options_of`).

Offers are in `beatz_offers.py`. Listing is free; the platform fee is the producer's plan's, as on every sale here.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .beatz_files import audio_of, given, hear_url, purge, take_url
from .beatz_terms import (
    FILE_LABEL, LIMITS, OPTIONS, ORDER, RULES_NOTE, UNSTATED, agreement, clean_terms, lines,
)
from .models import (
    BeatFile, BeatOffer, BeatOption, BeatPurchase, BeatSave, BeatUsage, BeatZ, ModerationAction, Notification, Post, Upload, Wallet,
    blocked_user_ids, minor_user_ids, split_cents,
)

User = get_user_model()

# What a beat may be priced at, in cents of real money (💵). The price is a dollar figure on the screen, so it is charged in
# dollars: it used to take SpinaZ for a number displayed as cents, which made a "$5" beat cost 500 🍥.
BEAT_PRICE_MIN_CENTS = 100
BEAT_PRICE_MAX_CENTS = 50000
EXCLUSIVE_MAX_CENTS = 1_000_000          # an exclusive is a buyout, and $500 is a low one
PAGE = 40
TAGS_MAX = 6
NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E"}


# ---- reading what came in ------------------------------------------------------------------------------------------------

def _clean_price(value, top=BEAT_PRICE_MAX_CENTS):
    try:
        cents = int(value)
    except (TypeError, ValueError):
        raise ValueError("Price must be a whole number of cents.")
    if not BEAT_PRICE_MIN_CENTS <= cents <= top:
        raise ValueError(f"Price must be between ${BEAT_PRICE_MIN_CENTS/100:.2f} and ${top/100:,.2f}.")
    return cents


def clean_key(value):
    """"A minor", "Am", "Bbm" -> "Am", "A#m". Anything else is no key at all."""
    s = str(value or "").strip().replace("♯", "#").replace("♭", "b")
    if not s:
        return ""
    note = s[0].upper() + (s[1] if len(s) > 1 and s[1] in "#b" else "")
    rest = s[len(note):].strip().lower()
    note = FLATS.get(note, note)
    if note not in NOTES or rest not in ("", "m", "min", "minor", "maj", "major"):
        return ""
    return note + ("m" if rest in ("m", "min", "minor") else "")


def relative_key(key):
    """The key that shares every note: Am and C. A melody that works over one works over the other."""
    n = NOTES.index(key.rstrip("m"))
    return NOTES[(n + 3) % 12] if key.endswith("m") else NOTES[(n - 3) % 12] + "m"


def clean_tags(value):
    raw = value if isinstance(value, list) else str(value or "").split(",")
    out = []
    for t in raw:
        t = " ".join(str(t).replace("#", " ").replace(",", " ").split()).lower()[:20]
        if t and t not in out:
            out.append(t)
    return f",{','.join(out[:TAGS_MAX])}," if out else ""


def _bpm(value):
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        n = 0
    if not 20 <= n <= 400:
        raise ValueError("Required, 20-400 BPM")
    return n


def _audio_for(user, upload_id):
    """One of the member's own uploads, or None. Raises ValueError otherwise."""
    if upload_id in (None, ""):
        return None
    up = Upload.objects.filter(pk=upload_id, user=user).first()
    if not up:
        raise ValueError("That audio isn't one of your uploads.")
    return up


# ---- a beat for the screen -----------------------------------------------------------------------------------------------

def options_of(beat, rows=None):
    """What is for sale on a beat, in the order of the ladder. A listing from before options is the one license it was."""
    rows = list(beat.options.all()) if rows is None else rows
    if rows:
        return [{"kind": r.kind, "price_cents": r.price_cents, "terms": r.terms, "offers": r.offers}
                for r in sorted(rows, key=lambda r: ORDER.index(r.kind))]
    kind = "exclusive" if beat.license_type == BeatZ.LICENSE_EXCLUSIVE else "mp3"
    return [{"kind": kind, "price_cents": beat.price_cents, "terms": dict(UNSTATED), "offers": False, "old": True}]


def split(beat, price_cents):
    """(platform fee, producer payout). The fee is the PRODUCER'S plan, the same as a post sale."""
    from .models import DEV_TAX, membership_for
    return split_cents(price_cents, DEV_TAX[membership_for(beat.producer).tier])


def refusal(beat, opt, *, files, user, held=(), taken=None):
    """Why this person can't license this option right now, or "". One rule for the button and for the charge."""
    taken = beat.exclusive_sold if taken is None else taken
    kinds = {f.kind for f in files}
    if user is not None and beat.producer_id == getattr(user, "id", None):
        return "It's your beat."
    if opt["kind"] in held:
        return "You already hold this license."
    if taken:
        return "The exclusive license has been sold."
    if not beat.listed:
        return "The producer has taken it off sale."
    if "preview" not in kinds and not audio_of(beat):
        return "No audio attached yet, and nobody can buy what they can't hear."
    if not (opt.get("old") and audio_of(beat)) and OPTIONS[opt["kind"]]["needs"] not in kinds:
        return f"The {FILE_LABEL[OPTIONS[opt['kind']]['needs']]} isn't attached yet."
    return ""


def _option_dict(beat, opt, why):
    o = OPTIONS[opt["kind"]]
    return {"kind": opt["kind"], "label": o["label"], "says": o["says"], "price_cents": opt["price_cents"], "terms": opt["terms"],
            "lines": lines(opt["terms"], opt["kind"]) if not opt.get("old") else ["Sold as one file, with no written limits"],
            "offers": bool(opt["offers"]) and o["paid"], "can_buy": not why, "why_not": why}


def beat_dict(beat, request=None, *, options=None, files=None, mine_held=None, sold=None, saved=None):
    """A beat for the screen. The keyword arguments are what a list has already batched; left out, they are looked up."""
    from .media import stable_media_url
    user = getattr(request, "user", None)
    signed_in = bool(user is not None and user.is_authenticated)
    files = list(beat.files.all()) if files is None else files
    opts = options_of(beat, options)
    if mine_held is None:
        mine_held = dict(BeatPurchase.objects.filter(beat=beat, buyer=user).order_by("id").values_list("option", "id")) if signed_in else {}
    held = {k or ("exclusive" if beat.license_type == BeatZ.LICENSE_EXCLUSIVE else "mp3"): v for k, v in mine_held.items()}
    sold = beat.purchases.count() if sold is None else sold
    taken = beat.exclusive_sold or (beat.license_type == BeatZ.LICENSE_EXCLUSIVE and not options_rows(options, beat) and sold > 0)
    preview = next((f for f in files if f.kind == "preview"), None)
    audio = hear_url(preview, request) if preview else stable_media_url(audio_of(beat), request) if audio_of(beat) else ""
    mine = signed_in and beat.producer_id == user.id
    rows = [_option_dict(beat, o, refusal(beat, o, files=files, user=user if signed_in else None, held=held, taken=taken)) for o in opts]
    can = next((r for r in rows if r["can_buy"]), None)
    exclusive = beat.license_type == BeatZ.LICENSE_EXCLUSIVE
    out = {
        "id": beat.id, "producer_id": beat.producer_id, "producer": beat.producer.username, "title": beat.title,
        "description": beat.description, "genre": beat.genre, "tempo_bpm": beat.tempo_bpm, "key": beat.musical_key,
        "tags": [t for t in beat.tags.split(",") if t], "price_cents": beat.price_cents, "license_type": beat.license_type,
        "quantity_available": beat.quantity_available,
        "left": max(0, (beat.quantity_available or 0) - (sold if exclusive else 0)) if not taken else 0,
        "sold": sold, "taken": taken, "listed": beat.listed, "audio_url": audio or None, "protected": bool(preview),
        "options": rows, "mine": mine, "owned_by_me": bool(held), "holds": sorted(held), "purchase_id": next(iter(held.values()), None),
        "can_buy": bool(can), "why_not": "" if can else rows[0]["why_not"] if rows else "", "created_at": beat.created_at,
    }
    if saved is not None:
        out["saved"] = saved
    if mine:
        out["files"] = [{"kind": f.kind, "label": FILE_LABEL[f.kind], "size_bytes": f.size_bytes, "url": take_url(f, request)} for f in files]
        out["missing"] = [{"option": o["kind"], "needs": OPTIONS[o["kind"]]["needs"]} for o in opts
                          if not o.get("old") and OPTIONS[o["kind"]]["needs"] not in {f.kind for f in files}]
    return out


def options_rows(options, beat):
    return beat.options.all() if options is None else options


def batch(beats, request):
    """Many beats for one screen, in the same number of queries however many there are."""
    ids = [b.id for b in beats]
    user = getattr(request, "user", None)
    sold = dict(BeatPurchase.objects.filter(beat_id__in=ids).values_list("beat_id").annotate(n=Count("id")))
    held, saved = {}, set()
    if user is not None and user.is_authenticated:
        for b, o, pk in BeatPurchase.objects.filter(beat_id__in=ids, buyer=user).order_by("id").values_list("beat_id", "option", "id"):
            held.setdefault(b, {})[o] = pk
        saved = set(BeatSave.objects.filter(user=user, beat_id__in=ids).values_list("beat_id", flat=True))
    return [beat_dict(b, request, options=list(b.options.all()), files=list(b.files.all()), mine_held=held.get(b.id, {}),
                      sold=sold.get(b.id, 0), saved=b.id in saved) for b in beats]


def shelf():
    return BeatZ.objects.select_related("producer", "audio_upload").prefetch_related("options", "files")


def store_options(beat, raw):
    """Replace what is for sale. Raises ValueError with the sentence to show; nothing is written then."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("Pick at least one license to sell.")
    rows, seen = [], set()
    for r in raw:
        kind = r.get("kind") if isinstance(r, dict) else None
        if kind not in OPTIONS or kind in seen:
            raise ValueError("That isn't a license BeatZ has, or it is there twice.")
        seen.add(kind)
        o = OPTIONS[kind]
        try:
            price = _clean_price(r.get("price_cents"), EXCLUSIVE_MAX_CENTS if kind == "exclusive" else BEAT_PRICE_MAX_CENTS) if o["paid"] else 0
            terms = clean_terms(r.get("terms"), kind)
        except ValueError as e:
            raise ValueError(f"{o['label']}: {e}")
        rows.append(BeatOption(beat=beat, kind=kind, price_cents=price, terms=terms, offers=bool(r.get("offers")) and o["paid"]))
    prices = {r.kind: r.price_cents for r in rows}
    if "exclusive" in prices and any(p >= prices["exclusive"] for k, p in prices.items() if k != "exclusive"):
        raise ValueError("Exclusive has to cost more than the licenses everybody can buy.")
    paid = [r for r in rows if r.price_cents]
    with transaction.atomic():
        beat.options.all().delete()
        BeatOption.objects.bulk_create(rows)
        beat.price_cents = min((r.price_cents for r in paid), default=0)
        beat.license_type = BeatZ.LICENSE_EXCLUSIVE if [r.kind for r in rows] == ["exclusive"] else BeatZ.LICENSE_NONEXCLUSIVE
        beat.quantity_available = 1 if beat.license_type == BeatZ.LICENSE_EXCLUSIVE else 1000
        beat.save()


def meta():
    """Everything the sell form needs to say, so no screen types a license, a limit or a price bound."""
    return {
        "licenses": [{"kind": k, "label": o["label"], "says": o["says"], "needs": o["needs"], "paid": o["paid"], "terms": o["terms"],
                      "gives": [FILE_LABEL[g] for g in o["gives"]], "fixed": k in ("free", "unlimited", "exclusive"),
                      "max_cents": EXCLUSIVE_MAX_CENTS if k == "exclusive" else BEAT_PRICE_MAX_CENTS} for k, o in OPTIONS.items()],
        "limits": [{"key": k, "label": a, "what": b} for k, a, b in LIMITS], "rules_note": RULES_NOTE,
        "min_cents": BEAT_PRICE_MIN_CENTS, "max_cents": BEAT_PRICE_MAX_CENTS, "tags_max": TAGS_MAX, "keys": [n + m for m in ("", "m") for n in NOTES],
    }


def _num(params, name):
    v = str(params.get(name) or "").strip()
    return int(v) if v.isdigit() else None


def search(params, beats):
    """The browse filters. Something typed that isn't a number is not a filter."""
    g, q, tag = (str(params.get(k) or "").strip()[:60] for k in ("genre", "q", "tag"))
    if g:
        beats = beats.filter(genre__iexact=g)
    for w in q.split()[:6]:
        beats = beats.filter(Q(title__icontains=w) | Q(genre__icontains=w) | Q(tags__icontains=w) | Q(producer__username__icontains=w)
                             | Q(description__icontains=w))
    if tag:
        beats = beats.filter(tags__contains=f",{tag.lower().lstrip('#')},")
    if _num(params, "producer_id"):
        beats = beats.filter(producer_id=_num(params, "producer_id"))
    if params.get("by"):
        beats = beats.filter(producer__username__iexact=str(params["by"])[:150])
    lo, hi, top = (_num(params, k) for k in ("bpm_min", "bpm_max", "max_cents"))
    if lo:
        beats = beats.filter(tempo_bpm__gte=lo)
    if hi:
        beats = beats.filter(tempo_bpm__lte=hi)
    if top is not None:
        beats = beats.filter(Q(price_cents__lte=top, price_cents__gt=0) | Q(options__kind="free")).distinct()
    key = clean_key(params.get("key"))
    if key:
        beats = beats.filter(musical_key__in=[key, relative_key(key)])
    lic = params.get("license")
    if lic in OPTIONS:
        old = {"exclusive": Q(options__isnull=True, license_type=BeatZ.LICENSE_EXCLUSIVE),
               "mp3": Q(options__isnull=True, license_type=BeatZ.LICENSE_NONEXCLUSIVE)}.get(lic, Q(pk__in=[]))
        beats = beats.filter(Q(options__kind=lic) | old).distinct()
    sort = params.get("sort")
    if sort == "popular":
        return beats.annotate(n_sold=Count("purchases", distinct=True)).order_by("-n_sold", "-created_at", "-id")
    if sort == "cheap":
        return beats.order_by("price_cents", "-created_at", "-id")
    return beats.order_by("-created_at", "-id")


def on_sale(user=None):
    """Listed, not sold outright, and from nobody this member has blocked or been blocked by."""
    beats = shelf().filter(listed=True, exclusive_sold=False)
    if user is not None and user.is_authenticated:
        beats = beats.exclude(producer_id__in=blocked_user_ids(user))
    return beats


class BeatListView(APIView):
    """GET browses what is on sale (`search`, `saved=1`, `offset`). POST lists a beat, or starts one as a draft."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        beats = on_sale(request.user)
        if request.query_params.get("saved") == "1":
            beats = shelf().filter(saves__user=request.user).exclude(producer_id__in=blocked_user_ids(request.user))
        at = _num(request.query_params, "offset") or 0
        rows = list(search(request.query_params, beats)[at:at + PAGE + 1])
        genres = (on_sale(request.user).exclude(genre="").values_list("genre").annotate(n=Count("id")).order_by("-n", "genre"))
        seen = {}
        for g, n in genres:
            k = g.strip().lower()
            seen[k] = (seen[k][0], seen[k][1] + n) if k in seen else (g.strip(), n)
        return Response({"beats": batch(rows[:PAGE], request), "more": len(rows) > PAGE, "next_offset": at + PAGE if len(rows) > PAGE else None,
                         "genres": [{"name": a, "n": n} for a, n in sorted(seen.values(), key=lambda x: (-x[1], x[0]))[:24]], **meta()})

    def post(self, request):
        d = request.data
        title = str(d.get("title") or "").strip()[:200]
        genre = " ".join(str(d.get("genre") or "").split())[:50]
        if not title:
            return Response({"title": "Required"}, status=status.HTTP_400_BAD_REQUEST)
        if not genre:
            return Response({"genre": "Required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            tempo = _bpm(d.get("tempo_bpm"))
        except ValueError as e:
            return Response({"tempo_bpm": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        license_type = d.get("license_type", BeatZ.LICENSE_NONEXCLUSIVE)
        options = d.get("options")
        if options is None and d.get("price_cents") is None:
            return Response({"price_cents": "Required"}, status=status.HTTP_400_BAD_REQUEST)
        if license_type not in [BeatZ.LICENSE_EXCLUSIVE, BeatZ.LICENSE_NONEXCLUSIVE]:
            return Response({"license_type": "Must be 'exclusive' or 'nonexclusive'"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                beat = BeatZ.objects.create(
                    producer=request.user, title=title, description=str(d.get("description") or "")[:2000], genre=genre, tempo_bpm=tempo,
                    price_cents=_clean_price(d.get("price_cents")) if options is None else 0, license_type=license_type,
                    # Exclusive is one buyer, always: a stock count above one would make the word mean nothing.
                    quantity_available=1 if license_type == BeatZ.LICENSE_EXCLUSIVE else 1000,
                    audio_upload=_audio_for(request.user, d.get("audio_upload_id")), musical_key=clean_key(d.get("key")),
                    tags=clean_tags(d.get("tags")), listed=options is None)
                if options is not None:
                    store_options(beat, options)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(beat_dict(beat, request), status=status.HTTP_201_CREATED)


class BeatDetailView(APIView):
    """GET one beat. PATCH edits it, its licenses and whether it is on sale. DELETE removes it, or takes it off sale if anybody
    holds a license, because their files and their proof live with it."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, beat_id):
        beat = shelf().filter(id=beat_id).first()
        if not beat:
            return None, Response({"detail": "Beat not found"}, status=status.HTTP_404_NOT_FOUND)
        if beat.producer_id != request.user.id:
            return None, Response({"detail": "Only the producer can update this beat"}, status=status.HTTP_403_FORBIDDEN)
        return beat, None

    def get(self, request, beat_id):
        beat = shelf().filter(id=beat_id).exclude(producer_id__in=blocked_user_ids(request.user)).first()
        if not beat:
            return Response({"detail": "Beat not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response({**batch([beat], request)[0], "rules_note": RULES_NOTE})

    def patch(self, request, beat_id):
        beat, no = self._own(request, beat_id)
        if no:
            return no
        d = request.data
        try:
            with transaction.atomic():
                if "title" in d:
                    beat.title = str(d["title"]).strip()[:200] or beat.title
                if "description" in d:
                    beat.description = str(d["description"])[:2000]
                if "genre" in d:
                    beat.genre = " ".join(str(d["genre"]).split())[:50] or beat.genre
                if "tempo_bpm" in d:
                    beat.tempo_bpm = _bpm(d["tempo_bpm"])
                if "key" in d:
                    beat.musical_key = clean_key(d["key"])
                if "tags" in d:
                    beat.tags = clean_tags(d["tags"])
                if "price_cents" in d and "options" not in d:
                    paid = [o for o in beat.options.all() if o.price_cents]
                    beat.price_cents = _clean_price(d["price_cents"])
                    if len(paid) == 1:
                        BeatOption.objects.filter(pk=paid[0].pk).update(price_cents=beat.price_cents)
                    elif paid:
                        raise ValueError("This beat has several licenses. Set each one's price.")
                if "audio_upload_id" in d:
                    beat.audio_upload = _audio_for(request.user, d["audio_upload_id"])
                if "options" in d:
                    store_options(beat, d["options"])
                if "listed" in d:
                    if not isinstance(d["listed"], bool):
                        raise ValueError("On sale is yes or no.")
                    if d["listed"]:
                        self._ready(beat)
                    beat.listed = d["listed"]
                beat.save()
        except (TypeError, ValueError) as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(beat_dict(shelf().get(pk=beat.pk), request))

    @staticmethod
    def _ready(beat):
        """Everything a buyer would need, before it goes on sale. Raises ValueError naming what is missing."""
        if beat.exclusive_sold:
            raise ValueError("The exclusive license has been sold, so it can't go back on sale.")
        if ModerationAction.objects.filter(ref=f"beat:{beat.pk}", action="delete").exists():
            raise ValueError("The platform owner took this listing down. Write to them from ProfileZ if you think that was a mistake.")
        rows = list(BeatOption.objects.filter(beat=beat))
        if not rows:
            return
        have = set(BeatFile.objects.filter(beat=beat).values_list("kind", flat=True))
        if "preview" not in have:
            raise ValueError("It needs its tagged preview first.")
        for r in rows:
            need = OPTIONS[r.kind]["needs"]
            if need not in have:
                raise ValueError(f"The {OPTIONS[r.kind]['label']} needs the {FILE_LABEL[need]} first.")

    def delete(self, request, beat_id):
        beat, no = self._own(request, beat_id)
        if no:
            return no
        n = beat.purchases.count()
        if n:
            BeatZ.objects.filter(pk=beat.pk).update(listed=False)
            return Response({"deleted": False, "detail": f"Taken off sale. {n} artist{'' if n == 1 else 's'} hold{'s' if n == 1 else ''} a "
                                                         "license, so the files stay for them."})
        files = [(f.file.storage, f.file.name) for f in beat.files.all()]
        beat.delete()
        purge(files)
        return Response({"deleted": True, "detail": "Deleted, with its files."})


class BeatSaveView(APIView):
    """POST {on} keeps a beat for later, or lets it go."""
    permission_classes = [IsAuthenticated]

    def post(self, request, beat_id):
        on = request.data.get("on")
        if not isinstance(on, bool) or not BeatZ.objects.filter(pk=beat_id).exists():
            return Response({"detail": "Beat not found"}, status=status.HTTP_404_NOT_FOUND)
        if on:
            BeatSave.objects.get_or_create(user=request.user, beat_id=beat_id)
        else:
            BeatSave.objects.filter(user=request.user, beat_id=beat_id).delete()
        return Response({"id": beat_id, "saved": on})


# ---- buying --------------------------------------------------------------------------------------------------------------

def _pick(beat, wanted):
    opts = options_of(beat)
    if wanted:
        return next((o for o in opts if o["kind"] == wanted), None)
    return next((o for o in opts if o["price_cents"]), opts[0])


def _agreed(beat, user, kind):
    """The offer both sides said yes to on this license, if it is still good."""
    return BeatOffer.objects.filter(beat=beat, buyer=user, option=kind, state=BeatOffer.ACCEPTED, ends_at__gt=timezone.now()).first()


def _ends(on, years):
    if not years:
        return None
    try:
        return on.replace(year=on.year + years)
    except ValueError:                      # bought on 29 February
        return on.replace(year=on.year + years, day=28)


class BeatPurchaseView(APIView):
    """GET ?option= is the quote: the price, your balance, the fee, the producer's cut and the agreement as it would be written.
    POST {option, price_cents} buys it, atomically. `price_cents` is the price the buyer was shown."""
    permission_classes = [IsAuthenticated]

    def get(self, request, beat_id):
        from .models import wallet_for
        beat = shelf().filter(id=beat_id).exclude(producer_id__in=blocked_user_ids(request.user)).first()
        opt = _pick(beat, request.query_params.get("option")) if beat else None
        if not opt:
            return Response({"detail": "Beat not found"}, status=status.HTTP_404_NOT_FOUND)
        row = batch([beat], request)[0]
        deal = _agreed(beat, request.user, opt["kind"])
        price = deal.amount_cents if deal else opt["price_cents"]
        fee, payout = split(beat, price)
        mine = next(o for o in row["options"] if o["kind"] == opt["kind"])
        now = timezone.now()
        return Response({
            **row, "option": {**mine, "price_cents": price, "listed_cents": opt["price_cents"], "agreed": bool(deal)}, "price_cents": price,
            "can_buy": mine["can_buy"], "why_not": mine["why_not"], "balance_cents": wallet_for(request.user).money_cents or 0,
            "fee_cents": fee, "producer_cents": payout, "files": [FILE_LABEL[k] for k, _ in given(opt["kind"], list(beat.files.all()), beat)],
            "agreement": agreement(number="given when you buy it", title=beat.title, producer=beat.producer.username, buyer=request.user.username,
                                   option=opt["kind"], terms=opt["terms"], price_cents=price, on=now,
                                   files=[k for k, _ in given(opt["kind"], list(beat.files.all()), beat)], ends=_ends(now, opt["terms"].get("years"))),
            "rules_note": RULES_NOTE,
        })

    def post(self, request, beat_id):
        from .models import Transaction, log_resource, wallet_for
        from .views import credit_owner

        def no(text, code=status.HTTP_400_BAD_REQUEST, **more):
            return Response({"detail": text, **more}, status=code)

        wallet_for(request.user)
        with transaction.atomic():
            # Locked, so two buyers racing for an exclusive can't both win, nor one buyer twice. Locked ALONE: Postgres refuses to
            # lock a row joined to something optional, and the audio here is optional.
            beat = BeatZ.objects.select_for_update().filter(id=beat_id).first()
            if not beat or beat.producer_id in blocked_user_ids(request.user):
                return no("Beat not found", status.HTTP_404_NOT_FOUND)
            if beat.producer_id == request.user.id:
                return no("Cannot purchase your own beat")
            opt = _pick(beat, request.data.get("option"))
            if not opt:
                return no("The producer has stopped selling that license. Nothing was charged.", status.HTTP_409_CONFLICT)
            kind, files = opt["kind"], list(beat.files.all())
            held = {k or kind for k in BeatPurchase.objects.filter(beat=beat, buyer=request.user).values_list("option", flat=True)}
            taken = beat.exclusive_sold or bool(opt.get("old") and kind == "exclusive" and beat.purchases.exists())
            why = refusal(beat, opt, files=files, user=request.user, held=held, taken=taken)
            if why:
                return no(f"{why} Nothing was charged.")
            deal = _agreed(beat, request.user, kind)
            price = deal.amount_cents if deal else opt["price_cents"]
            shown = request.data.get("price_cents")
            if shown not in (None, "") and str(shown) != str(price):
                return no(f"The price is ${price/100:,.2f} now. Nothing was charged. Look again before you buy.", status.HTTP_409_CONFLICT,
                          price_cents=price)
            fee, payout = split(beat, price) if price else (0, 0)
            if price:
                moved = Wallet.objects.filter(user=request.user, money_cents__gte=price).update(
                    money_cents=F("money_cents") - price, updated_at=timezone.now())
                if not moved:
                    have = wallet_for(request.user).money_cents or 0
                    return no(f"Insufficient balance. You need ${price/100:,.2f} and have ${have/100:,.2f}. Nothing was charged.",
                              status.HTTP_402_PAYMENT_REQUIRED, price_cents=price, balance_cents=have)
            now = timezone.now()
            ends = _ends(now, opt["terms"].get("years"))
            p = BeatPurchase.objects.create(
                buyer=request.user, beat=beat, option=kind, beat_title=beat.title, producer_name=beat.producer.username, terms=opt["terms"],
                license_type=BeatZ.LICENSE_EXCLUSIVE if kind == "exclusive" else BeatZ.LICENSE_NONEXCLUSIVE,
                price_cents=price, developer_cut_cents=fee, producer_payout_cents=payout, expires_at=ends)
            p.agreement = agreement(number=f"BZ-{p.pk:06d}", title=beat.title, producer=beat.producer.username, buyer=request.user.username,
                                    option=kind, terms=opt["terms"], price_cents=price, on=now, files=[k for k, _ in given(kind, files, beat)], ends=ends)
            p.save(update_fields=["agreement"])
            if kind == "exclusive":
                BeatZ.objects.filter(pk=beat.pk).update(exclusive_sold=True)
                BeatOffer.objects.filter(beat=beat, state__in=(BeatOffer.OPEN, BeatOffer.COUNTERED, BeatOffer.ACCEPTED)).exclude(
                    pk=deal.pk if deal else 0).update(state=BeatOffer.DECLINED)
            if deal:
                BeatOffer.objects.filter(pk=deal.pk).update(state=BeatOffer.PAID)
            if price:
                wallet_for(beat.producer)
                Wallet.objects.filter(user=beat.producer).update(money_cents=F("money_cents") + payout, updated_at=now)
                label = OPTIONS[kind]["label"]
                log_resource(beat.producer, Transaction.RES_MONEY, payout, note=f"BeatZ sale — {beat.title} ({label})", app_key="beatz")
                log_resource(request.user, Transaction.RES_MONEY, -price, note=f"BeatZ license — {beat.title} ({label})", app_key="beatz")
                credit_owner(request.user, fee, f"BeatZ platform fee (beat #{beat.id})")
        tell(beat.producer, f"@{request.user.username} licensed “{beat.title}” ({OPTIONS[kind]['label']})."
             + (f" +${payout/100:,.2f} is in your wallet." if price else " It was the free one."), "beatz:sales")
        return Response({
            "id": p.id, "beat_id": beat.id, "option": kind, "license_type": p.license_type, "price_cents": price,
            "producer_payout_cents": payout, "purchased_at": p.purchased_at, "balance_after": wallet_for(request.user).money_cents,
            "license": license_dict(p, request),
        }, status=status.HTTP_201_CREATED)


def tell(user, text, item):
    """A notice must never undo a sale."""
    try:
        Notification.objects.create(user=user, kind="pay", text=text[:280], item_id=item)
    except Exception:  # noqa: BLE001
        pass


# ---- what you hold, and what you sold ------------------------------------------------------------------------------------

def license_dict(p, request):
    """One license, for the artist who holds it: the files, the limits, the agreement and where they said they used it."""
    from .media import stable_media_url
    b = p.beat
    files = []
    if b:
        for k, f in given(p.option or ("exclusive" if p.license_type == BeatZ.LICENSE_EXCLUSIVE else "mp3"), list(b.files.all()), b):
            files.append({"kind": k, "label": FILE_LABEL[k], "url": stable_media_url(f, request) if k == "audio" else take_url(f, request),
                          "size_bytes": f.size_bytes})
    o = OPTIONS.get(p.option)
    return {
        "id": p.id, "number": f"BZ-{p.id:06d}", "beat_id": p.beat_id, "title": p.beat_title or (b.title if b else "A beat"),
        "producer": p.producer_name or (b.producer.username if b else ""), "option": p.option,
        "label": o["label"] if o else p.get_license_type_display(),
        "lines": lines(p.terms, p.option) if o else ["Sold before limits were written down"], "agreement": p.agreement,
        "price_cents": p.price_cents, "purchased_at": p.purchased_at, "expires_at": p.expires_at,
        "ended": bool(p.expires_at and p.expires_at < timezone.now()), "files": files,
        "bpm": b.tempo_bpm if b else None, "key": b.musical_key if b else "", "genre": b.genre if b else "",
        "gone": "" if files else "The producer has left or the file was lost, so there is nothing to download. Your agreement still stands.",
        "uses": [{"id": u.id, "kind": u.usage_kind, "label": u.get_usage_kind_display(), "details": u.details, "at": u.reported_at}
                 for u in p.usages.all()],
    }


class BeatLicensesView(APIView):
    """GET beatz/purchases/: every license you hold, newest first."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = (BeatPurchase.objects.filter(buyer=request.user).select_related("beat__producer", "beat__audio_upload")
                .prefetch_related("beat__files", "usages")[:300])
        return Response({"licenses": [license_dict(p, request) for p in rows],
                         "uses": [{"key": k, "label": v} for k, v in BeatUsage.USAGE_CHOICES],
                         "keep_note": "Download your files and keep them. They stay here while the producer is on Music ConnectZ; your agreement "
                                      "stays whatever happens."})


class BeatUsageReportView(APIView):
    """POST beatz/purchases/<id>/report-usage/ says where a licensed beat was used. The producer sees it with the sale."""
    permission_classes = [IsAuthenticated]

    def post(self, request, purchase_id):
        purchase = BeatPurchase.objects.filter(id=purchase_id, buyer=request.user).first()
        if not purchase:
            return Response({"detail": "Purchase not found"}, status=status.HTTP_404_NOT_FOUND)
        kind = request.data.get("usage_kind")
        if kind not in dict(BeatUsage.USAGE_CHOICES):
            return Response({"usage_kind": "Must be one of: personal, youtube, streaming, commercial"}, status=status.HTTP_400_BAD_REQUEST)
        post = upload = None
        if request.data.get("post_id"):
            post = Post.objects.filter(id=request.data["post_id"], author=request.user).first()
            if not post:
                return Response({"detail": "Post not found"}, status=status.HTTP_404_NOT_FOUND)
        if request.data.get("upload_id"):
            upload = Upload.objects.filter(id=request.data["upload_id"], user=request.user).first()
            if not upload:
                return Response({"detail": "Upload not found"}, status=status.HTTP_404_NOT_FOUND)
        if purchase.usages.count() >= 50:
            return Response({"detail": "That's fifty uses on one license already. Take one off first."}, status=status.HTTP_400_BAD_REQUEST)
        usage = BeatUsage.objects.create(purchase=purchase, post=post, upload=upload, usage_kind=kind,
                                         details=" ".join(str(request.data.get("details") or "").split())[:300])
        return Response({"id": usage.id, "usage_kind": usage.usage_kind, "label": usage.get_usage_kind_display(), "details": usage.details,
                         "reported_at": usage.reported_at}, status=status.HTTP_201_CREATED)


class BeatEarningsView(APIView):
    """GET beatz/earnings/: what your beats earned after the fee, by beat, with every sale and where it was used."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = list(BeatPurchase.objects.filter(beat__producer=request.user).select_related("beat", "buyer").prefetch_related("usages"))
        paid, by = [p for p in rows if p.price_cents], {}
        for p in paid:
            b = by.setdefault(p.beat_id, {"beat_id": p.beat_id, "beat_title": p.beat.title, "sales": 0, "earnings_cents": 0})
            b["sales"] += 1
            b["earnings_cents"] += p.producer_payout_cents
        return Response({
            "total_earnings_cents": sum(p.producer_payout_cents for p in paid), "total_sales": len(paid), "free_licenses": len(rows) - len(paid),
            "by_beat": sorted(by.values(), key=lambda b: -b["earnings_cents"]),
            "sales": [{"id": p.id, "number": f"BZ-{p.id:06d}", "beat_id": p.beat_id, "title": p.beat_title or p.beat.title, "buyer": p.buyer.username,
                       "label": OPTIONS[p.option]["label"] if p.option in OPTIONS else p.get_license_type_display(), "price_cents": p.price_cents,
                       "payout_cents": p.producer_payout_cents, "at": p.purchased_at, "agreement": p.agreement,
                       "uses": [{"label": u.get_usage_kind_display(), "details": u.details, "at": u.reported_at} for u in p.usages.all()]}
                      for p in rows[:200]],
        })


class ProducerBeatsView(APIView):
    """GET beatz/my-beats/: every beat of yours, drafts and sold ones included."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = batch(list(shelf().filter(producer=request.user).order_by("-created_at")), request)
        for r in rows:
            r["sales"] = r["sold"]
        return Response({"beats": rows, **meta()})


class BeatPublicView(APIView):
    """GET beatz/public/ [?id= | ?by= and the browse filters]: the same shelf for somebody with no account. Previews only. A
    producer known to be under 18 is reached by a link and never by browsing, the rule public posts follow."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        pk = _num(request.query_params, "id")
        if pk:
            rows = list(on_sale().filter(pk=pk))
        else:
            at = _num(request.query_params, "offset") or 0
            rows = list(search(request.query_params, on_sale())[at:at + PAGE])
            if not request.query_params.get("by"):
                young = minor_user_ids({b.producer_id for b in rows})
                rows = [b for b in rows if b.producer_id not in young]
        # Only what can be heard: a listing with nothing to play is no use to a stranger.
        return Response({"beats": [b for b in batch(rows, request) if b["audio_url"]], "rules_note": RULES_NOTE})
