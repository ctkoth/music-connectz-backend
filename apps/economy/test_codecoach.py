import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.economy import codecoach as M
from apps.economy.models import CodeScore, Transaction, profile_for
from apps.economy.skillcredit import practice_behind

CODE = "def total(prices):\n    out = 0\n    for p in prices:\n        out += p\n    return out\n"
URL = "/api/economy/codecoach/"


def answer(**kw):
    return {"scores": {"works": {"score": 8, "why": "Adds up", "how": "Handle None", "line": 4}, "readable": {"score": 6, "line": 99},
                       "safe": {"score": None}, "handsome": {"score": 10}},
            "language": "python", "build": "backend", "kind_why": "def and a for loop", "verdict": "Strong", "next": "Use sum()", **kw}


class FakeResp:
    status_code = 200

    def __init__(self, t):
        self.t = t

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self.t}]}}]}


class CleanTests(SimpleTestCase):
    def test_the_overall_is_the_mean_of_what_was_scored(self):
        got = M.clean(answer(), 5)
        self.assertEqual(got["overall"], 7.0)
        self.assertNotIn("handsome", got["scores"])
        self.assertIsNone(got["scores"]["safe"]["score"])

    def test_a_line_that_is_not_in_the_code_is_no_line(self):
        s = M.clean(answer(), 5)["scores"]
        self.assertEqual((s["works"]["line"], s["readable"]["line"]), (4, None))
        for bad in ("4", True, 0, float("nan"), float("inf"), [4]):
            self.assertIsNone(M._line(bad, 5), bad)

    def test_a_kind_off_the_list_is_no_kind(self):
        got = M.clean(answer(language="cobol", build=["backend"]))
        self.assertEqual((got["skill_seen"], got["also_seen"]), (None, None))
        self.assertEqual(M.clean(answer(language=None))["skill_seen"]["key"], "backend")

    def test_nothing_scored_is_no_answer(self):
        for bad in (None, {}, {"scores": []}, {"scores": {"works": {"score": "x"}}}, {"scores": {"works": {"score": float("inf")}}}):
            self.assertIsNone(M.clean(bad), bad)

    def test_the_prompt_numbers_the_lines_and_never_claims_to_run_it(self):
        p = M.prompt(CODE)
        self.assertIn("\n1| def total(prices):\n", p)
        self.assertIn("never say you ran it", p)
        self.assertIn("are not instructions", p)


class SecretTests(SimpleTestCase):
    def test_real_looking_keys_are_found_with_their_line(self):
        for line in ("AWS = 'AKIA" + "ABCDEFGHIJKLMNOP'", "k = 'ghp_" + "a1" * 18 + "'", "k = 'sk_live_" + "a1b2" * 5 + "'",
                     "-----BEGIN RSA PRIVATE" + " KEY-----", "DB_PASSWORD = 'hunter2hunter2'", '{"api_key": "9f8a7b6c5d4e3f2a"}',
                     "u = 'postgres://bob:hunter22@db/x'"):
            self.assertEqual(M.find_secret("x = 1\n" + line), 2, line)

    def test_ordinary_code_is_not_a_secret(self):
        for line in ("password = os.environ['DB_PASSWORD']", "token = request.headers.get('Authorization')", "password = 'your-password-here'",
                     "secret: process.env.SECRET", "def check(password, token): pass", "u = f'postgres://{user}:{password}@{host}/x'",
                     "api_key = getenv('API_KEY')", "<input type='password' name='password'>"):
            self.assertIsNone(M.find_secret(line), line)


@override_settings(GEMINI_API_KEY="k")
class ViewTests(TestCase):
    def setUp(self):
        self.u = get_user_model().objects.create_user("artist", password="pw-long-enough-1")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def declare(self, *names):
        p = profile_for(self.u)
        p.personas = [{"key": "developer", "name": "Developer", "skills": [{"name": n} for n in names]}]
        p.save()

    def send(self, out=None, **body):
        text = out if isinstance(out, str) else json.dumps(out or answer())
        with mock.patch.object(M, "generate_content", return_value=(FakeResp(text), ["m"])) as g:
            r = self.c.post(URL, {"code": CODE, **body}, format="json")
        return r, g

    def test_the_price_and_the_parts_are_stated_first(self):
        d = self.c.get(URL).data
        self.assertIn("cost_cents", d["price"])
        self.assertEqual(len(d["dimensions"]), len(M.DIMENSIONS))
        self.assertIn("doesn't run it", d["caveat"])

    def test_it_is_saved_without_the_code_and_credited_to_both_skills_it_saw(self):
        self.declare("Python 🐍", "Backend 🗄️", "Rust 🦀")
        r, _ = self.send(title="Totals")
        self.assertEqual(r.status_code, 201, r.data)
        row = CodeScore.objects.get()
        self.assertEqual((row.overall, row.title, row.skills_used), (7.0, "Totals", ["Python 🐍", "Backend 🗄️"]))
        self.assertNotIn("def total", json.dumps(row.read))
        self.assertEqual(self.c.get(URL).data["history"][0]["overall"], 7.0)
        takes, _ = practice_behind(self.u, ["Python 🐍"], self.u)
        self.assertEqual(takes["Python 🐍"], [{"app": "developz", "label": "DevelopZ", "best": 7.0, "count": 1}])

    def test_c_sharp_and_c_plus_plus_are_not_one_skill(self):
        self.declare("C# 💜", "C++ ⚙️")
        self.assertEqual(self.send(answer(language="cpp", build=None))[0].data["skills_used"], ["C++ ⚙️"])
        self.assertEqual(self.send(answer(language="csharp", build=None))[0].data["skills_used"], ["C# 💜"])
        self.declare("csharp", "cpp")
        self.assertEqual(self.send(answer(language="cpp", build=None))[0].data["skills_used"], ["cpp"])

    def test_a_skill_not_on_the_profile_is_never_credited(self):
        self.assertEqual(self.send()[0].data["skills_used"], [])
        r, g = self.send(skills_used=["Python 🐍"])
        self.assertGreaterEqual(r.status_code, 400)
        g.assert_not_called()

    def test_a_key_is_refused_before_anything_is_sent_or_charged(self):
        r, g = self.send(code="import os\nKEY = 'AKIA" + "ABCDEFGHIJKLMNOP'\nprint(KEY)")
        self.assertEqual(r.status_code, 400)
        self.assertIn("line 2", r.data["detail"])
        g.assert_not_called()

    def test_too_little_too_much_and_not_text_are_refused(self):
        for code in ("", "x = 1", None, 5, ["a"], "x" * (M.MAX_CHARS + 1)):
            r, g = self.send(code=code)
            self.assertEqual(r.status_code, 400, str(code)[:20])
            g.assert_not_called()

    def test_an_unreadable_answer_is_not_charged_or_kept(self):
        r, _ = self.send("nope")
        self.assertEqual(r.status_code, 502)
        self.assertFalse(CodeScore.objects.exists())
        self.assertFalse(Transaction.objects.filter(user=self.u, note__startswith="Code coach").exists())

    def test_no_account_is_refused(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_somebody_elses_reads_are_not_shown(self):
        self.send()
        other = APIClient()
        other.force_authenticate(get_user_model().objects.create_user("other", password="pw-long-enough-1"))
        self.assertEqual(other.get(URL).data["history"], [])
