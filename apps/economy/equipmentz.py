"""EquipmentZ: what a member owns, with where they bought it — a ProfileZ child. It REPLACES the name EquipmentZ (Corey, Dec
2026: "EQ" reads as two things and one list needs one name); the list underneath is the same `Profile.inventory`.

It is not a second list. `Profile.inventory` already holds what a member owns, with its photo, its worth, its ratings and its
AI read, and a second place to list a microphone would be two lists that disagree (see inventoryz.py). EquipmentZ is that list,
by its one name, with the two things it lacked:

  * **A purchase link on a piece** (`link`, written by `social.clean_inventory`): the page where it was bought, or can be
    bought again. An http(s) address with a real host and no embedded login (`wishlistz.clean_buy_link`); a bad one is
    refused with a sentence here and dropped by the profile cleaner, never trusted. It lives on the piece, so it shows
    wherever the piece does — to the members the member's inventory setting lets in, and on their public page — and the
    screen says so before the press. Free at every tier: it is the member's own text about their own things.
  * **Bringing a piece in from WishlistZ or ReWardZ.** A wish the member marked got, or one whose reward they claimed, is
    one tap from being a piece of gear, carrying its name and its buy link. Its price comes over as the piece's WORTH only
    when the member ticks that (worth has its own visibility setting, members by default, and a wish price is something
    they typed for themselves). Importing a wish the member had not marked got marks it got: owning it is what importing
    says. The wish stays in WishlistZ as the record. Nothing links the two afterwards (a piece is found by its name, as
    ratings already find it), so there is nothing to drift.
  * **Clothes are on the list too.** The inventory has always held a wardrobe, so a "clothes & merch" wish can be brought in
    as a `clothing` piece like any other; nothing is split off, so nothing can go missing from the one list.

Nothing here is paid or spent, and nothing about it moves a rating, price or rank.
"""
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LilithReward, WishItem, profile_for
from .social import INVENTORY_KINDS, INVENTORY_MAX, INVENTORY_WHERE, clean_inventory
from .wishlistz import clean_buy_link

GEAR_KINDS = INVENTORY_KINDS           # the whole list: the name used to split clothing off; one name now means one list
# A wish says what it is in six broad words; a piece says it in nine specific ones. The map is a starting point for the
# kind select on the import row, never a guess kept: the member picks.
KIND_FROM_WISH = {"instrument": "instrument", "gear": "other", "software": "software", "accessory": "accessory", "merch": "clothing", "other": "other"}
NOTE = ("EquipmentZ is everything you own — instruments, gear, software and clothes — with its photos, worth and ratings. "
        "A purchase link is free at every tier and costs nothing.")
LINK_NOTE = ("A purchase link shows wherever the piece does: to the members your inventory setting lets in, and on your public "
             "page. Leave it blank for a piece you'd rather not point at.")
IMPORT_NOTE = ("Bringing a wish in adds it to your gear with its name and buy link, and marks the wish as got. Its price comes "
               "over as the piece's worth only if you tick it.")
NOT_A_PIECE = "No such piece in your gear."


def _names(inv):
    return {str(x.get("name", "")).strip().lower() for x in inv if isinstance(x, dict)}


def importable(user, inv):
    """Wishes the member can bring in: got, or with a claimed reward — not clothes, not already a piece."""
    have = _names(inv)
    rows = {}
    for w in WishItem.objects.filter(user=user, got_at__isnull=False):
        rows[w.pk] = (w, "wishlistz", "Got it on WishlistZ")
    for r in LilithReward.objects.filter(user=user, claimed_at__isnull=False, wish__isnull=False).select_related("wish"):
        if r.wish_id not in rows:
            rows[r.wish_id] = (r.wish, "rewardz", f"Claimed on ReWardZ: {r.title}")
    out = []
    for w, source, label in rows.values():
        if w.name.strip().lower() in have:
            continue
        out.append({"wish": w.pk, "name": w.name, "kind": KIND_FROM_WISH.get(w.kind, "other"), "link": w.link,
                    "price_cents": w.price_cents, "source": source, "source_label": label,
                    "open_in": {"tab": "wishlistz" if source == "wishlistz" else "rewardz", "target": ""}})
    return out[:50]


