"""Skill contracts: percents that add to 100, signed by everyone, moved by each skill's rating on the song,
scaled back to 100%, never under half of what was agreed — and nobody inside the credits counts as a rater."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import skillsplit
from apps.economy.models import CollabDeal, ItemRating, Post

User = get_user_model()
PW = "pw-Long-enough-1"


class SkillSplitTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("beatz", "a@e.com", PW)
        self.b = User.objects.create_user("voxx", "b@e.com", PW)
        self.c = User.objects.create_user("mixx", "c@e.com", PW)
        self.deal = CollabDeal.objects.create(initiator=self.a, title="Song", participants=[
            {"username": "beatz"}, {"username": "voxx"}, {"username": "mixx"}])
        self.rows = [{"skill": "Beat", "username": "beatz", "pct": 30},
                     {"skill": "Vocals", "username": "voxx", "pct": 50},
                     {"skill": "Mix", "username": "mixx", "pct": 20}]
        self.post = Post.objects.create(author=self.a, title="Song", source_deal=self.deal,
                                        contributors=[{"username": "voxx"}, {"username": "mixx"}])
        self.ca = APIClient(); self.ca.force_authenticate(self.a)
        self.cb = APIClient(); self.cb.force_authenticate(self.b)
        self.fans = [User.objects.create_user(f"fan{i}", f"f{i}@e.com", PW) for i in range(5)]

    def _rate(self, skill, score, who=None):
        for u in (who or self.fans):
            ItemRating.objects.create(user=u, item_id=skillsplit.item_for(self.post.pk, skill), score=score)

    def _sign(self):
        self.deal.skill_split = self.rows
        self.deal.participants = [{"username": n, "accepted_at": "2026-12-01T00:00:00"} for n in ("beatz", "voxx", "mixx")]
        self.deal.save()

    def test_the_percents_must_add_to_exactly_100_and_name_people_on_the_deal(self):
        self.assertIsNotNone(skillsplit.clean_split([{**self.rows[0], "pct": 40}, *self.rows[1:]], self.deal)[1])
        self.assertIn("isn't on this deal", skillsplit.clean_split(
            [{"skill": "Beat", "username": "stranger", "pct": 100}], self.deal)[1])
        self.assertIsNone(skillsplit.clean_split(self.rows, self.deal)[1])

    def test_coreys_table(self):
        self._sign()
        self._rate("Beat", 9); self._rate("Vocals", 7); self._rate("Mix", 3)
        got = {r["skill"]: r["final_pct"] for r in skillsplit.plan(self.post)}
        self.assertAlmostEqual(got["Beat"], 35.59, places=1)
        self.assertAlmostEqual(got["Vocals"], 50.85, places=1)
        self.assertAlmostEqual(got["Mix"], 13.56, places=1)
        self.assertAlmostEqual(sum(got.values()), 100, places=1)

    def test_no_row_falls_under_half_of_what_was_agreed(self):
        self._sign()
        self._rate("Beat", 10); self._rate("Vocals", 10); self._rate("Mix", 1)
        got = {r["skill"]: r["final_pct"] for r in skillsplit.plan(self.post)}
        self.assertGreaterEqual(got["Mix"], 10.0)
        self.assertAlmostEqual(sum(got.values()), 100, places=1)

    def test_insiders_never_count_as_raters(self):
        self._sign()
        self._rate("Mix", 1, who=[self.a, self.b])
        self._rate("Mix", 1, who=self.fans[:3])        # 3 outsiders: under the minimum
        row = [r for r in skillsplit.plan(self.post) if r["skill"] == "Mix"][0]
        self.assertEqual(row["from"], "agreed")
        self.assertEqual(row["raters"], 3)

    def test_unrated_pays_exactly_the_agreed_percents_and_the_cents_add_up(self):
        self._sign()
        got = {u.username: c for u, c in skillsplit.shares(self.post, 1001)}
        self.assertEqual(sum(got.values()), 1001)
        self.assertEqual(got, {"beatz": 300, "voxx": 501, "mixx": 200})

    def test_a_skill_not_credited_on_the_song_earns_nothing(self):
        self.post.contributors = [{"username": "voxx"}]
        self.post.save()
        self._sign()
        got = {u.username: c for u, c in skillsplit.shares(self.post, 800)}
        self.assertNotIn("mixx", got)
        self.assertEqual(sum(got.values()), 800)

    def test_an_unsigned_contract_changes_nothing(self):
        self.deal.skill_split = self.rows
        self.deal.save()
        self.assertFalse(skillsplit.active(self.post))

    def test_changing_the_split_asks_everyone_else_to_sign_again(self):
        self._sign()
        new = [{**self.rows[0], "pct": 40}, {**self.rows[1], "pct": 40}, self.rows[2]]
        r = self.ca.put(f"/api/economy/collab/{self.deal.pk}/split/", {"rows": new}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sorted(r.json()["asked_to_sign_again"]), ["mixx", "voxx"])
        self.assertFalse(r.json()["signed"])

    def test_only_the_starter_writes_it(self):
        r = self.cb.put(f"/api/economy/collab/{self.deal.pk}/split/", {"rows": self.rows}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.cb.get(f"/api/economy/collab/{self.deal.pk}/split/").status_code, 200)

    def test_a_skill_on_a_song_is_a_social_item_a_listener_can_rate(self):
        self._sign()
        fan = APIClient(); fan.force_authenticate(self.fans[0])
        r = fan.post("/api/economy/social/rate/", {"item": f"skill:{self.post.pk}:Beat", "score": 8}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = fan.post("/api/economy/social/rate/", {"item": f"skill:{self.post.pk}:Nope", "score": 8}, format="json")
        self.assertEqual(r.status_code, 404)
