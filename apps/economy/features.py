"""Which tier opens which feature, in one table.

Gates were being written inline — vocalcoach.py hardcodes its own StatZ check —
so every new gated feature meant another hand-rolled 403 with its own wording,
and the client had no way to know what it could offer without guessing.

The client reads this from /api/economy/features/ and renders locks from it, so
a gate and the UI that advertises it can never disagree.
"""
from .models import TIER_DEBUG, TIER_FREE, TIER_PREMIUM, TIER_STATZ

# Highest last — membership is a ladder, and "at least" needs an order.
TIER_ORDER = [TIER_FREE, TIER_PREMIUM, TIER_STATZ, TIER_DEBUG]

FEATURES = {
    # The four that thread through every app, MCZ and OCC alike.
    #
    # LogZ is FREE and needs to stay that way. It was Premium, and being
    # Premium meant a member could not answer "did my referral pay?" or "what
    # took that ⚡" about their OWN account — which is the ladder rule's
    # "whether", not its "how much". The cross-pollination rule leans on it
    # too: a balance is supposed to lead back to the action that changed it,
    # and LogZ is the other side of that door.
    #
    # What a tier may sell here is depth, export or filters — how MUCH ledger,
    # never whether there is one. `test_logz` pins this from the other side.
    "logz": {
        "tier": TIER_FREE, "label": "LogZ", "emoji": "🪵",
        "blurb": "What Music ConnectZ did — every move you made and when.",
    },
    "tellz": {
        "tier": TIER_PREMIUM, "label": "TellZ", "emoji": "🗣️",
        "blurb": "What you input — every prompt and post you made, across any app or all of them.",
    },
    "incognito": {
        "tier": TIER_PREMIUM, "label": "Incognito", "emoji": "🕶️",
        "blurb": "Post without your name on it. Other members see \"Anonymous\"; the platform and its owner still know who wrote it.",
    },
    "suggestionz": {
        "tier": TIER_PREMIUM, "label": "SuggestionZ", "emoji": "💭",
        "blurb": "Proposes tasks and explains what, why and how — you decide whether it runs.",
    },
    # WishlistZ and ReWardZ (a ProfileZ child and a Lilith child). The wish list and the rewards are free; what Premium buys
    # is the platform doing the LOOKING (shop links per wish) and the PROPOSING (a goal per wish), and what StatZ buys is
    # Lilith doing it without being asked (statz_trial `reward_auto`). Nothing buys anything for the member: see wishlistz.py.
    "wishlist_buy": {
        "tier": TIER_PREMIUM, "label": "WishlistZ: where to buy", "emoji": "🛒",
        "blurb": "Shop links for every wish — Sweetwater, Guitar Center, Reverb, Thomann, Amazon, eBay — built from its name. No affiliate tag.",
    },
    "reward_suggest": {
        "tier": TIER_PREMIUM, "label": "ReWardZ suggestions", "emoji": "🎁",
        "blurb": "Lilith proposes a goal for each wish, sized to its price and your own pace, and says why — you decide whether to add it.",
    },
    "automationz": {
        "tier": TIER_STATZ, "label": "AutomationZ", "emoji": "🤖",
        "blurb": "Performs tasks without asking first and tells you in LogZ afterwards.",
    },
    # OCC.
    "gitz": {
        "tier": TIER_STATZ, "label": "GitZ", "emoji": "🐙",
        "blurb": "Git integration, synchronous with TaskZ — a commit is a task with a diff.",
    },
    "occ_cpp": {
        "tier": TIER_STATZ, "label": "C++ / Unreal", "emoji": "🎮",
        "blurb": "Build games in any language including C++. Unreal is StatZ-only.",
    },
    # Games ladder by HOW BIG, never whether (Corey's call): everybody builds a
    # basic game, Premium a medium one, StatZ an advanced one. occ_spec.GAME_LEVELS
    # says what each level holds; these are the tiers it reads.
    "occ_games": {
        "tier": TIER_FREE, "label": "Basic games", "emoji": "🕹️",
        "blurb": "One-screen games in Python, JavaScript or TypeScript.",
    },
    "occ_games_medium": {
        "tier": TIER_PREMIUM, "label": "Medium games", "emoji": "🎮",
        "blurb": "Levels, sprites, sound and saving, in any language except C++.",
    },
    # JournalZ. The diary itself is free and always will be — a paywall on
    # writing something down would make the app's most private surface its most
    # grasping one. What a tier buys is what you can DO with a year of entries
    # once you have one, which is a thing only a member who already kept the
    # habit has any use for.
    "journalz_lookback": {
        "tier": TIER_PREMIUM, "label": "On This Day", "emoji": "🕰️",
        "blurb": "This date in every year you've kept, side by side.",
    },
    "journalz_export": {
        "tier": TIER_PREMIUM, "label": "Journal export", "emoji": "📦",
        "blurb": "Your whole journal out as one file — Markdown or JSON, attachments listed.",
    },
    "pick_unlimited": {
        "tier": TIER_PREMIUM, "label": "PickConnectZ pins", "emoji": "📌",
        "blurb": "Pin as many features to the footer as you like. Free picks 2; AI fills the rest.",
    },
}


def rank(tier):
    try:
        return TIER_ORDER.index(tier)
    except ValueError:
        return 0


def required_tier(key):
    return (FEATURES.get(key) or {}).get("tier", TIER_FREE)


def can_use(tier, key):
    """True when `tier` opens `key`. Unknown features are open — a typo in a
    key should not silently lock a member out of something they paid for."""
    if key not in FEATURES:
        return True
    return rank(tier) >= rank(required_tier(key))


def gate_detail(key):
    """The 403 body. One wording for every gate, naming the tier and the app,
    so a member is never told 'upgrade' without being told to what or why."""
    f = FEATURES.get(key) or {}
    tier = f.get("tier", TIER_FREE)
    label = f.get("label", key)
    return {
        "detail": f"{label} is a {tier.title()} feature. Upgrade in MembershipZ to use it.",
        "feature": key,
        "required_tier": tier,
        "blurb": f.get("blurb", ""),
    }


def feature_map(tier):
    """Everything, with whether THIS member has it — the client renders locks
    from this rather than keeping its own copy of the tier rules."""
    return [
        {"key": k, "label": v["label"], "emoji": v["emoji"], "blurb": v["blurb"],
         "required_tier": v["tier"], "unlocked": can_use(tier, k)}
        for k, v in FEATURES.items()
    ]
