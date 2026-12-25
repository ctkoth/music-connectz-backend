"""Corey's own voice in BookZ: whose it is, who can get at it, and what a listener hears."""
import io
import json
import math
import struct
import sys
import tempfile
import types
import wave
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import narrator as N
from apps.economy import narrator_render as R
from apps.economy import whatsnew
from apps.economy.models import BookNarration, BookSummary, HouseVoice, membership_for

BOOKZ, VOICE, IN = "/api/economy/bookz/", "/api/economy/bookz/voice/", "/api/economy/bookz/narration/"
LINES = [{"h": True, "t": "One"}, {"h": False, "t": "First thing."}, {"h": False, "t": "Last thing."}]
MP3 = b"ID3" + bytes(range(256)) * 20
META = {"starts": [0, 1.5, 4.25], "seconds": 6.5, "redone": 1, "stretches": 3, "took": 60, "unsure": []}
MEDIA = tempfile.mkdtemp()


def clip(seconds=12, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 9))) for i in range(int(seconds * rate))))
    return SimpleUploadedFile("me.wav", out.getvalue(), content_type="audio/wav")


def member(name, owner=False, tier="free"):
    u = get_user_model().objects.create_user(name, f"{name}@e.com", "pw-Long-enough-1", is_superuser=owner)
    m = membership_for(u)
    m.tier = tier
    m.save()
    c = APIClient()
    c.force_authenticate(u)
    return u, c


@override_settings(MEDIA_ROOT=MEDIA, MODAL_TOKEN_ID="ak", MODAL_TOKEN_SECRET="as", API_PUBLIC_URL="https://api.test")
class Base(TestCase):
    def setUp(self):
        self.corey, self.oc = member("corey", owner=True)
        self.u, self.c = member("reader")

    def give(self):
        r = self.oc.post(VOICE, {"clip": clip(), "mine": "true"})
        self.assertEqual(r.status_code, 201, r.data)
        return HouseVoice.objects.get(key="corey")

    def summary(self, book="dune", minutes=5, voice="preset:corey:s", owner=None):      # slang is what a new member starts with
        return BookSummary.objects.create(book_key=book, minutes=minutes, voice=voice, owner=owner, lines=LINES)

    def heard(self, c=None, book="dune", minutes=5):
        return (c or self.c).get(f"{BOOKZ}summary/?book={book}&minutes={minutes}").json()["narration"]


class TheClipTests(Base):
    def test_only_the_owner_can_give_see_switch_or_remove_the_voice(self):
        for call in (self.c.get(VOICE), self.c.post(VOICE, {"clip": clip(), "mine": "true"}), self.c.patch(VOICE, {"on": False}, format="json"),
                     self.c.delete(VOICE)):
            self.assertEqual(call.status_code, 403)
        self.assertEqual(APIClient().get(VOICE).status_code, 401)
        self.assertFalse(HouseVoice.objects.exists())

    def test_it_has_to_be_said_to_be_your_own(self):
        r = self.oc.post(VOICE, {"clip": clip()})
        self.assertEqual(r.status_code, 400)
        self.assertIn("own voice", r.data["detail"])
        self.assertFalse(HouseVoice.objects.exists())

    def test_the_clip_is_kept_as_one_channel_and_comes_back_out_of_nothing(self):
        v = self.give()
        with wave.open(io.BytesIO(bytes(v.clip))) as w:
            self.assertEqual((w.getnchannels(), w.getframerate()), (1, 24000))
            self.assertAlmostEqual(w.getnframes() / 24000, 12, delta=.1)
        s = self.summary()
        N.keep(s, v, MP3, META)
        for c, url in ((self.oc, VOICE), (self.oc, BOOKZ), (self.c, BOOKZ), (self.c, f"{BOOKZ}summary/?book=dune&minutes=5")):
            body = c.get(url).content
            self.assertNotIn(v.mark.encode(), body)
            self.assertNotIn(b"RIFF", body)
            self.assertNotIn(b"clip\"", body)

    def test_a_clip_of_the_wrong_length_or_kind_is_refused_with_the_reason(self):
        for f, word in ((clip(3), "3 seconds"), (clip(45), "45 seconds"), (SimpleUploadedFile("a.txt", b"hello"), "opened as audio")):
            r = self.oc.post(VOICE, {"clip": f, "mine": "true"})
            self.assertEqual(r.status_code, 400)
            self.assertIn(word, r.data["detail"])
        self.assertEqual(self.oc.post(VOICE, {"mine": "true"}).status_code, 400)

    def test_a_clip_in_two_parts_is_still_in_two_parts_after_it_is_kept(self):
        """The reader finds the join by its dead silence, so opening and re-writing the file must not put a hiss in it."""
        a = clip(12, 24000).read()
        two = a[44:] + bytes(48000) + a[44:]
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(two)
        self.oc.post(VOICE, {"clip": SimpleUploadedFile("two.wav", out.getvalue()), "mine": "true"})
        with wave.open(io.BytesIO(bytes(HouseVoice.objects.get().clip))) as w:
            x = struct.unpack(f"<{w.getnframes()}h", w.readframes(w.getnframes()))
        self.assertEqual([round(len(p) / 24000) for p in R.split(x, 24000)], [12, 12])

    def test_the_owner_sees_what_is_read_waiting_and_why_nothing_happens(self):
        v = self.give()
        N.keep(self.summary(), v, MP3, META)
        self.summary("1984")
        d = self.oc.get(VOICE).json()
        self.assertEqual((d["ready"], d["waiting"], d["voice"]["on"], d["why_not"]), (1, 1, True, ""))
        with override_settings(MODAL_TOKEN_ID=""):
            self.assertIn("MODAL_TOKEN_ID", self.oc.get(VOICE).json()["why_not"])


