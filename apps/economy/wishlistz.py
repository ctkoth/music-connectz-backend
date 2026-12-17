"""WishlistZ: the music equipment, software and clothes a member wants — a ProfileZ child, private to its owner.

  * **A wish is a declaration, and it is the member's alone.** Nothing reads it as a measurement (no rating, price,
    rank or search moves because of what somebody wants) and nothing about it reaches another member: there is no
    visibility setting because there is no audience. If sharing a list is ever wanted, that is a new decision with its
    own default (and the privacy policy changes first), not a flag on this one.
  * **How many wishes is a volume, not a rung.** Free 12, Premium 24, StatZ 48 active at once: a wish list of three is
    not a list, so this sits beside the checklist's lines and the portfolio's links rather than on Corey's 3 / 6 / 12.
    A recommendation, Corey's to move. A wish marked got no longer counts, so getting one makes room; a member over the
    number keeps every wish and may edit, mark got and delete, and only a NEW one is refused.
  * **The tier buys WHERE to buy, never whether to want.** Every member keeps their own buy link per wish — it is
    their own text. Premium also gets a row of shop links per wish (`where_to_buy`) built from the wish's NAME and
    nothing else (never the note, the price, the member): a search on each shop, no affiliate tag, and said on screen.
    That is the same shape as LookZMaxZ's shop and the widget board — a capability on top of one everybody has.
  * **Every priced wish is checked against BudgetZ BEFORE it is bought.** `budgetz.afford` is read for each wish with a price,
    in its category (a wish's own, else the default for its kind — stands, storage and cables are "Gear", plugins "Software"),
    so the row says "$59 of $212 left this month, inside your Gear limit" or why not. It is a read: nothing is spent, reserved
    or moved. "I got it" can also LOG the price in BudgetZ as spent — only when the member ticks it, once per wish, as a line
    they could have typed (editable in full), because a financial record made behind somebody's back is not a convenience.
  * **Nothing buys anything.** No shop lets another program check out for a member without their card and their login,
    and this platform holds neither, so there is no "buy it for me". What StatZ automates is everything up to the
    checkout: Lilith can make the reward for a wish herself (rewardz.py). Putting a credential or a card behind a
    button is a decision that is the owner's, not this code's.
  * **A link is cleaned, never trusted.** A buy link is http or https with a real host and no embedded login; anything
    else is refused with a sentence rather than guessed at, because it is rendered as an anchor on the member's own
    screen. The shop search addresses are a closed list in this file; nothing the member types becomes one.
"""
from urllib.parse import quote_plus, urlparse

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import catalog as C
from .features import can_use
from .models import BudgetLine, BudgetLimit, WishItem, WishPrice, membership_for, notify

LIMITS = {"free": 12, "premium": 24, "statz": 48}
NAME_MAX = 80
NOTE_MAX = 200
LINK_MAX = 500
PRICE_MAX_CENTS = 10_000_000           # $100,000: a typo guard, not a tier

NOTE = ("Your wishlist is private: nobody else sees it, and nothing here moves a rating, a price or a rank. "
        "It pays nothing and costs nothing.")
BUY_NOTE = ("Shop links are a search on each shop for the wish's name, made when you look. We add no affiliate tag and "
            "earn nothing from them, and we can't buy for you: no shop lets another app check out without your card and "
            "login, and we keep neither.")
LOCKED_BUY = ("Where to buy is a Premium feature: a search on each shop for every wish, one tap away. Your own buy link on a "
              "wish is free, and so is the wish.")
NOT_YOURS = "No such wish."
KIND_KEYS = [k for k, _ in WishItem.KINDS]
KIND_LABELS = dict(WishItem.KINDS)

