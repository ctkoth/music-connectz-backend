"""Longer pieces: the whole price before the press, one arrangement, all or nothing, and what is charged."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import instrumental_song as song
from apps.economy import instrumentalz as iz
from apps.economy.deadline import COACH_BUDGET_SECONDS
from apps.economy.models import DAILY_PROMPT_MAX_CENTS, InstrumentalWork, Transaction, ai_energy_cost, membership_for, wallet_for
from apps.economy.test_instrumentalz import LOOP, URL, read_midi, reply

BODY = {"instruments": ["drums", "bass"], "bpm": 90, "key": "A minor", "length": "song"}


class SongTests(TestCase):
    def setUp(self):
        self.u = get_user_model().objects.create_user("beat", "beat@e.com", "pw12345678")
        self.at("statz")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        p = patch("apps.economy.instrumentalz._key", return_value="k")
        p.start()
        self.addCleanup(p.stop)

    def at(self, tier):
        m = membership_for(self.u)
        m.tier = tier
        m.save()

    def test_the_plan_sets_how_many_bars(self):
        self.fund(promptz=500)
        for tier, ok in (("free", ["4"]), ("premium", ["4", "8"]), ("statz", ["4", "8", "16", "32", "song"])):
            self.at(tier)
            d = self.c.get(URL).json()
            self.assertEqual([r["key"] for r in d["lengths"] if r["allowed"]], ok)
            self.assertEqual([r["key"] for r in d["lengths"] if r["can_run"]], ok)
            self.assertEqual(d["bars"], [b for b in (4, 8) if str(b) in ok])
        self.assertEqual([r["plan"] for r in d["lengths"]], ["free", "premium", "statz", "statz", "statz"])

    def test_past_the_plan_is_refused_before_the_composer_with_the_plan_that_has_it(self):
        self.fund(promptz=500)
        self.at("free")
        r, g = self.post(length="", bars=8)
        self.assertEqual((r.status_code, g.call_count, r.json()["plan"]), (403, 0, "premium"))
        self.assertIn("Premium writes up to 8 bars", r.json()["detail"])
        self.at("premium")
        r, g = self.post()
        self.assertEqual((r.status_code, g.call_count, r.json()["plan"]), (403, 0, "statz"))
        self.assertEqual(self.wallet().promptz, 500)

    def fund(self, promptz=0, cents=0, energy=500):
        w = wallet_for(self.u)
        w.promptz, w.money_cents, w.energy = promptz, cents, energy
        w.save()

    def wallet(self):
        w = wallet_for(self.u)
        w.refresh_from_db()
        return w

    def post(self, answers=None, **over):
        with patch("apps.economy.instrumentalz.generate_content", side_effect=answers or (lambda *a, **k: (reply(LOOP), ["m"]))) as g:
            r = self.c.post(URL, {**BODY, **over}, format="json")
        return r, g

    def test_every_length_states_its_whole_price_first(self):
        d = self.c.get(URL).json()
        rows = {r["key"]: r for r in d["lengths"]}
        self.assertEqual(list(rows), ["4", "8", "16", "32", "song"])
        per = ai_energy_cost(self.u)
        for k in song.FORMS:
            n = len(song.written(k))
            self.assertEqual((rows[k]["cost_cents"], rows[k]["energy_cost"]), (song.SECTION_PROMPTZ * n, per * n))
            self.assertFalse(rows[k]["free_today"])
            self.assertGreater(rows[k]["cost_cents"], DAILY_PROMPT_MAX_CENTS)
            self.assertEqual(sum(s["bars"] for s in rows[k]["sections"]), rows[k]["bars"])
        self.assertTrue(rows["4"]["free_today"])
        self.assertEqual(d["cost_cents"], rows["4"]["cost_cents"])
        self.assertLessEqual(song.SONG_BUDGET_SECONDS, COACH_BUDGET_SECONDS)

    def test_a_song_is_arranged_and_charged_as_quoted(self):
        self.fund(promptz=100)
        quote = {r["key"]: r for r in self.c.get(URL).json()["lengths"]}["song"]
        r, g = self.post()
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual(g.call_count, 7)
        self.assertEqual((d["bars"], d["charged_cents"]), (88, quote["cost_cents"]))
        w = self.wallet()
        self.assertEqual((w.promptz, w.energy), (100 - quote["cost_cents"], 500 - quote["energy_cost"]))
        self.assertEqual(w.prompts_used_today or 0, 0)          # the free allowance is untouched
        drums = next(t for t in d["tracks"] if t["instrument"] == "drums")
        self.assertEqual(len(drums["notes"]), 3 * 11)           # eleven sections played
        self.assertEqual(max(n[1] for n in drums["notes"]), 80 * 4 + 1)
        self.assertEqual(d["sections"][1], {"name": "Verse", "start": 8, "bars": 16})
        midi = self.c.get(f"{URL}{d['id']}/midi/").content
        marks = [e[0] for e in read_midi(midi)[3][0] if e[1] == ("meta", 0x06)]
        self.assertEqual(marks, [s["start"] * 4 * 480 for s in d["sections"]])

    def test_money_covers_what_promptz_do_not(self):
        self.fund(promptz=4, cents=50)
        r, _ = self.post(length="16")
        self.assertEqual(r.status_code, 201)
        w = self.wallet()
        self.assertEqual((w.promptz, w.money_cents), (0, 50 - (song.cost_of("16") - 4)))

    def test_too_little_is_refused_before_the_composer_runs(self):
        self.fund(promptz=song.cost_of("song") - 1)
        r, g = self.post()
        self.assertEqual((r.status_code, g.call_count), (402, 0))

    def test_low_energy_never_refuses_it(self):
        self.fund(promptz=100, energy=3)
        r, _ = self.post(length="16")
        self.assertEqual((r.status_code, self.wallet().energy), (201, 0))

    def test_one_missing_section_charges_nothing(self):
        self.fund(promptz=100)

        def answer(kind, body, **k):
            bad = "This is the BRIDGE" in body["contents"][0]["parts"][0]["text"]
            return reply({"tracks": []} if bad else LOOP), ["m"]
        r, g = self.post(answer)
        self.assertEqual((r.status_code, g.call_count), (502, 8))      # the bridge was tried twice
        self.assertIn("Nothing was charged", r.json()["detail"])
        self.assertEqual((self.wallet().promptz, self.wallet().energy), (100, 500))
        self.assertFalse(InstrumentalWork.objects.exists() or Transaction.objects.filter(user=self.u, kind="spend").exists())

    def test_later_sections_are_written_from_the_verse(self):
        self.fund(promptz=100)
        _, g = self.post(length="16")
        first, second = [c.args[1]["contents"][0]["parts"][0]["text"] for c in g.call_args_list]
        self.assertNotIn("<<<VERSE", first)
        self.assertIn("<<<VERSE", second)

    def test_an_unknown_length_is_refused_and_a_loop_is_as_it_was(self):
        self.assertEqual(self.post(length="album")[0].status_code, 400)
        r, g = self.post(length="", bars=8)
        self.assertEqual((r.status_code, g.call_count, r.json()["charged_cents"], r.json()["sections"]), (201, 1, 0, []))

    def test_a_song_progresses(self):
        names = [s["name"] for s in song.sections_of("song")]
        self.assertEqual(names, ["Intro", "Verse", "Hook", "Verse 2", "Hook", "Bridge", "Final hook", "Outro"])
        self.assertEqual(set(song.written("song")), set(song.ROLE))      # every section has its own instruction

    def test_a_loops_file_has_no_markers(self):
        tracks = iz.clean_tracks(LOOP, ["drums"], 4)
        self.assertNotIn(("meta", 0x06), [e[1] for e in read_midi(iz.midi_bytes(tracks, 90, "A minor"))[3][0]])
