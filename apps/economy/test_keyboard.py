"""The KeyConnectZ keyboard on a phone: pairing from the member's account, a token that reaches only the keyboard's own
endpoints, and a removal that works at once.

What these pin:
- a code is shown once, works once, expires, and a wrong guess is counted per connection;
- only a hash of the phone's token is stored, and the token authenticates as its member;
- the token reaches the KeyConnectZ translate, voice and state endpoints, and nothing else on the platform;
- unlinking from the phone or from the website stops the token at once;
- linking and using the keyboard spend and earn nothing.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts import ratelimit
from apps.economy.keyboardlink import LINK_FAIL_KIND, _h
from apps.economy.models import KeyboardLink, Membership, TIER_FREE, Transaction, Wallet

User = get_user_model()
FAR_IP = "203.0.113.77"


def member(name):
    u = User.objects.create_user(name, f"{name}@example.com", "pw12345!")
    Membership.objects.create(user=u, tier=TIER_FREE)
    Wallet.objects.create(user=u, spinaz=0)
    return u


class KeyboardLinkTests(APITestCase):

    def setUp(self):
        # Wrong-code counts live in the shared cache, so every test starts from none.
        from django.core.cache import cache
        cache.clear()
        self.user = member("keys")
        self.me = APIClient()
        self.me.force_authenticate(self.user)
        self.phone = APIClient(REMOTE_ADDR=FAR_IP)

    def _pair(self):
        r = self.me.post("/api/economy/keyz/keyboard/pair/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        return r.data["code"]

    def _link(self, code):
        return self.phone.post("/api/economy/keyz/keyboard/link/", {"code": code}, format="json")

    def test_a_code_is_eight_characters_and_links_once(self):
        code = self._pair()
        self.assertEqual(len(code), 8)
        r = self._link(code)
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertTrue(r.data["token"])
        self.assertEqual(r.data["username"], "keys")
        again = self._link(code)
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_the_code_is_read_forgivingly_but_not_guessed(self):
        code = self._pair()
        spaced = " ".join([code[:4], code[4:]]).lower()
        self.assertEqual(self._link(spaced).status_code, status.HTTP_200_OK)

    def test_an_expired_code_is_refused(self):
        code = self._pair()
        KeyboardLink.objects.filter(user=self.user).update(code_expires=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self._link(code).status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_a_hash_of_the_token_is_stored(self):
        code = self._pair()
        token = self._link(code).data["token"]
        link = KeyboardLink.objects.get(user=self.user)
        self.assertEqual(link.token_hash, _h(token))
        self.assertNotIn(token, (link.token_hash, link.code_hash))
        self.assertEqual(link.code_hash, "")

    def test_wrong_codes_are_counted_and_then_refused_for_a_while(self):
        self._pair()
        for _ in range(ratelimit.PER_IDENTIFIER):
            self.assertEqual(self._link("NOPE1234").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._link("NOPE1234").status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_the_token_authenticates_the_keyboard_endpoints_as_its_member(self):
        token = self._link(self._pair()).data["token"]
        phone = APIClient()
        r = phone.get("/api/economy/keyz/", HTTP_X_KEYBOARD_TOKEN=token)
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertIn("translate_remaining", r.data)
        self.assertIn("voice", r.data)
        # The translate view reaches the body check, so the token got past authentication.
        r = phone.post("/api/economy/keyz/translate/", {}, format="json", HTTP_X_KEYBOARD_TOKEN=token)
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_the_token_reaches_nothing_else_on_the_platform(self):
        token = self._link(self._pair()).data["token"]
        r = APIClient().get("/api/economy/sonday/", HTTP_X_KEYBOARD_TOKEN=token)
        self.assertIn(r.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_a_token_that_matches_nothing_is_refused_not_treated_as_a_guest(self):
        r = APIClient().get("/api/economy/keyz/", HTTP_X_KEYBOARD_TOKEN="not-a-real-token")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_the_phone_can_unlink_itself_and_the_token_stops_at_once(self):
        token = self._link(self._pair()).data["token"]
        phone = APIClient()
        self.assertEqual(phone.delete("/api/economy/keyz/keyboard/link/", HTTP_X_KEYBOARD_TOKEN=token).status_code,
                         status.HTTP_200_OK)
        r = phone.get("/api/economy/keyz/", HTTP_X_KEYBOARD_TOKEN=token)
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_the_member_can_remove_the_phone_from_the_website(self):
        token = self._link(self._pair()).data["token"]
        state = self.me.get("/api/economy/keyz/keyboard/state/")
        self.assertTrue(state.data["linked"])
        self.assertIsNotNone(state.data["linked_at"])
        removed = self.me.delete("/api/economy/keyz/keyboard/state/")
        self.assertFalse(removed.data["linked"])
        self.assertEqual(APIClient().get("/api/economy/keyz/", HTTP_X_KEYBOARD_TOKEN=token).status_code,
                         status.HTTP_401_UNAUTHORIZED)

    def test_linking_and_using_the_keyboard_spend_and_earn_nothing(self):
        before = Transaction.objects.filter(user=self.user).count()
        token = self._link(self._pair()).data["token"]
        APIClient().get("/api/economy/keyz/", HTTP_X_KEYBOARD_TOKEN=token)
        self.assertEqual(Transaction.objects.filter(user=self.user).count(), before)
        self.assertEqual(Wallet.objects.get(user=self.user).spinaz, 0)

    def test_the_member_sees_the_link_state_before_pairing(self):
        r = self.me.get("/api/economy/keyz/keyboard/state/")
        self.assertFalse(r.data["linked"])
        self.assertIsNone(r.data["linked_at"])
