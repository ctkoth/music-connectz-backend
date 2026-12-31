"""A past take can be put down as "not me", so a friend's file or somebody's video scored for a feel
never touches the member's own history, best score or ratings.

What is pinned, because each is where this feature could quietly do the wrong thing:

  1. **One flag leaves it out of EVERYTHING that measures the member** — the default manager skips it, so the
     history, the total, the personal best, the trend, the coach-best row, the skill blend and the month card
     all agree without each one remembering a filter.
  2. **It is a declaration and it is reversible** — nothing is deleted, the take waits under "Left out", and
     putting it back counts it again.
  3. **Only your own takes** — somebody else's id is a 404, and a left-out take cannot be posted or shared as yours.
  4. **The public card stops naming the member** and names them again when it is put back.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from . import takescorez as T
from .models import ScoreShare, TakeScore
from .test_takescorez import member, scored

User = get_user_model()


class NotMineTests(TestCase):
    def setUp(self):
        self.u = member("notmine")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.good = scored(self.u, pitch=6, tone=6)
        self.friend = scored(self.u, pitch=10, tone=10)          # somebody else's great take, scored for a feel
        scored(self.u, pitch=5, tone=5)
        self.url = lambda pk: f"/api/singz/take/{pk}/mine/"

    def _progress(self):
        return self.c.get("/api/singz/progress/?takes=all").data

    def test_the_take_leaves_every_measurement_and_waits_under_left_out(self):
        before = self._progress()
        self.assertEqual(before["total_takes"], 3)
        self.assertEqual(max(t["overall"] for t in before["takes"]), 10)
        r = self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        after = self._progress()
        self.assertEqual(after["total_takes"], 2)
        self.assertNotIn(self.friend.pk, [t["id"] for t in after["takes"]])
        self.assertEqual(max(t["overall"] for t in after["takes"]), 6)           # the 10 is not their best any more
        self.assertEqual([x["id"] for x in after["left_out"]], [self.friend.pk])
        self.assertTrue(after["left_out_note"])
        self.assertEqual(TakeScore.objects.filter(user=self.u).count(), 2)       # every reader sees two
        self.assertEqual(TakeScore.everything.filter(user=self.u).count(), 3)    # nothing was deleted
        self.assertEqual(self.u.take_scores.count(), 2)

    def test_putting_it_back_counts_it_again(self):
        self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        r = self.c.post(self.url(self.friend.pk), {"mine": True}, format="json")
        self.assertEqual(r.status_code, 200)
        p = self._progress()
        self.assertEqual(p["total_takes"], 3)
        self.assertEqual(p["left_out"], [])
        self.friend.refresh_from_db()
        self.assertFalse(self.friend.not_mine)
        self.assertIsNone(self.friend.not_mine_at)

    def test_it_is_only_ever_your_own_take(self):
        other = member("stranger")
        theirs = scored(other, pitch=7, tone=7)
        self.assertEqual(self.c.post(self.url(theirs.pk), {"mine": False}, format="json").status_code, 404)
        theirs.refresh_from_db()
        self.assertFalse(theirs.not_mine)

    def test_a_missing_or_junk_answer_is_refused_not_guessed(self):
        self.assertEqual(self.c.post(self.url(self.friend.pk), {}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url(self.friend.pk), {"mine": "maybe"}, format="json").status_code, 400)
        self.friend.refresh_from_db()
        self.assertFalse(self.friend.not_mine)

    def test_a_left_out_take_is_not_shareable_as_yours_but_can_be_posted_as_a_read_of_somebody_elses(self):
        """The share-as-mine door stays shut (the card would name the member). POSTING is open, labelled: the member
        paid for the read, and showing it to the person it is about is the reason somebody scores a friend's take."""
        self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        self.assertEqual(self.c.post(f"/api/singz/take/{self.friend.pk}/share/").status_code, 404)
        info = self.c.get(f"/api/singz/take/{self.friend.pk}/post/")
        self.assertEqual(info.status_code, 200)
        self.assertTrue(info.data["not_mine"])
        self.assertIn("somebody else's track", info.data["not_mine_note"])
        r = self.c.post(f"/api/singz/take/{self.friend.pk}/post/", {"score": False, "feedback": False, "recording": False}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        from .models import Post
        post = Post.objects.get(pk=r.data["post_id"])
        self.assertIn("A read of somebody else's track", post.description)
        self.assertIn("Not my own performance", post.description)
        # The card on that post names no performer, and the take is still out of every measurement.
        self.assertEqual((post.score or {}).get("coached_by", ""), "")
        self.assertEqual(self._progress()["total_takes"], 2)

    def test_a_left_out_take_is_still_only_postable_by_its_own_member(self):
        token = T.share_take(self.friend)
        self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        other = APIClient()
        other.force_authenticate(member("someoneelse"))
        self.assertEqual(other.get(f"/api/singz/take/{self.friend.pk}/post/").status_code, 404)
        self.assertTrue(token)
        r = other.post("/api/economy/postz/", {"title": "x", "coach_token": token, "score_visibility": ""}, format="json")
        self.assertEqual(r.status_code, 400)           # somebody else's detached card is not theirs to attach

    def test_posting_with_the_detached_read_card_works_for_the_member(self):
        from django.core.files.base import ContentFile
        from .models import Upload
        up = Upload.objects.create(user=self.u, name="friend.webm", size_bytes=3, content_type="audio/webm")
        up.file.save("friend.webm", ContentFile(b"abc"))
        TakeScore.objects.filter(pk=self.friend.pk).update(upload=up)       # a score is posted with its recording
        token = T.share_take(self.friend)
        self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        r = self.c.post("/api/economy/postz/", {"title": "A read", "coach_token": token, "score_visibility": ""}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        from .models import Post
        self.assertEqual(Post.objects.get(pk=r.data["id"]).score.get("coached_by", ""), "")

    def test_the_public_card_stops_naming_the_member_and_names_them_again_when_put_back(self):
        token = T.share_take(self.friend)
        self.assertTrue(token)
        self.assertEqual(ScoreShare.objects.get(token=token).user_id, self.u.pk)
        self.c.post(self.url(self.friend.pk), {"mine": False}, format="json")
        self.assertIsNone(ScoreShare.objects.get(token=token).user_id)            # no handle, no referral
        self.c.post(self.url(self.friend.pk), {"mine": True}, format="json")
        self.assertEqual(ScoreShare.objects.get(token=token).user_id, self.u.pk)

    def test_a_row_carries_the_door_with_what_it_does_said_before_the_press(self):
        row = self._progress()["takes"][0]
        door = next(e for e in row["exports"] if e["key"] == "not_mine")
        self.assertEqual(door["kind"], "not_mine")
        self.assertEqual(door["id"], row["id"])
        self.assertIsNone(door["cost"])
        self.assertIn("nothing is deleted", door["note"].lower())
        self.assertIn("stay paid", door["note"])                                  # XP and credits are not clawed back
        self.assertEqual(row["exports"][-1]["key"], "download")                    # the order the screen relies on

    def test_it_spends_and_earns_nothing(self):
        import inspect
        src = inspect.getsource(T.set_mine) + inspect.getsource(T.TakeMineView)
        for word in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bill"):
            self.assertNotIn(word, src)


class OtherWorkOpensAgainTests(TestCase):
    """A read of somebody else's work stays openable — labelled, with its doors — and never counts."""
    def setUp(self):
        self.u = member("otherwork")
        self.c = APIClient()
        self.c.force_authenticate(self.u)
        self.mine = scored(self.u, pitch=6, tone=6)
        self.friend = scored(self.u, pitch=10, tone=10)
        TakeScore.objects.filter(pk=self.friend.pk).update(read={"verdict": "Big voice.", "strengths": ["Tone"], "fixes": ["Breath"], "exact": 9.6})
        self.c.post(f"/api/singz/take/{self.friend.pk}/mine/", {"mine": False}, format="json")

    def test_it_is_served_as_a_full_labelled_row_and_not_in_the_history(self):
        p = self.c.get("/api/singz/progress/?takes=all").data
        self.assertEqual([t["id"] for t in p["takes"]], [self.mine.pk])          # history is only the member's own
        self.assertEqual(p["total_takes"], 1)
        self.assertEqual(p["personal_best"], 6)                                   # the friend's 10 is not their best
        row = p["other_takes"][0]
        self.assertEqual(row["id"], self.friend.pk)
        self.assertTrue(row["other"])
        self.assertEqual(row["other_label"], "Other's work")
        self.assertEqual(row["read"]["verdict"], "Big voice.")
        self.assertFalse(row["pb"])

    def test_the_doors_are_the_ones_that_make_sense_for_somebody_elses_work(self):
        row = self.c.get("/api/singz/progress/").data["other_takes"][0]
        keys = {(e.get("key"), e.get("kind")) for e in row["exports"]}
        flat = {x for pair in keys for x in pair}
        for bad in ("share", "promo", "not_mine"):
            self.assertNotIn(bad, flat)
        self.assertIn("post_take", flat)
        self.assertIn("mine_again", flat)

    def test_it_can_be_downloaded_and_posted(self):
        self.assertEqual(self.c.get(f"/api/singz/take/{self.friend.pk}/download/").status_code, 200)
        r = self.c.post(f"/api/singz/take/{self.friend.pk}/post/", {"score": False, "feedback": False, "recording": False}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
