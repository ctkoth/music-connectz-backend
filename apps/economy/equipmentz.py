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

  * **A piece can say which of the member's own skills it is used for** (`skills`, up to four, picked from the skills on their
    PersonaZ — never typed, never inferred from a name). It is a DECLARATION about the gear, not a measurement of the member:
    owning a microphone adds nothing to a Singer rating or to years of experience, which stay what listeners rated and the
    stints the member dated (`ratez.declared_skills`, the one reader). What the tie buys is the other direction — each skill
    shown with the gear that serves it, and the next step for the rating or the experience when one is missing.
    `test_equipmentz` fails if any other module reads the tie.

  * **"Since you got it" is a before-and-after, never a cause.** A piece can carry the day it was acquired (`acquired`). For each
    skill it is tied to, EquipmentZ then shows the AI COACH's scores on that skill's takes before that day and since — the
    overall and each dimension — plus the skill's listener rating and experience, with how many takes or ratings stood behind
    each side. The coach is the main one: it hears the recording, so its before-and-after is about the playing, while a
    listener rating moves with who rated what. It is the RPG character sheet's "stats since you equipped this", with the RPG's cheat left
    out: gear never ADDS to a stat, because a rating a purchase could raise would measure the purchase. A rating moves with the
    work posted and who rated it, and the note says so on the same card. A side with fewer than `MIN_SIDE` ratings is "not enough
    ratings yet to compare" — never a delta made from one vote. Decreases are shown exactly like increases.

