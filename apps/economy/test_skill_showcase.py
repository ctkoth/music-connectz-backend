"""A profile shows each skill's rating beside the work that earned it, to whoever may open that work."""
from rest_framework.test import APIClient

from django.utils import timezone

from apps.economy.models import BodieZRoutine, BodieZSession, Post, TakeScore, profile_for
from apps.economy.test_ratez_declared import DeclaredSkillsBase


class ShowcaseBase(DeclaredSkillsBase):
    def setUp(self):
        super().setUp()
        profile_for(self.maker).save()

    def inside(self, who=None):
        c = APIClient()
        c.force_authenticate(who or self.fans[4])
        r = c.get("/api/economy/members/maker/")
        self.assertEqual(r.status_code, 200)
        return r.data["skill_ratings"]

    def outside(self):
        r = APIClient().get("/api/economy/public/members/maker/")
        self.assertEqual(r.status_code, 200)
        return r.data["skill_ratings"]


class SkillShowcaseTests(ShowcaseBase):
    def test_the_rating_and_its_work_are_on_both_profiles(self):
        self.learn("mixing", "mastering")
        post = self.make_post(["mixing"])
        for fan, score in zip(self.fans, (6, 8, 9)):
            self.rate(fan, post, score)
        for rows in (self.inside(), self.outside(), self.inside(self.maker)):
            self.assertEqual([(r["skill"], r["rating"], r["count"]) for r in rows][:1], [("mixing", 8, 3)][:1])
            self.assertEqual([(w["title"], w["url"], w["rating"], w["count"]) for w in rows[0]["work"]],
                             [("Midnight", f"/p/{post.id}", 8, 3)])

    def test_work_is_named_only_to_somebody_who_may_open_it(self):
        self.learn("mixing")
        post = self.make_post(["mixing"], title="Unreleased")
        self.rate(self.fans[0], post, 7)
        Post.objects.filter(pk=post.pk).update(visibility="restricted")
        self.assertEqual(self.inside()[0]["work_total"], 1)
        self.assertEqual((self.outside()[0]["rating"], self.outside()[0]["work"]), (7, []))
        Post.objects.filter(pk=post.pk).update(visibility="private")
        self.assertEqual(self.inside()[0]["work"], [])
        self.assertEqual(self.inside(self.maker)[0]["work_total"], 1)

    def test_an_anonymous_post_is_never_named(self):
        self.learn("mixing")
        post = self.make_post(["mixing"], title="Secret")
        self.rate(self.fans[0], post, 7)
        Post.objects.filter(pk=post.pk).update(anonymous=True)
        for rows in (self.inside(), self.outside()):
            self.assertNotIn("Secret", str(rows))

    def test_a_skill_off_the_profile_needs_work_to_show_for_it(self):
        post = self.make_post(["mixing"])
        self.rate(self.fans[0], post, 7)
        self.assertEqual([r["persona"] for r in self.outside()], [""])
        Post.objects.filter(pk=post.pk).update(visibility="private")
        self.assertEqual(self.outside(), [])

    def test_a_skill_carries_its_start_and_price_and_an_unrated_one_is_none_not_zero(self):
        p = profile_for(self.maker)
        p.personas = [{"key": "weightlifter", "name": "W", "skills": [
            {"name": "bodybuilding", "periods": [{"start": "2010-01-01", "precision": "year"}], "rate_cents": 4000, "rate_unit": "hour"}]}]
        p.save()
        row = self.outside()[0]
        self.assertEqual((row["persona"], row["learned"], row["learned_precision"], row["rate_cents"], row["rate_unit"]),
                         ("weightlifter", "2010-01-01", "year", 4000, "hour"))
        self.assertEqual((row["rating"], row["count"], row["sessions"], row["takes"]), (None, 0, 0, []))

    def test_who_rated_is_never_told_to_somebody_else(self):
        self.learn("mixing")
        self.rate(self.fans[0], self.make_post(["mixing"]), 7)
        for rows in (self.inside(), self.outside()):
            self.assertNotIn("raters", rows[0])
            self.assertNotIn("fan0", str(rows))

    def test_hiding_personas_hides_their_ratings(self):
        self.learn("mixing")
        self.rate(self.fans[0], self.make_post(["mixing"]), 7)
        p = profile_for(self.maker)
        p.visibility = {"personas": "private"}
        p.save()
        self.assertEqual((self.inside(), self.outside()), ([], []))
        self.assertEqual(len(self.inside(self.maker)), 1)