class RemovingTests(TransactionTestCase):
    """On commit, so not inside a test's own transaction."""

    @override_settings(MEDIA_ROOT=MEDIA)
    def test_removing_the_voice_or_the_account_removes_every_reading_and_its_file(self):
        for how in ("remove", "account"):
            u, c = member("corey", owner=True)
            c.post(VOICE, {"clip": clip(), "mine": "true"})
            s, _ = BookSummary.objects.get_or_create(book_key="dune", minutes=5, voice="preset:corey", defaults={"lines": LINES})
            n = N.keep(s, HouseVoice.objects.get(), MP3, META)
            store, name = n.file.storage, n.file.name
            self.assertTrue(store.exists(name))
            if how == "remove":
                self.assertEqual(c.delete(VOICE).json()["voice"], None)
                u.delete()
            else:
                u.delete()
            self.assertFalse(store.exists(name), how)
            self.assertFalse(HouseVoice.objects.exists() or BookNarration.objects.exists(), how)
            self.assertTrue(BookSummary.objects.exists())             # the words are everybody's and stay

    @override_settings(MEDIA_ROOT=MEDIA)
    def test_a_new_reading_replaces_the_old_file(self):
        u, c = member("corey", owner=True)
        c.post(VOICE, {"clip": clip(), "mine": "true"})
        s = BookSummary.objects.create(book_key="dune", minutes=5, voice="preset:corey", lines=LINES)
        a = N.keep(s, HouseVoice.objects.get(), MP3, META).file
        b = N.keep(s, HouseVoice.objects.get(), MP3 + b"x", META).file
        self.assertNotEqual(a.name, b.name)
        self.assertFalse(a.storage.exists(a.name))
        self.assertTrue(b.storage.exists(b.name))


