"""A GameZ game made from an OCC project.

The wire between OCC's files and GameZ's game records. These tests pin the
things that would silently break it: a game that can't be made from a project
with no files, a second press that makes a copy, a project that isn't the
member's own being read, and a game made from a project that has no page to
open.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Game, OccFile

User = get_user_model()
PW = "hunter2hunter2"
URL = "/api/economy/gamez/from-project/"


class FromProjectTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("maker", "m@e.com", PW)
        self.other = User.objects.create_user("other", "o@e.com", PW)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def write(self, user, path, project="main"):
        return OccFile.objects.create(user=user, project=project, path=path, content="x")

    def test_anonymous_is_refused(self):
        anon = APIClient()
        self.assertIn(anon.get(URL).status_code, (401, 403))
        self.assertIn(anon.post(URL, {}, format="json").status_code, (401, 403))

    def test_no_files_says_build_in_occ_first_and_makes_nothing(self):
        d = self.client.get(URL).json()
        self.assertEqual(d["files"], 0)
        self.assertFalse(d["can_make"])
        self.assertIn("first", d["detail"])
        r = self.client.post(URL, {"title": "Snake"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Game.objects.count(), 0)

    def test_files_without_an_index_page_cannot_be_made(self):
        self.write(self.user, "main.js")
        d = self.client.get(URL).json()
        self.assertFalse(d["can_make"])
        self.assertIn("index.html", d["detail"])
        self.assertEqual(self.client.post(URL, {}, format="json").status_code, 400)
        self.assertEqual(Game.objects.count(), 0)

    def test_a_project_with_a_page_makes_one_game_from_it(self):
        self.write(self.user, "index.html")
        self.write(self.user, "main.js")
        d = self.client.get(URL).json()
        self.assertTrue(d["can_make"])
        self.assertEqual(d["files"], 2)
        r = self.client.post(URL, {"title": "Snake", "genre": "action"}, format="json")
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertFalse(body["exists"])
        game = Game.objects.get()
        self.assertEqual((game.user, game.project, game.title), (self.user, "main", "Snake"))
        self.assertEqual(game.status, Game.STATUS_DRAFT)
        self.assertEqual(body["game"]["id"], game.id)

    def test_a_second_press_returns_the_same_game_not_a_copy(self):
        self.write(self.user, "index.html")
        first = self.client.post(URL, {"title": "Snake"}, format="json").json()
        second = self.client.post(URL, {"title": "Snake again"}, format="json")
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["exists"])
        self.assertEqual(second.json()["game"]["id"], first["game"]["id"])
        self.assertEqual(Game.objects.count(), 1)
        self.assertEqual(Game.objects.get().title, "Snake")

    def test_only_the_members_own_files_count(self):
        self.write(self.other, "index.html")
        d = self.client.get(URL).json()
        self.assertEqual(d["files"], 0)
        self.assertFalse(d["can_make"])
        self.assertEqual(self.client.post(URL, {}, format="json").status_code, 400)

    def test_the_project_name_picks_which_files_are_used(self):
        self.write(self.user, "index.html", project="main")
        self.write(self.user, "index.html", project="arcade")
        r = self.client.post(URL, {"project": "arcade", "title": "Arcade"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Game.objects.get().project, "arcade")

    def test_a_blank_title_gets_a_default_and_a_bad_genre_is_dropped(self):
        self.write(self.user, "index.html")
        r = self.client.post(URL, {"title": "  ", "genre": "not-a-genre"}, format="json")
        self.assertEqual(r.status_code, 201)
        game = Game.objects.get()
        self.assertEqual(game.title, "My OCC game")
        self.assertEqual(game.genre, "")

    def test_the_game_it_made_is_listed_on_gamez_and_can_be_built(self):
        self.write(self.user, "index.html")
        self.client.post(URL, {"title": "Snake"}, format="json")
        listing = self.client.get("/api/economy/gamez/").json()
        games = listing["games"] if isinstance(listing, dict) else listing
        self.assertEqual(len(games), 1)
        game = Game.objects.get()
        build = self.client.post(f"/api/economy/gamez/{game.id}/build/", {}, format="json")
        # A successful build answers 201, the same as every other build here.
        self.assertEqual(build.status_code, 201, build.content[:200])
        self.assertTrue(build.json()["ok"])
        game.refresh_from_db()
        self.assertEqual(game.status, Game.STATUS_PLAYABLE)
        self.assertTrue(game.playable)