# Closed: nothing a member types becomes a search address. Each template has exactly one {q}. Written from the shops'
# own search pages as they stood when this was written and NOT clicked through from this build (the sandbox it was written
# in cannot reach them): if a shop moves its search, the link lands on its home page rather than anywhere unsafe.
MARKETS = [
    # Music and pro audio
    ("sweetwater", "Sweetwater", "https://www.sweetwater.com/store/search?s={q}"),
    ("guitarcenter", "Guitar Center", "https://www.guitarcenter.com/search?typeAheadTerm={q}"),
    ("reverb", "Reverb · new & used", "https://reverb.com/marketplace?query={q}"),
    ("thomann", "Thomann", "https://www.thomann.de/intl/search_dir.html?sw={q}"),
    ("samash", "Sam Ash", "https://www.samash.com/catalogsearch/result/?q={q}"),
    ("zzounds", "zZounds", "https://www.zzounds.com/search?q={q}"),
    ("musiciansfriend", "Musician's Friend", "https://www.musiciansfriend.com/search?typeAheadTerm={q}"),
    ("americanmusical", "American Musical Supply", "https://www.americanmusical.com/search?q={q}"),
    ("musicarts", "Music & Arts", "https://www.musicarts.com/search?q={q}"),
    ("perfectcircuit", "Perfect Circuit", "https://www.perfectcircuit.com/catalogsearch/result/?q={q}"),
    ("fullcompass", "Full Compass", "https://www.fullcompass.com/search?q={q}"),
    ("andertons", "Andertons (UK)", "https://www.andertons.co.uk/search?q={q}"),
    ("gear4music", "Gear4music", "https://www.gear4music.com/en/search?q={q}"),
    ("longmcquade", "Long & McQuade (Canada)", "https://www.long-mcquade.com/search/?q={q}"),
    # Cameras, screens and computers
    ("bhphoto", "B&H Photo", "https://www.bhphotovideo.com/c/search?q={q}"),
    ("adorama", "Adorama", "https://www.adorama.com/l/?searchinfo={q}"),
    ("bestbuy", "Best Buy", "https://www.bestbuy.com/site/searchpage.jsp?st={q}"),
    ("newegg", "Newegg", "https://www.newegg.com/p/pl?d={q}"),
    # Software, plugins and sample packs
    ("pluginboutique", "Plugin Boutique", "https://www.pluginboutique.com/search?q={q}"),
    ("nativeinstruments", "Native Instruments", "https://www.native-instruments.com/en/search/?q={q}"),
    ("loopmasters", "Loopmasters", "https://www.loopmasters.com/search?q={q}"),
    ("adsr", "ADSR Sounds", "https://www.adsrsounds.com/?s={q}"),
    ("audioplugindeals", "Audio Plugin Deals", "https://audioplugin.deals/?s={q}"),
    # Everything shops
    ("amazon", "Amazon", "https://www.amazon.com/s?k={q}"),
    ("ebay", "eBay", "https://www.ebay.com/sch/i.html?_nkw={q}"),
    ("walmart", "Walmart", "https://www.walmart.com/search?q={q}"),
    ("target", "Target", "https://www.target.com/s?searchTerm={q}"),
    ("googleshopping", "Google Shopping · compares shops", "https://www.google.com/search?tbm=shop&q={q}"),
    ("etsy", "Etsy", "https://www.etsy.com/search?q={q}"),
    ("aliexpress", "AliExpress", "https://www.aliexpress.com/wholesale?SearchText={q}"),
    ("costco", "Costco", "https://www.costco.com/CatalogSearch?keyword={q}"),
    # Second-hand
    ("fbmarketplace", "Facebook Marketplace", "https://www.facebook.com/marketplace/search?query={q}"),
    ("offerup", "OfferUp", "https://offerup.com/search?q={q}"),
    ("depop", "Depop", "https://www.depop.com/search/?q={q}"),
    ("poshmark", "Poshmark", "https://poshmark.com/search?query={q}"),
    ("thredup", "ThredUp", "https://www.thredup.com/products?search={q}"),
    # Clothes
    ("nike", "Nike", "https://www.nike.com/w?q={q}"),
    ("adidas", "Adidas", "https://www.adidas.com/us/search?q={q}"),
    ("uniqlo", "Uniqlo", "https://www.uniqlo.com/us/en/search?q={q}"),
    ("hm", "H&M", "https://www2.hm.com/en_us/search-results.html?q={q}"),
    ("zara", "Zara", "https://www.zara.com/us/en/search?searchTerm={q}"),
    ("asos", "ASOS", "https://www.asos.com/us/search/?q={q}"),
    ("nordstrom", "Nordstrom", "https://www.nordstrom.com/sr?keyword={q}"),
    ("urbanoutfitters", "Urban Outfitters", "https://www.urbanoutfitters.com/search?q={q}"),
    ("hottopic", "Hot Topic", "https://www.hottopic.com/search?q={q}"),
    # Stands, shelving and storage
    ("homedepot", "Home Depot", "https://www.homedepot.com/s/{q}"),
    ("lowes", "Lowe's", "https://www.lowes.com/search?searchTerm={q}"),
    ("ikea", "IKEA", "https://www.ikea.com/us/en/search/?q={q}"),
    ("containerstore", "The Container Store", "https://www.containerstore.com/s?q={q}"),
    ("wayfair", "Wayfair", "https://www.wayfair.com/keyword.php?keyword={q}"),
]
_MARKET = {k: (label, tpl) for k, label, tpl in MARKETS}
_MUSIC = ["sweetwater", "guitarcenter", "reverb", "thomann", "samash", "zzounds", "musiciansfriend", "americanmusical",
          "musicarts", "perfectcircuit", "fullcompass", "andertons", "gear4music", "longmcquade"]