Nothing here is paid or spent, and nothing about it moves a rating, price or rank.
"""
import datetime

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


SKILL_NOTE = ("Tying a piece to a skill says what it is used for. It does NOT change that skill's rating or experience: "
              "listeners rate the work, and experience is the time you dated on PersonaZ.")
NOT_A_SKILL = "That isn't one of the skills on your profile — add it in PersonaZ first."
MAX_TIES = 4


SINCE_NOTE = ("A before-and-after, not a cause. The coach's scores move with how you played those takes and the room they were in; "
              "ratings move with the work you posted and who rated it; experience moves with time. The gear adds nothing to any of "
              "them. Takes you marked not-yours are left out, as everywhere.")
MIN_SIDE = 3                     # ratings on EACH side before a change is worth saying: one vote is not a trend


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else round((xs[n // 2 - 1] + xs[n // 2]) / 2, 1)


def _years_by(periods, day):
    """Years served up to `day`, from the dated stints (the member's own, as `ratez.declared_skills` serves them)."""
    import datetime
    from .social import _as_date
    total = 0
    for pr in periods or []:
        a = _as_date(pr.get("start"))
        if not a or a >= day:
            continue
        b = _as_date(pr.get("end")) or day
        total += (min(b, day) - a).days
    return round(total / 365.25, 1) if total else None


def _coach_since(app, takes, day, labels):
    """The AI coach's scores on this skill's takes before the day and since. A side needs MIN_SIDE takes, and a dimension
    needs MIN_SIDE takes that scored it on each side. Nothing is averaged across coaches."""
    before = [t for t in takes if t[0] < day]
    after = [t for t in takes if t[0] >= day]
    out = {"app": app, "takes_before": len(before), "takes_since": len(after), "overall": None, "dimensions": [], "why": ""}
    if len(before) < MIN_SIDE or len(after) < MIN_SIDE:
        out["why"] = f"Not enough coach takes yet to compare — {MIN_SIDE} on each side of the day you got it."
        return out
    b, a = _median([t[1] for t in before]), _median([t[1] for t in after])
    out["overall"] = {"before": b, "now": a, "change": round(a - b, 1)}
    for key, label in labels.items():
        vb = [t[2][key] for t in before if isinstance(t[2].get(key), (int, float))]
        va = [t[2][key] for t in after if isinstance(t[2].get(key), (int, float))]
        if len(vb) >= MIN_SIDE and len(va) >= MIN_SIDE:
            mb, ma = _median(vb), _median(va)
            out["dimensions"].append({"key": key, "label": label, "before": mb, "now": ma, "change": round(ma - mb, 1)})
    return out


def since_for(user, skill_views, inv):
    """{(piece name, skill): since block} for every piece with a day it was acquired and a skill it is tied to. One query
    for all the ratings; a side without MIN_SIDE ratings has no number."""
    import datetime
    from .models import SkillRating
    from .instruments import scores_for
    from .models import TakeScore
    from .royaltyfactor import coach_skill_key
    wanted = {n for x in inv if x.get("acquired") for n in (x.get("skills") or []) if n in skill_views}
    if not wanted:
        return {}
    apps = {n: coach_skill_key(n) for n in wanted}
    takes = {}
    for app, overall, scores, at in (TakeScore.objects.filter(user=user, app_key__in={a for a in apps.values() if a},
                                                              overall__isnull=False)
                                     .order_by("-created_at").values_list("app_key", "overall", "scores", "created_at")[:600]):
        takes.setdefault(app, []).append((at.date(), overall, scores if isinstance(scores, dict) else {}))
    rows = {}
    for skill, score, at in SkillRating.objects.filter(subject=user, skill__in=wanted).values_list("skill", "score", "created_at"):
        rows.setdefault(skill, []).append((at.date(), score))
    today = datetime.date.today()
    out = {}
    for x in inv:
        day = datetime.date.fromisoformat(x["acquired"]) if x.get("acquired") else None
        for n in x.get("skills") or []:
            if not day or n not in skill_views:
                continue
            v = skill_views[n]
            before = [sc for d, sc in rows.get(n, []) if d < day]
            after = [sc for d, sc in rows.get(n, []) if d >= day]
            enough = len(before) >= MIN_SIDE and len(after) >= MIN_SIDE
            b, a = (_median(before), _median(after)) if enough else (None, None)
            yb, ya = _years_by(v.get("periods"), day), _years_by(v.get("periods"), today)
            app = apps.get(n)
            coach = _coach_since(app, takes.get(app, []), day, scores_for(app) if app else {}) if app else None
            out[(x["name"], n)] = {
                "coach": coach,
                "day": x["acquired"],
                "rating_before": b, "rating_now": a, "rating_change": round(a - b, 1) if enough else None,
                "ratings_before": len(before), "ratings_since": len(after),
                "rating_why": "" if enough else f"Not enough ratings yet to compare — {MIN_SIDE} on each side of the day you got it.",
                "years_then": yb, "years_now": ya,
                "years_change": round(ya - yb, 1) if yb is not None and ya is not None else None,
            }
    return out


PROJECTION_NOTE = ("A guess, not a promise. It is the middle of how YOUR coach overall moved after the gear you already own for this skill "
                   "— nobody else's, and never a claim that gear raises a score. Scores also move with practice and the room.")
MIN_PIECES = 2                   # past pieces with a measured change before a projection is said; one piece is not a pattern


def projection_for(user, skills):
    """{skill: projection} — what the coach overall MIGHT do if the member gets another piece for that skill, from their own
    history only: the change in their coach overall around each piece they already own and tied to it (`since_for`). Never from
    other members and never from a formula. `projected` is None, with the reason, below MIN_PIECES; the pieces behind it are
    always listed so the number can be checked."""
    skills = {s for s in skills if s}
    if not skills:
        return {}
    p = profile_for(user)
    inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict) and x.get("name")]
    known, _ = skills_state(user, inv)
    since = since_for(user, known, inv)
    out = {}
    for sk in skills:
        pieces = [{"name": piece, "change": s["coach"]["overall"]["change"], "day": s["day"]}
                  for (piece, k), s in since.items() if k == sk and s.get("coach") and s["coach"].get("overall")]
        changes = sorted(x["change"] for x in pieces)
        proj = None
        if len(changes) >= MIN_PIECES:
            n = len(changes)
            proj = changes[n // 2] if n % 2 else round((changes[n // 2 - 1] + changes[n // 2]) / 2, 1)
        out[sk] = {"skill": sk, "projected": proj, "pieces": pieces, "note": PROJECTION_NOTE,
                   "why": "" if proj is not None else
                          f"Nothing projected: it needs {MIN_PIECES} pieces you already own for {sk} with enough coach takes before and since."}
    return out


def _skill_view(s):
    """One declared skill as EquipmentZ shows it, with the next step for whatever is missing. Facts only — the rating and the
    years are `ratez.declared_skills`' own, and `None` is `None`, never 0."""
    if s["rating"] is None:
        cta = {"label": "Get it rated — post work that uses it", "tab": "postz", "target": "",
               "why": "No listener has rated this skill yet. A rating comes from people rating work you made with it."}
    elif s.get("years") is None:
        cta = {"label": "Add when you started", "tab": "personaz", "target": "",
               "why": "Experience is the time you dated on PersonaZ, and this skill has no dates yet."}
    else:
        cta = {"label": "See the work behind it", "tab": "ratez", "target": "", "why": ""}
    return {"skill": s["skill"], "periods": s.get("periods") or [], "rating": s["rating"], "count": s["count"],
            # One decimal, the way every other screen words experience (.5 is six months); the same sum `since_for` uses, so the
            # sheet and the since card never disagree. None, never 0, when nothing was dated.
            "years": _years_by(s.get("periods"), datetime.date.today()),
            "approximate": s.get("approximate", False), "learned": s.get("learned"),
            "learned_precision": s.get("learned_precision"), "cta": cta}


def skills_state(user, inv):
    """({skill name: view}, [by_skill rows]) — every declared skill with the gear tied to it. One read of the profile."""
    from .ratez import declared_skills
    known = {}
    for persona in declared_skills(user):
        for s in persona["skills"]:
            known.setdefault(s["skill"], {**_skill_view(s), "persona": persona["name"]})
    gear = {}
    for x in inv:
        for n in x.get("skills") or []:
            if n in known:
                gear.setdefault(n, []).append(x["name"])
    by = [{**v, "gear": gear.get(n, [])} for n, v in known.items()]
    by.sort(key=lambda r: (-len(r["gear"]), r["skill"].lower()))
    return known, by


def serve(user):
    from .wishlistz import auto_tie_gear
    auto_tie_gear(user)                # StatZ: a piece with one clear skill is tied before the sheet is drawn
    p = profile_for(user)
    inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict) and x.get("name")]
    known, by_skill = skills_state(user, inv)
    gear = []
    since = since_for(user, known, inv)
    for x in inv:
        y = dict(x)
        # Only skills the member still has: a removed skill stops being shown and is never remapped to another.
        y["skills"] = [{**known[n], "since": since.get((x["name"], n))} for n in (x.get("skills") or []) if n in known]
        gear.append(y)
    return {
        "skills_note": SKILL_NOTE, "since_note": SINCE_NOTE, "min_side": MIN_SIDE, "by_skill": by_skill, "max_ties": MAX_TIES,
        "skills_tab": {"tab": "personaz", "target": ""},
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
        row = {"name": w.name, "kind": kind, "where": where, "note": "",
               "acquired": (w.got_at or timezone.now()).date().isoformat()}
        if w.link:
            row["link"] = w.link
        if w.skill:                                # the member already said what it is for, on the wish: don't ask twice
            row["skills"], row["skills_asked"] = [w.skill], True
            if w.skill_auto:
                row["skills_auto"] = True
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


class EquipmentSkillsView(APIView):
    """PATCH /api/economy/equipmentz/skills/ {name, skills: [skill name]} — which of your skills a piece is used for."""
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        d = request.data or {}
        name = " ".join(str(d.get("name") or "").split()).lower()
        raw = d.get("skills")
        if not isinstance(raw, list):
            return Response({"detail": "Send the skills as a list."}, status=status.HTTP_400_BAD_REQUEST)
        acquired = d.get("acquired", None)
        if acquired not in (None, ""):
            import datetime
            try:
                day = datetime.date.fromisoformat(str(acquired)[:10])
            except ValueError:
                return Response({"detail": "Say the day you got it as a date."}, status=status.HTTP_400_BAD_REQUEST)
            if day > datetime.date.today():
                return Response({"detail": "A day you got it can't be in the future."}, status=status.HTTP_400_BAD_REQUEST)
        from .postz import declared_skill_names
        have = declared_skill_names(request.user)
        want = list(dict.fromkeys(" ".join(str(n).split())[:60] for n in raw if str(n).strip()))
        if any(n not in have for n in want):
            return Response({"detail": NOT_A_SKILL}, status=status.HTTP_400_BAD_REQUEST)
        if len(want) > MAX_TIES:
            return Response({"detail": f"A piece can be tied to {MAX_TIES} skills at most."}, status=status.HTTP_400_BAD_REQUEST)
        p = profile_for(request.user)
        inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict)]
        hit = next((x for x in inv if str(x.get("name", "")).strip().lower() == name), None) if name else None
        if not hit:
            return Response({"detail": NOT_A_PIECE}, status=status.HTTP_404_NOT_FOUND)
        hit["skills_asked"] = True         # the member has had their say, so StatZ never re-ties what they untied
        hit.pop("skills_auto", None)
        if want:
            hit["skills"] = want
        else:
            hit.pop("skills", None)
        if acquired == "":
            hit.pop("acquired", None)
        elif acquired is not None:
            hit["acquired"] = str(acquired)[:10]
        p.inventory = clean_inventory(inv)
        p.save(update_fields=["inventory", "updated_at"])
        return Response(serve(request.user))
