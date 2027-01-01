"""OpportunitieZ: say what you need, and the people who can do it put themselves forward.

Until January 2027 this was a read-only list of profile notes whose Message button did nothing. The notes are still served
(`OpportunitieZView`); what members post now is an `Opportunity`, and answering one is an `OpportunityAnswer`.

- **The pay is said up front and can't move once somebody has answered.** Money with an amount, a share of the royalties, a trade,
  or unpaid, which is called unpaid. People answered THAT pay, so changing it means a new posting.
- **No money is held here.** Choosing somebody leads to CollabZ, where it is held until the work is done. Said on the screen.
- **Free both ways.** Posting and answering cost nothing; how many postings are up at once is the plan's (`opportunities`), and a
  posting past the number is never taken down, only a new one is refused.
- **What a poster sees beside a name is evidence** (`standings`): the coach's middle score or other members' ratings in that skill,
  or nothing. Never a percentage match and never a rank; answers are in the order they came.
- **One age group and no blocks**, like the member search, on every door; each refusal is the same sentence, so it says nothing
  about who is under 18 or who blocked whom. The logged-out page never shows a known minor's posting.
- **It comes down by itself**: on the day after its deadline, or `UP_DAYS` after it was put up. Nothing is deleted; it goes back up
  with one press.
- **A poster may message who answered for free; the one answering gets that once they are shortlisted or chosen**, or an answer would
  be a free way to write to strangers (`answer_link`).
"""
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.lessonz import skills as SK

from .models import (
    DesignScore, Opportunity, OpportunityAnswer, Profile, SkillRating, TakeScore, blocked_user_ids, is_minor, membership_for,
    minor_user_ids, notify,
)

MAX_LIMIT = 100
PAGE = 30
UP_DAYS = 60
TITLE_MIN, TITLE_MAX, ABOUT_MAX, NOTE_MIN, NOTE_MAX = 6, 120, 4000, 20, 1000
SPOTS_MAX = 20
ANSWERS_A_DAY = 20                       # an engine bound against copy-pasting one note at everybody, not a plan's number
ANSWERS_SHOWN = 200
TELL_SCAN = 3000
CENTS_MAX = 10_000_000

# What can be asked for beyond the skills LessonZ teaches: key, label, emoji, the words a member's own skill has in it.
EXTRA = [
    ("promo", "Promotion", "📣", ("promot", "market", "playlist", "social", "publicity")),
    ("manager", "Management & booking", "🗂️", ("manag", "booking", "a&r")),
    ("code", "Apps & websites", "💻", ("code", "coding", "program", "develop", "website", "python", "javascript")),
    ("other", "Something else", "✨", ()),
]
SKILLS = [{"key": s["key"], "label": s["label"], "emoji": s["emoji"]} for s in SK.served()] + [
    {"key": k, "label": lab, "emoji": e} for k, lab, e, _ in EXTRA]
SKILL_KEYS = {s["key"]: s for s in SKILLS}
WAYS = [{"key": "online", "label": "Online"}, {"key": "person", "label": "In person"}, {"key": "either", "label": "Either"}]
PAYS = [
    {"key": "money", "label": "Money", "hint": "An amount you'll pay."},
    {"key": "split", "label": "Share of the royalties", "hint": "A percent of what the song earns."},
    {"key": "trade", "label": "Trade", "hint": "Your work for theirs. Say what you'll give."},
    {"key": "free", "label": "Unpaid", "hint": "No pay. Say what they get out of it."},
]
UNITS = {"job": "for the job", "hour": "an hour", "song": "a song", "show": "a show"}
MONEY_NOTE = "No money moves here. When you choose somebody, agree it in CollabZ, where it's held until the work is done."
GONE = "That posting isn't up any more."


def _int(v, default, lo, hi):
    """A query number, clamped. Junk is the default, never a 500."""
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _no(text, code=400, **more):
    return Response({"detail": text, **more}, status=code)


def _line(v, n):
    return " ".join(str(v or "").split())[:n]


# ---- Who may see whose ----
def shown_to(qs, user, owner="owner"):
    """`qs` without blocks either way or the other age group."""
    ids = set(qs.values_list(f"{owner}_id", flat=True).distinct())
    minors = minor_user_ids(ids)
    wrong = (ids - minors) if is_minor(user) else minors
    return qs.exclude(**{f"{owner}_id__in": (wrong | blocked_user_ids(user)) - {user.id}})