class HearingItTests(Base):
    def test_with_no_voice_given_nothing_changes(self):
        self.summary()
        self.assertIsNone(self.heard())
        self.assertIsNone(self.c.get(BOOKZ).json()["read_by"])

    def test_it_is_on_its_way_and_then_it_plays_with_a_time_for_every_line(self):
        v = self.give()
        s = self.summary()
        n = self.heard()
        self.assertEqual((n["state"], n["by"]), ("coming", "Corey"))
        self.assertNotIn("url", n)
        N.keep(s, v, MP3, META)
        n = self.heard()
        self.assertEqual((n["state"], n["starts"], n["seconds"]), ("ready", META["starts"], 6.5))
        self.assertIn("made by AI", n["note"])
        self.assertEqual(self.c.get(BOOKZ).json()["read_by"], {"who": "Corey", "books": {"dune": [5]}})
        r = APIClient().get(n["url"].split("testserver")[1])          # an <audio> tag sends no sign-in
        self.assertEqual((r.status_code, b"".join(r.streaming_content)), (200, MP3))

    def test_it_is_not_promised_when_it_cannot_be_made(self):
        self.give()
        s = self.summary()
        with override_settings(MODAL_TOKEN_ID=""):
            self.assertIsNone(self.heard())
        BookNarration.objects.create(summary=s, voice=HouseVoice.objects.get(), tries=N.TRIES)
        self.assertIsNone(self.heard())

    def test_switched_off_or_changed_the_old_reading_is_not_played(self):
        v = self.give()
        N.keep(self.summary(), v, MP3, META)
        self.oc.patch(VOICE, {"on": False}, format="json")
        self.assertIsNone(self.heard())
        self.oc.patch(VOICE, {"on": True}, format="json")
        self.assertEqual(self.heard()["state"], "ready")
        self.assertEqual(self.oc.patch(VOICE, {"on": "off"}, format="json").status_code, 400)
        HouseVoice.objects.update(mark="another clip")
        self.assertEqual(self.heard()["state"], "coming")

    def test_only_the_corey_voice_is_read_by_corey(self):
        self.give()
        self.assertIsNone(N.for_listener(self.summary(voice="preset:lilith")))
        self.assertIsNone(N.for_listener(self.summary("1984", voice="custom:3:abc", owner=self.u)))
        self.assertEqual(N.waiting(HouseVoice.objects.get()).count(), 0)

    def test_each_wording_of_the_corey_voice_is_its_own_reading(self):
        v = self.give()
        clean, slang = self.summary(voice="preset:corey"), self.summary()
        self.assertEqual(set(N.waiting(v)), {clean, slang})
        N.keep(slang, v, MP3, META)
        self.assertEqual((N.for_listener(clean)["state"], N.for_listener(slang)["state"]), ("coming", "ready"))
        self.assertIsNone(N.read_books("preset:corey", None, 5))          # the shelf promises only the words this member hears
        self.assertEqual(N.read_books("preset:corey:s", None, 5)["books"], {"dune": [5]})

    def test_emoji_are_never_handed_to_the_reader(self):
        s = self.summary()
        s.lines = [{"h": True, "t": "🔥 One"}, {"h": False, "t": "It burns 🌶️, slowly."}]
        self.assertEqual([x["t"] for x in N.job_for(None, [s], 60)["items"][0]["lines"]], ["One", "It burns, slowly."])

    def test_a_longer_reading_than_the_plan_allows_is_not_on_the_shelf(self):
        v = self.give()
        N.keep(self.summary(minutes=15), v, MP3, META)
        self.assertIsNone(self.c.get(BOOKZ).json()["read_by"])
        _, statz = member("s", tier="statz")
        self.assertEqual(statz.get(BOOKZ).json()["read_by"], {"who": "Corey", "books": {"dune": [15]}})


class TheFileTests(Base):
    def setUp(self):
        super().setUp()
        self.n = N.keep(self.summary(), self.give(), MP3, META)
        self.url = f"{IN}{self.n.pk}/{self.n.file.name.split('/')[-1]}"

    def ask(self, spec=None):
        r = APIClient().get(self.url, **({"HTTP_RANGE": spec} if spec else {}))
        return r, b"".join(r.streaming_content) if r.streaming else b""

    def test_a_player_can_jump(self):
        r, body = self.ask()
        self.assertEqual((r.status_code, r["Accept-Ranges"], body), (200, "bytes", MP3))
        size = len(MP3)
        for spec, want, where in (("bytes=0-1", MP3[:2], f"bytes 0-1/{size}"), ("bytes=100-", MP3[100:], f"bytes 100-{size - 1}/{size}"),
                                  ("bytes=-5", MP3[-5:], f"bytes {size - 5}-{size - 1}/{size}"), ("bytes=10-999999", MP3[10:], f"bytes 10-{size - 1}/{size}")):
            r, body = self.ask(spec)
            self.assertEqual((r.status_code, body, r["Content-Range"], r["Content-Length"]), (206, want, where, str(len(want))), spec)
        self.assertEqual(self.ask(f"bytes={size}-")[0].status_code, 416)
        for junk in ("bytes=-", "lines=1-2", "bytes=5-2x"):
            self.assertEqual(self.ask(junk)[0].status_code, 200, junk)

    def test_the_name_and_the_number_have_to_agree(self):
        self.assertEqual(APIClient().get(f"{IN}{self.n.pk}/guess.mp3").status_code, 404)
        self.n.file.storage.delete(self.n.file.name)
        self.assertEqual(APIClient().get(self.url).status_code, 404)