_GENERAL = ["amazon", "ebay", "googleshopping", "walmart", "target", "etsy", "aliexpress", "costco"]
_USED = ["fbmarketplace", "offerup"]
_CLOTHES = ["nike", "adidas", "uniqlo", "hm", "zara", "asos", "nordstrom", "urbanoutfitters", "hottopic", "depop", "poshmark", "thredup"]
_SOFTWARE = ["pluginboutique", "nativeinstruments", "loopmasters", "adsr", "audioplugindeals"]
_ELECTRONICS = ["bhphoto", "adorama", "bestbuy", "newegg"]
_STORAGE = ["ikea", "containerstore", "homedepot", "lowes", "wayfair"]
# Corey's first six, in his order: the shops most members will want first. They lead every list they suit.
TOP = ["sweetwater", "bhphoto", "amazon", "walmart", "ebay", "newegg"]


def _pin(front, rest):
    """`front` first, then the rest in order, no shop twice."""
    return list(dict.fromkeys(list(front) + list(rest)))


# A plugin is not on Reverb's shelves and a hoodie is not on Sweetwater's: each kind searches the shops that carry it,
# most likely first, with TOP pinned where it suits. Fifty shops in all, none of them an affiliate: the screens show the
# first few and fold the rest.
KIND_MARKETS = {
    "instrument": _pin(TOP, _MUSIC + _GENERAL[:3] + _USED + _ELECTRONICS[:2] + _GENERAL[3:]),
    "gear": _pin(TOP, _MUSIC + _ELECTRONICS + _GENERAL + _USED),
    "accessory": _pin(TOP, _MUSIC[:6] + _STORAGE + _GENERAL + _MUSIC[6:] + _ELECTRONICS + _USED),
    "software": _pin(["sweetwater", "bhphoto", "amazon"], _SOFTWARE + ["thomann", "musiciansfriend", "googleshopping"]),
    "merch": _pin(["amazon", "walmart", "ebay"], _CLOTHES[:9] + _GENERAL[:4] + ["etsy"] + _CLOTHES[9:] + ["aliexpress", "fbmarketplace"]),
    "other": _pin(["amazon", "walmart", "ebay", "newegg"], _GENERAL + _USED + _ELECTRONICS[2:] + _STORAGE[:2]),
}


# Where a wish's price is checked in BudgetZ when the member has not said. BudgetZ's own default categories.
CATEGORY_FOR_KIND = {"instrument": "Gear", "gear": "Gear", "accessory": "Gear", "software": "Software",
                     "merch": "Other", "other": "Other"}
CATEGORY_MAX = 40


def category_of(w):
    return w.budget_category or CATEGORY_FOR_KIND.get(w.kind, "Other")


def categories(user):
    """The categories a wish may be checked in: BudgetZ's defaults plus any the member made a limit for."""
    from .budgetz import DEFAULT_CATEGORIES
    own = BudgetLimit.objects.filter(user=user).values_list("category", flat=True)
    return list(dict.fromkeys(list(DEFAULT_CATEGORIES) + list(own)))


def verdicts(user, rows):
    """{wish id: BudgetZ's go-ahead} for every un-got wish with a price — one budget read for all of them. Spends nothing."""
    todo = [w for w in rows if not w.got_at and w.price_cents]
    if not todo:
        return {}
    try:
        from . import budgetz
        month = budgetz.summary(user, budgetz._month(None))
        return {w.pk: budgetz.afford(user, w.price_cents, category_of(w), month_data=month) for w in todo}
    except Exception:
        return {}                      # a budget that cannot be read is no verdict, never a wrong one


def limit_for(tier):
    return LIMITS.get((tier or "free").lower())


def active_count(user):
    return WishItem.objects.filter(user=user, got_at__isnull=True).count()


def full(user, tier):
    cap = limit_for(tier)
    if cap is not None and active_count(user) >= cap:
        more = C.higher_tiers_keep(limit_for, tier, "keeps", " wishes")
        return (f"{cap} wishes is the most your plan keeps at once. Every one you have stays; mark one as got or delete "
                f"one to make room." + (f" {more}." if more else ""))
    return None


def clean_buy_link(raw):
    """An http(s) address with a real host and no embedded login, or "" for blank. ValueError with the sentence otherwise."""
    url = str(raw or "").strip()
    if not url:
        return ""
    if len(url) > LINK_MAX:
        raise ValueError(f"A buy link is {LINK_MAX} characters at most.")
    if "://" not in url:
        url = "https://" + url                     # what people type is "sweetwater.com/…", so it is completed
    try:
        u = urlparse(url)
        host = (u.hostname or "").lower()
    except ValueError:
        raise ValueError("That doesn't look like a web link.")
    if u.scheme not in ("http", "https") or not host or "." not in host or u.username or u.password:
        raise ValueError("A buy link has to be a web address (https://…) with no login in it.")
    if any(c in url for c in (" ", "\n", "\r", "\t", "<", ">", '"')):
        raise ValueError("That doesn't look like a web link.")
    return url