def live(now=None):
    now = now or timezone.now()
    return (Opportunity.objects.filter(status="open", taken_down=False)
            .filter(Q(deadline__gte=now.date()) | Q(deadline__isnull=True, up_since__gte=now - timedelta(days=UP_DAYS))))


def _is_live(o, now=None):
    now = now or timezone.now()
    return (o.status == "open" and not o.taken_down
            and (o.deadline >= now.date() if o.deadline else o.up_since >= now - timedelta(days=UP_DAYS)))


def answer_link(me, other):
    """Did an answer open a conversation between these two? (messages_view.is_cold)"""
    return OpportunityAnswer.objects.filter(
        Q(opportunity__owner=me, user=other, status__in=("sent", "short", "chosen"))
        | Q(opportunity__owner=other, user=me, status__in=("short", "chosen"))).exists()


# ---- Skills ----
def skill_key(name):
    key = SK.key_of(name)
    if key in SKILL_KEYS:
        return key
    words = SK.tidy(name).replace("_", " ").split()
    return next((k for k, _, _, starts in EXTRA if any(w.startswith(starts) for w in words) and starts), "other")


def skills_of(names):
    return {skill_key(n) for n in names} - {"other"}


def my_skills(user):
    from .postz import declared_skill_names
    return skills_of(declared_skill_names(user))


def standings(user_ids, key):
    """{user_id: {rating, why}} for the ones with something behind them. Two queries however many people."""
    row = SK.BY_KEY.get(key)
    if not row or not user_ids:
        return {}
    coach, takes, votes, out = row[3], {}, {}, {}
    if coach:
        reads = (DesignScore.objects.filter(user_id__in=user_ids) if coach == "designz"
                 else TakeScore.objects.filter(user_id__in=user_ids, app_key=coach, overall__isnull=False))
        for uid, score in reads.order_by("-created_at").values_list("user_id", "overall"):
            if len(takes.setdefault(uid, [])) < SK.LAST_TAKES:
                takes[uid].append(score)
    for uid, name, score in SkillRating.objects.filter(subject_id__in=user_ids).values_list("subject_id", "skill", "score"):
        if SK.key_of(name) == key:
            votes.setdefault(uid, []).append(score)
    for uid in user_ids:
        t, v, found = takes.get(uid, []), votes.get(uid, []), []
        if len(t) >= SK.MIN_TAKES:
            found.append((float(SK._middle(t)), f"AI coach, last {len(t)}"))
        if len(v) >= SK.MIN_RATERS:
            found.append((float(SK._middle(v)), f"{len(v)} members' ratings"))
        if found:
            best = max(found)
            out[uid] = {"rating": round(best[0], 1), "why": best[1]}
    return out


# ---- Words and shapes ----
def pay_line(o):
    if o.pay == "money":
        amount = f"${o.pay_cents / 100:,.2f}".replace(".00", "")
        return f"{amount} {UNITS.get(o.pay_unit, '')}".strip()
    if o.pay == "split":
        return f"{o.split_pct}% of the royalties"
    return "Trade" if o.pay == "trade" else "Unpaid"


def opp_dict(o, me=None, mine=None, saved=(), fit=(), answers=None):
    s = SKILL_KEYS.get(o.skill, SKILL_KEYS["other"])
    up = _is_live(o)
    out = {
        "id": o.id, "title": o.title, "about": o.about, "skill": o.skill, "skill_label": s["label"], "emoji": s["emoji"],
        "way": o.way, "way_label": next((w["label"] for w in WAYS if w["key"] == o.way), ""), "place": o.place,
        "pay": o.pay, "pay_cents": o.pay_cents, "pay_unit": o.pay_unit, "split_pct": o.split_pct, "pay_line": pay_line(o),
        "spots": o.spots, "deadline": o.deadline.isoformat() if o.deadline else None, "up": up, "status": o.status,
        "ended": "" if up else ("Taken down by Music ConnectZ" if o.taken_down else "Filled" if o.status == "filled"
                                else "Closed" if o.status == "closed" else "Ended"),
        "by": o.owner.username, "posted_at": o.up_since.isoformat(), "path": f"/opportunitie?o={o.id}",
    }
    if me is not None:
        out.update(mine=o.owner_id == me.id, saved=o.id in saved, fits=o.skill in fit,
                   my_answer=mine and {"status": mine.status, "note": mine.note, "item": mine.item})
    if answers is not None:
        out["answers"] = answers
    return out