def serve(user):
    p = profile_for(user)
    inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict) and x.get("name")]
    gear = inv
    return {
        "items": gear, "importable": importable(user, inv),
        "kinds": list(GEAR_KINDS), "where": list(INVENTORY_WHERE), "count": len(inv), "limit": INVENTORY_MAX,
        "note": NOTE, "link_note": LINK_NOTE, "import_note": IMPORT_NOTE,
        "cost": "Free — nothing is spent or earned.",
        "inventory_tab": {"tab": "profilez", "target": "profile-fields"},
        "wishlist_tab": {"tab": "wishlistz", "target": "wishlistz-list"},
        "rewards_tab": {"tab": "rewardz", "target": "rewardz-list"},
    }


class EquipmentView(APIView):
    """GET /api/economy/equipmentz/ — the member's gear and what they could bring in."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(serve(request.user))


class EquipmentImportView(APIView):
    """POST /api/economy/equipmentz/import/ {wish, kind?, where?, with_price?} — a got or claimed wish becomes a piece of gear."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        d = request.data or {}
        try:
            wid = int(d.get("wish"))
        except (TypeError, ValueError):
            return Response({"detail": "No such wish."}, status=status.HTTP_400_BAD_REQUEST)
        w = WishItem.objects.filter(pk=wid, user=request.user).first()
        if not w:
            return Response({"detail": "No such wish."}, status=status.HTTP_400_BAD_REQUEST)
        has_claimed = LilithReward.objects.filter(user=request.user, wish=w, claimed_at__isnull=False).exists()
        if not w.got_at and not has_claimed:
            return Response({"detail": "Mark it as got on WishlistZ first — or claim its reward. This list is what you own."},
                            status=status.HTTP_400_BAD_REQUEST)
        kind = str(d.get("kind") or KIND_FROM_WISH.get(w.kind, "other"))
        if kind not in GEAR_KINDS:
            return Response({"detail": "Pick one of: " + ", ".join(GEAR_KINDS) + "."}, status=status.HTTP_400_BAD_REQUEST)
        where = str(d.get("where") or "home")
        if where not in INVENTORY_WHERE:
            return Response({"detail": "Pick one of: " + ", ".join(INVENTORY_WHERE) + "."}, status=status.HTTP_400_BAD_REQUEST)

        p = profile_for(request.user)
        inv = [x for x in (p.inventory or []) if isinstance(x, dict)]
        if w.name.strip().lower() in _names(inv):
            return Response({"detail": "That's already in your gear."}, status=status.HTTP_400_BAD_REQUEST)
        if len(inv) >= INVENTORY_MAX:
            return Response({"detail": f"{INVENTORY_MAX} pieces is the most an inventory holds. Remove one to make room."},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        row = {"name": w.name, "kind": kind, "where": where, "note": ""}
        if w.link:
            row["link"] = w.link
        if d.get("with_price") in (True, "true", "1", 1) and w.price_cents:
            row["price_cents"] = w.price_cents
        p.inventory = clean_inventory(inv + [row])
        p.save(update_fields=["inventory", "updated_at"])
        if not w.got_at:
            WishItem.objects.filter(pk=w.pk, got_at__isnull=True).update(got_at=timezone.now())
        return Response({"brought_in": w.name, **serve(request.user)}, status=status.HTTP_201_CREATED)


class EquipmentLinkView(APIView):
    """PATCH /api/economy/equipmentz/link/ {name, link} — set or clear where a piece was bought."""
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        d = request.data or {}
        name = " ".join(str(d.get("name") or "").split()).lower()
        try:
            link = clean_buy_link(d.get("link"))
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        p = profile_for(request.user)
        inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict)]
        hit = next((x for x in inv if str(x.get("name", "")).strip().lower() == name), None) if name else None
        if not hit:
            return Response({"detail": NOT_A_PIECE}, status=status.HTTP_404_NOT_FOUND)
        if link:
            hit["link"] = link
        else:
            hit.pop("link", None)
        p.inventory = clean_inventory(inv)
        p.save(update_fields=["inventory", "updated_at"])
        return Response(serve(request.user))