def where_to_buy(name, kind):
    """[{key, label, url}] — the shops that carry this kind of thing, searched for this name."""
    q = quote_plus(" ".join(str(name or "").split())[:NAME_MAX])
    keys = KIND_MARKETS.get(kind) or KIND_MARKETS["other"]
    return [{"key": k, "label": _MARKET[k][0], "url": _MARKET[k][1].format(q=q)} for k in keys]


def _cents(raw):
    if raw in (None, ""):
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        raise ValueError("A price is a whole number of cents.")
    try:
        n = int(raw)
    except (TypeError, ValueError):
        raise ValueError("A price is a whole number of cents.")
    if n < 0 or n > PRICE_MAX_CENTS:
        raise ValueError("A price has to be between $0 and $100,000.")
    return n


def _clean(d, item=None, user=None):
    """The validated fields in a request. Refuses, never trims: a wish name cut short without a word is a different wish."""
    out = {}
    if item is None or "name" in d:
        name = " ".join(str(d.get("name") or "").split())
        if not name:
            raise ValueError("Say what you want.")
        if len(name) > NAME_MAX:
            raise ValueError(f"A wish is {NAME_MAX} characters at most.")
        out["name"] = name
    if "kind" in d:
        kind = str(d.get("kind") or "").strip().lower()
        if kind not in KIND_KEYS:
            raise ValueError("Pick one of: " + ", ".join(KIND_LABELS[k] for k in KIND_KEYS) + ".")
        out["kind"] = kind
    if "note" in d:
        note = " ".join(str(d.get("note") or "").split())
        if len(note) > NOTE_MAX:
            raise ValueError(f"A note is {NOTE_MAX} characters at most.")
        out["note"] = note
    if "link" in d:
        out["link"] = clean_buy_link(d.get("link"))
    if "skill" in d:
        out["skill_auto"] = False                  # the member's own say replaces StatZ's
        sk = " ".join(str(d.get("skill") or "").split())[:60]
        if sk:
            from .postz import declared_skill_names
            if sk not in declared_skill_names(user):
                raise ValueError("That isn't one of the skills on your profile — add it in PersonaZ first.")
        out["skill"] = sk
    if "skill_asked" in d:
        out["skill_asked"] = d.get("skill_asked") in (True, "true", "1", 1)
    if "target_cents" in d:
        out["target_cents"] = _cents(d.get("target_cents"))
    if "price_cents" in d:
        out["price_cents"] = _cents(d.get("price_cents"))
    if "budget_category" in d:
        cat = " ".join(str(d.get("budget_category") or "").split())
        if len(cat) > CATEGORY_MAX:
            raise ValueError(f"A category is {CATEGORY_MAX} characters at most.")
        out["budget_category"] = cat
    return out


def item_dict(w, buy_allowed, reward=None, budget=None, projection=None, ask=None):
    return {
        "budget_category": category_of(w), "budget_category_set": bool(w.budget_category), "budget": budget,
        "id": w.pk, "name": w.name, "kind": w.kind, "kind_label": KIND_LABELS.get(w.kind, ""), "note": w.note,
        "link": w.link, "price_cents": w.price_cents, "target_cents": w.target_cents, "got": bool(w.got_at),
        "watch": watch_of(w), "skill": w.skill, "projection": projection if not w.got_at else None,
        "skill_ask": ask if not w.got_at and not w.skill and not w.skill_asked else None,
        "skill_auto": ({"because": (suggest_skills(w.name, w.kind, w.note, {w.skill}) or [{}])[0].get("because", "")}
                       if w.skill and w.skill_auto else None),
        "got_at": w.got_at.isoformat() if w.got_at else None, "created_at": w.created_at.isoformat(),
        # Premium: the shops, built now from the name. Not stored, so a shop that moves is fixed in one place.
        "where_to_buy": where_to_buy(w.name, w.kind) if buy_allowed else [],
        "reward": reward,
        "open_in": {"tab": "rewardz", "target": "rewardz-new"} if not w.got_at and not reward else
                   ({"tab": "rewardz", "target": f"rewardz-{reward['id']}"} if reward else None),
    }