def _rows(qs, me, counts=False):
    """A page of postings in a fixed number of queries."""
    opps = list(qs.select_related("owner"))
    ids = [o.id for o in opps]
    mine = {a.opportunity_id: a for a in OpportunityAnswer.objects.filter(user=me, opportunity_id__in=ids)}
    saved = set(Opportunity.savers.through.objects.filter(user_id=me.id, opportunity_id__in=ids).values_list("opportunity_id", flat=True))
    fit = my_skills(me)
    n = (dict(OpportunityAnswer.objects.filter(opportunity_id__in=ids).exclude(status="back").order_by()
              .values_list("opportunity_id").annotate(n=Count("id"))) if counts else {})
    return [opp_dict(o, me, mine.get(o.id), saved, fit, n.get(o.id, 0) if counts else None) for o in opps]


def narrow(qs, q):
    """The filters a member or a visitor can set. Junk narrows nothing."""
    for w in _line(q.get("q"), 80).split():
        qs = qs.filter(Q(title__icontains=w) | Q(about__icontains=w) | Q(place__icontains=w) | Q(owner__username__icontains=w))
    if q.get("skill") in SKILL_KEYS:
        qs = qs.filter(skill=q["skill"])
    if q.get("pay") == "paid":
        qs = qs.filter(pay="money")
    elif q.get("pay") in {p["key"] for p in PAYS}:
        qs = qs.filter(pay=q["pay"])
    if q.get("way") in ("online", "person"):
        qs = qs.filter(way__in=(q["way"], "either"))
    return qs


# ---- Limits ----
def limit_for(user):
    from .catalog import TIER_LIMITS
    return TIER_LIMITS.get(membership_for(user).tier, TIER_LIMITS["free"]).get("opportunities")


def room(user):
    from .catalog import TIER_LIMITS, higher_tiers_keep
    cap, up = limit_for(user), live().filter(owner=user).count()
    return {"limit": cap, "up": up, "full": cap is not None and up >= cap,
            "next": higher_tiers_keep(lambda t: TIER_LIMITS[t].get("opportunities"), membership_for(user).tier)}


def _full(r):
    return _no(f"You have {r['up']} postings up, which is what your plan holds. Close one, or go up: {r['next']}." if r["next"]
               else f"You have {r['up']} postings up, which is what your plan holds. Close one first.", 402, at_limit=True, room=r)


# ---- Writing one ----
def clean(d, now=None):
    """(fields, problem) from what was sent. Only what was named is returned, so an edit changes only that."""
    now, out = now or timezone.now(), {}
    if "title" in d:
        out["title"] = _line(d["title"], TITLE_MAX)
        if len(out["title"]) < TITLE_MIN:
            return None, "Say what you need in a few words."
    if "about" in d:
        out["about"] = str(d["about"] or "").strip()
        if len(out["about"]) > ABOUT_MAX:
            return None, f"Keep the details to {ABOUT_MAX:,} characters."
    if "skill" in d:
        if d["skill"] not in SKILL_KEYS:
            return None, "Pick who you're looking for."
        out["skill"] = d["skill"]
    if "way" in d:
        if d["way"] not in {w["key"] for w in WAYS}:
            return None, "Online, in person, or either?"
        out["way"] = d["way"]
    if "place" in d:
        out["place"] = _line(d["place"], 80)
    if "spots" in d:
        if isinstance(d["spots"], bool) or not str(d["spots"]).isdigit() or not 1 <= int(d["spots"]) <= SPOTS_MAX:
            return None, f"How many people, from 1 to {SPOTS_MAX}?"
        out["spots"] = int(d["spots"])
    if "deadline" in d:
        out["deadline"] = None
        if d["deadline"]:
            try:
                out["deadline"] = date.fromisoformat(str(d["deadline"]))
            except ValueError:
                return None, "That isn't a date."
            if not now.date() <= out["deadline"] <= now.date() + timedelta(days=366):
                return None, "Pick a closing date from today to a year from now."
    if "pay" in d:
        if d["pay"] not in {p["key"] for p in PAYS}:
            return None, "Say what it pays. Unpaid is an answer too."
        out.update(pay=d["pay"], pay_cents=0, pay_unit="", split_pct=0)
        n = d.get("pay_cents") if d["pay"] == "money" else d.get("split_pct")
        whole = not isinstance(n, bool) and str(n if n is not None else "").isdigit() and len(str(n)) < 10
        if d["pay"] == "money":
            if not whole or not 100 <= int(n) <= CENTS_MAX:
                return None, "Say how much, $1 or more."
            out.update(pay_cents=int(n), pay_unit=d.get("pay_unit") if d.get("pay_unit") in UNITS else "job")
        elif d["pay"] == "split":
            if not whole or not 1 <= int(n) <= 100:
                return None, "What percent, from 1 to 100?"
            out["split_pct"] = int(n)
    return out, None


