"""PoliticZ — a declared stance, private by default, and never readable through the member search."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import politicz as pz
from apps.economy.models import profile_for
from apps.economy.visibility import DEFAULTS, PRIVATE

U = get_user_model()


class ListTests(TestCase):
    def test_the_list_is_grouped_closed_and_open_logged_out(self):
        r = APIClient().get("/api/economy/politicz/")
        self.assertEqual(r.status_code, 200)
        keys = [o["key"] for g in r.json()["groups"] for o in g["options"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("conservative", keys); self.assertIn("progressive", keys)
        self.assertIn("never moves a rating", r.json()["note"])

    def test_clean_never_refuses(self):
        self.assertEqual(pz.clean_politics(" Libertarian "), "libertarian")
        for junk in ("", None, "nonsense", "left-ish"):
            self.assertEqual(pz.clean_politics(junk), "")

    def test_it_is_private_by_default(self):
        self.assertEqual(DEFAULTS["politics"], PRIVATE)


class ProfileAndSearchTests(TestCase):
    def setUp(self):
        self.me = U.objects.create_user("me", password="x")
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def member(self, name, stance, show=False):
        u = U.objects.create_user(name, password="x")
        p = profile_for(u); p.politics = stance
        if show:
            p.visibility = {"politics": ["member"]}
        p.save()
        return u

    def names(self, q):
        r = self.c.get(f"/api/economy/members/?{q}")
        return {m["username"] for m in r.json().get("members", r.json() if isinstance(r.json(), list) else [])}

    def test_both_writers_clean_and_save_it(self):
        self.c.post("/api/economy/profile/", {"politics": " Green "}, format="json")
        self.assertEqual(profile_for(self.me).politics, "green")
        self.c.patch("/api/auth/me/", {"politics": "socialist"}, format="json")
        self.assertEqual(profile_for(self.me).politics, "socialist")
        self.c.post("/api/economy/profile/", {"politics": "garbage"}, format="json")
        self.assertEqual(profile_for(self.me).politics, "")

    def test_a_hidden_stance_is_never_a_filter_oracle(self):
        self.member("hidden", "conservative", show=False)
        self.member("shown", "conservative", show=True)
        self.member("other", "green", show=True)
        self.assertEqual(self.names("politics=conservative"), {"shown"})

    def test_the_undeclared_never_match(self):
        self.member("blank", "", show=True)
        self.assertEqual(self.names("politics=conservative"), set())

    def test_a_private_stance_is_not_on_the_card(self):
        self.member("hidden", "conservative", show=False)
        r = self.c.get("/api/economy/members/?q=hidden").json()
        rows = r.get("members", r) if isinstance(r, dict) else r
        for m in rows:
            if m["username"] == "hidden":
                self.assertFalse(m.get("politics"))


class QuizTests(TestCase):
    URL = "/api/economy/politicz/test/"

    def post(self, answers):
        return APIClient().post(self.URL, {"answers": answers}, format="json")

    def test_agreeing_with_everything_leans_neither_way(self):
        from apps.economy import politicz_quiz as q
        self.assertEqual(sum(lean for _, _, lean in q.STATEMENTS), 0)
        self.assertEqual(q.position({i: 2 for i in q.IDS}), "center")

    def test_each_line_answered_exactly_comes_back_as_itself(self):
        from apps.economy import politicz_quiz as q
        for k, line in q.OUTLOOKS.items():
            top = self.post({i: v for i, v in line.items() if v is not None}).json()["outlooks"][0]
            self.assertEqual((top["key"], top["percent"], top["differ"]), (k, 100, []))
            self.assertEqual(top["can_declare"], pz.clean_politics(k) == k)
        for k, _label, line in q.PARTIES:
            top = self.post({i: (v or 0) for i, v in line.items()}).json()["parties"]
            self.assertIn((k, 100), [(p["key"], p["percent"]) for p in top])

    def test_known_sides_land_on_their_side_and_ordinary_views_are_never_called_extreme(self):
        from apps.economy import politicz_quiz as q
        full = lambda k: q.position({i: v for i, v in q.OUTLOOKS[k].items() if v is not None})
        self.assertEqual((full("progressive"), full("conservative")), ("left", "right"))
        ends = {q.position({i: 2 * s * lean or 0 for i, _, lean in q.STATEMENTS}) for s in (1, -1)}
        self.assertEqual(ends, {"left", "right"})
        for k in set(q.OUTLOOKS) - set(q.DEFINES):
            got = q.score({i: v for i, v in q.OUTLOOKS[k].items() if v is not None})
            named = {o["key"] for o in got["outlooks"]}
            self.assertNotIn("fascist", named, k)
            self.assertNotIn(got["position"]["key"], ("far_left", "far_right"), k)
        for _k, _label, line in q.PARTIES:      # a party's whole line, with every silence read as "in the middle"
            named = {o["key"] for o in q.score({i: v or 0 for i, v in line.items()})["outlooks"]}
            self.assertFalse(named & {"fascist", "communist"}, _k)

    def test_an_extreme_is_named_only_with_what_defines_it(self):
        from apps.economy import politicz_quiz as q
        for k, far in q.FAR.items():
            mine = {i: v for i, v in q.OUTLOOKS[k].items() if v is not None}
            d = q.score(mine)
            self.assertEqual((d["outlooks"][0]["key"], d["position"]["key"]), (k, far))
            self.assertTrue(d["outlooks"][0]["about"])
            for i in q.DEFINES[k]:
                d = q.score({**mine, i: 0})
                self.assertNotIn(k, {o["key"] for o in d["outlooks"]})

    def test_the_result_says_the_members_own_platform_in_words(self):
        from apps.economy import politicz_quiz as q
        d = q.score({**{i: 0 for i in q.IDS}, "s1": 2, "s5": -1, "e1": 1})
        by = {t["topic"]: t for t in d["platform"]}
        self.assertEqual(by["Abortion"]["wants"], [{"text": q.PLANKS["s1"][0], "strong": True}])
        self.assertEqual(by["Religion and tradition"]["wants"], [{"text": q.PLANKS["s5"][1], "strong": False}])
        self.assertEqual(by["Religion and tradition"]["undecided"], [q.TEXT["s4"]])
        self.assertEqual(set(q.ABOUT), set(q.OUTLOOKS))
        self.assertNotIn("Taxes", [t["topic"] for t in q.platform({"e1": 1})])      # a skipped topic is left out

    def test_a_mixed_bag_names_no_outlook_it_is_not_close_to(self):
        from apps.economy import politicz_quiz as q
        order = [i for _, ids in q.TOPICS for i in ids]
        mixed = {i: 2 - (n * 7) % 5 for n, i in enumerate(order)}
        for shift in range(5):
            d = q.score({i: (v + 2 + shift) % 5 - 2 for i, v in mixed.items()})
            self.assertTrue(all(o["percent"] >= q.CLOSE for o in d["outlooks"]))
            self.assertFalse({o["key"] for o in d["outlooks"]} & set(q.DEFINES))

    def test_every_statement_is_asked_once_under_its_topic(self):
        from apps.economy import politicz_quiz as q
        rows = APIClient().get(self.URL).json()["statements"]
        self.assertEqual(sorted(r["id"] for r in rows), sorted(q.IDS))
        seen = [r["topic"] for r in rows]
        self.assertEqual([t for n, t in enumerate(seen) if n == 0 or seen[n - 1] != t], [t for t, _ in q.TOPICS])

    def test_a_middle_or_short_answer_is_said_and_never_guessed(self):
        from apps.economy import politicz_quiz as q
        d = self.post({i: 0 for i in q.IDS}).json()
        self.assertEqual((d["middle"], d["outlooks"], d["parties"], d["position"]["key"]), (True, [], [], "center"))
        self.assertEqual(self.post({"e1": 2}).status_code, 400)
        for junk in (None, [], "x", {i: 9 for i in q.IDS}, {i: True for i in q.IDS}):
            self.assertEqual(self.post(junk).status_code, 400)

    def test_nothing_is_kept_or_written(self):
        from apps.economy import politicz_quiz as q
        me = U.objects.create_user("quiz", password="x"); profile_for(me)
        c = APIClient(); c.force_authenticate(me)
        with self.assertNumQueries(0):
            r = c.post(self.URL, {"answers": dict(q.OUTLOOKS["green"])}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(profile_for(me).politics, "")