PRICE_NOTE = ("Prices here are ones YOU saw and typed in, with the shop. Nothing is looked up for you: Music ConnectZ does not "
              "read shops' prices, so a number here is never presented as a live quote. Set a target and you are told when one "
              "you log is at or under it.")
WATCH_KEEP = 8                 # prices served per wish: the picture of where it has been, not a database dump


def watch_of(w):
    """What the price log says about one wish — from the rows, never stored. None-safe: no prices is a state, not a zero."""
    rows = list(w.prices.all()[:WATCH_KEEP]) if w.pk else []
    low = min((r.price_cents for r in rows), default=None)
    last = rows[0] if rows else None
    return {
        "prices": [{"id": r.pk, "price_cents": r.price_cents, "shop": r.shop, "at": r.seen_at.isoformat()} for r in rows],
        "last_cents": last.price_cents if last else None, "lowest_cents": low,
        "at_target": bool(last and w.target_cents and last.price_cents <= w.target_cents),
        "note": PRICE_NOTE,
    }


def log_price(user, w, cents, shop=""):
    """Record a price the member saw. Tells them (once, here) when it is at or under their target. Never changes the wish's
    own price or buys anything; the member decides whether to adopt it."""
    shop = " ".join(str(shop or "").split())[:40]
    row = WishPrice.objects.create(wish=w, price_cents=cents, shop=shop)
    hit = bool(w.target_cents and cents <= w.target_cents and not w.got_at)
    if hit:
        try:
            notify(user, "system", f"🏷️ {w.name}: {shop or 'a shop'} at ${cents/100:,.2f} — at or under your ${w.target_cents/100:,.2f}.",
                   item_id="wishlistz")
        except Exception:
            pass                       # a notice must never undo the log
    return row, hit


# --- "Is it for this skill?" ------------------------------------------------------------------------------------------------
# A suggestion with its reason, never a tie made for the member (the same line interestz draws for strengths): the member says
# yes or no, and a no is remembered. WHAT a thing is for is a written rule below — a closed list a person can read and argue with,
# not a model guessing from a product name — and the answer is only ever one of the skills already on the member's profile.
# A thing the rules do not recognise is not asked about: no suggestion beats a wrong one.
SKILL_NOTE = ("Suggested from what the item is, and only from the skills on your profile. Saying yes only lets the coach-score "
              "line below work; it changes no rating and costs nothing.")
COACH_LABEL = {"singz": "SingZ", "rapz": "RapZ", "guitarz": "GuitarZ", "bassz": "BassZ", "keyz": "KeyZ", "drumz": "DrumZ",
               "violinz": "ViolinZ", "producez": "ProduceZ"}
# (words that name it, the coaches that listen to what it is used for, words that rule it out). Whole words only, plural allowed.
GEAR_COACH = [
    (("microphone", "mic", "pop filter", "preamp", "vocal booth", "lavalier"), ("singz", "rapz"), ()),
    (("guitar", "ukulele", "capo", "fretboard", "pedalboard", "guitar pedal", "overdrive", "distortion"), ("guitarz",), ("bass",)),
    (("pedal",), ("guitarz",), ("sustain", "piano", "keyboard", "kick", "drum", "bass")),
    (("bass guitar", "bass amp", "bass strings", "bass"), ("bassz",), ("trap", "traps", "panel", "panels", "treatment", "drop")),
    (("keyboard", "piano", "synth", "synthesizer", "sustain pedal", "midi keyboard"), ("keyz", "producez"), ()),
    (("drum", "drums", "snare", "cymbal", "hi-hat", "hihat", "drumstick", "drumsticks", "kick pedal"), ("drumz",), ()),
    (("violin", "viola", "fiddle", "rosin", "chin rest"), ("violinz",), ()),
    (("daw", "plugin", "sample pack", "drum machine", "midi controller", "studio monitor", "studio monitors"), ("producez",), ()),
]


def _has_word(text, phrase):
    import re
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"s?(?![a-z0-9])", text) is not None


def suggest_skills(name, kind, note, declared):
    """[{skill, coach, label, because}] — the member's OWN skills this item is for, best first, at most two. Empty when the
    rules don't recognise the item or the member has no skill the coach for it scores."""
    import re
    from .royaltyfactor import coach_skill_key
    text = " ".join(str(name or "").lower().split())
    hits = []                                       # (coach, the word that named it)
    for words, coaches, unless in GEAR_COACH:
        if any(_has_word(text, u) for u in unless):
            continue
        word = next((x for x in sorted(words, key=len, reverse=True) if _has_word(text, x)), None)
        if word:
            hits += [(c, f"a {word}") for c in coaches if c not in [h[0] for h in hits]]
    m = re.match(r"Suggested by the (\w+) coach", str(note or ""))
    if m and m.group(1) in COACH_LABEL and m.group(1) not in [h[0] for h in hits]:
        hits.insert(0, (m.group(1), None))          # the coach's own suggestion: its reason is the coach
    out = []
    for coach, word in hits:
        for sk in sorted(declared):
            if coach_skill_key(sk) == coach and sk not in [o["skill"] for o in out]:
                label = COACH_LABEL[coach]
                because = (f"Your {label} coach suggested it." if word is None else
                           f"{word[0].upper() + word[1:]} is used for {sk}, and your {label} coach scores that skill.")
                out.append({"skill": sk, "coach": coach, "label": label, "because": because})
    return out[:2]