class HandingOverTests(Base):
    def setUp(self):
        super().setUp()
        self.v, self.s = self.give(), self.summary()

    def send(self, mp3=MP3, meta=None, ticket=None, **kw):
        head = {"HTTP_X_NARRATION": N.ticket(self.s.pk, MP3) if ticket is None else ticket}
        return APIClient().post(IN, {"file": SimpleUploadedFile("n.mp3", mp3), "meta": json.dumps(meta or {**META, "voice_mark": self.v.mark})}, **head, **kw)

    def test_the_cron_hands_a_reading_over_and_it_plays(self):
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.heard()["state"], "ready")

    def test_nobody_else_can(self):
        for r in (self.send(ticket=""), self.send(ticket="made-up"), self.send(mp3=MP3 + b"another file"),
                  self.send(ticket=N.signing.dumps({"s": self.s.pk, "h": "0" * 64}, salt="something.else"))):
            self.assertEqual(r.status_code, 403)
        with patch("django.core.signing.time.time", return_value=0):
            old = N.ticket(self.s.pk, MP3)
        self.assertEqual(self.send(ticket=old).status_code, 403)
        self.assertFalse(BookNarration.objects.exists())

    def test_a_reading_that_no_longer_fits_is_refused(self):
        ok = {**META, "voice_mark": self.v.mark}
        for bad in ({**ok, "voice_mark": "older"}, {**ok, "starts": [0, 1]}, {**ok, "starts": [0, 5, 2]}, {**ok, "starts": [0, "x", 2]}, {**ok, "starts": None}):
            self.assertEqual(self.send(meta=bad).status_code, 409, bad)
        page = b"<html>not audio</html>" * 80
        self.assertEqual(self.send(mp3=page, ticket=N.ticket(self.s.pk, page)).status_code, 409)
        self.assertFalse(BookNarration.objects.exclude(file="").exists())


