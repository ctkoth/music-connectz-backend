"""The whole song and each part of it, scored apart, and each part's score credited to who made it with which skill."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.economy import coachsections as cs
from apps.economy import postparts as pp
from apps.economy import ratez, songparts
from apps.economy.models import ItemRating, Post, PostPart, SkillRating, TakeScore, profile_for
from apps.economy.royaltyfactor import coach_skill_key
from apps.economy.vocalcoach import score_take, strength_weighted_exact

User = get_user_model()
RAP = {"flow": 9, "timing": 8, "breath": 6, "clarity": 7, "delivery": 9}
SING = {"pitch": 6, "tone": 8, "breath": 5, "range": 7, "agility": 6}
ANY = {"timing": 7, "tone": 8, "technique": 6, "dynamics": 7, "cleanliness": 7}


def entry(app_key, scores, **kw):
    return {"app_key": app_key, "artist": None, "where": "", "scores": scores, "strength": "s", "fix": "f", **kw}


def reply(**kw):
    r = mock.Mock(status_code=200, text="")
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({"score": 7, "scores": RAP, **kw})}]}}]}
    return r, ["m"]


def listen(app_key, seen=None, declared=(), artists=(), my_part=None, user=None, **answer):
    def gen(kind, body, **_):
        if seen is not None:
            seen.append(body["contents"][0]["parts"][0]["text"])
        return reply(**answer)
    with mock.patch("apps.economy.vocalcoach._key", return_value="k"), \
            mock.patch("apps.economy.vocalcoach.generate_content", side_effect=gen):
        out, err = score_take(app_key, None, "", genre="Rap", target="", difficulty="builder", think=False, user=user,
                              declared=declared, artists=artists, my_part=my_part, link_part={"file_data": {"file_uri": "x"}})
    assert err is None, err
    return out


class WholeAndPartTests(SimpleTestCase):
    def test_a_song_with_nothing_declared_gets_a_number_for_every_section(self):
        seen = []
        out = listen("rapz", seen, parts=[{"label": "Verse 1", "from": 20, "to": 76, "scores": RAP, "why": "tight"},
                                          {"label": "Hook", "from": 76, "to": 100, "scores": {**RAP, "flow": 3}},
                                          {"label": "Outro", "scores": {"flow": 5}}, {"scores": RAP}, "x"])
        self.assertIn("EACH PART, AS WELL AS THE WHOLE", seen[0])
        v, h = out["parts"]
        self.assertEqual((v["label"], v["from"], v["to"], v["exact"], v["who"]),
                         ("Verse 1", 20, 76, strength_weighted_exact(RAP), []))
        self.assertLess(h["exact"], v["exact"])

    def test_the_parts_never_move_the_overall(self):
        whole = listen("rapz")["score_exact"]
        self.assertEqual(listen("rapz", parts=[{"label": "V", "scores": {k: 1 for k in RAP}}])["score_exact"], whole)

    def test_no_parts_heard_says_nothing(self):
        self.assertNotIn("parts", listen("rapz"))


class BandTests(SimpleTestCase):
    LINEUP = [entry("rapz", RAP), entry("producez", {}), entry("drumz", None), entry("other", ANY, instrument="trombone")]

    def test_every_player_and_the_beat_is_scored_in_every_section(self):
        from apps.economy.instruments import INSTRUMENTS
        drums = {k: 8 for k in INSTRUMENTS["drumz"]["scores"]}
        beat = {k: 6 for k in INSTRUMENTS["producez"]["scores"]}
        band = [entry("rapz", RAP), entry("producez", beat), entry("drumz", drums), entry("other", ANY, instrument="trombone")]
        seen = []
        out = listen("songz", seen, lineup=band, scores={}, parts=[
            {"label": "Verse 1", "from": 20, "to": 76, "by": n, "scores": e["scores"]} for n, e in enumerate(band, 1)])
        self.assertIn("LIVE BAND", seen[0])
        self.assertEqual([p["job"] for p in out["parts"]], ["Rapper", "Beat & production", "Drummer", "Trombone"])
        self.assertEqual({p["from"] for p in out["parts"]}, {20})

    def test_an_instrument_we_do_not_know_is_left_out_and_never_named_by_the_model(self):
        self.assertEqual(songparts.clean_lineup([entry("other", ANY, instrument="kazoo"), entry("other", ANY)]), [])
        row = songparts.view(songparts.clean_lineup([entry("other", ANY, instrument="Cello")]), "premium")["parts"][0]
        self.assertEqual((row["label"], row["who"], row["open_in"]["tab"]), ("Cello", "Cello", ""))
        self.assertEqual(len(row["dims"]), 5)

    def test_a_left_out_line_up_entry_never_shifts_the_ones_after_it(self):
        out = listen("songz", scores={}, lineup=[entry("rapz", {"flow": 8}), entry("singz", SING)],
                     parts=[{"label": "Hook", "by": 2, "scores": SING}])
        self.assertEqual(out["parts"][0]["job"], "Vocalist")

    def test_a_bass_guitar_is_a_bass(self):
        self.assertEqual([coach_skill_key(s) for s in ("bass_guitar", "electric_guitar", "saxophone", "trumpet")],
                         ["bassz", "guitarz", "saxz", "trumpetz"])


class CreditedTests(TestCase):
    def setUp(self):
        self.a, self.b, self.fan = [User.objects.create_user(n, f"{n}@e.com", "pw-Long-enough-1") for n in ("usera", "userb", "fan")]
        for u, skills in ((self.a, ["rapping"]), (self.b, ["drums", "lead_vocals"])):
            p = profile_for(u)
            p.personas = [{"key": "independent_artist", "name": "Artist", "skills": [{"name": s} for s in skills]}]
            p.coach_counts_for_skillz = True
            p.save()
        self.post = Post.objects.create(author=self.a, title="Song", visibility="public", skills_used=["rapping"],
                                        contributors=[{"username": "userb", "slot": "audio"}])
        self.client = APIClient()
        self.client.force_authenticate(self.a)

    def put(self, *parts):
        return self.client.put(f"/api/economy/postz/{self.post.id}/parts/", {"parts": list(parts)}, format="json")

    def verse(self, **kw):
        r = self.put({"name": "Verse 1", "start_s": 20, "end_s": 76, "credits": ["usera", "userb"],
                      "skills": {"usera": ["rapping"], "userb": ["drums"]}, **kw})
        self.assertEqual(r.status_code, 200, r.content)
        return PostPart.objects.get(post=self.post)

    def test_a_part_names_its_people_and_only_skills_they_really_have(self):
        part = self.verse()
        self.assertEqual(part.skills, {"usera": ["rapping"], "userb": ["drums"]})
        r = self.put({"name": "Verse 1", "credits": ["userb"], "skills": {"userb": ["rapping"]}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("@userb", r.data["detail"])
        shown = self.client.get(f"/api/economy/postz/{self.post.id}/").data
        self.assertEqual(shown["parts"][0]["skills"]["userb"], ["drums"])

    def test_the_model_gets_the_part_and_never_the_people(self):
        self.verse()
        declared, seen = cs.declared_for(self.post), []
        artists = cs.artists_from(declared)
        self.assertEqual([(a["name"], a["app_key"], a["where"]) for a in artists],
                         [("usera", "rapz", ["Verse 1"]), ("userb", "drumz", ["Verse 1"])])
        listen("songz", seen, declared=declared, artists=artists, scores={})
        self.assertIn("P1: Verse 1, 0:20 to 1:16", seen[0])
        self.assertNotIn("usera", seen[0])

    def test_each_score_lands_on_who_did_that_and_not_on_everybody_in_the_part(self):
        self.verse()
        declared = cs.declared_for(self.post)
        lineup = songparts.clean_lineup([entry("rapz", RAP), entry("singz", SING)])
        rows = cs.clean([{"id": "P1", "by": 1, "scores": RAP}, {"id": "P1", "by": 2, "scores": SING}, {"id": "P9", "scores": RAP}],
                        "songz", declared=declared, lineup=lineup)
        self.assertEqual([(r["label"], r["from"], r["to"], r["who"], r["skills"]) for r in rows],
                         [("Verse 1", 20, 76, ["usera"], ["rapping"]), ("Verse 1", 20, 76, [], [])])

    def test_the_coach_counts_with_the_persons_own_part_and_not_the_whole_take(self):
        part = self.verse()
        rows = cs.kept(cs.clean([{"id": "P1", "scores": RAP}], "rapz", declared=cs.declared_for(self.post)))
        TakeScore.objects.create(user=self.a, app_key="rapz", ref=f"post:{self.post.id}", overall=3, read={"parts": rows})
        got = pp.coach_reading(self.post, part)
        self.assertEqual((got["median"], got["whole_take"]), (strength_weighted_exact(RAP), False))
        TakeScore.objects.create(user=self.b, app_key="drumz", ref=f"post:{self.post.id}", overall=3, read={})
        self.assertTrue(pp.coach_reading(self.post, part)["whole_take"])

    def rate(self, item, score):
        c = APIClient()
        c.force_authenticate(self.fan)
        with mock.patch("apps.economy.social.post_interaction_block", return_value=None):
            r = c.post("/api/economy/social/rate/", {"item": item, "score": score}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def skill(self, user, name):
        return next((s for s in ratez.skills_of(user) if s["skill"] == name), {}).get("rating")

    def test_a_parts_rating_is_apart_from_the_songs_and_lands_on_each_persons_skill(self):
        Post.objects.filter(pk=self.post.pk).update(contributors=[])
        self.post.refresh_from_db()
        part = PostPart.objects.create(post=self.post, name="Verse 1", credits=["usera"], skills={"usera": ["rapping"]})
        whole, item = f"post:{self.post.id}", f"part:{part.id}"
        self.rate(whole, 9)
        self.assertEqual(self.skill(self.a, "rapping"), 9)
        self.rate(item, 4)
        self.assertEqual(self.skill(self.a, "rapping"), 4)                       # one listener, one voice per skill
        self.assertEqual(ItemRating.objects.get(item_id=whole).score, 9)         # the song keeps its own
        self.rate(whole, 10)
        self.assertEqual(self.skill(self.a, "rapping"), 4)
        work = ratez.skill_showcase(self.a, self.fan)[0]["work"]
        self.assertEqual([(w["title"], w["rating"]) for w in work], [("Song · Verse 1", 4)])
        self.rate(item, 0)
        self.assertEqual(self.skill(self.a, "rapping"), 10)
        self.rate(whole, 0)
        self.assertFalse(SkillRating.objects.exists())

    def test_an_anonymous_posts_parts_name_nobody(self):
        self.verse()
        self.post.anonymous = True
        row = pp.summaries([self.post])[self.post.id][0]
        self.assertEqual((row["name"], row["credits"], row["skills"]), ("Verse 1", [], {}))