SKILL_AUTO_LOCKED = ("On StatZ, a wish or a piece of gear is tied to the skill it is for by itself, when the rules point at exactly "
                     "one of your skills. Without StatZ you are asked, and a yes ties it.")
SKILL_AUTO_WHAT = ("StatZ ties a wish or a piece of gear to a skill of yours when the rules point at exactly one, and says why on "
                   "the item. Two possible skills (Singer and Rapper, say) are still asked, never picked. You can untie one: it "
                   "stays untied. It changes no rating and spends nothing.")


def skill_auto_allowed(user):
    from .statz_trial import has_statz
    return has_statz(user)


def skill_auto_on(user):
    from .models import LilithAuto
    row = LilithAuto.objects.filter(user=user).first()
    return True if row is None else row.skills_on


def skill_auto_state(user):
    ok = skill_auto_allowed(user)
    return {"allowed": ok, "on": skill_auto_on(user), "what": SKILL_AUTO_WHAT, "locked": "" if ok else SKILL_AUTO_LOCKED}


def auto_tie_wishes(user, rows, declared):
    """StatZ: tie each unanswered wish to its ONE clear skill. Marks it answered, so an untie stays untied. Never raises."""
    try:
        if not declared or not skill_auto_allowed(user) or not skill_auto_on(user):
            return
        for w in rows:
            if w.got_at or w.skill or w.skill_asked:
                continue
            s = suggest_skills(w.name, w.kind, w.note, declared)
            if len(s) == 1:
                w.skill, w.skill_asked, w.skill_auto = s[0]["skill"], True, True
                w.save(update_fields=["skill", "skill_asked", "skill_auto"])
    except Exception:
        pass


def auto_tie_gear(user):
    """The same for pieces of gear with no skills and no answer yet. Never raises."""
    try:
        from .models import profile_for
        from .postz import declared_skill_names
        from .social import clean_inventory
        declared = declared_skill_names(user)
        if not declared or not skill_auto_allowed(user) or not skill_auto_on(user):
            return
        p = profile_for(user)
        inv = [dict(x) for x in (p.inventory or []) if isinstance(x, dict)]
        changed = False
        for x in inv:
            if x.get("skills") or x.get("skills_asked") or not x.get("name"):
                continue
            s = suggest_skills(x["name"], x.get("kind"), "", declared)
            if len(s) == 1:
                x["skills"], x["skills_asked"], x["skills_auto"] = [s[0]["skill"]], True, True
                changed = True
        if changed:
            p.inventory = clean_inventory(inv)
            p.save(update_fields=["inventory", "updated_at"])
    except Exception:
        pass


def serve(user):
    from . import rewardz
    rewardz.run_auto(user)             # StatZ: a wish added a minute ago already has its reward (it says so on the row)
    tier = membership_for(user).tier
    buy = can_use(tier, "wishlist_buy")
    rows = list(WishItem.objects.filter(user=user).prefetch_related("prices"))
    budget = verdicts(user, rows)
    rewards = rewardz.open_by_wish(user, [w.pk for w in rows])
    cap = limit_for(tier)
    from .equipmentz import projection_for
    proj = projection_for(user, {w.skill for w in rows if w.skill and not w.got_at})
    from .postz import declared_skill_names
    declared = declared_skill_names(user)
    auto_tie_wishes(user, rows, declared)
    return {
        "skill_auto_state": skill_auto_state(user),
        "skills": sorted(declared),
        "skill_note": SKILL_NOTE,
        "items": [item_dict(w, buy, rewards.get(w.pk), budget.get(w.pk), proj.get(w.skill),
                            ask=(suggest_skills(w.name, w.kind, w.note, declared) or None)
                            if declared and not w.got_at and not w.skill and not w.skill_asked else None)
                  for w in rows],
        "categories": categories(user),
        "budget_note": ("BudgetZ checks each wish's price against this month before you buy it — what's left, and your limit for its "
                        "category. It only reads: nothing is spent or set aside. Tick \"log it\" when you get one and it is added "
                        "to BudgetZ as spent."),
        "kinds": [{"key": k, "label": l} for k, l in WishItem.KINDS],
        "limit": cap, "used": sum(1 for w in rows if not w.got_at),
        "next": C.higher_tiers_keep(limit_for, tier, "keeps", " wishes"),
        "note": NOTE, "cost": "Free — a wish costs nothing and pays nothing.",
        "buy": {"allowed": buy, "note": BUY_NOTE,
                "locked": "" if buy else LOCKED_BUY,
                "markets": [{"key": k, "label": l} for k, l, _ in MARKETS]},
        "auto": {"on_statz": True, "note": ("On StatZ, Lilith makes a reward goal for each of your wishes herself — sized to its "
                                            "price — and tells you when you've earned one. She can't buy it for you: no shop "
                                            "lets another app check out without your card and login."),
                 "tab": "rewardz", "target": "rewardz-auto"},
        "rewards_tab": {"tab": "rewardz", "target": "rewardz-new"},
        "budget_tab": {"tab": "budgetz", "target": ""},
    }


