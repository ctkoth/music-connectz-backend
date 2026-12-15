from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from . import twofactor

User = get_user_model()
PW = "Tr0ub4dor&3-horse"


class TwoFactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user("tfa", "tfa@example.com", PW)
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def _enable(self):
        s = self.c.post("/api/auth/two-factor/", {"action": "setup"}, format="json").json()["secret"]
        code = twofactor._code_at(s, twofactor.current_step())
        r = self.c.post("/api/auth/two-factor/", {"action": "enable", "code": code}, format="json")
        return s, r

    def test_rfc6238_vector(self):
        # RFC 6238 appendix B, SHA-1, T=59s -> 94287082 (8 digits); the last six are 287082.
        import base64
        secret = base64.b32encode(b"12345678901234567890").decode()
        self.assertEqual(twofactor._code_at(secret, 59 // 30), "287082")

    def test_enable_needs_a_correct_code_and_returns_recovery_once(self):
        self.c.post("/api/auth/two-factor/", {"action": "setup"}, format="json")
        bad = self.c.post("/api/auth/two-factor/", {"action": "enable", "code": "000000"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(twofactor.is_on(self.u))
        _, r = self._enable()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["recovery_codes"]), twofactor.RECOVERY_COUNT)
        self.assertNotIn("recovery_codes", self.c.get("/api/auth/two-factor/").json())

    def test_login_asks_for_a_code_and_wrong_code_fails(self):
        secret, _ = self._enable()
        anon = APIClient()
        r = anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(r.json()["two_factor_required"])
        self.assertNotIn("access", r.json())
        w = anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": "123456"}, format="json")
        self.assertEqual(w.status_code, 400)
        self.assertNotIn("access", w.json())

    def test_right_code_signs_in_once_only(self):
        secret, _ = self._enable()
        # the enable step already used the current step; the next step's code is fine, then it is spent
        nxt = twofactor._code_at(secret, twofactor.current_step() + 1)
        anon = APIClient()
        ok = anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": nxt}, format="json")
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertIn("access", ok.json())
        again = anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": nxt}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_recovery_code_works_once(self):
        _, r = self._enable()
        rc = r.json()["recovery_codes"][0]
        anon = APIClient()
        self.assertEqual(anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": rc}, format="json").status_code, 200)
        self.assertEqual(anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": rc}, format="json").status_code, 400)

    def test_disable_needs_password_and_code(self):
        secret, r = self._enable()
        rc = r.json()["recovery_codes"][1]
        no_pw = self.c.post("/api/auth/two-factor/", {"action": "disable", "password": "nope", "code": rc}, format="json")
        self.assertEqual(no_pw.status_code, 400)
        self.assertTrue(twofactor.is_on(self.u))
        ok = self.c.post("/api/auth/two-factor/", {"action": "disable", "password": PW, "code": rc}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertFalse(twofactor.is_on(self.u))
        self.assertEqual(APIClient().post("/api/auth/login/", {"identifier": "tfa", "password": PW}, format="json").status_code, 200)

    def test_guessing_codes_after_the_password_is_rate_limited(self):
        self._enable()
        anon = APIClient()
        codes = [str(i).zfill(6) for i in range(100000, 100030)]
        seen = {anon.post("/api/auth/login/", {"identifier": "tfa", "password": PW, "code": c}, format="json").status_code for c in codes}
        self.assertIn(429, seen)