def tell_who_fits(o):
    """A bell for members whose own PersonaZ holds the skill asked for. One unread from a poster at a time; never raises."""
    try:
        from .newpost_notify import announce_item
        from .personaz import personas_of
        if o.skill == "other":
            return 0
        fits = []
        for p in Profile.objects.exclude(user=o.owner).select_related("user").order_by("-updated_at")[:TELL_SCAN]:
            names = [s.get("name") for per in personas_of(p) for s in (per.get("skills") or []) if isinstance(s, dict) and s.get("name")]
            if o.skill in skills_of(names):
                fits.append(p.user)
        return announce_item(o.owner, f"💼 @{o.owner.username} needs {SKILL_KEYS[o.skill]['label'].lower()}: {o.title} ({pay_line(o)})",
                             f"job:{o.id}", to=fits) if fits else 0
    except Exception:   # noqa: BLE001 - a posting is up whether or not anybody was told
        return 0


class OpportunitieZMetaView(APIView):
    """GET: the lists and sentences the form draws, and how many postings this member may have up."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"skills": SKILLS, "ways": WAYS, "pays": PAYS, "units": [{"key": k, "label": v} for k, v in UNITS.items()],
                         "mine": sorted(my_skills(request.user)), "room": room(request.user), "up_days": UP_DAYS, "spots_max": SPOTS_MAX,
                         "title_max": TITLE_MAX, "about_max": ABOUT_MAX, "note_min": NOTE_MIN, "note_max": NOTE_MAX, "money_note": MONEY_NOTE})


class OpportunitiesView(APIView):
    """GET ?q&skill&pay&way&fit=1&saved=1&view=mine|answered&sort=new|pay|soon&offset; POST puts one up."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, q = request.user, request.query_params
        if q.get("view") == "mine":
            return Response({"results": _rows(Opportunity.objects.filter(owner=me)[:200], me, counts=True), "room": room(me)})
        if q.get("view") == "answered":
            rows = Opportunity.objects.filter(answers__user=me).exclude(answers__user=me, answers__status="back")
            return Response({"results": _rows(shown_to(rows, me)[:200], me)})
        qs = narrow(shown_to(live(), me), q)
        if q.get("fit"):
            qs = qs.filter(skill__in=my_skills(me)).exclude(owner=me)
        if q.get("saved"):
            qs = qs.filter(savers=me)
        if q.get("sort") == "pay":
            qs = qs.order_by("-pay_cents", "-up_since")
        elif q.get("sort") == "soon":
            qs = qs.filter(deadline__isnull=False).order_by("deadline", "-up_since")
        offset = _int(q.get("offset"), 0, 0, 10 ** 6)
        total, rows = qs.count(), _rows(qs[offset:offset + PAGE], me)
        return Response({"results": rows, "total": total, "next": offset + PAGE if offset + PAGE < total else None})

    def post(self, request):
        me = request.user
        d = {**{k: None for k in ("title", "skill", "pay")}, **(request.data or {})}
        fields, problem = clean(d)
        if problem:
            return _no(problem)
        from django.contrib.auth import get_user_model
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=me.pk)      # two presses at once must not both take the last place
            r = room(me)
            if r["full"]:
                return _full(r)
            o = Opportunity.objects.create(owner=me, up_since=timezone.now(), **fields)
        told = tell_who_fits(o)
        return Response({**_rows(Opportunity.objects.filter(pk=o.pk), me, counts=True)[0], "told": told}, status=201)


def _one(pk, me):
    """A posting this member may open: one that is up, or theirs, or one they answered."""
    o = Opportunity.objects.select_related("owner").filter(pk=pk).first()
    if o is None or o.owner_id == me.id:
        return o
    if not shown_to(Opportunity.objects.filter(pk=pk), me).exists():
        return None
    return o if _is_live(o) or o.answers.filter(user=me).exclude(status="back").exists() else None