class MakingThemTests(Base):
    def reader(self, *results, stop=None):
        """A stand-in for the container: reads the first len(results), then stops the way it is told to."""
        def make(voice, todo, budget):
            self.asked = [s.book_key for s in todo]
            for s, _ in zip(todo, results):
                yield s, MP3, META
            if stop:
                raise N.NarratorError(stop)
        return make

    def run_it(self, *a, **k):
        return N.run_due(make=self.reader(*a, **k), deliver=N.keep)

    def test_an_hour_with_nothing_waiting_opens_no_container(self):
        make = MagicMock()
        self.assertEqual(N.run_due(make=make)[0], 0)
        self.give()
        self.assertEqual(N.run_due(make=make)[0], 0)
        make.assert_not_called()
        with override_settings(MODAL_TOKEN_ID=""):
            self.assertIn("isn't connected", N.run_due()[1])

    def test_the_newest_is_read_first_and_none_is_read_twice(self):
        self.give()
        for b in ("dune", "1984", "sapiens"):
            self.summary(b)
        self.assertEqual(self.run_it(1, 1)[0], 2)
        self.assertEqual(self.asked, ["sapiens", "1984", "dune"])
        self.assertEqual(self.run_it(1, 1)[0], 1)
        self.assertEqual(self.asked, ["dune"])
        self.assertEqual(self.run_it(1)[0], 0)

    def test_no_time_left_is_not_held_against_a_summary_but_breaking_the_reader_is(self):
        self.give()
        a, b = self.summary("dune"), self.summary("1984")
        for _ in range(5):
            self.run_it()                                             # out of time every hour
        self.assertEqual(set(BookNarration.objects.values_list("tries", flat=True)), {0})
        for i in range(N.TRIES):
            made, said = self.run_it(stop="it fell over")
            self.assertEqual(made, 0)
            self.assertIn("fell over", said)
            BookNarration.objects.update(tried_at=timezone.now() - timedelta(hours=3))
        self.assertEqual(BookNarration.objects.get(summary=b).tries, N.TRIES)
        self.assertEqual(self.run_it(1)[0], 1)                        # the one that broke it no longer stands in the way
        self.assertEqual(self.asked, ["dune"])
        self.assertTrue(BookNarration.objects.get(summary=a).file)
        self.assertEqual(self.oc.get(VOICE).json()["gave_up"], 1)

    def test_after_a_new_clip_everything_is_read_again_and_a_breaking_one_still_gives_up(self):
        N.keep(self.summary(), self.give(), MP3, META)
        self.assertEqual(self.run_it(1)[0], 0)
        self.oc.post(VOICE, {"clip": clip(14), "mine": "true"})
        for i in range(N.TRIES + 1):                                  # it still has the old reading's file, which must not make it special
            self.asked = []
            self.run_it(stop="it fell over")
            self.assertEqual(bool(self.asked), i < N.TRIES, i)
            BookNarration.objects.update(tried_at=timezone.now() - timedelta(hours=3))
        self.assertIsNone(self.heard())
        self.oc.post(VOICE, {"clip": clip(16), "mine": "true"})
        self.assertEqual(self.run_it(1)[0], 1)
        self.assertEqual(self.heard()["state"], "ready")

    def test_one_being_read_is_not_started_twice(self):
        self.give()
        s = self.summary()
        BookNarration.objects.create(summary=s, voice=HouseVoice.objects.get(), tries=1, tried_at=timezone.now())
        self.assertEqual(self.run_it(1)[0], 0)

    def test_the_day_has_a_ceiling(self):
        self.give()
        n = N.keep(self.summary("dune"), HouseVoice.objects.get(), MP3, {**META, "took": N.MINUTES_A_DAY * 60})
        self.summary("1984")
        self.assertEqual(self.run_it(1)[0], 0)
        BookNarration.objects.filter(pk=n.pk).update(made_at=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.run_it(1)[0], 1)

    def test_the_container_gets_the_clip_and_the_lines_no_network_and_is_always_closed(self):
        v, s = self.give(), self.summary()
        files = {f"/job/{s.pk}.json": json.dumps(META), f"/job/{s.pk}.mp3": MP3}
        for code in (0, 1):
            fs = MagicMock()
            fs.write_bytes.side_effect = lambda data, path: files.__setitem__(path, data)
            fs.write_text.side_effect = lambda text, path: files.__setitem__(path, text)
            fs.read_text.side_effect = fs.read_bytes.side_effect = lambda path: files[path]
            box = MagicMock(filesystem=fs)
            box.exec.return_value = MagicMock(stdout=["read 1\n"], wait=lambda: code, stderr=MagicMock(read=lambda: "oh no"))
            fake = MagicMock()
            fake.Sandbox.create.return_value = box
            with patch.dict(sys.modules, {"modal": fake}):
                got = []
                try:
                    for x in N.on_modal(v, [s], 600):
                        got.append(x)
                except N.NarratorError:
                    self.assertEqual(code, 1)
                self.assertEqual(got, [(s, MP3, META)])                # what it finished is kept even when it then fell over
            self.assertTrue(fake.Sandbox.create.call_args.kwargs["block_network"])
            self.assertEqual(files["/job/voice.wav"], bytes(v.clip))
            job = json.loads(files["/job/job.json"])
            self.assertEqual(job["items"], [{"id": str(s.pk), "lines": LINES}])
            box.terminate.assert_called_once()

    def test_the_real_modal_library_takes_the_container_as_it_is_described(self):
        """Building the description talks to nobody, so a renamed argument shows here and not in the first paid run."""
        import inspect

        import modal
        self.assertTrue(N._image(modal))
        known = inspect.signature(modal.Sandbox.create).parameters
        for k in ("image", "app", "gpu", "cpu", "memory", "timeout", "block_network"):
            self.assertIn(k, known)


class TheNoticeTests(Base):
    def test_members_are_told_only_once_there_is_something_to_hear(self):
        row = next(f for f in whatsnew.FEATURES if f["key"] == "bookz_corey")
        self.assertFalse(row["when"]())
        N.keep(self.summary(), self.give(), MP3, META)
        self.assertTrue(row["when"]())


