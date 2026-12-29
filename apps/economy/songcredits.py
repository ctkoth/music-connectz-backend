"""Who performed each part of a SongZ song, and the score that puts on THEIR profile.

`partcredit` already asks a named member and waits for the answer; this joins a confirmed credit to the number that part's
coach gave it. Three things hold it:

* **Nothing shows until the member named says yes**, and they see the number first. They can take it back whenever they like.
* **The number is read off the song, never stored on the credit**, so deleting the song takes the credit's score with it.
* **It is its own list, beside `coach_best` and never inside it.** Somebody else sent that song, so it does not move the
  member's own best score, their history or their rating. The same `coach_best` setting decides who sees both.

The detail of a part (dimensions, reasons, drills) stays in the owner's report. A credit shows the coach, the number, what
is working and whose song it was.
"""
from .models import PartCredit, TakeScore, blocked_user_ids, may_contact

ROLE = {"singz": "sang", "rapz": "rapped", "producez": "produced"}      # every other coach is an instrument
MAX_ROWS = 12


def part_of(owner, work, part):
    """(take, part) when it is really on one of the owner's songs, else None."""
    if not str(work).isdigit():
        return None
    take = TakeScore.objects.filter(pk=int(work), user=owner, app_key="songz").first()
    p = next((p for p in (take.lineup if take else []) if p["id"] == part), None)
    return (take, p) if p else None


def name_me(owner, take, part):
    """The owner says a part is theirs, or takes it back. Returns whether it is theirs now."""
    me = f"@{owner.username}"
    part["name"] = "" if part["name"].lower() == me.lower() else me
    take.save(update_fields=["lineup"])
    return bool(part["name"])


def credits_on(owner, take_id):
    """{part id: [{id, username, status}]} for the owner's own report."""
    out = {}
    for c in PartCredit.objects.filter(owner=owner, app="songz", work=str(take_id)).select_related("credited").order_by("created_at"):
        out.setdefault(c.part, []).append({"id": c.pk, "username": c.credited.username, "status": c.status})
    return out


def tag_artists(owner, take):
    """Ask everybody typed as @username who was matched to a part. Returns a line for each one that couldn't be asked."""
    from .partcredit import make_credit
    notes = []
    for p in take.lineup or []:
        who = p["name"][1:].strip() if p["name"].startswith("@") else ""
        if not who or who.lower() == owner.username.lower():
            continue
        r = make_credit(owner, {"app": "songz", "work": str(take.pk), "part": p["id"], "username": who})
        if r.status_code >= 400:
            notes.append(f"@{who}: {r.data['detail']}")
    return notes


def _takes(credits):
    """{(owner id, take id): take} for many credits in one query."""
    ids = {int(c.work) for c in credits if c.work.isdigit()}
    return {(t.user_id, t.pk): t for t in TakeScore.objects.filter(pk__in=ids, app_key="songz")} if ids else {}


def _row(take, p, by):
    from .instruments import profile_for_app
    from .songparts import _icons
    emoji, icon = _icons().get(p["app_key"], ("🎵", ""))
    return {"app": p["app_key"], "label": p.get("instrument") or profile_for_app(p["app_key"])["label"], "emoji": emoji, "icon": icon,
            "job": p["job"].rstrip("0123456789 "),      # "Rapper 2" only means something beside Rapper 1
            "exact": p["exact"], "strength": p["strength"], "genre": take.genre, "by": by, "at": take.created_at.isoformat()}


def song_credits(user, viewer):
    """The parts this member is on: the ones they confirmed on other people's songs, and the ones they named themselves on."""
    rows = []
    credits = list(PartCredit.objects.filter(credited=user, app="songz", status="accepted").select_related("owner")[:MAX_ROWS])
    if credits:
        takes, hidden = _takes(credits), blocked_user_ids(viewer)
        for c in credits:
            take = takes.get((c.owner_id, int(c.work))) if c.work.isdigit() else None
            p = next((p for p in (take.lineup if take else []) if p["id"] == c.part), None)
            # Naming the owner to somebody they blocked, or across the age wall, is the one thing a credit must not do.
            if p and c.owner_id not in hidden and (c.owner_id == viewer.pk or may_contact(viewer, c.owner)):
                rows.append(_row(take, p, c.owner.username))
    me = f"@{user.username}".lower()
    for take in TakeScore.objects.filter(user=user, app_key="songz").exclude(lineup=[]).order_by("-created_at")[:MAX_ROWS]:
        rows += [_row(take, p, user.username) for p in take.lineup if p["name"].lower() == me]
    return sorted(rows, key=lambda r: r["at"], reverse=True)[:MAX_ROWS]


def with_scores(rows):
    """Credit rows for the member who has to answer, with the number they are saying yes to."""
    rows = list(rows)
    ids = {int(r["work"]) for r in rows if r["app"] == "songz" and r["work"].isdigit()}
    takes = {(t.user.username, t.pk): t for t in TakeScore.objects.filter(pk__in=ids, app_key="songz").select_related("user")} if ids else {}
    for r in rows:
        if r["app"] != "songz":
            continue
        take = takes.get((r["owner"], int(r["work"]))) if r["work"].isdigit() else None
        p = next((p for p in (take.lineup if take else []) if p["id"] == r["part"]), None)
        r["score"] = _row(take, p, r["owner"]) if p else None
    return rows
