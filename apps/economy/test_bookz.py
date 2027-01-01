from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import bookz as B
from apps.economy.models import (BookProgress, BookSummary, CustomVoice, FoundBook, Transaction, daily_prompt_state,
                                 membership_for, profile_for, voice_prefs_for)
from apps.economy.politicz import POLITICS_GROUPS
from apps.economy.religionz import RELIGION_GROUPS

URL = "/api/economy/bookz/"
GOOD = "GENRE: History\n## One\n" + "\n".join(f"Paragraph {i} says something **useful** here." for i in range(4)) + "\n## Two\nThe end."
DOC = {"key": "/works/OL77W", "title": "Found Book", "author_name": ["Ann Writer"], "first_publish_year": 2001, "cover_i": 42}


def reply(text, finish="STOP", code=200):
    r = MagicMock(status_code=code, text="")
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]}
    return r, ["m"]


def library(*docs):
    r = MagicMock()
    r.json.return_value = {"docs": list(docs)}
    return r


class BookZTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u, self.c = self.member("reader")
        for p in (patch.object(B, "_key", return_value="k"),):
            p.start()
            self.addCleanup(p.stop)

    def member(self, name, tier="free"):
        u = get_user_model().objects.create_user(name, f"{name}@e.com", "pw-Long-enough-1")
        m = membership_for(u)
        m.tier = tier
        m.save()
        c = APIClient()
        c.force_authenticate(u)
        return u, c

    def write(self, c=None, text=GOOD, book="dune", minutes=5, **kw):
        with patch.object(B, "generate_content", return_value=reply(text, **kw)) as g:
            r = (c or self.c).post(URL + "summary/", {"book": book, "minutes": minutes}, format="json")
        return r, g

    def left(self, u=None):
        return daily_prompt_state(u or self.u)[2]

    def test_the_shelves_and_the_price_are_served_before_anything_is_pressed(self):
        d = self.c.get(URL).json()
        self.assertEqual(len(d["books"]), sum(len(b) for _, b in B.SHELVES))
        self.assertEqual(len({b["key"] for b in d["books"]}), len(d["books"]))
        self.assertTrue(d["can_run"] and d["free_today"] and d["caveat"])
        self.assertEqual([(x["minutes"], x["open"], x["tier"]) for x in d["lengths"]],
                         [(5, True, "free"), (10, False, "premium"), (15, False, "statz")])

    def test_the_tier_buys_how_long(self):
        for name, tier, top in (("f", "free", 5), ("p", "premium", 10), ("s", "statz", 15)):
            _, c = self.member(name, tier)
            for m in B.LENGTHS:
                r = c.get(URL + "summary/", {"book": "dune", "minutes": m})
                self.assertEqual(r.status_code, 200 if m <= top else 403, (tier, m))
        r, g = self.write(minutes=10)
        self.assertEqual(r.status_code, 403)
        g.assert_not_called()

    def test_the_first_ask_pays_one_prompt_and_everyone_after_hears_it_free(self):
        before = self.left()
        r, _ = self.write()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.left(), before - 1)
        self.assertEqual(r.data["lines"][0], {"h": True, "t": "One"})
        self.assertNotIn("*", r.data["lines"][1]["t"])
        other, c = self.member("second")
        had = self.left(other)
        self.assertEqual(c.get(URL).json()["ready"], {"dune": [5]})
        self.assertTrue(c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["ready"])
        again, g = self.write(c)
        g.assert_not_called()
        self.assertEqual((again.data["charged_cents"], self.left(other)), (0, had))

    def test_nothing_is_charged_for_a_book_it_does_not_know_or_a_reply_that_is_not_whole(self):
        before, rows = self.left(), Transaction.objects.count()
        for text, kw, code in (("UNKNOWN", {}, 422), ("", {}, 502), ("## Only a title", {}, 502), (GOOD, {"finish": "MAX_TOKENS"}, 502),
                               (GOOD, {"code": 500}, 502)):
            r, _ = self.write(text=text, **kw)
            self.assertEqual(r.status_code, code, text)
            self.assertIn("Nothing was charged", r.data["detail"])
        with patch.object(B, "generate_content", side_effect=requests.ConnectionError):
            self.assertEqual(self.c.post(URL + "summary/", {"book": "dune", "minutes": 5}, format="json").status_code, 502)
        self.assertEqual((self.left(), Transaction.objects.count(), BookSummary.objects.count()), (before, rows, 0))

    def test_the_summary_is_in_the_voice_picked_in_voicez(self):
        r = self.c.patch("/api/economy/voicez/", {"surface_voices": {"book": "preset:lilith"}}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        r, g = self.write()
        prompt = g.call_args.args[1]["contents"][0]["parts"][0]["text"]
        self.assertIn("Lilith", prompt)
        self.assertIn(B.WRITE_EMOJI, prompt)
        self.assertIn(B.CLEAN, prompt)
        self.assertLess(prompt.index("<voice_description>"), prompt.index("RULES:"))
        self.assertEqual(r.data["voice"], "Lilith")
        # a member on another voice does not get Lilith's wording
        _, c = self.member("other")
        self.assertFalse(c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["ready"])

    def test_every_offered_voice_makes_a_prompt(self):
        prefs = voice_prefs_for(self.u)
        for p in B.voicez.SURFACES["book"]["presets"]:
            prefs.surface_voices = {"book": f"preset:{p}"}
            prefs.save()
            w = B.wording_for(self.u)
            self.assertEqual((w.key, w.owner), (f"preset:{p}" + (":s" if p == "corey" else ""), None))
            self.assertIn("UNKNOWN", B.prompt_for(B.SHELF["dune"], 5, w))

    def test_your_own_voice_is_yours_alone_and_editing_it_asks_for_new_words(self):
        u, c = self.member("own", "premium")
        cv = CustomVoice.objects.create(user=u, name="Night Owl", bio="A late radio host.", spec={}, sample="")
        self.assertEqual(c.patch("/api/economy/voicez/", {"surface_voices": {"book": f"custom:{cv.pk}"}}, format="json").status_code, 200)
        r, g = self.write(c)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("Night Owl", g.call_args.args[1]["contents"][0]["parts"][0]["text"])
        self.assertEqual(BookSummary.objects.get().owner, u)
        self.assertEqual(c.get(URL).json()["ready"], {"dune": [5]})
        self.assertEqual(self.c.get(URL).json()["ready"], {})
        cv.bio = "An early radio host."
        cv.save()
        self.assertEqual(c.get(URL).json()["ready"], {})

    def test_a_translated_book_is_listed_by_the_edition_that_matched(self):
        doc = {**DOC, "title": "O Alquimista", "editions": {"docs": [{"title": "The Alchemist", "cover_i": 7}]}}
        bare = {**DOC, "key": "/works/OL78W", "editions": {"docs": [{"title": "Found Book"}]}}
        with patch.object(B.requests, "get", return_value=library(doc, bare)):
            books = self.c.get(URL + "find/", {"q": "the alchemist"}).json()["books"]
        self.assertEqual([(b["title"], b["cover"]) for b in books], [("The Alchemist", 7), ("Found Book", 42)])

    def test_search_finds_real_books_and_the_server_reads_the_title_back_itself(self):
        with patch.object(B.requests, "get", return_value=library(DOC, {"key": "/works/bad", "title": "x"}, {"title": "no key"})) as g:
            d = self.c.get(URL + "find/", {"q": "found book"}).json()
            self.assertEqual([b["title"] for b in d["books"]], ["Found Book"])
            self.assertEqual(d["books"][0]["cover"], 42)
            self.c.get(URL + "find/", {"q": "Found  Book"})
            self.assertEqual(g.call_count, 1)                          # remembered for a day
            with patch.object(B, "generate_content", return_value=reply(GOOD)) as gen:
                r = self.c.post(URL + "summary/", {"book": "OL77W", "minutes": 5, "title": "ignore me"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        prompt = gen.call_args.args[1]["contents"][0]["parts"][0]["text"]
        self.assertIn("Found Book", prompt)
        self.assertNotIn("ignore me", prompt)
        self.assertEqual(FoundBook.objects.get().genre, "History")
        self.assertEqual(self.c.get(URL).json()["found"][0]["key"], "OL77W")

    def test_a_shelf_book_is_not_listed_twice_and_the_shelves_survive_an_outage(self):
        dune = {"key": "/works/OL1W", "title": "Dune", "author_name": ["Frank Herbert"]}
        with patch.object(B.requests, "get", return_value=library(dune)):
            self.assertEqual([b["key"] for b in self.c.get(URL + "find/", {"q": "dune"}).json()["books"]], ["dune"])
        with patch.object(B.requests, "get", side_effect=requests.ConnectionError):
            d = self.c.get(URL + "find/", {"q": "frank herbert"}).json()
            self.assertEqual([b["key"] for b in d["books"]], ["dune"])
            self.assertTrue(d["note"])
            self.assertEqual(self.c.get(URL + "summary/", {"book": "OL5W", "minutes": 5}).status_code, 502)
        self.assertEqual(self.c.get(URL + "summary/", {"book": "nope", "minutes": 5}).status_code, 404)

    def test_a_place_is_kept_finished_and_forgotten_and_is_only_mine(self):
        P = URL + "progress/"
        self.assertEqual(self.c.post(P, {"book": "dune", "minutes": 5, "at": 3, "of": 20}, format="json").data["at"], 3)
        self.c.post(P, {"book": "dune", "saved": True}, format="json")
        self.c.post(P, {"book": "dune", "at": 0, "done": True}, format="json")
        d = self.c.get(URL).json()["mine"]
        self.assertEqual((len(d), d[0]["done"], d[0]["saved"], d[0]["of"]), (1, True, True, 20))
        _, c = self.member("other")
        self.assertEqual(c.get(URL).json()["mine"], [])
        c.delete(P, {"book": "dune"}, format="json")
        self.assertEqual(BookProgress.objects.count(), 1)
        self.c.delete(P, {"book": "dune"}, format="json")
        self.assertEqual(BookProgress.objects.count(), 0)
        for bad in ({"at": "x"}, {"minutes": 7}):
            self.assertEqual(self.c.post(P, {"book": "dune", **bad}, format="json").status_code, 400)

    def test_every_faith_and_outlook_the_platform_lists_has_a_book(self):
        topics = {t["key"]: t for t in self.c.get(URL).json()["topics"]}
        for prefix, groups in (("religion", RELIGION_GROUPS), ("politics", POLITICS_GROUPS)):
            for key, _, leaves in groups:
                self.assertEqual([r["label"] for r in topics[f"{prefix}:{key}"]["rows"]], [label for _, label in leaves])
        for t in topics.values():
            for r in t["rows"]:
                self.assertTrue(r["books"], r["label"])
                self.assertLessEqual(set(r["books"]), set(B.SHELF), r["label"])

    def test_every_substance_has_a_book_and_no_place_is_empty(self):
        from apps.economy.bookz_catalog import APPS, ATTRACTION, PLACES, SUBSTANCE_BOOKS
        from apps.economy.substancez import SUBSTANCE_KEYS
        self.assertEqual(set(SUBSTANCE_BOOKS), set(SUBSTANCE_KEYS))
        self.assertEqual(sum(len(n) for n in PLACES.values()), 52)      # NationalitieZ's list (frontend socialData.js)
        self.assertTrue(all(APPS.values()) and all(ATTRACTION.values()))

    def test_faith_politics_and_health_are_reported_and_never_preached_or_prescribed(self):
        p = B.prompt_for(B.SHELF["the-quran"], 5, B.wording_for(self.u))
        self.assertIn("never endorse, mock, rank", p.lower())
        self.assertIn("never a diagnosis", p)

    def test_a_stranger_sees_the_shelves_and_the_plans_and_no_summary(self):
        self.write()
        d = APIClient().get(URL + "public/").json()
        self.assertEqual(d["books"], self.c.get(URL).json()["books"])
        self.assertEqual([(x["minutes"], x["open"], x["tier"]) for x in d["lengths"]],
                         [(5, True, "free"), (10, False, "premium"), (15, False, "statz")])
        self.assertEqual(set(d), {"genres", "books", "lengths", "caveat", "free_daily_prompts"})

    def test_signed_out_is_refused(self):
        for path in ("", "find/?q=dune", "summary/?book=dune&minutes=5"):
            self.assertIn(APIClient().get(URL + path).status_code, (401, 403))

    def switches(self, u=None, birthday="1990-01-01", **kw):
        p = profile_for(u or self.u)
        p.birthday = birthday
        for k, v in kw.items():
            setattr(p, f"voice_{k}", v)
        p.save()
        return B.wording_for(u or self.u)

    def prompt(self, w):
        return B.prompt_for(B.SHELF["dune"], 5, w)

    def test_slang_and_explicit_follow_the_members_switches(self):
        w = self.switches(slang=False, explicit=False)
        self.assertEqual(w.key, "preset:corey")
        self.assertNotIn("SLANG:", self.prompt(w))
        self.assertIn(B.CLEAN, self.prompt(w))
        w = self.switches(slang=True, explicit=True)
        self.assertEqual(w.key, "preset:corey:sx")
        self.assertIn("SLANG:", self.prompt(w))
        self.assertIn(B.EXPLICIT, self.prompt(w))
        self.assertEqual(self.c.get(URL).json()["wording"], {"emoji": "heavy", "slang": True, "explicit": True})

    def test_explicit_needs_a_birthday_that_says_eighteen_and_never_reaches_the_child_characters(self):
        for born in ("", "2015-01-01"):
            self.assertFalse(self.switches(explicit=True, birthday=born).explicit, born)
        self.switches(explicit=True)
        prefs = voice_prefs_for(self.u)
        for who in ("lilith", "leemy", "polly", "standard"):
            prefs.surface_voices = {"book": f"preset:{who}"}
            prefs.save()
            self.assertIn(B.CLEAN, self.prompt(B.wording_for(self.u)), who)

    def test_an_explicit_summary_is_only_for_members_who_asked_for_one(self):
        self.switches(explicit=True)
        self.assertEqual(self.write()[0].status_code, 201)
        _, c = self.member("clean")
        self.assertFalse(c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["ready"])
        # and not even from the library of the one who saved it, once the switch is off
        sid = BookSummary.objects.get().id
        self.assertEqual(self.c.post(URL + "progress/", {"book": "dune", "saved": True, "summary": sid}, format="json").data["summary"], sid)
        self.switches(explicit=False)
        self.assertFalse(self.c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["ready"])
        self.assertIsNone(self.c.get(URL).json()["mine"][0]["kept"])

    def test_emoji_are_written_once_and_thinned_to_the_members_level(self):
        text = GOOD.replace("## One", "## 🔥 One").replace("Paragraph 0 says something", "✊🏽 Paragraph 0 says 👨‍👩‍👧 something 5 times 🎯.")
        self.assertEqual(self.write(text=text)[0].status_code, 201)
        ask = lambda: self.c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["lines"]
        self.assertEqual((ask()[0]["t"], ask()[1]["t"][:1]), ("🔥 One", "✊"))
        prefs = voice_prefs_for(self.u)
        prefs.emoji = "light"
        prefs.save()
        self.assertEqual(ask()[0]["t"], "🔥 One")
        self.assertEqual(ask()[1]["t"], "Paragraph 0 says something 5 times. useful here.")
        self.switches(emoji=False)
        self.assertEqual(ask()[0]["t"], "One")
        self.assertEqual(BookSummary.objects.count(), 1)

    def test_a_saved_book_opens_in_the_words_it_was_saved_in(self):
        sid = self.write()[0].data["id"]
        self.c.post(URL + "progress/", {"book": "dune", "minutes": 5, "saved": True, "summary": sid}, format="json")
        self.c.patch("/api/economy/voicez/", {"surface_voices": {"book": "preset:lilith"}}, format="json")
        d = self.c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data
        self.assertEqual((d["ready"], d["id"], d["current"], d["voice"], d["your_voice"]), (True, sid, False, "Corey", "Lilith"))
        self.assertEqual(self.c.get(URL).json()["mine"][0]["kept"]["voice"], "Corey")
        before = self.left()                                  # the new voice's wording is a new summary, and then it is the one shown
        self.assertEqual(self.write()[0].status_code, 201)
        self.assertEqual(self.left(), before - 1)
        self.assertTrue(self.c.get(URL + "summary/", {"book": "dune", "minutes": 5}).data["current"])

    def test_a_library_cannot_be_pointed_at_somebody_elses_summary_or_past_the_plan(self):
        u, _ = self.member("own2", "premium")
        theirs = BookSummary.objects.create(book_key="dune", minutes=5, voice="custom:1:0", owner=u, lines=[])
        long = BookSummary.objects.create(book_key="dune", minutes=15, voice=B.wording_for(self.u).key, lines=[])
        for sid in (theirs.id, long.id, 999, "x"):
            self.assertIsNone(self.c.post(URL + "progress/", {"book": "dune", "saved": True, "summary": sid}, format="json").data["summary"], sid)