class WishlistView(APIView):
    """GET / POST /api/economy/wishlistz/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(serve(request.user))

    def post(self, request):
        tier = membership_for(request.user).tier
        try:
            data = _clean(request.data, user=request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        why = full(request.user, tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        w = WishItem.objects.create(user=request.user, **data)
        return Response(item_dict(w, can_use(tier, "wishlist_buy")), status=status.HTTP_201_CREATED)


def _log_spend(w):
    """Add the wish's price to BudgetZ as spent today, once. Returns what happened, in words — never raises into the save."""
    import datetime as dt
    from .budgetz import MAX_LINES_PER_MONTH
    if not w.price_cents:
        return {"logged": False, "reason": "It has no price, so there is nothing to log."}
    ext = f"wish:{w.pk}"
    if BudgetLine.objects.filter(user=w.user, ext_id=ext).exists():
        return {"logged": False, "reason": "It's already in BudgetZ."}
    today = dt.date.today()
    first = today.replace(day=1)
    nxt = dt.date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    if BudgetLine.objects.filter(user=w.user, on__gte=first, on__lt=nxt).count() >= MAX_LINES_PER_MONTH:
        return {"logged": False, "reason": f"This month in BudgetZ holds {MAX_LINES_PER_MONTH} lines already."}
    BudgetLine.objects.create(user=w.user, kind="expense", category=category_of(w), amount_cents=w.price_cents, on=today,
                              note=f"WishlistZ: {w.name}"[:120], source="manual", ext_id=ext)
    return {"logged": True, "category": category_of(w), "amount_cents": w.price_cents,
            "reason": f"Added ${w.price_cents / 100:,.2f} to BudgetZ as spent, in {category_of(w)}."}


