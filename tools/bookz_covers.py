"""Find Open Library covers for BookZ shelf books that have none in apps/economy/bookz_covers.json.

    python tools/bookz_covers.py out.json          # candidates for the books with no cover yet
    python tools/bookz_covers.py out.json --all    # candidates for every book

It prints nothing into the app: it writes {book: [cover ids]} to out.json for somebody to LOOK at
(https://covers.openlibrary.org/b/id/<id>-M.jpg) and copy one id per book across. Picking blind went wrong twice: the
work's own cover came back in Spanish, and "an English edition" came back as a Korean/English bilingual one.

Candidates are on English-only editions of the most-published work with that title and author, and are served by Open
Library itself rather than redirected to archive.org, so they load in one hop.
"""
import importlib.util
import json
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ECON = Path(__file__).resolve().parents[1] / "apps" / "economy"
spec = importlib.util.spec_from_file_location("bookz_catalog", ECON / "bookz_catalog.py")
cat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cat)
WANT = 5            # candidates per book
AGENT = {"User-Agent": "BookZ"}


def slug(t):
    t = "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def get(path, **params):
    for n in range(5):
        try:
            r = requests.get(f"https://openlibrary.org/{path}", timeout=25, headers=AGENT, params=params)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if n == 4:
                raise
            time.sleep(2 * (n + 1))


def direct(cover):
    try:
        r = requests.head(f"https://covers.openlibrary.org/b/id/{cover}-M.jpg", timeout=15, headers=AGENT, allow_redirects=False)
        return r.status_code == 200
    except requests.RequestException:
        return False


def look(book):
    title, author = book
    key, surname = slug(title), slug(author.split(" and ")[0]).split("-")[-1]
    want = key.removeprefix("the-")
    try:
        docs = get("search.json", title=title, author=surname, limit=20, fields="key,title,author_name,edition_count").get("docs", [])
        hits = [d for d in docs if slug(d.get("title", "")).removeprefix("the-").startswith(want)
                and surname in slug(" ".join(d.get("author_name") or []))]
        work = max(hits, key=lambda d: d.get("edition_count") or 0, default=None)
        if not work:
            return key, []
        ids = []
        for offset in range(0, 600, 200):
            page = get(f"{work['key'].strip('/')}/editions.json", limit=200, offset=offset).get("entries", [])
            for e in page:
                if [x.get("key") for x in e.get("languages") or []] == ["/languages/eng"]:
                    ids += [c for c in (e.get("covers") or [])[:1] if c and c > 0]
            if len(page) < 200:
                break
    except requests.RequestException as e:
        print(f"{key}: {e}")
        return key, []
    good = []
    for c in sorted(set(ids), key=lambda c: (c >= 8_000_000, c))[:40]:     # the older scans are the ones served in one hop
        if direct(c):
            good.append(c)
        if len(good) == WANT:
            break
    return key, good


if __name__ == "__main__":
    out, everything = Path(sys.argv[1]), "--all" in sys.argv
    todo = [(t, a) for _, books in cat.SHELVES for t, a, _y in books if everything or slug(t) not in cat.COVERS]
    with ThreadPoolExecutor(4) as pool:
        got = dict(pool.map(look, todo))
    out.write_text(json.dumps(got, indent=1))
    print(f"{len(got)} books, none found for: {', '.join(k for k, v in got.items() if not v) or 'none'}")
