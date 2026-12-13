from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import inferno
from apps.economy.models import Block, InfernoMatch, InfernoSwipe, Profile

User = get_user_model()


def member(name, intents=("date",), on=True, minor=False, verified=True):
    u = User.objects.create_user(name, f"{name}@x.test", "pw-Long-enough-1")
    p, _ = Profile.objects.get_or_create(user=u)
    p.display_name = name.title()
    p.verified_18plus = verified
    if minor:
        p.birthday = (date.today() - timedelta(days=365 * 15)).isoformat()
    p.save()
    c = APIClient()
    c.force_authenticate(u)
    if on:
        c.post("/api/economy/inferno/", {"on": True, "intents": list(intents)}, format="json")
    return u, c


class InfernoTests(TestCase):
    def test_you_are_not_in_a_deck_until_you_turn_it_on_and_say_what_you_want(self):
        a, ca = member("ann")
        b, cb = member("bob", on=False)
        self.assertEqual(ca.get("/api/economy/inferno/deck/").json()["cards"], [])
        r = cb.post("/api/economy/inferno/", {"on": True}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("looking for", r.json()["detail"])

    def test_a_card_needs_a_shared_intent_and_only_verified_adults_appear_or_swipe(self):
        a, ca = member("ann", ("date",))
        member("cat", ("collab",))
        member("dan", ("date", "collab"))
        member("tee", ("date",), minor=True, verified=False)
        member("una", ("date",), verified=False)
        names = [c["username"] for c in ca.get("/api/economy/inferno/deck/").json()["cards"]]
        self.assertEqual(names, ["dan"])
        for who in ("tee", "una"):       # a minor, and an adult who has not passed the ID check
            c = APIClient(); c.force_authenticate(User.objects.get(username=who))
            self.assertEqual(c.get("/api/economy/inferno/deck/").status_code, 403)
            self.assertEqual(c.post("/api/economy/inferno/swipe/", {"username": "ann", "like": True}, format="json").status_code, 403)
            self.assertEqual(c.post("/api/economy/inferno/", {"on": True, "intents": ["date"]}, format="json").status_code, 403)

    def test_a_like_is_silent_until_mutual_then_both_match_once(self):
        a, ca = member("ann")
        b, cb = member("bob")
        r = ca.post("/api/economy/inferno/swipe/", {"username": "bob", "like": True}, format="json").json()
        self.assertFalse(r["matched"])
        self.assertEqual(InfernoMatch.objects.count(), 0)
        self.assertEqual(ca.get("/api/economy/inferno/matches/").json()["matches"], [])
        r = cb.post("/api/economy/inferno/swipe/", {"username": "ann", "like": True}, format="json").json()
        self.assertTrue(r["matched"])
        self.assertEqual(r["match"]["intents"], ["date"])
        self.assertEqual(r["match"]["open_in"]["to"], "ann")
        cb.post("/api/economy/inferno/swipe/", {"username": "ann", "like": True}, format="json")
        self.assertEqual(InfernoMatch.objects.count(), 1)
        self.assertEqual([m["username"] for m in ca.get("/api/economy/inferno/matches/").json()["matches"]], ["bob"])

    def test_a_pass_is_silent_and_the_card_does_not_come_back(self):
        a, ca = member("ann")
        b, cb = member("bob")
        ca.post("/api/economy/inferno/swipe/", {"username": "bob", "like": False}, format="json")
        self.assertEqual(ca.get("/api/economy/inferno/deck/").json()["cards"], [])
        cb.post("/api/economy/inferno/swipe/", {"username": "ann", "like": True}, format="json")
        self.assertEqual(InfernoMatch.objects.count(), 0)

    def test_people_who_already_liked_you_lead_the_deck(self):
        a, ca = member("ann")
        member("zed")
        b, cb = member("bob")
        member("yan")
        cb.post("/api/economy/inferno/swipe/", {"username": "ann", "like": True}, format="json")
        self.assertEqual(ca.get("/api/economy/inferno/deck/").json()["cards"][0]["username"], "bob")

    def test_blocks_hide_a_card_and_refuse_a_swipe(self):
        a, ca = member("ann")
        b, cb = member("bob")
        Block.objects.create(blocker=a, blocked=b)
        self.assertEqual(ca.get("/api/economy/inferno/deck/").json()["cards"], [])
        self.assertEqual(ca.post("/api/economy/inferno/swipe/", {"username": "bob", "like": True}, format="json").status_code, 404)

    def test_the_daily_like_ceiling_refuses_a_like_but_never_a_pass(self):
        a, ca = member("ann")
        b, cb = member("bob")
        for i in range(inferno.DAILY_LIKES):
            u = User.objects.create_user(f"x{i}", f"x{i}@x.test", "pw-Long-enough-1")
            InfernoSwipe.objects.create(user=a, target=u, like=True)
        r = ca.post("/api/economy/inferno/swipe/", {"username": "bob", "like": True}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Nothing was recorded", r.json()["detail"])
        self.assertEqual(ca.post("/api/economy/inferno/swipe/", {"username": "bob", "like": False}, format="json").status_code, 200)

    def test_a_card_never_carries_the_birthday_or_location(self):
        a, ca = member("ann")
        b, cb = member("bob")
        p = Profile.objects.get(user=b)
        p.birthday, p.location = "1990-05-05", "Austin"
        p.save()
        card = ca.get("/api/economy/inferno/deck/").json()["cards"][0]
        self.assertNotIn("1990", str(card))
        self.assertNotIn("Austin", str(card))
