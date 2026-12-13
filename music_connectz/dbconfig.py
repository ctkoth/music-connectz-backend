"""What changes when DATABASE_URL points at a connection pooler.

Neon serves every database at two addresses: a direct one, and a pooled one
whose hostname ends in `-pooler`, which is PgBouncer in transaction mode. The
console shows the pooled one by default, so it is the easy one to paste.

A pooled address does not support two things settings.py relies on:

- **`WITH HOLD` cursors.** Django runs `.iterator()` as a server-side cursor,
  and with autocommit on that cursor is `WITH HOLD`. Neon's docs list it as
  unsupported on pooled connections. `.iterator()` runs in the OAuth hint,
  FunnelZ, the JournalZ export and several management commands, so each of
  those would fail. `DISABLE_SERVER_SIDE_CURSORS` makes Django fetch those
  rows client-side instead.
- **Session settings.** `statement_timeout`, sent as a startup option, does
  not stay with this client. PgBouncer hands the server connection to the
  next client with the setting still on it. Neon's docs say such settings
  "carry over". So the startup option is not sent.

The direct address is still the one to use, because the app holds a handful
of persistent connections and needs none of the pooler. This only stops a
pasted pooled address from taking the site down.
"""
from urllib.parse import urlsplit


def is_pooled(url: str) -> bool:
    """True when the database host is a pooler endpoint (Neon's `-pooler`)."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    return host.split(".", 1)[0].endswith("-pooler")


def make_pool_safe(db: dict) -> None:
    """Adjust a parsed DATABASES entry so it works through a pooler."""
    db["DISABLE_SERVER_SIDE_CURSORS"] = True
    options = db.get("OPTIONS", {})
    opts = options.get("options", "")
    if "statement_timeout" in opts:
        kept = " ".join(p for p in _split_c(opts) if "statement_timeout" not in p)
        if kept:
            options["options"] = kept
        else:
            options.pop("options", None)


def _split_c(opts: str):
    """Split '-c a=1 -c b=2' into ['-c a=1', '-c b=2']."""
    parts, cur = [], []
    for tok in opts.split():
        if tok == "-c" and cur:
            parts.append(" ".join(cur))
            cur = []
        cur.append(tok)
    if cur:
        parts.append(" ".join(cur))
    return parts
