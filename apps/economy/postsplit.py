"""Who a post's earnings go to, and in what shares.

A post made by several members belongs to all of them, so its earnings are
split among them rather than paid to whoever pressed Post. The rule is the
one CollabZ already uses for the deal the post came out of, so a post and
its deal can never disagree about who did what:

  * from a CollabZ deal — by each contributor's rating on that deal, once
    RATING_SPLIT_MIN_RATERS people outside the deal have rated; until then by
    the deal's agreed worth
  * credited contributors, no deal — by each person's RATING in the skill they brought to the post (Corey: Collab
    and Socialize both split by rating), once at least one of them has a rating that counts; a credited person with
    none yet counts at the pivot (5), neutral and neither punished nor favoured. Equal shares only when nobody
    credited has a rating that counts yet, because there is nothing to weigh by
  * nobody else credited — all to the author

Shares always sum to exactly the amount; the rounding remainder goes to the
largest share.
"""
from django.contrib.auth import get_user_model


def _weights(post):
    names = [c.get("username") for c in (post.contributors or [])
             if isinstance(c, dict) and c.get("username")]
    if post.author.username not in names:
        names.insert(0, post.author.username)
    if len(names) <= 1:
        return {post.author.username: 1.0}, "solo"

    deal = post.source_deal
    if deal is not None:
        from .collab import rating_split
        parts, snap = rating_split(deal)
        if snap.get("applied"):
            w = {p["username"]: float(p.get("receives_cents") or 0) for p in parts}
            how = "rating"
        else:
            w = {p.get("username"): float(p.get("worth_cents") or p.get("receives_cents") or 0)
                 for p in deal.participants}
            how = "worth"
        w = {u: v for u, v in w.items() if u in names and v > 0}
        if w:
            return w, how
    by_rating = _rating_weights(post, names)
    if by_rating:
        return by_rating, "rating"
    return {u: 1.0 for u in names}, "equal"


def _rating_weights(post, names):
    """{username: weight} from each credited person's counted rating, or {} when nobody has one.

    A split of the SAME pot, never new money: the shares still sum to the amount, the stronger rating takes the larger
    share, and no haircut is applied on top (a rating share has already been moved by the rating, and moving it twice is
    the double-count the deal's own rated split avoids). Unrated counts at the pivot, so a new member credited beside a
    well-rated one is not paid nothing for not being rated yet."""
    from . import royaltyfactor as rf
    users = {u.username: u for u in get_user_model().objects.filter(username__in=list(names))}
    rated = {}
    for name in names:
        user = users.get(name)
        r = rf.counted_skill_rating(post, user) if user is not None else None
        if r is not None and r > 0:
            rated[name] = float(r)
    if not rated:
        return {}
    return {name: rated.get(name, float(rf.PIVOT)) for name in names}


# How a split is worded for the person about to pay into it, and for the people credited on it. Said before the money
# moves (the cost/gain rule), and read from here so no screen retypes the rule.
BASIS_NOTE = {
    "rating": ("Split by rating: each person's share follows how others rated what they brought. Somebody not rated "
               "yet counts as a 5, so a new member is neither paid nothing nor put ahead."),
    "worth": "Split on the deal's agreed worth, until enough people outside the deal have rated each contribution.",
    "equal": "Shared equally, because nobody credited has a rating that counts yet.",
}


def basis_note(shares):
    """The sentence for how `shares` (what post_shares returned) were split; empty for a solo post or a mixed answer."""
    bases = {b for _u, _c, b in shares}
    return BASIS_NOTE.get(next(iter(bases)), "") if len(bases) == 1 else ""


def post_shares(post, cents):
    """[(user, cents, basis)] summing to `cents`."""
    cents = int(cents or 0)
    weights, how = _weights(post)
    users = {u.username: u for u in get_user_model().objects.filter(username__in=list(weights))}
    weights = {u: w for u, w in weights.items() if u in users}
    if not weights or cents <= 0:
        return [(post.author, cents, "solo")]
    total = sum(weights.values())
    order = sorted(weights, key=lambda u: weights[u])
    out, handed = [], 0
    for i, u in enumerate(order):
        share = cents - handed if i == len(order) - 1 else int(cents * weights[u] / total)
        handed += share if i < len(order) - 1 else 0
        out.append((users[u], share, how))
    return out