class OpportunityView(APIView):
    """GET one (the poster's has the answers); PATCH {…fields} or {do: close|open}; DELETE."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        o = _one(pk, request.user)
        if o is None:
            return _no(GONE, 404)
        out = _rows(Opportunity.objects.filter(pk=pk), request.user, counts=o.owner_id == request.user.id)[0]
        if out["mine"]:
            out["people"] = people(o, request.user)
        return Response(out)

    def patch(self, request, pk):
        me, d = request.user, request.data or {}
        from django.contrib.auth import get_user_model
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=me.pk)
            o = Opportunity.objects.select_for_update().filter(pk=pk, owner=me).first()
            if o is None:
                return _no(GONE, 404)
            if o.taken_down:
                return _no("Music ConnectZ took this down, so it can't go back up. You can delete it.", 403)
            if d.get("do") == "close":
                o.status = "closed"
            elif d.get("do") == "open":
                if not _is_live(o):
                    r = room(me)
                    if r["full"]:
                        return _full(r)
                    if o.deadline and o.deadline < timezone.now().date():
                        o.deadline = None
                    if o.answers.filter(status="chosen").count() >= o.spots:
                        return _no("Every spot is taken. Raise how many people you need first.", 409)
                    o.status, o.up_since = "open", timezone.now()
            else:
                fields, problem = clean(d)
                if problem:
                    return _no(problem)
                fixed = [k for k in ("skill", "pay", "pay_cents", "pay_unit", "split_pct") if k in fields and fields[k] != getattr(o, k)]
                if fixed and o.answers.exclude(status="back").exists():
                    return _no("People answered for this skill and this pay, so those stay. Post a new one to change them.", 409)
                for k, v in fields.items():
                    setattr(o, k, v)
            o.save()
        return self.get(request, pk)

    def delete(self, request, pk):
        o = Opportunity.objects.filter(pk=pk, owner=request.user).first()
        if o is None:
            return _no(GONE, 404)
        o.delete()
        return Response({"deleted": True})


# ---- Answering ----
def people(o, me):
    """Who answered, in the order they came, with what stands behind them."""
    from .itemcards import cards
    rows = list(shown_to(o.answers.exclude(status="back"), me, "user").select_related("user")[:ANSWERS_SHOWN])
    marks, found = standings([a.user_id for a in rows], o.skill), cards([a.item for a in rows if a.item], me)
    return [{"id": a.id, "by": a.user.username, "note": a.note, "status": a.status, "at": a.created_at.isoformat(),
             "work": found.get(a.item), "standing": marks.get(a.user_id)} for a in rows]


class OpportunityAnswerView(APIView):
    """POST {note, item?} puts you forward (again after taking it back); DELETE takes it back."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, d = request.user, request.data or {}
        o = _one(pk, me)
        if o is None or not _is_live(o):
            return _no(GONE, 404)
        if o.owner_id == me.id:
            return _no("This one is yours.", 403)
        note = str(d.get("note") or "").strip()
        if len(note) < NOTE_MIN:
            return _no("Say why it should be you, in a sentence or two.")
        if len(note) > NOTE_MAX:
            return _no(f"Keep it to {NOTE_MAX:,} characters.")
        item = str(d.get("item") or "")
        if item:
            from .itemcards import may_post
            card, maker, problem = may_post(item, me)
            if problem or maker is None or maker.id != me.id:
                return _no("Pick something of your own that they can open.")
        since = timezone.now() - timedelta(days=1)
        old = OpportunityAnswer.objects.filter(opportunity=o, user=me).first()
        if old and old.status != "back":
            return _no("You've already answered this one.", 409)
        if not old and OpportunityAnswer.objects.filter(user=me, created_at__gte=since).count() >= ANSWERS_A_DAY:
            return _no(f"That's {ANSWERS_A_DAY} in a day. More tomorrow.", 429)
        try:
            with transaction.atomic():
                OpportunityAnswer.objects.update_or_create(opportunity=o, user=me, defaults={"note": note, "item": item, "status": "sent"})
        except IntegrityError:
            return _no("You've already answered this one.", 409)
        if not old:                                   # taking it back and sending again doesn't ring twice
            notify(o.owner, "opportunity", f"🙋 @{me.username} can do it: {o.title}", actor=me, item_id=f"job:{o.id}")
        return Response(_rows(Opportunity.objects.filter(pk=pk), me)[0], status=201)

    def delete(self, request, pk):
        n = OpportunityAnswer.objects.filter(opportunity_id=pk, user=request.user).exclude(status__in=("back", "chosen")).update(
            status="back", updated_at=timezone.now())
        return Response({"taken_back": True}) if n else _no("There's nothing to take back. If they chose you, tell them in a message.", 409)