class WishDetailView(APIView):
    """PATCH / DELETE /api/economy/wishlistz/<id>/ — edit, mark got (or not), delete."""
    permission_classes = [IsAuthenticated]

    def _own(self, request, pk):
        return WishItem.objects.filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        w = self._own(request, pk)
        if not w:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        d = request.data
        tier = membership_for(request.user).tier
        try:
            data = _clean(d, w, user=request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        for k, v in data.items():
            setattr(w, k, v)
        logged = None
        if "got" in d:
            if d["got"] in (True, "true", "1", 1):
                first = not w.got_at
                w.got_at = w.got_at or timezone.now()
                if first and d.get("log_spend") in (True, "true", "1", 1):
                    logged = _log_spend(w)
            elif w.got_at:
                # Taking a "got" back puts it on the list again, so it has to fit under the number like a new wish.
                why = full(request.user, tier)
                if why:
                    return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
                w.got_at = None
        w.save()
        out = item_dict(w, can_use(tier, "wishlist_buy"))
        if logged is not None:
            out["budget_logged"] = logged
        return Response(out)

    def delete(self, request, pk):
        w = self._own(request, pk)
        if not w:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        # A reward that points at it keeps its goal and title (SET_NULL); only the link to the wish goes. Lilith must not
        # make another for a wish somebody threw away, but the wish is gone with it, so nothing is left to remember.
        w.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class WishPriceView(APIView):
    """POST /api/economy/wishlistz/<id>/price/ {price_cents, shop?} — log a price you saw. Free; changes nothing else."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        w = WishItem.objects.filter(pk=pk, user=request.user).first()
        if not w:
            return Response({"detail": NOT_YOURS}, status=status.HTTP_404_NOT_FOUND)
        try:
            cents = _cents(request.data.get("price_cents"))
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if not cents:
            return Response({"detail": "Say what price you saw."}, status=status.HTTP_400_BAD_REQUEST)
        row, hit = log_price(request.user, w, cents, request.data.get("shop"))
        w = WishItem.objects.prefetch_related("prices").get(pk=w.pk)
        # What BudgetZ says about THIS price, before they decide to buy at it. A read.
        budget = verdicts(request.user, [_with_price(w, cents)]).get(w.pk)
        return Response({"hit": hit, "budget": budget, "item": item_dict(w, can_use(membership_for(request.user).tier, "wishlist_buy"))},
                        status=status.HTTP_201_CREATED)


def _with_price(w, cents):
    """A throwaway copy of the wish at the price just seen, so BudgetZ can be asked about it. Never saved."""
    c = WishItem(pk=w.pk, user_id=w.user_id, name=w.name, kind=w.kind, budget_category=w.budget_category, price_cents=cents)
    return c


class WishPriceDetailView(APIView):
    """DELETE /api/economy/wishlistz/<id>/price/<price_id>/ — take back a price you logged wrong."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, price_id):
        n, _ = WishPrice.objects.filter(pk=price_id, wish_id=pk, wish__user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT if n else status.HTTP_404_NOT_FOUND)


# Which kind of wish a coach's advice category is. Closed: a category not here becomes "gear".
COACH_KIND = {"microphone": "gear", "interface_preamp": "gear", "monitoring": "gear", "room": "accessory",
              "eq": "software", "compression": "software", "deessing": "software", "reverb_delay": "software",
              "gain_staging": "gear", "limiter_loudness": "software", "format_dither": "software", "other": "gear"}
COACH_NOTE = ("A coach's gear advice is its read of ONE take, from what it heard — a suggestion with its reason, not a "
              "need. Adding one puts a name on your WishlistZ and nothing else: no price, no purchase.")


class WishFromCoachView(APIView):
    """POST /api/economy/wishlistz/from-coach/ {take_id, item, product} — put a product the coach suggested on the list.

    The name is read from the take's own stored gear advice (indexes, never text from the request), so a client cannot
    put words in the coach's mouth. Free; costs nothing and spends nothing."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .models import TakeScore
        d = request.data
        try:
            tid, ii, pi = int(d.get("take_id")), int(d.get("item")), int(d.get("product"))
        except (TypeError, ValueError):
            return Response({"detail": "Say which take, item and product."}, status=status.HTTP_400_BAD_REQUEST)
        take = TakeScore.everything.filter(pk=tid, user=request.user).first()
        items = ((take.upgrades or {}).get("items") or []) if take else []
        try:
            it = items[ii]
            name = it["products"][pi]["name"]
        except (IndexError, KeyError, TypeError):
            return Response({"detail": "That suggestion isn't there."}, status=status.HTTP_404_NOT_FOUND)
        name = " ".join(str(name).split())[:NAME_MAX]
        have = WishItem.objects.filter(user=request.user, got_at__isnull=True, name__iexact=name).first()
        if have:
            return Response({"already": True, "item": item_dict(have, False), "detail": "That's already on your list."})
        tier = membership_for(request.user).tier
        why = full(request.user, tier)
        if why:
            return Response({"detail": why, "at_limit": True}, status=status.HTTP_402_PAYMENT_REQUIRED)
        note = f"Suggested by the {take.app_key} coach — {it.get('heading') or it.get('category')}"[:200]
        w = WishItem.objects.create(user=request.user, name=name, kind=COACH_KIND.get(it.get("category"), "gear"), note=note)
        return Response({"already": False, "item": item_dict(w, can_use(tier, "wishlist_buy"))}, status=status.HTTP_201_CREATED)


class WishSkillSuggestView(APIView):
    """GET /api/economy/wishlistz/suggest-skill/?name=&kind= — which of YOUR skills a thing is for, with the reason, so the add
    form can ask "is it for this skill?" as the name is typed. Reads the rule table; stores nothing; free."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .postz import declared_skill_names
        name = " ".join(str(request.query_params.get("name") or "").split())[:NAME_MAX]
        sug = suggest_skills(name, request.query_params.get("kind"), "", declared_skill_names(request.user)) if name else []
        return Response({"suggestions": sug, "note": SKILL_NOTE})


class SkillAutoView(APIView):
    """POST /api/economy/wishlistz/skill-auto/ {on} — StatZ's automatic skill ties, on or off. Off always works; on needs StatZ."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .models import LilithAuto
        on = bool((request.data or {}).get("on"))
        if on and not skill_auto_allowed(request.user):
            return Response({"detail": SKILL_AUTO_LOCKED, **skill_auto_state(request.user)}, status=status.HTTP_403_FORBIDDEN)
        LilithAuto.objects.update_or_create(user=request.user, defaults={"skills_on": on})
        return Response(skill_auto_state(request.user))