class SkillCreditTests(ShowcaseBase):
    SESSIONS = "/api/economy/bodiez/sessions/"

    def finish(self, **kw):
        return BodieZSession.objects.create(user=self.maker, ended_at=timezone.now(), **kw)

    def credit(self, sess, skills):
        return self.client.patch(f"{self.SESSIONS}{sess.id}/", {"skills_used": skills}, format="json")

    def test_a_workout_is_credited_and_the_profile_says_only_how_many(self):
        self.learn("bodybuilding", persona="weightlifter")
        for _ in range(2):
            r = self.credit(self.finish(notes="left knee sore"), ["bodybuilding"])
            self.assertEqual((r.status_code, r.data["skills_used"]), (200, ["bodybuilding"]))
        self.finish()
        for rows in (self.inside(), self.outside()):
            self.assertEqual((rows[0]["sessions"], rows[0]["rating"], rows[0]["count"]), (2, None, 0))
            self.assertNotIn("knee", str(rows))

    def test_only_a_declared_skill_and_a_refusal_changes_nothing(self):
        sess = self.finish()
        for bad in (["bodybuilding"], "bodybuilding", None):
            self.assertEqual(self.credit(sess, bad).status_code, 400)
        sess.refresh_from_db()
        self.assertEqual(sess.skills_used, [])

    def test_a_routine_remembers_what_it_was_credited_to(self):
        self.learn("bodybuilding", persona="weightlifter")
        routine = BodieZRoutine.objects.create(user=self.maker, title="Chest")
        self.finish(routine=routine, skills_used=["bodybuilding", "dropped"])
        r = self.client.post(self.SESSIONS, {"routine_id": routine.id}, format="json")
        self.assertEqual((r.status_code, r.data["skills_used"]), (201, ["bodybuilding"]))

    def test_a_take_is_credited_and_follows_the_coach_score_setting(self):
        self.learn("any_singing")
        from apps.economy.takescorez import record
        take = record(self.maker, "singz", {"score": 8, "scores": {}})
        self.assertEqual(take.skills_used, ["any_singing"])       # the one skill that fits
        self.assertEqual([(t["app"], t["best"], t["count"]) for t in self.inside()[0]["takes"]], [("singz", 8, 1)])
        self.assertEqual(self.outside()[0]["takes"], [])          # coach scores are members-only by default
        url = f"/api/economy/takescorez/{take.pk}/skills/"
        self.assertEqual(self.client.post(url, {"skills_used": ["nope"]}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"skills_used": []}, format="json").data["skills_used"], [])
        other = APIClient()
        other.force_authenticate(self.fans[0])
        self.assertEqual(other.post(url, {"skills_used": []}, format="json").status_code, 404)

    def test_two_skills_that_fit_a_coach_are_left_for_the_member_to_pick(self):
        self.learn("any_singing", "vocal_runs")
        from apps.economy.takescorez import record
        self.assertEqual(record(self.maker, "singz", {"score": 8, "scores": {}}).skills_used, [])

    def test_a_take_of_a_post_takes_the_posts_skills(self):
        self.learn("any_singing", "vocal_runs")
        post = self.make_post(["vocal_runs"])
        from apps.economy.takescorez import record
        take = record(self.maker, "singz", {"score": 8, "scores": {}}, source="post", ref=f"post:{post.id}")
        self.assertEqual(take.skills_used, ["vocal_runs"])
        self.assertEqual(TakeScore.objects.count(), 1)
