"""A feed post is free; the skill price is what a battle or collab entry costs.

Corey, Dec 2026: the ⚡ charge on a post limited nothing (the post went through either way) and was one more thing
for a newcomer to puzzle over. The daily post count is what bounds posting.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Post, Transaction, membership_for, profile_for, wallet_for

User = get_user_model()
PW = "hunter2hunter2"
POSTZ = "/api/economy/postz/"
COST = "/api/economy/postz/cost/"


class CostBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="maker", password=PW)
        membership_for(self.user)
        p = profile_for(self.user)
        p.personas = [{"key": "producer", "name": "Beat Producer", "skills": [
            {"name": "Beat Producer", "rate_cents": 40},
            {"name": "Mix / Master Engineer", "rate_cents": 25},
            {"name": "Ghost Writer"},              # no rate — costs nothing
        ]}]
        p.save(update_fields=["personas"])
        w = wallet_for(self.user)
        w.energy = 500
        w.save(update_fields=["energy"])
        self.client = APIClient()
        self.client.force_authenticate(self.user)


class ThePriceIsQuotedFirstTests(CostBase):
    def test_the_cost_endpoint_totals_the_skills(self):
        r = self.client.get(f"{COST}?skills=Beat Producer,Mix / Master Engineer")
        self.assertEqual(r.data["cost"], {"resource": "energy", "amount": 65})

    def test_it_breaks_the_price_down_per_skill(self):
        r = self.client.get(f"{COST}?skills=Beat Producer,Ghost Writer")
        lines = {l["skill"]: l["cents"] for l in r.data["lines"]}
        self.assertEqual(lines, {"Beat Producer": 40, "Ghost Writer": 0})

    def test_an_unpriced_skill_costs_nothing_and_says_so(self):
        r = self.client.get(f"{COST}?skills=Ghost Writer")
        self.assertEqual(r.data["cost"]["amount"], 0)
        self.assertIn("free", r.data["note"])

    def test_no_skills_costs_nothing(self):
        self.assertEqual(self.client.get(COST).data["cost"]["amount"], 0)

    def test_it_says_what_will_actually_come_off(self):
        w = wallet_for(self.user); w.energy = 30; w.save(update_fields=["energy"])
        r = self.client.get(f"{COST}?skills=Beat Producer")
        self.assertEqual(r.data["cost"]["amount"], 40)
        self.assertEqual(r.data["charged"], 30)      # energy never goes negative
        self.assertFalse(r.data["affordable"])

    def test_it_lists_which_skills_have_a_price_at_all(self):
        r = self.client.get(COST)
        self.assertEqual(r.data["priced_skills"],
                         ["Beat Producer", "Mix / Master Engineer"])


class AFeedPostIsFreeTests(CostBase):
    def _post(self, **body):
        r = self.client.post(POSTZ, {"title": "Take", **body}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["energy_charged"], 0)
        return r

    def test_priced_skills_cost_nothing_to_post(self):
        self._post(skills_used=["Beat Producer", "Mix / Master Engineer"])
        self.assertEqual(wallet_for(self.user).energy, 500)
        self.assertFalse(Transaction.objects.filter(user=self.user, resource="energy").exists())

    def test_a_post_with_no_skills_costs_nothing(self):
        self._post()
        self.assertEqual(wallet_for(self.user).energy, 500)

    def test_a_member_with_no_energy_can_post(self):
        w = wallet_for(self.user); w.energy = 0; w.save(update_fields=["energy"])
        self._post(skills_used=["Beat Producer"])

    def test_publishing_a_private_post_is_free(self):
        pid = self._post(skills_used=["Beat Producer"], visibility="private").data["id"]
        Post.objects.filter(pk=pid).update(skill_cost_cents=0)
        r = self.client.post(POSTZ, {"edit_id": pid, "visibility": "public"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(wallet_for(self.user).energy, 500)

    def test_the_post_still_records_the_price_of_its_skills_from_my_rates(self):
        r = self._post(skills_used=["Beat Producer"], skill_cost_cents=99999)
        self.assertEqual(Post.objects.get(pk=r.data["id"]).skill_cost_cents, 40)
