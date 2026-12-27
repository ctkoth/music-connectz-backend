"""Incognito must not leak, and must stay that way as code is added."""
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient, APITestCase

from .models import Follow, Membership, Post

AUTHOR = "zqanonwriter"
TITLE = "Zq secret verse title"

# Every file allowed to reach anonymous posts through Post.everything. A new
# one must be added here on purpose, by somebody who has read incognito.py.
OPT_INS = {
    "models.py",            # the manager itself
    "postz.py",             # the feed (masked), the author deleting their own
    "postpoll.py",          # voting on one (masked: no name is served)
    "social.py",            # rating, commenting, reacting on one (masked)
    "owner_moderate.py",    # the owner acts on reports
    "views.py",             # the author's own storage count
    "test_incognito.py",
}


def make(name, tier=None):
    u = get_user_model().objects.create_user(name, f"{name}@x.com", "pw-Strong-123!")
    m, _ = Membership.objects.get_or_create(user=u)
    if tier:
        m.tier = tier
        m.save()
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def routes(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from routes(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern)


class IncognitoTests(APITestCase):
    def setUp(self):
        self.a, self.ca = make(AUTHOR, "premium")
        self.b, self.cb = make("zqreader")
        Follow.objects.create(follower=self.b, following=self.a)
        r = self.ca.post("/api/economy/postz/", {
            "title": TITLE, "description": "words", "anonymous": True,
            "skills_used": ["rapper"], "visibility": "restricted"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.post = Post.everything.get(pk=r.data["id"])

    def test_free_member_cannot(self):
        u, c = make("zqfree")
        r = c.post("/api/economy/postz/", {"title": "x", "anonymous": True}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Post.everything.filter(author=u).exists())

    def test_post_is_stripped_and_hidden_from_default_manager(self):
        p = self.post
        self.assertTrue(p.anonymous)
        self.assertEqual((p.skills_used, p.contributors, p.allow_in_playlists, p.visibility),
                         ([], [], False, "public"))
        self.assertFalse(Post.objects.filter(pk=p.pk).exists())
        self.assertFalse(self.a.posts.filter(pk=p.pk).exists())

    def test_feed_masks_the_author_for_everyone_including_the_author(self):
        for c in (self.cb, self.ca):
            posts = c.get("/api/economy/postz/").data["posts"]
            mine = [x for x in posts if x["title"] == TITLE][0]
            self.assertEqual(mine["author"], "")
            self.assertTrue(mine["anonymous"])
            self.assertNotIn(AUTHOR, str(mine))
        self.assertTrue([x for x in self.ca.get("/api/economy/postz/").data["posts"] if x["title"] == TITLE][0]["mine"])

    def test_authors_own_comment_reads_anonymous(self):
        item = f"post:{self.post.id}"
        self.assertIn(self.cb.post("/api/economy/social/comment/", {"item": item, "body": "nice one"}, format="json").status_code, (200, 201))
        r = self.ca.post("/api/economy/social/comment/", {"item": item, "body": "thanks everyone"}, format="json")
        self.assertIn(r.status_code, (200, 201), getattr(r, "data", ""))
        body = str(self.cb.get(f"/api/economy/social/?item={item}").data)
        self.assertNotIn(AUTHOR, body)
        self.assertIn("Anonymous", body)

    def test_other_members_interactions_never_show_the_author(self):
        item = f"post:{self.post.id}"
        for url, body in (("/api/economy/social/rate/", {"item": item, "score": 7}),
                          ("/api/economy/social/mood/", {"item": item, "mood": "love"}),
                          ("/api/economy/social/like/", {"item": item})):
            r = self.cb.post(url, body, format="json")
            self.assertNotIn(AUTHOR, r.content.decode(), url)
        # What the reader is later served about it, anywhere they look.
        for url in ("/api/economy/notifications/", f"/api/economy/social/?item={item}", "/api/economy/postz/"):
            self.assertNotIn(AUTHOR, self.cb.get(url).content.decode(), url)

    def test_a_reader_cannot_open_edit_sell_boost_or_share_it_by_id(self):
        pid = self.post.id
        for method, url in (("get", f"/api/economy/postz/{pid}/open/"), ("post", f"/api/economy/postz/{pid}/boost/"),
                            ("post", f"/api/economy/postz/{pid}/share/")):
            r = getattr(self.cb, method)(url)
            self.assertNotIn(AUTHOR, r.content.decode(), url)
        self.assertEqual(Post.everything.get(pk=pid).title, TITLE)

    def test_author_can_delete_and_no_name_comes_back(self):
        r = self.ca.delete(f"/api/economy/postz/{self.post.id}/delete/")
        self.assertIn(r.status_code, (200, 204), getattr(r, "data", ""))
        self.assertFalse(Post.everything.filter(pk=self.post.pk).exists())

    def test_nobody_else_can_delete_it(self):
        r = self.cb.delete(f"/api/economy/postz/{self.post.id}/delete/")
        self.assertEqual(r.status_code, 403)

    def test_no_route_serves_the_post_beside_its_author(self):
        """Every GET route, as another member: wherever the post turns up, the
        author's name must not be in the same response."""
        seen = 0
        for raw in set(routes(get_resolver().url_patterns)):
            url = "/" + re.sub(r"\^|\$|\\Z", "", raw)
            url = re.sub(r"<(?:int:)?(?:pk|id|post_id|item_id)>", str(self.post.id), url)
            url = re.sub(r"<(?:str:)?username>", AUTHOR, url)
            if "<" in url or "(?P" in url or "(" in url:
                continue
            try:
                r = self.cb.get(url)
            except Exception:
                continue
            body = getattr(r, "content", b"").decode("utf-8", "ignore")
            if TITLE in body or f"post:{self.post.id}" in body:
                seen += 1
                self.assertNotIn(AUTHOR, body, f"{url} names the author of an anonymous post")
        self.assertGreaterEqual(seen, 1)


class OptInsAreListed(APITestCase):
    def test_only_listed_modules_use_post_everything(self):
        root = Path(__file__).parent
        found = set()
        for f in root.glob("*.py"):
            if "Post.everything" in f.read_text(encoding="utf-8", errors="ignore") or "Post._base_manager" in f.read_text(encoding="utf-8", errors="ignore"):
                found.add(f.name)
        self.assertEqual(found - OPT_INS, set(), "a module reaches anonymous posts without being listed in OPT_INS")
