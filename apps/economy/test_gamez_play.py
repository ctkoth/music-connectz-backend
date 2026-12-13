"""A built game is played in a frame, and a frame cannot send the login header.

So the owner asks for a link (POST play-link/) and the frame opens it, and the
game's own files with it. These pin that a link opens its own game and no other,
stops when it is forged or expired, and that a frame navigation without a login
answers 401 rather than a 500 page.
"""

import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.gamez_build import PLAY_SALT, PLAY_TTL
from apps.economy.models import Game, OccFile

# What a browser sends when an iframe navigates to a URL.
FRAME_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"


class PlayLinkTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="maker", password="pw-maker-123")
        self.other = User.objects.create_user(username="someone", password="pw-other-123")
        self.owner_api = self.api_for(self.owner)
        self.other_api = self.api_for(self.other)

    def api_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def playable_game(self, user, api, title="Snake"):
        OccFile.objects.create(user=user, project="main", path="index.html",
                               content='<!doctype html><script src="main.js"></script>')
        OccFile.objects.create(user=user, project="main", path="main.js",
                               content="document.title = 'snake';")
        made = api.post("/api/economy/gamez/from-project/", {"title": title}, format="json")
        self.assertIn(made.status_code, (200, 201), made.content[:200])
        game = Game.objects.get(pk=made.json()["game"]["id"])
        built = api.post(f"/api/economy/gamez/{game.pk}/build/", {}, format="json")
        self.assertEqual(built.status_code, 201, built.content[:200])
        game.refresh_from_db()
        self.assertTrue(game.playable)
        return game

    def link_for(self, game):
        r = self.owner_api.post(f"/api/economy/gamez/{game.pk}/play-link/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:200])
        return r.json()["url"]

    def test_a_frame_with_no_login_gets_a_401_not_a_500_page(self):
        game = self.playable_game(self.owner, self.owner_api)
        r = APIClient().get(f"/api/economy/gamez/{game.pk}/play/", HTTP_ACCEPT=FRAME_ACCEPT)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r["Content-Type"].split(";")[0], "application/json")

    def test_the_owner_gets_a_link_and_the_frame_loads_the_game_and_its_files(self):
        game = self.playable_game(self.owner, self.owner_api)
        url = self.link_for(game)
        self.assertIn(f"/api/economy/gamez/{game.pk}/play/t/", url)
        # Anonymous, as a frame is: the token in the address is the only login.
        entry = APIClient().get(url, HTTP_ACCEPT=FRAME_ACCEPT)
        self.assertEqual(entry.status_code, 200)
        self.assertIn(b"main.js", entry.content)
        self.assertTrue(entry["Content-Security-Policy"].startswith("sandbox"))
        # Only this site may frame a game; Django's default DENY would refuse our own page.
        self.assertEqual(entry["X-Frame-Options"], "SAMEORIGIN")
        script = APIClient().get(url + "main.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn(b"document.title", script.content)

    def test_a_link_opens_its_own_game_and_no_other(self):
        mine = self.playable_game(self.owner, self.owner_api, "Mine")
        theirs = self.playable_game(self.other, self.other_api, "Theirs")
        token = self.link_for(mine).rstrip("/").split("/")[-1]
        r = APIClient().get(f"/api/economy/gamez/{theirs.pk}/play/t/{token}/")
        self.assertEqual(r.status_code, 404)

    def test_a_forged_link_is_refused(self):
        game = self.playable_game(self.owner, self.owner_api)
        token = self.link_for(game).rstrip("/").split("/")[-1]
        forged = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
        r = APIClient().get(f"/api/economy/gamez/{game.pk}/play/t/{forged}/")
        self.assertEqual(r.status_code, 404)

    def test_a_link_stops_working_when_it_expires(self):
        game = self.playable_game(self.owner, self.owner_api)
        url = self.link_for(game)
        self.assertEqual(APIClient().get(url).status_code, 200)
        later = time.time() + PLAY_TTL + 60
        with mock.patch("django.core.signing.time.time", return_value=later):
            self.assertEqual(APIClient().get(url).status_code, 404)

    def test_a_token_made_for_someone_else_does_not_open_an_unshared_game(self):
        game = self.playable_game(self.owner, self.owner_api)
        token = signing.dumps({"g": game.pk, "u": self.other.pk}, salt=PLAY_SALT)
        r = APIClient().get(f"/api/economy/gamez/{game.pk}/play/t/{token}/")
        self.assertEqual(r.status_code, 404)

    def test_another_member_cannot_ask_for_a_link_to_an_unshared_game(self):
        game = self.playable_game(self.owner, self.owner_api)
        r = self.other_api.post(f"/api/economy/gamez/{game.pk}/play-link/", {}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_a_game_that_is_not_built_gets_no_link(self):
        OccFile.objects.create(user=self.owner, project="main", path="index.html",
                               content="<p>draft</p>")
        made = self.owner_api.post("/api/economy/gamez/from-project/", {"title": "Draft"},
                                   format="json")
        game_id = made.json()["game"]["id"]
        r = self.owner_api.post(f"/api/economy/gamez/{game_id}/play-link/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Build it first", r.json()["detail"])
