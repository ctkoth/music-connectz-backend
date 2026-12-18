from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.economy import moneybattle_gate as g


class GateTests(SimpleTestCase):
    def test_nothing_is_allowed_by_default(self):
        self.assertEqual(g.ALLOWED_STATES, frozenset())
        self.assertFalse(g.check(None)["allowed"])

    def test_unknown_state_is_refused_even_when_a_list_exists(self):
        self.assertFalse(g.check(None, allowed=frozenset({"ZZ"}))["allowed"])

    def test_known_state_must_be_listed(self):
        orig = g.member_state
        try:
            g.member_state = lambda u: "TX"
            self.assertFalse(g.check(None, allowed=frozenset({"CA"}))["allowed"])
            self.assertTrue(g.check(None, allowed=frozenset({"TX"}))["allowed"])
        finally:
            g.member_state = orig


class EndpointTests(TestCase):
    def test_vote_endpoint_says_real_money_is_off(self):
        u = get_user_model().objects.create_user(username="gate", password="x" * 12)
        c = APIClient()
        c.force_authenticate(u)
        r = c.get("/api/economy/battlez/moneyvote/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["real_money"]["allowed"])