class OpportunityPickView(APIView):
    """POST {do: choose|short|no|undo} by the poster, on one answer."""
    permission_classes = [IsAuthenticated]
    TO = {"choose": "chosen", "short": "short", "no": "no", "undo": "sent"}

    def post(self, request, pk, answer_id):
        me, to = request.user, self.TO.get((request.data or {}).get("do"))
        if not to:
            return _no("Choose, shortlist or pass?")
        with transaction.atomic():
            o = Opportunity.objects.select_for_update().filter(pk=pk, owner=me, taken_down=False).first()
            a = o and o.answers.select_related("user").exclude(status="back").filter(pk=answer_id).first()
            if not a or not shown_to(OpportunityAnswer.objects.filter(pk=a.pk), me, "user").exists():
                return _no("That answer isn't here any more.", 404)
            was = a.status
            if to == "chosen" and was != "chosen" and o.answers.filter(status="chosen").count() >= o.spots:
                return _no("Every spot is taken. Raise how many people you need first.", 409)
            a.status = to
            a.save(update_fields=["status", "updated_at"])
            full = o.answers.filter(status="chosen").count() >= o.spots
            filled_now = full and o.status == "open"
            if filled_now:
                o.status = "filled"
                o.save(update_fields=["status", "updated_at"])
            elif not full and o.status == "filled":
                o.status = "open"
                o.save(update_fields=["status", "updated_at"])
            rest = list(o.answers.filter(status__in=("sent", "short")).select_related("user")) if filled_now else []
        # A "no" is never sent as a notice: they see it on their own list. Filling it tells everybody still waiting, once.
        if to == "chosen" and was != "chosen":
            notify(a.user, "opportunity", f"🎉 @{me.username} chose you: {o.title}", actor=me, item_id=f"job:{o.id}")
        elif to == "short" and was == "sent":
            notify(a.user, "opportunity", f"👀 @{me.username} shortlisted you: {o.title}", actor=me, item_id=f"job:{o.id}")
        for r in rest:
            notify(r.user, "opportunity", f"This one is filled: {o.title}", actor=me, item_id=f"job:{o.id}")
        return OpportunityView().get(request, pk)


class OpportunitySaveView(APIView):
    """POST {on} keeps a posting on your own list."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        o = _one(pk, request.user)
        if o is None:
            return _no(GONE, 404)
        on = (request.data or {}).get("on") is not False
        (o.savers.add if on else o.savers.remove)(request.user)
        return Response({"saved": on})


class OpportunitiesPublicView(APIView):
    """GET, signed out: what is up, or one by ?id. Never a known minor's."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        q = request.query_params
        qs = narrow(live(), q)
        if q.get("id"):
            qs = qs.filter(pk=_int(q["id"], 0, 0, 10 ** 9))
        qs = qs.exclude(owner_id__in=minor_user_ids(qs.values_list("owner_id", flat=True).distinct()))
        return Response({"results": [opp_dict(o) for o in qs.select_related("owner")[:PAGE]], "total": qs.count(), "skills": SKILLS})


# ---- The notes on members' profiles ----
def seeking_profiles():
    """Profiles with an ACTIVE seeking note that says what they need, newest first.

    One queryset for the page and the total. The page used to slice every profile with
    any `seeking` value and filter in Python afterwards, so a page of 50 could show 3 —
    or none while active entries sat further down — and the total counted a set the
    page never drew from.
    """
    return (Profile.objects
            .filter(seeking__active=True, seeking__help_needed__isnull=False)
            .exclude(seeking__help_needed="")
            .select_related("user__membership")
            .order_by("-updated_at", "-pk"))


class OpportunitieZView(APIView):
    """GET /api/economy/opportunitiez/ — members whose profile says what they need."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        limit = _int(request.GET.get("limit"), 50, 1, MAX_LIMIT)
        offset = _int(request.GET.get("offset"), 0, 0, 10 ** 6)
        qs = shown_to(seeking_profiles(), request.user, "user")
        opportunities = []
        for p in qs[offset:offset + limit]:
            seeking = p.seeking or {}
            # A member whose membership row was never made is a Free member, not a
            # missing one — the old inner join on tier hid them from the board.
            membership = getattr(p.user, "membership", None)
            opportunities.append({
                "id": p.user_id,
                "username": p.user.username,
                "avatar": p.avatar.url if p.avatar else None,
                "help_needed": seeking.get("help_needed", ""),
                "status": seeking.get("status", ""),
                "current_reach": seeking.get("current_reach", ""),
                "rate": seeking.get("rate", ""),
                "tier": membership.tier if membership else "free",
                "updated_at": p.updated_at.isoformat(),
            })
        return Response({"results": opportunities, "total": qs.count()})
