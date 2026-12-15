"""Incognito: post without your name on it (Premium).

What it is, said as exactly as the code can keep it:

* Other members see "Anonymous" in place of the author. The SERVER still knows
  who wrote it: moderation, reports, blocks and account deletion all need that,
  and the platform owner can act on an anonymous post like any other. It is
  anonymity from other members, not from the platform.
* **It fails closed.** An anonymous post is not in `Post.objects` (see
  `models.VisiblePostManager`), so a screen, export, share card, search or sweep
  nobody audited cannot show it. The places that must see it use
  the `everything` manager and are listed in `test_incognito.OPT_INS`.
* **It carries nothing that points back at the member.** No contributors,
  credits, skills (a skill's rating is the member's), coach read (its share
  card names them), derived-from, price, restricted-join reward, promotion or
  royalty. A post that earned would need a payee, which is a name.
* The member may not edit it afterwards (an edit path is one more place a
  name could ride in); they can delete it. Their own comments on it read as
  "Anonymous" too.

Limits worth knowing before relying on it: what the member WRITES can name them,
a media file's own name is theirs, and posting time can be correlated with when
somebody was online. The screen says the first two before the press.
"""
from .features import can_use, gate_detail
from .models import membership_for

ANON = "Anonymous"
NOTE = ("Other members see \"Anonymous\" instead of your name. Music ConnectZ and its owner still know who "
        "wrote it, and can act on it like any post. An anonymous post carries no skills, coach read, credits, "
        "price or royalties, and can be deleted but not edited. Anything you write in it, or in a file's own "
        "name, can still identify you.")


def allowed(user):
    return can_use(membership_for(user).tier, "incognito")


def refusal(user):
    """None when the member may post anonymously, else the sentence."""
    return None if allowed(user) else gate_detail("incognito")


def strip(d):
    """The parts of a post payload an anonymous post may not carry."""
    d = dict(d)
    for k in ("skills_used", "contributors", "derived", "score", "coach_token", "price_cents", "gates"):
        d.pop(k, None)
    d["allow_in_playlists"] = False
    if str(d.get("visibility", "public")).lower() == "restricted":
        d["visibility"] = "public"
    return d
