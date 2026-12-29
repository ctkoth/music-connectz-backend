"""Playing, finding, keeping and copying playlists (playlistplay.py, playlistz.py)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import playlistplay as pp
from apps.economy.models import (
    Block, ItemRating, Notification, Playlist, PlaylistCollaborator, PlaylistItem, PlaylistSave, Post, Upload,
)

User = get_user_model()
URL = "/api/economy/playlistz/"
YT = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
SC = "https://soundcloud.com/k-oth/demo"


class Answer:
    def __init__(self, body, code=200):
        self.body, self.status_code = body, code

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, n):
        yield self.body


class Base(TestCase):
    def setUp(self):
        self.me, self.ann, self.bob = (User.objects.create_user(n, f"{n}@e.com", "hunter2hunter2") for n in ("me", "ann", "bob"))
        self.c = APIClient()
        self.c.force_authenticate(self.me)
        self.as_ann = APIClient()
        self.as_ann.force_authenticate(self.ann)
        p = patch("apps.economy.playlistplay.requests.get", side_effect=lambda *a, **k: Answer(b"", 404))
        self.get = p.start()
        self.addCleanup(p.stop)

    def pl(self, owner=None, **k):
        return Playlist.objects.create(owner=owner or self.me, **{"title": "Set", **k})

    def song(self, author=None, **k):
        return Post.objects.create(author=author or self.ann, **{
            "title": "Song", "media_type": "audio", "media_url": "https://x.test/a.mp3", **k})

    def add(self, pl, body, client=None):
        return (client or self.c).post(f"{URL}{pl.id}/items/", body, format="json")

    def rows(self, pl, client=None):
        return (client or self.c).get(f"{URL}{pl.id}/").data["items"]


class PlayTests(Base):
    def test_a_song_a_video_and_an_album_play_what_they_hold(self):
        pl = self.pl()
        self.add(pl, {"post_id": self.song().id})
        self.add(pl, {"post_id": self.song(title="V", media_type="video", media_url="https://x.test/v.mp4").id})
        self.add(pl, {"post_id": self.song(title="A", media_url="", media_type="", is_album=True, items=[
            {"type": "audio", "url": "https://x.test/1.mp3", "title": "One"}, {"type": "image", "url": "https://x.test/c.jpg"},
            {"type": "audio", "url": "https://x.test/2.mp3", "title": "Two"}]).id})
        a, v, al = self.rows(pl)
        self.assertEqual([(t["kind"], t["src"]) for t in a["play"]], [("audio", "https://x.test/a.mp3")])
        self.assertEqual(v["play"][0]["kind"], "video")
        self.assertEqual([t["title"] for t in al["play"]], ["One", "Two"])
        self.assertEqual(al["image"], "https://x.test/c.jpg")

    def test_a_link_plays_in_the_providers_player_or_not_at_all(self):
        pl = self.pl()
        for u in (YT, SC, "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "https://my.site/song"):
            self.assertEqual(self.add(pl, {"url": u, "title": "t"}).status_code, 201)
        yt, sc, sp, other = self.rows(pl)
        self.assertEqual(yt["play"][0]["src"], "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertTrue(yt["play"][0]["says_when_done"] and sc["play"][0]["says_when_done"])
        self.assertFalse(sp["play"][0]["says_when_done"])
        self.assertEqual(other["play"], [])

    def test_a_lost_file_is_not_offered(self):
        up = Upload.objects.create(user=self.ann, name="a.mp3", content_type="audio/mpeg", missing_since=timezone.now())
        up.file.save("lostsong.mp3", ContentFile(b"x"))
        tail = up.file.name.rsplit("/", 1)[-1]
        pl = self.pl()
        self.add(pl, {"post_id": self.song(media_url=f"https://x.test/api/economy/media/{up.id}/{tail}").id})
        self.assertEqual(self.rows(pl)[0]["play"], [])

    def test_a_track_the_viewer_cant_open_says_and_plays_nothing(self):
        s = self.song(visibility="restricted", items=[{"type": "image", "url": "https://x.test/secret.jpg"}])
        pl = self.pl()
        self.add(pl, {"post_id": s.id})
        out = APIClient().get(f"/api/playlistz/{pl.id}/").data
        self.assertEqual((out["items"][0]["play"], out["items"][0]["image"], out["art"]), ([], "", []))
        self.assertNotIn("x.test", str(out))

    def test_a_long_playlist_costs_what_a_short_one_does(self):
        def cost(n):
            pl = self.pl(title=f"n{n}")
            for i in range(n):
                PlaylistItem.objects.create(playlist=pl, position=i, kind="post", post=self.song(), added_by=self.me)
                PlaylistItem.objects.create(playlist=pl, position=i, kind="link", url=f"https://my.site/{i}", added_by=self.me)
            with self.assertNumQueries(self.base) if hasattr(self, "base") else CountIt() as q:
                self.rows(pl)
            return q
        self.base = len(cost(2).captured_queries)
        cost(12)


def CountIt():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    return CaptureQueriesContext(connection)


class AddTests(Base):
    def test_the_same_track_twice_is_asked_about_first(self):
        pl, s = self.pl(), self.song()
        self.add(pl, {"post_id": s.id})
        r = self.add(pl, {"post_id": s.id})
        self.assertEqual((r.status_code, r.data["duplicate"]), (409, True))
        self.assertEqual(self.add(pl, {"post_id": s.id, "again": True}).status_code, 201)
        self.add(pl, {"url": YT, "title": "x"})
        self.assertEqual(self.add(pl, {"url": YT}).status_code, 409)

    def test_our_own_link_goes_in_as_the_post_with_the_posts_rules(self):
        pl, s = self.pl(), self.song()
        r = self.add(pl, {"kind": "link", "url": f"https://www.musicconnectz.net/p/{s.id}"})
        self.assertEqual(r.data["item"]["post_id"], s.id)
        no = self.song(allow_in_playlists=False)
        self.assertEqual(self.add(pl, {"url": f"https://musicconnectz.net/p/{no.id}"}).status_code, 403)

    def test_a_link_names_itself(self):
        self.get.side_effect = lambda *a, **k: Answer(b'{"title": "Flickermood by Forss", "author_name": "Forss"}')
        pl = self.pl()
        r = self.add(pl, {"url": SC + "?si=abc"})
        self.assertEqual((r.data["item"]["title"], r.data["item"]["artist"]), ("Flickermood", "Forss"))
        # Asked of a fixed address, about one we rebuilt.
        self.assertEqual(self.get.call_args.args[0], "https://soundcloud.com/oembed")
        self.assertEqual(self.get.call_args.kwargs["params"]["url"], SC)
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])

    def test_a_link_nobody_can_name_stays_blank_and_nothing_else_is_asked(self):
        for body in (b"<html>", b"[1]", b'{"title": 5}', b"x" * (pp.NAME_BYTES + 1)):
            self.get.side_effect = lambda *a, **k: Answer(body)
            self.assertEqual(pp.name_for(YT), ("", ""))
        self.get.reset_mock()
        self.assertEqual(pp.name_for("https://my.site/x"), ("", ""))
        self.get.assert_not_called()

    def test_a_links_name_can_be_corrected_by_whoever_added_it_or_the_owner(self):
        pl = self.pl()
        i = self.add(pl, {"url": "https://my.site/x"}).data["item"]
        self.assertTrue(i["can_name"])
        at = f"{URL}{pl.id}/items/{i['id']}/"
        self.assertEqual(self.c.patch(at, {"title": " My  song "}, format="json").data["item"]["title"], "My song")
        self.assertEqual(self.as_ann.patch(at, {"title": "no"}, format="json").status_code, 404)
        p = self.add(pl, {"post_id": self.song().id}).data["item"]
        self.assertEqual(self.c.patch(f"{URL}{pl.id}/items/{p['id']}/", {"title": "no"}, format="json").status_code, 404)

    def test_junk_ids_are_refused(self):
        for bad in ("abc", -1, 10 ** 30, True, [1]):
            self.assertEqual(self.add(self.pl(), {"kind": "post", "post_id": bad}).status_code, 400)


class FindKeepCopyTests(Base):
    def find(self, **q):
        return [p["title"] for p in self.c.get(URL, {"feed": "find", **q}).data["playlists"]]

    def full(self, owner, title, **k):
        pl = self.pl(owner, title=title, **k)
        PlaylistItem.objects.create(playlist=pl, position=1, kind="link", url=YT, title="Midnight Drive")
        return pl

    def test_find_is_other_peoples_playlists_with_something_in_them(self):
        self.full(self.ann, "Late"); self.full(self.bob, "Early"); self.full(self.me, "Mine")
        self.full(self.ann, "Hidden", visibility="private"); self.pl(self.ann, title="Empty")
        self.assertEqual(self.find(), ["Early", "Late"])
        self.assertEqual(self.find(q="late"), ["Late"])
        self.assertEqual(self.find(q="@an"), ["Late"])
        self.assertEqual(self.find(q="midnight"), ["Early", "Late"])
        Block.objects.create(blocker=self.bob, blocked=self.me)
        self.assertEqual(self.find(), ["Late"])

    def test_a_track_made_private_cant_be_found_by_its_old_name(self):
        s = self.song(title="Secret name")
        pl = self.pl(self.bob, title="P")
        PlaylistItem.objects.create(playlist=pl, position=1, kind="post", post=s, title=s.title)
        self.assertEqual(self.find(q="secret"), ["P"])
        Post.objects.filter(pk=s.pk).update(visibility="private")
        self.assertEqual(self.find(q="secret"), [])

    def test_sorts_and_pages(self):
        a, b = self.full(self.ann, "A"), self.full(self.ann, "B")
        ItemRating.objects.create(user=self.bob, item_id=a.item_key, score=9)
        PlaylistSave.objects.create(user=self.bob, playlist=a)
        self.assertEqual((self.find(), self.find(sort="rated"), self.find(sort="kept")), (["B", "A"], ["A", "B"], ["A", "B"]))
        with patch.object(pp, "PAGE", 1):
            r = self.c.get(URL, {"feed": "find"}).data
            self.assertEqual((len(r["playlists"]), r["next"]), (1, 1))
            self.assertIsNone(self.c.get(URL, {"feed": "find", "offset": 1}).data["next"])
        self.assertEqual(b.owner, self.ann)

    def test_a_list_of_playlists_costs_the_same_however_many(self):
        self.full(self.ann, "1")
        with CountIt() as one:
            self.find()
        for i in range(8):
            self.full(self.ann, str(i))
        with self.assertNumQueries(len(one.captured_queries)):
            self.find()

    def test_keeping_one(self):
        pl = self.full(self.ann, "Late")
        r = self.c.post(f"{URL}{pl.id}/save/", {"saved": True}, format="json")
        self.assertEqual((r.data["saved"], r.data["kept"]), (True, 1))
        self.assertEqual([p["title"] for p in self.c.get(URL, {"feed": "saved"}).data["playlists"]], ["Late"])
        self.assertFalse(Notification.objects.filter(user=self.ann).exists())
        Playlist.objects.filter(pk=pl.pk).update(visibility="private")
        self.assertEqual(self.c.get(URL, {"feed": "saved"}).data["playlists"], [])
        self.assertEqual(self.c.post(f"{URL}{pl.id}/save/", {"saved": True}, format="json").status_code, 404)
        self.assertEqual(self.c.post(f"{URL}{pl.id}/save/", {"saved": False}, format="json").data["kept"], 0)
        self.assertEqual(self.c.post(f"{URL}{pl.id}/save/", {"saved": "yes"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(f"{URL}{self.pl().id}/save/", {"saved": True}, format="json").status_code, 400)

    def test_a_copy_is_mine_private_and_leaves_out_what_i_may_not_take(self):
        pl = self.full(self.ann, "Late")
        for s in (self.song(self.bob), self.song(self.bob, allow_in_playlists=False), self.song(self.bob, visibility="private")):
            PlaylistItem.objects.create(playlist=pl, position=5, kind="post", post=s, title=s.title, added_by=self.ann)
        r = self.c.post(f"{URL}{pl.id}/copy/")
        self.assertEqual((r.status_code, r.data["owner"], r.data["visibility"], r.data["count"], r.data["left_out"]), (201, "me", "private", 2, 2))
        self.assertEqual(pl.items.count(), 4)
        self.assertEqual(self.c.post(f"{URL}{self.pl(self.ann, visibility='private').id}/copy/").status_code, 404)

    def test_a_block_closes_the_list_both_ways(self):
        pl = self.full(self.ann, "Late")
        Block.objects.create(blocker=self.ann, blocked=self.me)
        self.assertEqual(self.c.get(f"{URL}{pl.id}/").status_code, 404)


class QuietTests(Base):
    def told(self):
        return Notification.objects.filter(user=self.bob, kind="newpost").count()

    def test_members_are_told_once_and_only_when_there_is_something_to_hear(self):
        pl = Playlist.objects.get(pk=self.c.post(URL, {"title": "New"}, format="json").data["id"])
        for i in range(2):
            self.add(pl, {"url": f"https://my.site/{i}"})
        self.assertEqual(self.told(), 0)
        self.add(pl, {"url": "https://my.site/3"})
        self.assertEqual(self.told(), 1)
        Notification.objects.all().delete()
        self.add(pl, {"url": "https://my.site/4"})
        self.assertEqual(self.told(), 0)

    def test_a_private_one_tells_nobody_until_it_is_opened(self):
        pl = self.pl(visibility="private")
        for _ in range(3):
            self.add(pl, {"post_id": self.song().id})
        self.assertFalse(Notification.objects.filter(user=self.ann).exists())
        self.assertEqual(self.as_ann.get(f"{URL}appearances/").data["appearances"], [])
        self.c.patch(f"{URL}{pl.id}/", {"visibility": "public"}, format="json")
        self.assertEqual(self.told(), 1)
        self.assertEqual(len(self.as_ann.get(f"{URL}appearances/").data["appearances"]), 3)

    def test_a_cover_is_your_own_picture_and_never_an_address(self):
        pl = self.pl()
        at = f"{URL}{pl.id}/"
        self.assertEqual(self.c.patch(at, {"cover_url": "https://evil.test/track.gif"}, format="json").data["cover_url"], "")
        up = Upload.objects.create(user=self.me, name="c.png", content_type="image/png")
        up.file.save("c.png", ContentFile(b"x"))
        self.assertIn(f"/api/economy/media/{up.id}/", self.c.patch(at, {"cover_upload_id": up.id}, format="json").data["cover_url"])
        Upload.objects.filter(pk=up.pk).update(user=self.ann)
        for bad in (up.id, "x", 10 ** 30):
            self.assertEqual(self.c.patch(at, {"cover_upload_id": bad}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(at, {"cover_upload_id": None}, format="json").data["cover_url"], "")

    def test_a_collaborator_may_add(self):
        pl = self.pl(self.ann)
        PlaylistCollaborator.objects.create(playlist=pl, user=self.me)
        got = self.c.get(f"{URL}{pl.id}/").data
        self.assertEqual((got["can_add"], got["can_reorder"], got["mine"]), (True, False, False))
