"""Skill experience and skill rating as RequirementZ ranges, on their own and scoped to a skill type."""
from datetime import date

from apps.economy.gates import clean_gates, describe, failing_gate, member_metrics
from apps.economy.models import Profile, profile_for
from apps.economy.test_skill_showcase import ShowcaseBase


def years_ago(n):
    return date(date.today().year - n, 1, 1).isoformat()


class SkillGateTests(ShowcaseBase):
    def setUp(self):
        super().setUp()
        p = profile_for(self.maker)
        p.personas = [
            {"key": "producer", "name": "Producer", "skills": [
                {"name": "mixing", "periods": [{"start": years_ago(3), "precision": "year"}]}]},
            {"key": "weightlifter", "name": "Weightlifter", "skills": [
                {"name": "bodybuilding", "periods": [{"start": years_ago(20), "precision": "year"}]}]}]
        p.save()
        self.rate(self.fans[0], self.make_post(["mixing"]), 8)

    def fails(self, **gates):
        return failing_gate(member_metrics(Profile.objects.get(user=self.maker)), clean_gates(gates))

    def test_experience_is_the_longest_skill_and_rating_the_best_rated(self):
        self.assertIsNone(self.fails(exp=[15, None], skill=[7, 9]))
        self.assertEqual(self.fails(exp=[30, None]), "exp")
        self.assertEqual(self.fails(skill=[9, None]), "skill")

    def test_a_skill_type_scopes_both_to_the_skills_it_covers(self):
        producer, lifter = [{"persona": "producer"}], [{"skill": "bodybuilding"}]
        self.assertIsNone(self.fails(exp=[2, None], skill=[8, None], skills=producer))
        self.assertEqual(self.fails(exp=[15, None], skills=producer), "exp")
        self.assertIsNone(self.fails(exp=[15, None], skills=lifter))
        self.assertEqual(self.fails(skill=[1, None], skills=lifter), "skill")      # never rated: out

    def test_hidden_personas_are_never_read(self):
        p = profile_for(self.maker)
        p.visibility = {"personas": "private"}
        p.save()
        self.assertEqual(self.fails(exp=[1, None]), "exp")
        self.assertEqual(self.fails(skill=[1, None]), "skill")

    def test_the_member_search_takes_both(self):
        self.client.force_authenticate(self.fans[1])

        def found(q):
            return "maker" in [m["username"] for m in self.client.get(f"/api/economy/members/?{q}").data["members"]]
        self.assertTrue(found("exp_min=15&skill_min=8"))
        self.assertFalse(found("exp_min=25"))
        self.assertFalse(found("skill_min=9"))
        self.assertFalse(found("exp_max=10"))

    def test_words(self):
        g = clean_gates({"exp": [5, None], "skill": [7, 9], "price": [2050, 4000], "rating": [None, 5]})
        self.assertEqual([describe(k, g) for k in ("exp", "skill", "price", "rating")],
                         ["skill experience at least 5 years", "skill rating 7–9", "skill price $20.50–$40", "overall rating at most 5"])
