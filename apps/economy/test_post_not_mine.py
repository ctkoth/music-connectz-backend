from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.economy.models import Post, TakeScore
from apps.economy.takescorez import set_mine

User = get_user_model()


class NotMinePostTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("p", "p@e.com", "hunter2hunter2")
        self.post = Post.objects.create(author=self.u, title="t", score={"score": 9})

    def test_marking_the_take_not_mine_puts_the_disclaimer_on_its_post(self):
        take = TakeScore.objects.create(user=self.u, app_key="singz", overall=9, ref=f"post:{self.post.pk}")
        set_mine(take, False)
        self.post.refresh_from_db()
        self.assertTrue(self.post.not_mine)
        set_mine(TakeScore.everything.get(pk=take.pk), True)
        self.post.refresh_from_db()
        self.assertFalse(self.post.not_mine)

    def test_a_not_mine_post_shows_no_score_and_says_so(self):
        from rest_framework.test import APIClient
        from apps.economy.postz import NOT_MINE_POST_DISCLAIMER
        Post.objects.filter(pk=self.post.pk).update(not_mine=True)
        c = APIClient()
        c.force_authenticate(self.u)
        rows = c.get("/api/economy/postz/?sort=new").json()["posts"]
        row = next(r for r in rows if r["id"] == self.post.pk)
        self.assertIsNone(row["score"])
        self.assertTrue(row["not_mine"])
        self.assertEqual(row["not_mine_note"], NOT_MINE_POST_DISCLAIMER)