class WhatIsSaidTests(SimpleTestCase):
    def test_figures_and_our_names_are_written_the_way_they_are_said(self):
        for t, want in (("In 1984 it sold 25,000 copies for $3.50, up 12%.",
                         "In nineteen eighty-four it sold twenty-five thousand copies for three dollars and fifty cents, up twelve percent."),
                        ("The 1990s, the 1910s and the 1900s.", "The nineteen nineties, the nineteen tens and the nineteen hundreds."),
                        ("The 21st, 12th and 40th day of 2008.", "The twenty-first, twelfth and fortieth day of two thousand eight."),
                        ("BookZ and Music ConnectZ, RapZ & StatZ.", "Books and Music Connects, Raps and Stats."),
                        ("$2 million, 1.5 times, 1066, 1905 and 0.", "two million dollars, one point five times, ten sixty-six, nineteen oh five and zero."),
                        ("Zoe sat in NZ with JAZZ.", "Zoe sat in NZ with JAZZ."), ("Yes and/or no…", "Yes or no.")):
            self.assertEqual(R.for_the_ear(t), want)

    def test_a_line_is_cut_at_sentences_and_no_word_is_lost(self):
        t = ("One here. " * 30 + "A long one, " + "with many parts, " * 30 + "that ends. Done?").strip()
        got = R.stretches(t)
        self.assertEqual(" ".join(got), t)
        self.assertTrue(all(len(x) <= R.STRETCH * 1.35 for x in got))
        self.assertEqual(R.stretches("Short."), ["Short."])
        self.assertLessEqual(max(map(len, R.stretches("word " * 200))), R.STRETCH * 1.35)

    def test_a_swapped_word_is_caught_and_a_different_spelling_is_not(self):
        self.assertAlmostEqual(R.wrong("So stop asking how big your goal is.", "So start asking how big your goal is"), 1 / 8)
        self.assertEqual(R.wrong("It's 12% better, and that can't last.", "It is twelve percent better and that cannot last."), 0)
        self.assertEqual(R.wrong("Dr. Grey didn't go.", "Doctor Gray did not go"), 0)
        self.assertGreater(R.wrong("He did not go.", "He did go."), 0)
        self.assertEqual(R.wrong("One two.", ""), 1)
        said = "None of that asked for your permission, but the story you tell yourself is still in your hands."
        self.assertLess(R.wrong(said, said.replace("asked", "asks")), .02)         # nobody could hear the difference
        self.assertGreater(R.wrong(said, said.replace("asked", "called")), .05)
        self.assertGreater(R.wrong("It is his.", "It is hid."), .3)                # too short to have an ending to lose

    def test_a_clip_with_a_dead_second_in_it_is_two_and_a_pause_is_not(self):
        r = 100
        talk, sound, dead = [.1] * (8 * r), [.2] * (9 * r), [0] * r
        secs = lambda x: [len(p) / r for p in R.split(x, r)]                      # noqa: E731
        self.assertEqual(secs(talk + dead + sound), [8, 9])
        self.assertEqual(secs(dead + talk + dead + sound), [9, 9])                 # silence at the start is not the join
        for whole in (talk, talk + dead[:50] + sound, talk + dead + [.1] * r, talk + [.0001] * r + sound):
            self.assertEqual(len(R.split(whole, r)), 1)

    def test_the_better_try_is_the_one_with_the_right_words(self):
        good, swapped = {"wrong": 0, "like": .7}, {"wrong": .1, "like": .95}
        self.assertTrue(R.better(good, swapped))
        self.assertFalse(R.better(swapped, good))
        self.assertTrue(R.better({"wrong": 0, "like": .9}, good))

    def test_nothing_that_could_be_a_voice_is_in_this_repository(self):
        import subprocess
        from pathlib import Path
        root = Path(N.__file__).resolve().parents[2]
        r = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True)
        if r.returncode:
            self.skipTest("not a checkout")
        sounds = [f for f in r.stdout.split("\n") if f.lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg", ".safetensors", ".pt", ".npy"))]
        self.assertEqual([f for f in sounds if "voice" in f.lower() or "corey" in f.lower()], [])
