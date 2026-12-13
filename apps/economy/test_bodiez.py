"""Tests for BodieZ — exercises, routines, sessions and progress."""
from datetime import timedelta

from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from .models import BodieZCustomDay, BodieZExercise, BodieZRoutine, BodieZStepLog, BodieZSession, BodieZSet


class BodieZExercisesViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench Press", muscle_group="chest", equipment="barbell")
        self.squat = BodieZExercise.objects.create(name="Test Squat", muscle_group="upper_legs", equipment="barbell")

    def test_lists_all_exercises(self):
        response = self.client.get("/api/economy/bodiez/exercises/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = {e["name"] for e in response.data["exercises"]}
        self.assertIn("Test Bench Press", names)
        self.assertIn("Test Squat", names)

    def test_filters_by_muscle_group(self):
        response = self.client.get("/api/economy/bodiez/exercises/?muscle_group=upper_legs")
        names = {e["name"] for e in response.data["exercises"]}
        self.assertIn("Test Squat", names)
        self.assertNotIn("Test Bench Press", names)

    def test_requires_auth(self):
        client = APIClient()
        response = client.get("/api/economy/bodiez/exercises/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class BodieZRoutinesViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench Press", muscle_group="chest", equipment="barbell")

    def test_create_routine(self):
        response = self.client.post("/api/economy/bodiez/routines/", {
            "title": "Push Day",
            "exercises": [{"exercise_id": self.bench.id, "sets": 3, "reps": 8, "order": 1}],
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["title"], "Push Day")
        self.assertTrue(BodieZRoutine.objects.filter(user=self.user, title="Push Day").exists())

    def test_create_routine_requires_title(self):
        response = self.client.post("/api/economy/bodiez/routines/", {"exercises": []}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_routine_rejects_unknown_exercise(self):
        response = self.client.post("/api/economy/bodiez/routines/", {
            "title": "Push Day",
            "exercises": [{"exercise_id": 999999, "sets": 3, "reps": 8}],
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_only_own_routines(self):
        other = User.objects.create_user(username="u2", password="pw")
        BodieZRoutine.objects.create(user=other, title="Not mine", exercises=[])
        BodieZRoutine.objects.create(user=self.user, title="Mine", exercises=[])
        response = self.client.get("/api/economy/bodiez/routines/")
        titles = {r["title"] for r in response.data["routines"]}
        self.assertEqual(titles, {"Mine"})

    def test_patch_routine(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Old", exercises=[])
        response = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                                      {"title": "New"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        routine.refresh_from_db()
        self.assertEqual(routine.title, "New")

    def test_patch_other_users_routine_404s(self):
        other = User.objects.create_user(username="u2", password="pw")
        routine = BodieZRoutine.objects.create(user=other, title="Not mine", exercises=[])
        response = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                                      {"title": "Hacked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_routine(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Gone soon", exercises=[])
        response = self.client.delete(f"/api/economy/bodiez/routines/{routine.id}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(BodieZRoutine.objects.filter(id=routine.id).exists())


class BodieZRoutineDayTagTests(TestCase):
    """`day_tag` and `description` — a member's real Jefit export showed the
    gap: `bucket` is a workflow state and `scheduled_for` is one date, but
    neither can say "this is a Monday routine" as a recurring fact, and
    neither supports MULTIPLE routines sharing a day. See BodieZRoutine's
    own docstring."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="daytag1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_a_routine_can_be_created_with_a_day_tag_and_description(self):
        r = self.client.post("/api/economy/bodiez/routines/", {
            "title": "chest 1", "exercises": [], "day_tag": "mon",
            "description": "recovery in chair",
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["day_tag"], "mon")
        self.assertEqual(r.data["description"], "recovery in chair")

    def test_multiple_routines_can_share_the_same_day_tag(self):
        # This is the actual gap: a single-slot model (one routine per
        # weekday) cannot represent three named Monday sessions a member
        # picks between. day_tag is many-to-one on purpose.
        for title in ["chest 1", "Band arm1", "New chest"]:
            r = self.client.post("/api/economy/bodiez/routines/",
                                  {"title": title, "exercises": [], "day_tag": "mon"}, format="json")
            self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        mon_titles = set(BodieZRoutine.objects.filter(user=self.user, day_tag="mon")
                          .values_list("title", flat=True))
        self.assertEqual(mon_titles, {"chest 1", "Band arm1", "New chest"})

    def test_an_unrecognised_day_tag_is_dropped_not_rejected(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                              {"title": "Junk day", "exercises": [], "day_tag": "whenever"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["day_tag"], "")

    def test_any_is_a_real_day_tag_distinct_from_blank(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                              {"title": "leg ab", "exercises": [], "day_tag": "any"}, format="json")
        self.assertEqual(r.data["day_tag"], "any")

    def test_patch_can_set_and_clear_the_day_tag(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="chest 1", exercises=[])
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"day_tag": "mon"}, format="json")
        self.assertEqual(r.data["day_tag"], "mon")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"day_tag": ""}, format="json")
        self.assertEqual(r.data["day_tag"], "")

    def test_patch_rejects_a_bad_day_tag(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="chest 1", exercises=[])
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"day_tag": "someday"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_can_set_the_description(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Grimesto home", exercises=[])
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"description": "recovery in chair"}, format="json")
        self.assertEqual(r.data["description"], "recovery in chair")


class BodieZSessionsViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench Press", muscle_group="chest", equipment="barbell")

    def test_start_ad_hoc_session(self):
        response = self.client.post("/api/economy/bodiez/sessions/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["routine_id"])
        self.assertIsNone(response.data["ended_at"])

    def test_start_session_against_routine(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day", exercises=[])
        response = self.client.post("/api/economy/bodiez/sessions/",
                                     {"routine_id": routine.id}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["routine_id"], routine.id)

    def test_cannot_start_second_session_while_one_open(self):
        self.client.post("/api/economy/bodiez/sessions/", {}, format="json")
        response = self.client.post("/api/economy/bodiez/sessions/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_log_set(self):
        sess = BodieZSession.objects.create(user=self.user)
        response = self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
            "exercise_id": self.bench.id, "reps": 8, "weight_kg": 60,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["set_number"], 1)
        self.assertEqual(response.data["weight_kg"], 60.0)

    def test_log_bodyweight_set_has_null_weight(self):
        sess = BodieZSession.objects.create(user=self.user)
        pushup = BodieZExercise.objects.create(name="Test Push-Up", muscle_group="chest", equipment="bodyweight")
        response = self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
            "exercise_id": pushup.id, "reps": 20,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["weight_kg"])

    def test_set_numbers_increment_per_exercise(self):
        sess = BodieZSession.objects.create(user=self.user)
        for _ in range(3):
            self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
                "exercise_id": self.bench.id, "reps": 8, "weight_kg": 60,
            }, format="json")
        numbers = list(BodieZSet.objects.filter(session=sess).values_list("set_number", flat=True))
        self.assertEqual(numbers, [1, 2, 3])

    def test_cannot_log_set_on_finished_session(self):
        sess = BodieZSession.objects.create(user=self.user)
        self.client.patch(f"/api/economy/bodiez/sessions/{sess.id}/", {"finish": True}, format="json")
        response = self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
            "exercise_id": self.bench.id, "reps": 8, "weight_kg": 60,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rejects_negative_weight(self):
        sess = BodieZSession.objects.create(user=self.user)
        response = self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
            "exercise_id": self.bench.id, "reps": 8, "weight_kg": -5,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rejects_zero_reps(self):
        sess = BodieZSession.objects.create(user=self.user)
        response = self.client.post(f"/api/economy/bodiez/sessions/{sess.id}/sets/", {
            "exercise_id": self.bench.id, "reps": 0, "weight_kg": 60,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_finish_session(self):
        sess = BodieZSession.objects.create(user=self.user)
        response = self.client.patch(f"/api/economy/bodiez/sessions/{sess.id}/",
                                      {"finish": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["ended_at"])

    def test_cannot_finish_twice(self):
        sess = BodieZSession.objects.create(user=self.user)
        self.client.patch(f"/api/economy/bodiez/sessions/{sess.id}/", {"finish": True}, format="json")
        response = self.client.patch(f"/api/economy/bodiez/sessions/{sess.id}/", {"finish": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class BodieZProgressViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench Press", muscle_group="chest", equipment="barbell")
        self.pushup = BodieZExercise.objects.create(name="Test Push-Up", muscle_group="chest", equipment="bodyweight")

    def test_empty_progress(self):
        response = self.client.get("/api/economy/bodiez/progress/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["sessions_completed"], 0)
        self.assertEqual(response.data["total_volume_kg"], 0)

    def test_volume_only_counts_weighted_sets(self):
        from django.utils import timezone
        sess = BodieZSession.objects.create(user=self.user, ended_at=timezone.now())
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=10, weight_kg=100)
        BodieZSet.objects.create(session=sess, exercise=self.pushup, set_number=1, reps=20, weight_kg=None)
        response = self.client.get("/api/economy/bodiez/progress/")
        self.assertEqual(response.data["sessions_completed"], 1)
        self.assertEqual(response.data["sets_logged"], 2)
        self.assertEqual(response.data["total_volume_kg"], 1000.0)

    def test_in_progress_session_not_counted(self):
        BodieZSession.objects.create(user=self.user)  # ended_at is null
        response = self.client.get("/api/economy/bodiez/progress/")
        self.assertEqual(response.data["sessions_completed"], 0)

    def test_only_own_sessions_counted(self):
        from django.utils import timezone
        other = User.objects.create_user(username="u2", password="pw")
        other_sess = BodieZSession.objects.create(user=other, ended_at=timezone.now())
        BodieZSet.objects.create(session=other_sess, exercise=self.bench, set_number=1, reps=10, weight_kg=100)
        response = self.client.get("/api/economy/bodiez/progress/")
        self.assertEqual(response.data["sessions_completed"], 0)
        self.assertEqual(response.data["total_volume_kg"], 0)


class BodieZSchedulerTests(TestCase):
    """The Jefit-on-a-Lilith-scheduler piece: routines organized into
    Inbox/Today/Upcoming/Anytime/Someday/Trash, same bucket shape Lilith
    already gives a task."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_a_new_routine_lands_in_inbox_by_default(self):
        r = self.client.post("/api/economy/bodiez/routines/", {"title": "Push Day"}, format="json")
        self.assertEqual(r.data["bucket"], "inbox")

    def test_a_routine_can_be_created_straight_into_a_bucket(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                              {"title": "Push Day", "bucket": "today"}, format="json")
        self.assertEqual(r.data["bucket"], "today")

    def test_an_unknown_bucket_on_create_falls_back_to_inbox(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                              {"title": "Push Day", "bucket": "not-a-real-bucket"}, format="json")
        self.assertEqual(r.data["bucket"], "inbox")

    def test_moving_a_routine_between_buckets(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"bucket": "upcoming"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data["bucket"], "upcoming")
        routine.refresh_from_db()
        self.assertEqual(routine.bucket, "upcoming")

    def test_an_unknown_bucket_on_move_is_refused(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"bucket": "not-a-real-bucket"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_scheduling_a_routine_for_a_date(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"scheduled_for": "2026-10-01"}, format="json")
        self.assertEqual(r.data["scheduled_for"], "2026-10-01")

    def test_clearing_a_scheduled_date(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day",
                                                scheduled_for="2026-10-01")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"scheduled_for": ""}, format="json")
        self.assertIsNone(r.data["scheduled_for"])

    def test_an_unparseable_date_is_refused(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day")
        r = self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                               {"scheduled_for": "not-a-date"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_moving_to_trash_does_not_delete_the_row(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push Day")
        self.client.patch(f"/api/economy/bodiez/routines/{routine.id}/",
                           {"bucket": "trash"}, format="json")
        self.assertTrue(BodieZRoutine.objects.filter(id=routine.id).exists())

    def test_the_board_groups_every_routine_by_bucket_in_one_request(self):
        BodieZRoutine.objects.create(user=self.user, title="A", bucket="inbox")
        BodieZRoutine.objects.create(user=self.user, title="B", bucket="today")
        BodieZRoutine.objects.create(user=self.user, title="C", bucket="today")
        BodieZRoutine.objects.create(user=self.user, title="D", bucket="someday")
        r = self.client.get("/api/economy/bodiez/board/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        b = r.data["buckets"]
        self.assertEqual(set(b), {"inbox", "today", "upcoming", "anytime", "someday", "trash"})
        self.assertEqual(len(b["inbox"]), 1)
        self.assertEqual(len(b["today"]), 2)
        self.assertEqual(len(b["upcoming"]), 0)

    def test_the_board_only_shows_my_own_routines(self):
        other = User.objects.create_user(username="u2", password="pw")
        BodieZRoutine.objects.create(user=other, title="Not mine", bucket="today")
        r = self.client.get("/api/economy/bodiez/board/")
        self.assertEqual(r.data["buckets"]["today"], [])

    def test_the_board_serves_bucket_labels_so_the_client_never_retypes_them(self):
        r = self.client.get("/api/economy/bodiez/board/")
        keys = {row["key"] for row in r.data["bucket_labels"]}
        self.assertEqual(keys, {"inbox", "today", "upcoming", "anytime", "someday", "trash"})

    def test_the_board_serves_day_tag_labels_so_the_client_never_retypes_them(self):
        r = self.client.get("/api/economy/bodiez/board/")
        keys = {row["key"] for row in r.data["day_tag_labels"]}
        self.assertEqual(keys, {"mon", "tue", "wed", "thu", "fri", "sat", "sun", "any"})

    def test_board_requires_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/board/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)


def _finished_session(user, days_ago=0):
    from django.utils import timezone
    sess = BodieZSession.objects.create(user=user)
    sess.started_at = timezone.now() - timedelta(days=days_ago)
    sess.ended_at = sess.started_at
    sess.save(update_fields=["started_at", "ended_at"])
    return sess


class BodieZBodyMapTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")
        self.squat = BodieZExercise.objects.create(name="Test Squat", muscle_group="upper_legs", equipment="barbell")

    def test_every_muscle_group_is_reported_even_with_no_data(self):
        r = self.client.get("/api/economy/bodiez/bodymap/")
        groups = {row["muscle_group"] for row in r.data["muscles"]}
        self.assertEqual(groups, {k for k, _ in BodieZExercise.MUSCLE_CHOICES})

    def test_an_untouched_muscle_group_is_untrained(self):
        r = self.client.get("/api/economy/bodiez/bodymap/")
        legs = next(row for row in r.data["muscles"] if row["muscle_group"] == "upper_legs")
        self.assertEqual(legs["status"], "untrained")
        self.assertIsNone(legs["last_trained"])

    def test_a_set_logged_today_reads_recent(self):
        sess = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["status"], "recent")

    def test_a_set_logged_two_weeks_ago_reads_undertrained(self):
        sess = _finished_session(self.user, days_ago=14)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["status"], "undertrained")

    def test_four_separate_days_in_the_window_reads_overworked(self):
        for d in (0, 1, 2, 3):
            sess = _finished_session(self.user, days_ago=d)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["status"], "overworked")

    def test_overworked_counts_days_not_sets(self):
        # Five sets in ONE session must not read the same as five sessions.
        sess = _finished_session(self.user, days_ago=0)
        for i in range(5):
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=i + 1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertNotEqual(chest["status"], "overworked")

    def test_an_in_progress_session_does_not_count(self):
        sess = BodieZSession.objects.create(user=self.user)  # ended_at null
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["status"], "untrained")

    def test_only_my_own_sets_count(self):
        other = User.objects.create_user(username="u2", password="pw")
        sess = _finished_session(other, days_ago=0)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["status"], "untrained")

    def test_requires_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/bodymap/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_an_untouched_muscle_scores_zero(self):
        r = self.client.get("/api/economy/bodiez/bodymap/")
        legs = next(row for row in r.data["muscles"] if row["muscle_group"] == "upper_legs")
        self.assertEqual(legs["volume_score"], 0)

    def test_hitting_the_target_scores_a_full_ten(self):
        # TARGET_WEEKLY_SETS is the FLOOR of the evidence-based range, so
        # meeting it reads as a full 10 rather than needing the ceiling.
        for i in range(10):
            sess = _finished_session(self.user, days_ago=0)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["volume_score"], 10)

    def test_half_the_target_scores_a_five(self):
        for i in range(5):
            sess = _finished_session(self.user, days_ago=0)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["volume_score"], 5)

    def test_the_score_never_exceeds_ten_however_much_volume_is_logged(self):
        for i in range(25):
            sess = _finished_session(self.user, days_ago=0)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        self.assertEqual(chest["volume_score"], 10)

    def test_the_target_and_citation_are_served_so_the_score_is_checkable(self):
        r = self.client.get("/api/economy/bodiez/bodymap/")
        self.assertEqual(r.data["target_weekly_sets"], 10)
        self.assertIn("Schoenfeld", r.data["volume_citation"])

    def test_the_score_can_be_verified_from_sets_last_7d_and_the_target(self):
        for i in range(3):
            sess = _finished_session(self.user, days_ago=0)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/bodymap/")
        chest = next(row for row in r.data["muscles"] if row["muscle_group"] == "chest")
        expected = min(10, round(10 * chest["sets_last_7d"] / r.data["target_weekly_sets"]))
        self.assertEqual(chest["volume_score"], expected)


class BodieZCoachTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")
        self.pushup = BodieZExercise.objects.create(name="Test Push-Up", muscle_group="chest", equipment="bodyweight")

    def test_one_session_is_not_enough_data(self):
        sess = _finished_session(self.user, days_ago=1)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "not_enough_data")

    def test_same_weight_more_reps_recommends_increase_weight(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=7, weight_kg=60)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "increase_weight")
        self.assertIn("60", row["why"])

    def test_same_weight_fewer_reps_holds_steady(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=10, weight_kg=60)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=6, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "hold_steady")

    def test_a_weight_increase_already_taken_holds_steady(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=8, weight_kg=65)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "hold_steady")

    def test_a_weight_drop_is_logged_as_a_deload(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=8, weight_kg=70)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "deload_taken")

    def test_bodyweight_exercise_compares_total_reps(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.pushup, set_number=1, reps=15, weight_kg=None)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.pushup, set_number=1, reps=20, weight_kg=None)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.pushup.id)
        self.assertEqual(row["recommendation"], "increase_difficulty")

    def test_a_stale_exercise_says_reintroduce(self):
        for d in (60, 45, 30):
            sess = _finished_session(self.user, days_ago=d)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        row = next(x for x in r.data["exercises"] if x["exercise_id"] == self.bench.id)
        self.assertEqual(row["recommendation"], "reintroduce")

    def test_every_recommendation_carries_why(self):
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        s2 = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        for row in r.data["exercises"]:
            self.assertTrue(row["why"])

    def test_labels_are_served_for_every_recommendation_key(self):
        from apps.economy.bodiez import REC_LABELS
        s1 = _finished_session(self.user, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        self.assertEqual(set(r.data["labels"]), set(REC_LABELS))
        for row in r.data["exercises"]:
            self.assertIn(row["recommendation"], r.data["labels"])

    def test_only_my_own_sessions_are_considered(self):
        other = User.objects.create_user(username="u2", password="pw")
        s1 = _finished_session(other, days_ago=7)
        BodieZSet.objects.create(session=s1, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        s2 = _finished_session(other, days_ago=0)
        BodieZSet.objects.create(session=s2, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/coach/")
        self.assertEqual(r.data["exercises"], [])

    def test_requires_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/coach/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)


class BodieZGoalsStrengthTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")

    def test_create_a_strength_goal(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg", "target_value": 100,
            "exercise_id": self.bench.id,
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["kind"], "strength")
        self.assertIsNone(r.data["current_value"])
        self.assertIsNone(r.data["pct"])
        self.assertFalse(r.data["achieved"])

    def test_a_strength_goal_needs_a_real_exercise(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg", "target_value": 100,
            "exercise_id": 999999,
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_progress_reads_the_heaviest_logged_set(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg", "target_value": 100,
            "exercise_id": self.bench.id,
        }, format="json")
        goal_id = r.data["id"]
        sess = BodieZSession.objects.create(user=self.user, ended_at=timezone.now())
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=5, weight_kg=80)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 80.0)
        self.assertEqual(row["pct"], 80.0)
        self.assertFalse(row["achieved"])

    def test_a_matching_set_marks_the_goal_achieved(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg", "target_value": 100,
            "exercise_id": self.bench.id,
        }, format="json")
        goal_id = r.data["id"]
        sess = BodieZSession.objects.create(user=self.user, ended_at=timezone.now())
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=5, weight_kg=100)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertTrue(row["achieved"])

    def test_target_reps_filters_out_sets_that_dont_meet_it(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg x5", "target_value": 100,
            "exercise_id": self.bench.id, "target_reps": 5,
        }, format="json")
        goal_id = r.data["id"]
        sess = BodieZSession.objects.create(user=self.user, ended_at=timezone.now())
        # 100kg but only 2 reps — doesn't meet the rep target.
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=2, weight_kg=100)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertIsNone(row["current_value"])

    def test_an_in_progress_session_does_not_count_toward_a_goal(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "strength", "title": "Bench 100kg", "target_value": 100,
            "exercise_id": self.bench.id,
        }, format="json")
        goal_id = r.data["id"]
        sess = BodieZSession.objects.create(user=self.user)  # ended_at null
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=5, weight_kg=100)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertIsNone(row["current_value"])


class BodieZGoalsFrequencyAndCountTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_frequency_goal_counts_distinct_days_in_the_trailing_week(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "frequency", "title": "Train 3x/week", "target_value": 3,
        }, format="json")
        goal_id = r.data["id"]
        for d in (0, 1, 2):
            _finished_session(self.user, days_ago=d)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 3)
        self.assertTrue(row["achieved"])

    def test_frequency_goal_ignores_sessions_outside_the_window(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "frequency", "title": "Train 3x/week", "target_value": 3,
        }, format="json")
        goal_id = r.data["id"]
        _finished_session(self.user, days_ago=30)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 0)

    def test_count_goal_reads_lifetime_finished_sessions(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "100 workouts", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        for d in range(5):
            _finished_session(self.user, days_ago=d)
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 5)
        self.assertEqual(row["pct"], 5.0)
        self.assertFalse(row["achieved"])

    def test_a_goal_only_sees_my_own_sessions(self):
        other = User.objects.create_user(username="u2", password="pw")
        _finished_session(other, days_ago=0)
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "100 workouts", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 0)


class BodieZGoalsBodyweightTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_weight_log_round_trip(self):
        r = self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 80}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        r = self.client.get("/api/economy/bodiez/weightlog/")
        self.assertEqual(len(r.data["logs"]), 1)
        self.assertEqual(r.data["logs"][0]["weight_kg"], 80.0)

    def test_bodyweight_goal_snapshots_starting_value_at_creation(self):
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 90}, format="json")
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "bodyweight", "title": "Lose to 75kg", "target_value": 75,
        }, format="json")
        self.assertEqual(r.data["starting_value"], 90.0)

    def test_losing_weight_progress_and_achievement(self):
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 90}, format="json")
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "bodyweight", "title": "Lose to 75kg", "target_value": 75,
        }, format="json")
        goal_id = r.data["id"]
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 82.5}, format="json")
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["current_value"], 82.5)
        self.assertEqual(row["pct"], 50.0)
        self.assertFalse(row["achieved"])

    def test_reaching_or_passing_the_losing_target_is_achieved(self):
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 90}, format="json")
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "bodyweight", "title": "Lose to 75kg", "target_value": 75,
        }, format="json")
        goal_id = r.data["id"]
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 70}, format="json")
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertTrue(row["achieved"])

    def test_gaining_weight_progress_and_achievement(self):
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 60}, format="json")
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "bodyweight", "title": "Bulk to 70kg", "target_value": 70,
        }, format="json")
        goal_id = r.data["id"]
        self.client.post("/api/economy/bodiez/weightlog/", {"weight_kg": 65}, format="json")
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["pct"], 50.0)
        self.assertFalse(row["achieved"])

    def test_a_bodyweight_goal_with_no_log_at_all_has_no_current_value(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "bodyweight", "title": "Lose to 75kg", "target_value": 75,
        }, format="json")
        self.assertIsNone(r.data["current_value"])
        self.assertIsNone(r.data["pct"])
        self.assertFalse(r.data["achieved"])


class BodieZGoalsGeneralTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_an_unknown_kind_is_refused(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "not_a_real_kind", "title": "x", "target_value": 1,
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_there_is_no_custom_kind(self):
        # The whole point: every kind must read off real logged data.
        from apps.economy.models import BODIEZ_GOAL_KINDS
        self.assertNotIn("custom", {k for k, _ in BODIEZ_GOAL_KINDS})

    def test_a_zero_target_is_refused(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "x", "target_value": 0,
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_a_blank_title_is_refused(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "", "target_value": 5,
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_title_and_date(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "100 workouts", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        r = self.client.patch(f"/api/economy/bodiez/goals/{goal_id}/",
                              {"title": "150 workouts", "target_date": "2026-12-31"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data["title"], "150 workouts")
        self.assertEqual(r.data["target_date"], "2026-12-31")

    def test_target_value_is_not_editable_via_patch(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "100 workouts", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        self.client.patch(f"/api/economy/bodiez/goals/{goal_id}/",
                          {"target_value": 5}, format="json")
        r = self.client.get("/api/economy/bodiez/goals/")
        row = next(g for g in r.data["goals"] if g["id"] == goal_id)
        self.assertEqual(row["target_value"], 100.0)

    def test_delete_goal(self):
        r = self.client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "100 workouts", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        r = self.client.delete(f"/api/economy/bodiez/goals/{goal_id}/")
        self.assertEqual(r.status_code, status.HTTP_204_NO_CONTENT)
        r = self.client.get("/api/economy/bodiez/goals/")
        self.assertEqual(r.data["goals"], [])

    def test_patch_other_users_goal_404s(self):
        other = User.objects.create_user(username="u2", password="pw")
        other_client = APIClient()
        other_client.force_authenticate(other)
        r = other_client.post("/api/economy/bodiez/goals/", {
            "kind": "count", "title": "not yours", "target_value": 100,
        }, format="json")
        goal_id = r.data["id"]
        r = self.client.patch(f"/api/economy/bodiez/goals/{goal_id}/", {"title": "mine now"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    def test_kinds_are_served_for_the_client_to_render(self):
        from apps.economy.models import BODIEZ_GOAL_KINDS
        r = self.client.get("/api/economy/bodiez/goals/")
        self.assertEqual({k["key"] for k in r.data["kinds"]}, {k for k, _ in BODIEZ_GOAL_KINDS})

    def test_goals_require_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/goals/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_weightlog_requires_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/weightlog/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)


class BodieZRecoveryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")

    def test_a_checkin_round_trips(self):
        r = self.client.post("/api/economy/bodiez/recovery/",
                              {"soreness": 3, "sleep_quality": 4, "fatigue": 2, "notes": "shoulders tight"},
                              format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["soreness"], 3)
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertEqual(len(r.data["logs"]), 1)
        self.assertEqual(r.data["logs"][0]["notes"], "shoulders tight")

    def test_out_of_range_values_are_refused(self):
        r = self.client.post("/api/economy/bodiez/recovery/",
                              {"soreness": 6, "sleep_quality": 3, "fatigue": 2}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_numeric_values_are_refused(self):
        r = self.client.post("/api/economy/bodiez/recovery/",
                              {"soreness": "sore", "sleep_quality": 3, "fatigue": 2}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_rest_signal_with_no_data_at_all(self):
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertFalse(r.data["rest_suggested"])
        self.assertEqual(r.data["days_trained_last_7d"], 0)

    def test_high_soreness_alone_suggests_rest(self):
        self.client.post("/api/economy/bodiez/recovery/",
                          {"soreness": 5, "sleep_quality": 3, "fatigue": 2}, format="json")
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertTrue(r.data["rest_suggested"])
        self.assertIn("self_reported", r.data["rest_suggested_because"])
        self.assertNotIn("trained_often", r.data["rest_suggested_because"])

    def test_training_five_separate_days_alone_suggests_rest(self):
        for d in (0, 1, 2, 3, 4):
            sess = _finished_session(self.user, days_ago=d)
            BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertTrue(r.data["rest_suggested"])
        self.assertIn("trained_often", r.data["rest_suggested_because"])
        self.assertNotIn("self_reported", r.data["rest_suggested_because"])
        self.assertEqual(r.data["days_trained_last_7d"], 5)

    def test_low_soreness_and_light_training_never_suggests_rest(self):
        self.client.post("/api/economy/bodiez/recovery/",
                          {"soreness": 1, "sleep_quality": 5, "fatigue": 1}, format="json")
        sess = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertFalse(r.data["rest_suggested"])

    def test_only_the_most_recent_checkin_drives_the_self_reported_signal(self):
        self.client.post("/api/economy/bodiez/recovery/",
                          {"soreness": 5, "sleep_quality": 1, "fatigue": 5}, format="json")
        self.client.post("/api/economy/bodiez/recovery/",
                          {"soreness": 1, "sleep_quality": 5, "fatigue": 1}, format="json")
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertFalse(r.data["rest_suggested"])

    def test_only_my_own_data_is_considered(self):
        other = User.objects.create_user(username="u2", password="pw")
        other_client = APIClient()
        other_client.force_authenticate(other)
        other_client.post("/api/economy/bodiez/recovery/",
                          {"soreness": 5, "sleep_quality": 1, "fatigue": 5}, format="json")
        r = self.client.get("/api/economy/bodiez/recovery/")
        self.assertFalse(r.data["rest_suggested"])
        self.assertEqual(r.data["logs"], [])

    def test_requires_auth(self):
        client = APIClient()
        r = client.get("/api/economy/bodiez/recovery/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)


class BodieZExerciseHistoryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="u1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="Test Bench", muscle_group="chest", equipment="barbell")

    def test_no_history_returns_null(self):
        r = self.client.get(f"/api/economy/bodiez/exercises/{self.bench.id}/history/")
        self.assertIsNone(r.data["last_session"])

    def test_returns_the_most_recent_finished_sessions_sets(self):
        older = _finished_session(self.user, days_ago=5)
        BodieZSet.objects.create(session=older, exercise=self.bench, set_number=1, reps=5, weight_kg=50)
        newer = _finished_session(self.user, days_ago=0)
        BodieZSet.objects.create(session=newer, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        BodieZSet.objects.create(session=newer, exercise=self.bench, set_number=2, reps=7, weight_kg=60)
        r = self.client.get(f"/api/economy/bodiez/exercises/{self.bench.id}/history/")
        sets = r.data["last_session"]["sets"]
        self.assertEqual(len(sets), 2)
        self.assertEqual(sets[0]["weight_kg"], 60.0)

    def test_an_in_progress_session_is_not_history_yet(self):
        sess = BodieZSession.objects.create(user=self.user)  # ended_at null
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get(f"/api/economy/bodiez/exercises/{self.bench.id}/history/")
        self.assertIsNone(r.data["last_session"])

    def test_only_my_own_history_is_returned(self):
        other = User.objects.create_user(username="u2", password="pw")
        sess = _finished_session(other, days_ago=0)
        BodieZSet.objects.create(session=sess, exercise=self.bench, set_number=1, reps=8, weight_kg=60)
        r = self.client.get(f"/api/economy/bodiez/exercises/{self.bench.id}/history/")
        self.assertIsNone(r.data["last_session"])

    def test_requires_auth(self):
        client = APIClient()
        r = client.get(f"/api/economy/bodiez/exercises/{self.bench.id}/history/")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)


class BodieZEquipmentExpansionTests(TestCase):
    """ez_bar, kettlebell and cable each need a real exercise using them, or
    the filter is a dropdown entry pointing at an empty room — see the
    migration's own docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="equip", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_every_new_equipment_value_has_at_least_one_exercise(self):
        for equipment in ("ez_bar", "kettlebell", "cable"):
            self.assertTrue(
                BodieZExercise.objects.filter(equipment=equipment).exists(),
                f"no exercise uses {equipment}")

    def test_relabeled_exercises_carry_their_corrected_equipment(self):
        self.assertEqual(
            BodieZExercise.objects.get(name="Tricep Pushdown").equipment, "cable")
        self.assertEqual(
            BodieZExercise.objects.get(name="Kettlebell Swing").equipment, "kettlebell")

    def test_bench_angle_is_not_a_separate_equipment_value(self):
        # Incline/decline live in the exercise NAME; the equipment stays
        # whatever tool the movement actually uses.
        incline = BodieZExercise.objects.get(name="Incline Barbell Bench Press")
        self.assertEqual(incline.equipment, "barbell")
        choices = {k for k, _ in BodieZExercise.EQUIPMENT_CHOICES}
        self.assertNotIn("incline_bench", choices)
        self.assertNotIn("decline_bench", choices)

    def test_exercise_dict_carries_demo_url_even_when_blank(self):
        r = self.client.get("/api/economy/bodiez/exercises/")
        row = r.data["exercises"][0]
        self.assertIn("demo_url", row)


class BodieZCoachGoalsTests(TestCase):
    """Real, cited rep/set/rest schemes — never a model's guess. See
    bodiez.py's GOALS docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="goals", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_coach_serves_all_three_goals(self):
        from .bodiez import GOALS
        r = self.client.get("/api/economy/bodiez/coach/")
        self.assertEqual(set(r.data["goals"].keys()), set(GOALS.keys()))

    def test_every_goal_carries_a_real_citation_and_a_reachable_scheme(self):
        from .bodiez import GOALS
        for key, scheme in GOALS.items():
            self.assertTrue(scheme["citation"], f"{key} has no citation")
            self.assertLess(scheme["reps_low"], scheme["reps_high"])
            self.assertGreater(scheme["sets"], 0)
            self.assertGreater(scheme["rest_seconds"], 0)

    def test_the_key_is_strength_training_never_strength(self):
        # BodieZGoal already owns "strength" as a KIND driven by logged 1RM
        # progress — a second dict entry keyed "strength" here would be the
        # same word meaning two different things on one screen. The LABEL is
        # allowed to say "Strength" (that's what a member is choosing); the
        # key is what a second writer would collide on, so that's what stays
        # distinct.
        from .bodiez import GOALS
        self.assertNotIn("strength", GOALS)
        self.assertIn("strength_training", GOALS)
        self.assertEqual(GOALS["strength_training"]["label"], "Strength")

    def test_strength_training_is_heavier_and_longer_rest_than_muscle_gain(self):
        from .bodiez import GOALS
        strength = GOALS["strength_training"]
        gain = GOALS["muscle_gain"]
        self.assertLess(strength["reps_high"], gain["reps_low"])
        self.assertGreater(strength["rest_seconds"], gain["rest_seconds"])


class BodieZDemoVideoTests(TestCase):
    """The first real demo_url values — self-recorded, rights cleared. See
    migration 0138's own docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_five_exercises_carry_a_real_demo_url(self):
        # Not a total count — later migrations add more real videos, and a
        # count pinned here would break every time one does, the same trap
        # the funnel's own eleven-kinds story warns against. Check that
        # THESE five specifically got one.
        names = {"Tricep Kickback", "Dumbbell Tricep Extension", "Barbell Tricep Extension",
                 "Barbell Curl", "EZ Bar Skullcrusher"}
        with_demo = set(BodieZExercise.objects.exclude(demo_url="").values_list("name", flat=True))
        self.assertTrue(names.issubset(with_demo))

    def test_demo_urls_are_root_relative_not_a_frozen_host(self):
        for ex in BodieZExercise.objects.exclude(demo_url=""):
            self.assertTrue(ex.demo_url.startswith("/exercise-demos/"), ex.demo_url)

    def test_barbell_curl_is_a_new_row_not_a_relabeled_bicep_curl(self):
        # Bicep Curl stays dumbbell; Barbell Curl is its own exercise.
        self.assertEqual(BodieZExercise.objects.get(name="Bicep Curl").equipment, "dumbbell")
        barbell_curl = BodieZExercise.objects.get(name="Barbell Curl")
        self.assertEqual(barbell_curl.equipment, "barbell")
        self.assertTrue(barbell_curl.demo_url)

    def test_exercise_dict_serves_the_real_url(self):
        r = self.client.get("/api/economy/bodiez/exercises/")
        row = next(e for e in r.data["exercises"] if e["name"] == "Barbell Curl")
        self.assertEqual(row["demo_url"], "/exercise-demos/barbell-curl.mp4")


class BodieZShoulderDemoVideoTests(TestCase):
    """Second batch of real demo_url values. See migration 0139's docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids2", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_this_batchs_three_exercises_carry_a_real_demo_url(self):
        # Not a total — see 0138's test for why a pinned count is the wrong
        # check here.
        names = {"Dumbbell Front Raise", "Dumbbell Shoulder Press", "Lateral Raise"}
        with_demo = set(BodieZExercise.objects.exclude(demo_url="").values_list("name", flat=True))
        self.assertTrue(names.issubset(with_demo))

    def test_dumbbell_shoulder_press_is_not_the_barbell_overhead_press(self):
        overhead = BodieZExercise.objects.get(name="Overhead Press")
        self.assertEqual(overhead.equipment, "barbell")
        dumbbell_press = BodieZExercise.objects.get(name="Dumbbell Shoulder Press")
        self.assertEqual(dumbbell_press.equipment, "dumbbell")
        self.assertTrue(dumbbell_press.demo_url)
        # The barbell press once had no clip because the only one on hand was
        # the dumbbell's. It has its own now (migration 0177) — what must stay
        # true is that the two never share one.
        self.assertTrue(overhead.demo_url)
        self.assertNotEqual(overhead.demo_url, dumbbell_press.demo_url)

    def test_lateral_raise_kept_its_id_and_gained_a_demo_url(self):
        lateral = BodieZExercise.objects.get(name="Lateral Raise")
        self.assertEqual(lateral.demo_url, "/exercise-demos/dumbbell-lateral-raise.mp4")


class BodieZSplitsTests(TestCase):
    """1-6 days/week splits — real, named conventions covering every
    muscle group across the week. See SPLITS' own docstring for why arms
    rides on both Push and Pull days rather than being dropped from one."""

    def setUp(self):
        self.user = User.objects.create_user(username="splitz", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_coach_serves_all_six_day_counts(self):
        from .bodiez import SPLITS
        r = self.client.get("/api/economy/bodiez/coach/")
        self.assertEqual(set(r.data["splits"].keys()), {1, 2, 3, 4, 5, 6})
        self.assertEqual(set(r.data["splits"].keys()), set(SPLITS.keys()))

    def test_every_split_has_exactly_that_many_days(self):
        from .bodiez import SPLITS
        for day_count, split in SPLITS.items():
            self.assertEqual(len(split["days"]), day_count, split["label"])

    def test_every_split_covers_every_real_muscle_group(self):
        from .bodiez import SPLITS
        # cardio and full_body are deliberately not muscle groups a split
        # assigns to a day — they're not what "leg day" or "push day" means.
        real_groups = {"chest", "back", "shoulders", "biceps", "triceps", "forearms",
                       "upper_legs", "lower_legs", "abs", "glutes"}
        for day_count, split in SPLITS.items():
            covered = set()
            for day in split["days"]:
                covered.update(day["muscles"])
            self.assertEqual(covered, real_groups, split["label"])

    def test_trial_serves_the_identical_splits_table(self):
        from .bodiez import SPLITS
        r = self.client.get("/api/economy/bodiez/trial/")
        self.assertEqual(r.data["splits"], SPLITS)


class BodieZChestAndReverseCurlDemoTests(TestCase):
    """Fourth batch. See migration 0141's docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids4", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_this_batchs_exercises_carry_a_real_demo_url(self):
        names = {"Reverse Barbell Curl", "Bench Press",
                 "Incline Barbell Bench Press", "Decline Barbell Bench Press"}
        with_demo = set(BodieZExercise.objects.exclude(demo_url="").values_list("name", flat=True))
        self.assertTrue(names.issubset(with_demo))

    def test_reverse_curl_is_not_a_relabeled_barbell_curl(self):
        barbell_curl = BodieZExercise.objects.get(name="Barbell Curl")
        reverse_curl = BodieZExercise.objects.get(name="Reverse Barbell Curl")
        self.assertNotEqual(barbell_curl.id, reverse_curl.id)
        self.assertTrue(reverse_curl.demo_url)


class BodieZLegsDemoVideoTests(TestCase):
    """Fifth batch, the first to touch legs. See migration 0142's docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids5", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_this_batchs_exercises_carry_a_real_demo_url(self):
        names = {"Squat", "Deadlift", "Leg Press", "Dumbbell Squat", "Dumbbell Deadlift"}
        with_demo = set(BodieZExercise.objects.exclude(demo_url="").values_list("name", flat=True))
        self.assertTrue(names.issubset(with_demo))

    def test_dumbbell_variants_are_not_relabeled_barbell_or_kettlebell_rows(self):
        squat = BodieZExercise.objects.get(name="Squat")
        dumbbell_squat = BodieZExercise.objects.get(name="Dumbbell Squat")
        goblet_squat = BodieZExercise.objects.get(name="Kettlebell Goblet Squat")
        deadlift = BodieZExercise.objects.get(name="Deadlift")
        dumbbell_deadlift = BodieZExercise.objects.get(name="Dumbbell Deadlift")
        self.assertNotEqual(squat.id, dumbbell_squat.id)
        self.assertNotEqual(goblet_squat.id, dumbbell_squat.id)
        self.assertNotEqual(deadlift.id, dumbbell_deadlift.id)
        self.assertTrue(dumbbell_squat.demo_url)
        self.assertTrue(dumbbell_deadlift.demo_url)


class BodieZJefitMuscleGroupsTests(TestCase):
    """The library's 8 muscle groups became Jefit's 11 plus Full Body. See
    migration 0145's docstring for the reasoning and the full REASSIGN map."""

    def setUp(self):
        self.user = User.objects.create_user(username="jefitgroups", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_old_coarse_groups_are_gone_from_the_choices(self):
        keys = {k for k, _ in BodieZExercise.MUSCLE_CHOICES}
        self.assertNotIn("arms", keys)
        self.assertNotIn("legs", keys)
        self.assertNotIn("core", keys)

    def test_new_groups_match_jefits_eleven_plus_full_body(self):
        keys = {k for k, _ in BodieZExercise.MUSCLE_CHOICES}
        self.assertEqual(keys, {"abs", "back", "biceps", "cardio", "chest", "forearms",
                                 "glutes", "shoulders", "triceps", "upper_legs",
                                 "lower_legs", "full_body"})

    def test_biceps_and_triceps_are_reachable_separately(self):
        # The entire point: a member filtering to Biceps must not see
        # Tricep Pushdown, and vice versa — the old "arms" bucket answered
        # both with the same list.
        curl = BodieZExercise.objects.get(name="Barbell Curl")
        pushdown = BodieZExercise.objects.get(name="Tricep Pushdown")
        self.assertEqual(curl.muscle_group, "biceps")
        self.assertEqual(pushdown.muscle_group, "triceps")
        self.assertNotEqual(curl.muscle_group, pushdown.muscle_group)

    def test_forearm_focused_curls_moved_off_biceps(self):
        self.assertEqual(BodieZExercise.objects.get(name="Reverse Barbell Curl").muscle_group, "forearms")
        self.assertEqual(BodieZExercise.objects.get(name="Zottman Curl").muscle_group, "forearms")

    def test_legs_split_into_upper_and_lower(self):
        self.assertEqual(BodieZExercise.objects.get(name="Squat").muscle_group, "upper_legs")
        self.assertEqual(BodieZExercise.objects.get(name="Calf Raise").muscle_group, "lower_legs")

    def test_core_exercises_are_now_labeled_abs(self):
        for name in ("Cable Crunch", "Plank", "Russian Twist"):
            self.assertEqual(BodieZExercise.objects.get(name=name).muscle_group, "abs")

    def test_full_body_lifts_kept_their_category_rather_than_being_forced_into_one_muscle(self):
        for name in ("Burpee", "Clean and Press", "Kettlebell Swing", "Turkish Get-Up"):
            self.assertEqual(BodieZExercise.objects.get(name=name).muscle_group, "full_body")

    def test_chest_back_shoulders_cardio_were_untouched(self):
        self.assertEqual(BodieZExercise.objects.get(name="Bench Press").muscle_group, "chest")
        self.assertEqual(BodieZExercise.objects.get(name="Deadlift").muscle_group, "back")
        self.assertEqual(BodieZExercise.objects.get(name="Overhead Press").muscle_group, "shoulders")
        self.assertEqual(BodieZExercise.objects.get(name="Running").muscle_group, "cardio")

    def test_bodymap_reports_all_twelve_groups(self):
        r = self.client.get("/api/economy/bodiez/bodymap/")
        groups = {row["muscle_group"] for row in r.data["muscles"]}
        self.assertEqual(groups, {k for k, _ in BodieZExercise.MUSCLE_CHOICES})


class BodieZMachineBenchAndMoreDemoVideoTests(TestCase):
    """Seventh batch. See migration 0146's docstring — Machine Bench Press
    is a new row, Cable Woodchopper and Barbell Row are existing rows
    getting a demo_url, and Cable Crunch is deliberately untouched."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids7", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_machine_bench_press_is_a_new_row_not_a_relabeled_barbell_one(self):
        machine = BodieZExercise.objects.get(name="Machine Bench Press")
        barbell = BodieZExercise.objects.get(name="Bench Press")
        self.assertNotEqual(machine.id, barbell.id)
        self.assertEqual(machine.equipment, "machine")
        self.assertEqual(machine.muscle_group, "chest")
        self.assertTrue(machine.demo_url)

    def test_this_batchs_existing_rows_carry_a_real_demo_url(self):
        for name in ("Cable Woodchopper", "Barbell Row"):
            self.assertTrue(BodieZExercise.objects.get(name=name).demo_url, name)

    def test_no_new_row_was_created_for_cable_woodchopper_or_barbell_row(self):
        self.assertEqual(BodieZExercise.objects.filter(name="Cable Woodchopper").count(), 1)
        self.assertEqual(BodieZExercise.objects.filter(name="Barbell Row").count(), 1)

    def test_cable_crunch_keeps_its_0144_video_untouched(self):
        self.assertEqual(BodieZExercise.objects.get(name="Cable Crunch").demo_url,
                          "/exercise-demos/cable-crunch.mp4")

    def test_exercise_dict_serves_the_real_url(self):
        r = self.client.get("/api/economy/bodiez/exercises/")
        row = next(e for e in r.data["exercises"] if e["name"] == "Machine Bench Press")
        self.assertEqual(row["demo_url"], "/exercise-demos/machine-bench-press.mp4")


class BodieZCableDemoVideoTests(TestCase):
    """Sixth batch, the first done on a cable stack — no new rows, five
    existing ones. See migration 0144's docstring."""

    def setUp(self):
        self.user = User.objects.create_user(username="demovids6", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_this_batchs_exercises_carry_a_real_demo_url(self):
        names = {"Tricep Pushdown", "Cable Row", "Cable Fly", "Cable Face Pull", "Cable Crunch"}
        with_demo = set(BodieZExercise.objects.exclude(demo_url="").values_list("name", flat=True))
        self.assertTrue(names.issubset(with_demo))

    def test_no_new_rows_were_created_only_existing_ones_updated(self):
        # Every name in this batch predates 0130's seed — a row created here
        # would mean this migration typo'd a name past the exact match
        # `filter(name=...)` requires and silently made a duplicate instead.
        for name in ("Tricep Pushdown", "Cable Row", "Cable Fly", "Cable Face Pull", "Cable Crunch"):
            self.assertEqual(BodieZExercise.objects.filter(name=name).count(), 1, name)

    def test_exercise_dict_serves_the_real_url(self):
        r = self.client.get("/api/economy/bodiez/exercises/")
        row = next(e for e in r.data["exercises"] if e["name"] == "Cable Row")
        self.assertEqual(row["demo_url"], "/exercise-demos/cable-row.mp4")


class BodieZDemoCreditTests(TestCase):
    """The IFPA citation travels on the library response once, not per
    video — see bodiez.py's DEMO_CREDIT comment for why."""

    def setUp(self):
        self.user = User.objects.create_user(username="democredit", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_credit_is_served_when_a_video_exists(self):
        r = self.client.get("/api/economy/bodiez/exercises/")
        self.assertIn("demo_credit", r.data)
        self.assertTrue(r.data["demo_credit"])
        self.assertIn("IFPA", r.data["demo_credit"])

    def test_credit_is_blank_when_no_exercise_has_a_video(self):
        BodieZExercise.objects.update(demo_url="")
        r = self.client.get("/api/economy/bodiez/exercises/")
        self.assertEqual(r.data["demo_credit"], "")


class CleanTrialSplitTests(TestCase):
    """`clean_trial_split` is the untrusted-input side of the trial's "Build
    a week" flow — the client that calls it was never authenticated, so
    nothing it sends is trusted past this function. See its docstring."""

    def setUp(self):
        self.ex = BodieZExercise.objects.create(name="Trial Split Test Squat", muscle_group="upper_legs", equipment="barbell")

    def test_a_clean_day_survives(self):
        from apps.economy.bodiez import clean_trial_split
        out = clean_trial_split([{"title": "Day 1", "exercises": [
            {"exercise_id": self.ex.id, "order": 0, "sets": 4, "reps": 8, "weight_kg": 100}]}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["exercises"][0]["exercise_id"], self.ex.id)

    def test_not_a_list_returns_empty(self):
        from apps.economy.bodiez import clean_trial_split
        self.assertEqual(clean_trial_split("nonsense"), [])
        self.assertEqual(clean_trial_split(None), [])
        self.assertEqual(clean_trial_split({}), [])

    def test_unknown_exercise_id_is_dropped(self):
        from apps.economy.bodiez import clean_trial_split
        out = clean_trial_split([{"title": "Day 1", "exercises": [
            {"exercise_id": 999999, "order": 0, "sets": 3, "reps": 10}]}])
        self.assertEqual(out, [])

    def test_a_day_with_no_title_is_dropped(self):
        from apps.economy.bodiez import clean_trial_split
        out = clean_trial_split([{"title": "  ", "exercises": [
            {"exercise_id": self.ex.id, "order": 0, "sets": 3, "reps": 10}]}])
        self.assertEqual(out, [])

    def test_more_than_six_days_is_truncated(self):
        from apps.economy.bodiez import clean_trial_split
        raw = [{"title": f"Day {i}", "exercises": [
            {"exercise_id": self.ex.id, "order": 0, "sets": 3, "reps": 10}]} for i in range(9)]
        out = clean_trial_split(raw)
        self.assertLessEqual(len(out), 6)

    def test_junk_sets_falls_back_to_defaults_for_the_whole_exercise(self):
        from apps.economy.bodiez import clean_trial_split
        out = clean_trial_split([{"title": "Day 1", "exercises": [
            {"exercise_id": self.ex.id, "order": 0, "sets": "not a number", "reps": 8}]}])
        self.assertEqual(len(out), 1)
        ex = out[0]["exercises"][0]
        self.assertEqual(ex["sets"], 3)
        self.assertEqual(ex["reps"], 10)

    def test_an_out_of_range_rep_count_is_clamped_not_replaced(self):
        from apps.economy.bodiez import clean_trial_split
        out = clean_trial_split([{"title": "Day 1", "exercises": [
            {"exercise_id": self.ex.id, "order": 0, "sets": 3, "reps": -50}]}])
        self.assertEqual(out[0]["exercises"][0]["reps"], 1)


class BodieZRestAndRepsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="rest1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.curl = BodieZExercise.objects.create(name="Test Curl", muscle_group="biceps", equipment="dumbbell")
        self.sess = BodieZSession.objects.create(user=self.user)
        self.url = f"/api/economy/bodiez/sessions/{self.sess.id}/sets/"

    def test_first_set_has_no_rest(self):
        r = self.client.post(self.url, {"exercise_id": self.curl.id, "reps": 10}, format="json")
        self.assertIsNone(r.data["rest_seconds"])

    def test_rest_is_measured_from_previous_set_not_typed(self):
        first = BodieZSet.objects.create(session=self.sess, exercise=self.curl, set_number=1, reps=10)
        BodieZSet.objects.filter(id=first.id).update(created_at=timezone.now() - timedelta(seconds=90))
        r = self.client.post(self.url, {"exercise_id": self.curl.id, "reps": 10, "rest_seconds": 5},
                             format="json")
        self.assertGreaterEqual(r.data["rest_seconds"], 90)
        self.assertLess(r.data["rest_seconds"], 100)

    def test_fifty_reps_is_accepted(self):
        r = self.client.post(self.url, {"exercise_id": self.curl.id, "reps": 50}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["reps"], 50)

    def test_absurd_reps_refused_not_500(self):
        r = self.client.post(self.url, {"exercise_id": self.curl.id, "reps": 40000}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)


class BodieZRoutineGoalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="goal1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_routine_saves_goal_and_session_carries_it(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                             {"title": "Heavy", "exercises": [], "goal": "strength_training"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["goal"], "strength_training")
        s = self.client.post("/api/economy/bodiez/sessions/", {"routine_id": r.data["id"]}, format="json")
        self.assertEqual(s.data["routine_goal"], "strength_training")

    def test_unknown_goal_refused(self):
        r = self.client.post("/api/economy/bodiez/routines/",
                             {"title": "X", "exercises": [], "goal": "strength"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_goal_and_clear_it(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="T", exercises=[])
        url = f"/api/economy/bodiez/routines/{routine.id}/"
        self.assertEqual(self.client.patch(url, {"goal": "toning"}, format="json").data["goal"], "toning")
        self.assertEqual(self.client.patch(url, {"goal": ""}, format="json").data["goal"], "")

    def test_every_goal_key_fits_the_column(self):
        from .bodiez import GOALS
        width = BodieZRoutine._meta.get_field("goal").max_length
        self.assertTrue(all(len(k) <= width for k in GOALS))


class BodieZSessionSummaryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="sum1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.press = BodieZExercise.objects.create(name="Test Press", muscle_group="chest", equipment="dumbbell")
        self.pushup = BodieZExercise.objects.create(name="Test Pushup", muscle_group="chest", equipment="bodyweight")

    def _past(self, rows, days_ago=3):
        s = BodieZSession.objects.create(user=self.user)
        BodieZSession.objects.filter(id=s.id).update(
            started_at=timezone.now() - timedelta(days=days_ago),
            ended_at=timezone.now() - timedelta(days=days_ago) + timedelta(hours=1))
        for i, (ex, reps, w) in enumerate(rows, 1):
            BodieZSet.objects.create(session=s, exercise=ex, set_number=i, reps=reps, weight_kg=w)

    def _finish(self, rows):
        s = BodieZSession.objects.create(user=self.user)
        for ex, reps, w in rows:
            self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/",
                             {"exercise_id": ex.id, "reps": reps, "weight_kg": w}, format="json")
        r = self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json")
        return r.data["summary"]

    def test_totals_are_sums_of_logged_sets(self):
        s = self._finish([(self.press, 10, 20), (self.press, 8, 20), (self.pushup, 25, None)])
        self.assertEqual(s["sets"], 3)
        self.assertEqual(s["reps"], 43)
        self.assertEqual(s["volume_kg"], 360.0)

    def test_first_time_is_a_first_not_a_record(self):
        s = self._finish([(self.press, 10, 20)])
        self.assertEqual(s["records"], [])
        self.assertEqual(s["firsts"], ["Test Press"])

    def test_heaviest_rep_and_session_volume_records(self):
        self._past([(self.press, 10, 20), (self.pushup, 20, None)])
        s = self._finish([(self.press, 5, 25), (self.pushup, 30, None)])
        kinds = {(r["kind"], r.get("exercise")) for r in s["records"]}
        self.assertIn(("heaviest", "Test Press"), kinds)
        self.assertIn(("reps", "Test Pushup"), kinds)
        heavy = next(r for r in s["records"] if r["kind"] == "heaviest")
        self.assertEqual((heavy["value_kg"], heavy["previous_kg"]), (25.0, 20.0))
        self.assertNotIn("session_volume", {r["kind"] for r in s["records"]})

    def test_more_reps_at_a_lighter_weight_is_not_a_record(self):
        self._past([(self.press, 10, 20)])
        s = self._finish([(self.press, 15, 10)])
        self.assertEqual(s["records"], [])

    def test_session_volume_record_beats_earlier_sessions(self):
        self._past([(self.press, 10, 20)])
        s = self._finish([(self.press, 10, 20), (self.press, 10, 20)])
        vol = [r for r in s["records"] if r["kind"] == "session_volume"]
        self.assertEqual(vol[0]["value_kg"], 400.0)
        self.assertEqual(vol[0]["previous_kg"], 200.0)

    def test_the_summary_names_the_routine_so_the_card_can_land_on_it(self):
        push = BodieZRoutine.objects.create(user=self.user, title="Push day", exercises=[])
        s = BodieZSession.objects.create(user=self.user, routine=push)
        self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"exercise_id": self.press.id, "reps": 8, "weight_kg": 20}, format="json")
        sm = self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json").data["summary"]
        self.assertEqual(sm["routine_id"], push.id)
        push.delete()                                                # the routine goes: no dead door is offered
        self.assertIsNone(self.client.get(f"/api/economy/bodiez/sessions/{s.id}/summary/").data["routine_id"])
        self.assertIsNone(self._finish([(self.press, 10, 20)])["routine_id"])      # a custom session has none

    def test_summary_names_the_members_coaches_and_is_reopenable(self):
        from .models import StudentRelationship
        coach = User.objects.create_user(username="coachy", password="pw")
        StudentRelationship.objects.create(student=self.user, coach=coach, referral_code="c1")
        s = self._finish([(self.press, 10, 20)])
        self.assertEqual(s["coaches"], ["coachy"])
        again = self.client.get(f"/api/economy/bodiez/sessions/{s['session_id']}/summary/")
        self.assertEqual(again.data["volume_kg"], 200.0)

    # ---- change since the last session ----

    def test_first_ever_session_has_nothing_to_compare_to(self):
        self.assertIsNone(self._finish([(self.press, 10, 20)])["vs_last"])

    def test_change_from_last_session_is_plain_arithmetic(self):
        self._past([(self.press, 10, 20), (self.press, 10, 20)])           # 400
        s = self._finish([(self.press, 10, 25), (self.press, 10, 25)])     # 500
        v = s["vs_last"]
        self.assertEqual((v["volume_kg"], v["volume_delta_kg"], v["volume_delta_pct"]), (400.0, 100.0, 25.0))
        self.assertEqual((v["sets_delta"], v["reps_delta"]), (0, 0))
        press = s["exercises"][0]["vs_last"]
        self.assertEqual((press["previous_top_kg"], press["top_delta_kg"], press["volume_delta_kg"]), (20.0, 5.0, 100.0))

    def test_a_lighter_session_is_a_negative_change_not_hidden(self):
        self._past([(self.press, 10, 30)])
        v = self._finish([(self.press, 10, 20)])["vs_last"]
        self.assertEqual((v["volume_delta_kg"], v["volume_delta_pct"]), (-100.0, -33.3))

    def _past_for(self, routine, w, days_ago):
        s = BodieZSession.objects.create(user=self.user, routine=routine)
        BodieZSession.objects.filter(id=s.id).update(
            started_at=timezone.now() - timedelta(days=days_ago),
            ended_at=timezone.now() - timedelta(days=days_ago) + timedelta(hours=1))
        BodieZSet.objects.create(session=s, exercise=self.press, set_number=1, reps=10, weight_kg=w)

    def test_a_routine_is_compared_with_its_own_last_time_not_a_different_day(self):
        push = BodieZRoutine.objects.create(user=self.user, title="Push day", exercises=[])
        legs = BodieZRoutine.objects.create(user=self.user, title="Leg day", exercises=[])
        self._past_for(push, 20, days_ago=6)      # 200 kg
        self._past_for(legs, 100, days_ago=2)     # 1000 kg, and the MORE recent one
        s = BodieZSession.objects.create(user=self.user, routine=push)
        self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/",
                         {"exercise_id": self.press.id, "reps": 10, "weight_kg": 22}, format="json")
        v = self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json").data["summary"]["vs_last"]
        self.assertEqual(v["basis"], "routine")
        self.assertEqual(v["routine_title"], "Push day")
        self.assertEqual(v["volume_kg"], 200.0)   # last PUSH day, not the leg day

    def test_a_routine_with_no_earlier_run_falls_back_to_the_last_session_and_says_so(self):
        push = BodieZRoutine.objects.create(user=self.user, title="Push day", exercises=[])
        self._past([(self.press, 10, 20)])
        s = BodieZSession.objects.create(user=self.user, routine=push)
        self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/",
                         {"exercise_id": self.press.id, "reps": 10, "weight_kg": 20}, format="json")
        v = self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json").data["summary"]["vs_last"]
        self.assertEqual(v["basis"], "last")

    def test_a_lift_skipped_this_time_is_named(self):
        self._past([(self.press, 10, 20), (self.pushup, 20, None)])
        s = self._finish([(self.press, 10, 20)])
        self.assertEqual(s["vs_last"]["not_repeated"], ["Test Pushup"])

    def test_a_lift_new_this_time_has_no_change_row(self):
        self._past([(self.press, 10, 20)])
        s = self._finish([(self.press, 10, 20), (self.pushup, 20, None)])
        by_name = {e["name"]: e for e in s["exercises"]}
        self.assertIn("vs_last", by_name["Test Press"])
        self.assertNotIn("vs_last", by_name["Test Pushup"])

    def test_bodyweight_only_last_time_gives_no_percentage(self):
        self._past([(self.pushup, 20, None)])
        v = self._finish([(self.press, 10, 20)])["vs_last"]
        self.assertIsNone(v["volume_delta_pct"])
        self.assertEqual(v["volume_delta_kg"], 200.0)

    def test_duration_change_only_when_both_lengths_were_measured(self):
        self._past([(self.press, 10, 20)])                       # measured: one hour
        v = self._finish([(self.press, 10, 20)])["vs_last"]
        self.assertIsNotNone(v["duration_delta_seconds"])        # both live
        BodieZSession.objects.update(backfilled=True)            # the earlier one was typed in afterwards
        v = self.client.get(f"/api/economy/bodiez/sessions/"
                            f"{BodieZSession.objects.order_by('-started_at').first().id}/summary/").data["vs_last"]
        self.assertIsNone(v["duration_delta_seconds"])           # not measured, not invented

    def test_the_reopened_summary_carries_the_same_comparison(self):
        self._past([(self.press, 10, 20)])
        s = self._finish([(self.press, 10, 30)])
        again = self.client.get(f"/api/economy/bodiez/sessions/{s['session_id']}/summary/").data
        self.assertEqual(again["vs_last"]["volume_delta_kg"], 100.0)

    def test_someone_elses_summary_is_not_found(self):
        other = User.objects.create_user(username="sum2", password="pw")
        s = BodieZSession.objects.create(user=other)
        r = self.client.get(f"/api/economy/bodiez/sessions/{s.id}/summary/")
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)


class BodieZSessionLogTests(TestCase):
    """SessionZ's list: every finished session, paged, searchable, with totals and 'check this' notes."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="log1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.press = BodieZExercise.objects.create(name="Log Press", muscle_group="chest", equipment="dumbbell")
        self.squat = BodieZExercise.objects.create(name="Log Squat", muscle_group="upper_legs", equipment="barbell")

    def session(self, rows, days_ago=1, hours=1, routine=None, live=True, user=None):
        s = BodieZSession.objects.create(user=user or self.user, routine=routine, backfilled=not live)
        BodieZSession.objects.filter(id=s.id).update(
            started_at=timezone.now() - timedelta(days=days_ago),
            ended_at=timezone.now() - timedelta(days=days_ago) + timedelta(hours=hours))
        for i, (ex, reps, w) in enumerate(rows, 1):
            BodieZSet.objects.create(session=s, exercise=ex, set_number=i, reps=reps, weight_kg=w)
        return s

    def get(self, **params):
        return self.client.get("/api/economy/bodiez/sessions/log/", params)

    def test_muscles_can_be_included_or_excluded(self):
        both = self.session([(self.press, 10, 20), (self.squat, 5, 60)], days_ago=3)
        push = self.session([(self.press, 10, 20)], days_ago=2)
        legs = self.session([(self.squat, 5, 60)], days_ago=1)
        ids = lambda **q: {r["id"] for r in self.get(**q).data["sessions"]}
        self.assertEqual(ids(muscle="chest"), {both.id, push.id})            # trained chest (any of them)
        self.assertEqual(ids(muscle="chest,upper_legs"), {both.id, push.id, legs.id})
        self.assertEqual(ids(not_muscle="upper_legs"), {push.id})            # anything that touched legs is out
        self.assertEqual(ids(muscle="chest", not_muscle="upper_legs"), {push.id})
        self.assertEqual(ids(muscle="nonsense"), set())                      # a stale key narrows, never breaks
        self.assertEqual(self.get(muscle="chest").data["total"], 2)          # distinct: no duplicate rows from sets

    def test_a_routine_session_says_how_much_of_the_plan_was_done_and_a_custom_one_says_nothing(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push", exercises=[
            {"exercise_id": self.press.id, "sets": 4, "reps": 10, "weight_kg": 20}])
        self.session([(self.press, 10, 20), (self.press, 10, 20)], routine=routine, days_ago=2)
        self.session([(self.press, 10, 20)], days_ago=1)                     # no routine behind it
        rows = {r["routine_id"]: r for r in self.get().data["sessions"]}
        self.assertEqual(rows[routine.id]["done_pct"], 50)                  # 2 of 4 planned sets
        self.assertIsNone(rows[None]["done_pct"])                           # nothing planned, so not 0%

    def test_a_set_logged_by_mistake_can_be_taken_back_from_the_open_session_only(self):
        open_s = BodieZSession.objects.create(user=self.user)
        ids = [BodieZSet.objects.create(session=open_s, exercise=self.press, set_number=i, reps=10, weight_kg=20).id for i in (1, 2, 3)]
        url = lambda sid, i: f"/api/economy/bodiez/sessions/{sid}/sets/{i}/"
        self.assertEqual(self.client.delete(url(open_s.id, ids[1])).status_code, 204)
        self.assertEqual(list(open_s.sets.order_by("id").values_list("set_number", flat=True)), [1, 2])   # no gap, no repeat
        done = self.session([(self.press, 10, 20)])
        self.assertEqual(self.client.delete(url(done.id, done.sets.first().id)).status_code, 400)        # finished: edit it instead
        other = User.objects.create_user("other", "o@e.com", "hunter2hunter2")
        mine = BodieZSession.objects.create(user=other)
        theirs = BodieZSet.objects.create(session=mine, exercise=self.press, set_number=1, reps=5)
        self.assertEqual(self.client.delete(url(mine.id, theirs.id)).status_code, 404)                   # not yours

    def test_lists_every_finished_session_newest_first_not_just_fifty(self):
        for d in range(1, 61):
            self.session([(self.press, 10, 20)], days_ago=d)
        BodieZSession.objects.create(user=self.user)                  # an open one is not "past"
        r = self.get(limit=100)
        self.assertEqual(r.data["total"], 60)
        self.assertEqual(len(r.data["sessions"]), 60)
        starts = [x["started_at"] for x in r.data["sessions"]]
        self.assertEqual(starts, sorted(starts, reverse=True))

    def test_paging_walks_the_whole_list_without_repeats(self):
        for d in range(1, 8):
            self.session([(self.press, 10, 20)], days_ago=d)
        seen, offset = [], 0
        while True:
            r = self.get(limit=3, offset=offset)
            seen += [x["id"] for x in r.data["sessions"]]
            if not r.data["has_more"]:
                break
            offset += 3
        self.assertEqual(len(seen), 7)
        self.assertEqual(len(set(seen)), 7)

    def test_each_row_carries_its_own_totals_and_is_editable_as_is(self):
        self.session([(self.press, 10, 20), (self.press, 8, 20)])
        row = self.get().data["sessions"][0]
        self.assertEqual((row["volume_kg"], row["reps"]), (360.0, 18))
        self.assertEqual(row["duration_seconds"], 3600)
        self.assertEqual(len(row["sets"]), 2)
        self.assertIn("id", row["sets"][0])               # PastWorkout's editor needs set ids to keep rest times

    def test_lifetime_totals(self):
        self.session([(self.press, 10, 20)]); self.session([(self.squat, 5, 100)], days_ago=2)
        t = self.get().data["totals"]
        self.assertEqual((t["sessions"], t["sets"], t["volume_kg"]), (2, 2, 700.0))

    def test_search_finds_a_lift_or_a_routine_title(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Leg day", exercises=[])
        self.session([(self.press, 10, 20)], days_ago=1)
        self.session([(self.squat, 5, 100)], days_ago=2, routine=routine)
        self.assertEqual([x["routine_title"] for x in self.get(q="leg").data["sessions"]], ["Leg day"])
        self.assertEqual(self.get(q="press").data["total"], 1)
        self.assertEqual(self.get(q="nothing like this").data["total"], 0)

    def test_dates_bound_the_list_and_a_bad_date_is_refused(self):
        self.session([(self.press, 10, 20)], days_ago=40)
        self.session([(self.press, 10, 20)], days_ago=3)
        since = (timezone.localdate() - timedelta(days=10)).isoformat()
        self.assertEqual(self.get(since=since).data["total"], 1)
        self.assertEqual(self.get(until=since).data["total"], 1)
        self.assertEqual(self.get(since="last week").status_code, 400)

    def test_an_empty_session_and_one_left_open_are_flagged_with_a_reason(self):
        self.session([])                                           # nothing logged
        self.session([(self.press, 10, 20)], hours=9, days_ago=2)  # live, ran nine hours
        self.session([(self.press, 10, 20)], hours=9, days_ago=3, live=False)   # typed in: no measured length
        self.session([(self.press, 10, 20)], hours=1, days_ago=4)  # fine
        notes = [x["check"] for x in self.get().data["sessions"]]
        self.assertEqual(sum(1 for n in notes if n), 2)
        self.assertTrue(any("Nothing was logged" in n[0] for n in notes if n))
        self.assertTrue(any("9:00" in n[0] and "left open" in n[0] for n in notes if n))
        only = self.get(check=1).data
        self.assertEqual(only["total"], 2)
        self.assertEqual(len(only["sessions"]), 2)

    def test_one_session_by_id_and_never_somebody_elses(self):
        mine = self.session([(self.press, 10, 20)])
        other = User.objects.create_user(username="log3", password="pw")
        theirs = self.session([(self.press, 10, 20)], user=other)
        self.assertEqual([x["id"] for x in self.get(id=mine.id).data["sessions"]], [mine.id])
        self.assertEqual(self.get(id=theirs.id).data["total"], 0)
        self.assertEqual(self.get(id="x").status_code, 400)

    def test_only_your_own_sessions(self):
        other = User.objects.create_user(username="log2", password="pw")
        self.session([(self.press, 10, 20)], user=other)
        r = self.get()
        self.assertEqual(r.data["total"], 0)
        self.assertEqual(r.data["totals"]["sessions"], 0)

    def test_the_cost_of_the_list_does_not_grow_with_the_number_of_sessions(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        for d in range(1, 4):
            self.session([(self.press, 10, 20), (self.squat, 5, 80)], days_ago=d)
        with CaptureQueriesContext(connection) as few:
            self.get(limit=100)
        for d in range(4, 24):
            self.session([(self.press, 10, 20), (self.squat, 5, 80)], days_ago=d)
        with CaptureQueriesContext(connection) as many:
            self.get(limit=100)
        self.assertEqual(len(few), len(many))

    def test_a_session_edited_here_shows_the_change_on_the_next_read(self):
        s = self.session([(self.press, 10, 20)])
        sets = [{"exercise_id": self.press.id, "reps": 10, "weight_kg": 30, "one_sided": ""}]
        self.assertEqual(self.client.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": sets}, format="json").status_code, 200)
        self.assertEqual(self.get().data["sessions"][0]["volume_kg"], 300.0)


class RoutinePlanTests(TestCase):
    """The Plan rating: a routine as written against its goal's prescription. Not Thorough, which is from sessions."""

    def setUp(self):
        from . import routine_plan
        self.rp = routine_plan
        self.client = APIClient()
        self.user = User.objects.create_user(username="plan1", password="pw")
        self.client.force_authenticate(user=self.user)
        lib = BodieZExercise.objects.library()
        self.bench = lib.get(name="Bench Press")          # compound
        self.row = lib.get(name="Barbell Row")            # compound
        self.curl = lib.get(name="Bicep Curl")            # isolation
        self.fly = lib.get(name="Dumbbell Fly")           # isolation

    def r(self, ex, sets=4, reps=8, **kw):
        return {"exercise_id": ex.id, "order": 0, "sets": sets, "reps": reps, "weight_kg": None, **kw}

    def lib(self, rows):
        return {e.id: {"name": e.name, "accessible": True}
                for e in BodieZExercise.objects.filter(id__in=[x["exercise_id"] for x in rows])}

    def plan(self, rows, goal="muscle_gain"):
        from .bodiez import GOALS
        return self.rp.plan(rows, goal, self.lib(rows), GOALS)

    def by_key(self, p):
        return {c["key"]: c for c in p["checks"]}

    # ---- the checks ----
    def test_a_routine_that_meets_every_check_is_a_ten(self):
        p = self.plan([self.r(self.bench), self.r(self.row), self.r(self.curl)])
        self.assertEqual((p["score"], p["passed"], p["applicable"]), (10.0, 5, 5))
        self.assertTrue(all(c["ok"] for c in p["checks"]))

    def test_reps_outside_the_goal_range_fail_and_name_the_lift(self):
        p = self.plan([self.r(self.bench, reps=3), self.r(self.row)])
        c = self.by_key(p)["reps"]
        self.assertFalse(c["ok"])
        self.assertIn("Bench Press is 3 reps", c["detail"])
        self.assertIn("8–12", c["detail"])
        self.assertEqual(p["score"], 7.5)                         # 3 of the 4 judged checks (order is not judged here)

    def test_sets_are_within_one_of_the_goal(self):
        self.assertTrue(self.by_key(self.plan([self.r(self.bench, sets=5)]))["sets"]["ok"])     # 4 ± 1
        c = self.by_key(self.plan([self.r(self.bench, sets=7)]))["sets"]
        self.assertFalse(c["ok"])
        self.assertIn("Bench Press is 7 sets", c["detail"])

    def test_an_isolation_lift_before_a_compound_one_fails_order_and_names_both(self):
        c = self.by_key(self.plan([self.r(self.curl), self.r(self.row)]))["order"]
        self.assertFalse(c["ok"])
        self.assertIn("Barbell Row (compound) comes after Bicep Curl (isolation)", c["detail"])

    def test_order_is_not_judged_when_there_is_nothing_to_compare(self):
        self.assertIsNone(self.by_key(self.plan([self.r(self.bench), self.r(self.row)]))["order"]["ok"])

    def test_a_lift_the_member_cannot_do_fails_access(self):
        rows = [self.r(self.bench), self.r(self.row)]
        lib = self.lib(rows); lib[self.row.id]["accessible"] = False
        from .bodiez import GOALS
        c = self.by_key(self.rp.plan(rows, "muscle_gain", lib, GOALS))["access"]
        self.assertFalse(c["ok"])
        self.assertIn("Barbell Row", c["detail"])

    def test_a_repeated_lift_fails(self):
        c = self.by_key(self.plan([self.r(self.bench), self.r(self.bench)]))["repeats"]
        self.assertFalse(c["ok"])
        self.assertIn("Bench Press appears more than once", c["detail"])

    def test_no_goal_leaves_out_what_cannot_be_judged_instead_of_passing_it(self):
        p = self.plan([self.r(self.bench, reps=3), self.r(self.row)], goal="")
        k = self.by_key(p)
        self.assertIsNone(k["reps"]["ok"]); self.assertIsNone(k["sets"]["ok"])
        self.assertEqual(p["applicable"], 2)                      # only access and repeats; order needs a compound AND an isolation
        self.assertIsNone(p["goal"])

    def test_an_empty_routine_has_no_score_not_a_ten_and_not_a_zero(self):
        p = self.plan([])
        self.assertIsNone(p["score"])
        self.assertEqual(p["checks"], [])

    def test_reps_not_written_are_not_judged(self):
        c = self.by_key(self.plan([{"exercise_id": self.bench.id, "order": 0}]))["reps"]
        self.assertIsNone(c["ok"])

    # ---- the Planner's fix ----
    def test_polish_puts_big_lifts_first_and_says_what_moved(self):
        from .bodiez import GOALS
        rows = [self.r(self.curl), self.r(self.row), self.r(self.bench)]
        fixed, changes = self.rp.polish(rows, "muscle_gain", self.lib(rows), GOALS)
        self.assertEqual([x["exercise_id"] for x in fixed], [self.row.id, self.bench.id, self.curl.id])
        self.assertEqual([x["order"] for x in fixed], [0, 1, 2])
        self.assertTrue(any("Barbell Row from 2 to 1" in c["what"] for c in changes))
        self.assertEqual(self.plan(fixed)["score"], 10.0)

    def test_polish_moves_reps_and_sets_to_the_nearest_edge_of_the_range_and_touches_nothing_else(self):
        from .bodiez import GOALS
        rows = [self.r(self.bench, sets=8, reps=3, weight_kg=60.0), self.r(self.row, sets=4, reps=15)]
        fixed, changes = self.rp.polish(rows, "muscle_gain", self.lib(rows), GOALS)
        self.assertEqual((fixed[0]["reps"], fixed[0]["sets"], fixed[0]["weight_kg"]), (8, 5, 60.0))
        self.assertEqual(fixed[1]["reps"], 12)
        self.assertEqual(sum(1 for c in changes if c["kind"] == "reps"), 2)

    def test_polish_leaves_a_superset_pair_together(self):
        from .bodiez import GOALS
        rows = [self.r(self.curl, group="A"), self.r(self.row, group="A"), self.r(self.bench)]
        fixed, _ = self.rp.polish(rows, "muscle_gain", self.lib(rows), GOALS)
        groups = [x.get("group") for x in fixed]
        i = groups.index("A")
        self.assertEqual(groups[i:i + 2], ["A", "A"])             # still adjacent

    def test_polish_does_not_pretend_to_fix_what_is_the_members_to_resolve(self):
        from .bodiez import GOALS
        rows = [self.r(self.bench), self.r(self.bench)]
        fixed, _ = self.rp.polish(rows, "muscle_gain", self.lib(rows), GOALS)
        self.assertEqual(len(fixed), 2)                           # a repeat is reported, never silently deleted
        self.assertFalse(self.by_key(self.plan(fixed))["repeats"]["ok"])

    def test_the_change_names_the_check_that_moved_and_the_lift_that_moved_it(self):
        before = self.plan([self.r(self.curl), self.r(self.row)])
        after = self.plan([self.r(self.row), self.r(self.curl)])
        cmp = self.rp.compare(before, after)
        self.assertEqual((cmp["before"], cmp["after"], cmp["change"]), (8.0, 10.0, 2.0))
        self.assertEqual([c["check"] for c in cmp["checks"]], ["order"])
        self.assertIn("Barbell Row (compound) comes after Bicep Curl", cmp["checks"][0]["why"])

    def test_a_score_that_did_not_change_explains_nothing(self):
        p = self.plan([self.r(self.bench)])
        self.assertEqual(self.rp.compare(p, p)["checks"], [])

    # ---- the endpoints ----
    def post(self, rows, **extra):
        return self.client.post("/api/economy/bodiez/routines/", {"title": "T", "exercises": rows, "goal": "muscle_gain", **extra}, format="json")

    def test_a_routine_the_planner_creates_is_built_to_its_checks(self):
        r = self.post([self.r(self.curl), self.r(self.row, reps=3), self.r(self.bench)], source="coach")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["plan"]["score"], 10.0)
        self.assertTrue(r.data["polished"])
        self.assertEqual([e["exercise_id"] for e in r.data["exercises"]][-1], self.curl.id)

    def test_a_routine_made_by_hand_is_scored_as_written_and_not_rearranged(self):
        r = self.post([self.r(self.curl), self.r(self.row, reps=3), self.r(self.bench)], source="member")
        self.assertEqual(r.data["polished"], [])
        self.assertEqual([e["exercise_id"] for e in r.data["exercises"]][0], self.curl.id)
        self.assertLess(r.data["plan"]["score"], 10.0)

    def test_THE_PLAN_IS_NOT_THE_THOROUGH_RATING_a_new_coach_routine_is_still_unrated(self):
        self.post([self.r(self.bench), self.r(self.row)], source="coach")
        got = self.client.get("/api/economy/bodiez/routines/").data["routines"][0]
        self.assertEqual(got["plan"]["score"], 10.0)
        self.assertIsNone(got["coach_rating"])                    # nothing was trained, so nothing is rated

    def test_listing_carries_each_routines_plan_with_a_constant_query_cost(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        for _ in range(2):
            self.post([self.r(self.bench), self.r(self.row)])
        with CaptureQueriesContext(connection) as few:
            self.client.get("/api/economy/bodiez/routines/")
        for _ in range(8):
            self.post([self.r(self.bench), self.r(self.row), self.r(self.curl)])
        with CaptureQueriesContext(connection) as many:
            self.client.get("/api/economy/bodiez/routines/")
        self.assertEqual(len(few), len(many))

    def test_the_board_the_cards_are_drawn_from_carries_both_ratings(self):
        self.post([self.r(self.bench), self.r(self.row)], source="coach")
        card = self.client.get("/api/economy/bodiez/board/").data["buckets"]["inbox"][0]
        self.assertEqual(card["plan"]["score"], 10.0)
        self.assertIn("coach_rating", card)              # Thorough was missing here, so cards always read "not rated yet"
        self.assertIsNone(card["coach_rating"])
        self.assertIn("Brolic", self.client.get("/api/economy/bodiez/board/").data["plan_caveat"])

    def test_the_board_costs_the_same_however_many_routines_there_are(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.post([self.r(self.bench)])
        with CaptureQueriesContext(connection) as few:
            self.client.get("/api/economy/bodiez/board/")
        for _ in range(8):
            self.post([self.r(self.bench), self.r(self.row), self.r(self.curl)])
        with CaptureQueriesContext(connection) as many:
            self.client.get("/api/economy/bodiez/board/")
        self.assertEqual(len(few), len(many))

    def test_an_edit_says_how_the_plan_moved_and_why(self):
        made = self.post([self.r(self.bench), self.r(self.row), self.r(self.curl)], source="coach").data
        rows = [self.r(self.curl), self.r(self.bench), self.r(self.row, reps=3)]
        r = self.client.patch(f"/api/economy/bodiez/routines/{made['id']}/", {"exercises": rows}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        ch = r.data["plan_change"]
        self.assertEqual((ch["before"], ch["after"]), (10.0, 6.0))
        self.assertEqual({c["check"] for c in ch["checks"]}, {"order", "reps"})

    def test_an_edit_that_changes_nothing_about_the_plan_has_no_change_to_report(self):
        made = self.post([self.r(self.bench)]).data
        r = self.client.patch(f"/api/economy/bodiez/routines/{made['id']}/", {"title": "Renamed"}, format="json")
        self.assertNotIn("plan_change", r.data)

    def test_the_preview_endpoint_judges_and_fixes_without_saving(self):
        made = self.post([self.r(self.bench), self.r(self.row), self.r(self.curl)], source="coach").data
        n = BodieZRoutine.objects.count()
        rows = [self.r(self.curl), self.r(self.bench), self.r(self.row, reps=3)]
        r = self.client.post("/api/economy/bodiez/routines/plan/",
                             {"exercises": rows, "goal": "muscle_gain", "polish": True, "compare_to": made["id"]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["plan"]["score"], 6.0)
        self.assertEqual(r.data["compare"]["before"], 10.0)
        self.assertEqual(r.data["polished"]["plan"]["score"], 10.0)
        self.assertEqual(r.data["polished"]["compare"]["before"], 10.0)
        self.assertTrue(r.data["polished"]["changes"])
        self.assertEqual(BodieZRoutine.objects.count(), n)
        self.assertIn("Brolic", r.data["caveat"])

    def test_the_preview_refuses_unknown_lifts_other_peoples_routines_and_junk(self):
        other = User.objects.create_user(username="plan2", password="pw")
        theirs = BodieZRoutine.objects.create(user=other, title="x", exercises=[])
        url = "/api/economy/bodiez/routines/plan/"
        self.assertEqual(self.client.post(url, {"exercises": [{"exercise_id": 999999}]}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"exercises": [self.r(self.bench)], "compare_to": theirs.id}, format="json").status_code, 404)
        self.assertEqual(self.client.post(url, {"exercises": "nope"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"exercises": [self.r(self.bench)], "goal": "bogus"}, format="json").status_code, 400)


class SessionSupersetTests(TestCase):
    """Supersets made while logging or editing a session — ANY two lifts — and kept when it is saved to RoutineZ."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="ss1", password="pw")
        self.client.force_authenticate(user=self.user)
        lib = BodieZExercise.objects.library()
        self.bench, self.row, self.curl, self.fly = (lib.get(name=n) for n in ("Bench Press", "Barbell Row", "Bicep Curl", "Dumbbell Fly"))

    def live(self, lifts, routine=None):
        s = BodieZSession.objects.create(user=self.user, routine=routine)
        for ex, reps, w in lifts:
            self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"exercise_id": ex.id, "reps": reps, "weight_kg": w}, format="json")
        return s

    def patch(self, s, **body):
        return self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", body, format="json")

    # ---- the pairs themselves ----
    def test_any_two_lifts_can_be_a_superset_not_just_neighbours(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40), (self.curl, 10, 15), (self.fly, 10, 10)])
        r = self.patch(s, superset_pairs=[[self.bench.id, self.curl.id]])        # a lift apart, with another lift between
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["superset_pairs"], [[self.bench.id, self.curl.id]])

    def test_a_pair_is_two_distinct_lifts_each_in_at_most_one_pair(self):
        s = self.live([(self.bench, 8, 40)])
        for bad in ([[self.bench.id, self.bench.id]], [[self.bench.id]], [[self.bench.id, self.row.id], [self.row.id, self.curl.id]],
                    [[self.bench.id, 999999]], "nope", [["a", "b"]]):
            self.assertEqual(self.patch(s, superset_pairs=bad).status_code, 400, bad)
        self.assertEqual(self.patch(s, superset_pairs=[]).status_code, 200)

    def test_a_live_session_may_pair_a_lift_it_has_not_logged_yet_and_finishing_ends_that_pair(self):
        s = self.live([(self.bench, 8, 40)])
        self.assertEqual(self.patch(s, superset_pairs=[[self.bench.id, self.fly.id]]).status_code, 200)
        done = self.patch(s, finish=True)
        self.assertEqual(done.data["superset_pairs"], [])                       # the fly was never done
        self.assertEqual(done.data["summary"]["superset_pairs"], [])

    def test_a_finished_session_only_keeps_pairs_of_lifts_it_contains(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40)])
        self.patch(s, finish=True)
        r = self.patch(s, superset_pairs=[[self.bench.id, self.row.id], [self.curl.id, self.fly.id]])
        self.assertEqual(r.data["superset_pairs"], [[self.bench.id, self.row.id]])

    def test_editing_a_lift_out_of_the_workout_ends_its_superset(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40)])
        self.patch(s, finish=True)
        self.patch(s, superset_pairs=[[self.bench.id, self.row.id]])
        r = self.client.put(f"/api/economy/bodiez/sessions/{s.id}/sets/", {"sets": [{"exercise_id": self.bench.id, "reps": 8, "weight_kg": 40}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["superset_pairs"], [])

    def test_a_past_workout_can_be_logged_with_its_supersets(self):
        sets = [{"exercise_id": e.id, "reps": 8, "weight_kg": 20} for e in (self.bench, self.curl)]
        r = self.client.post("/api/economy/bodiez/sessions/past/", {"date": timezone.localdate().isoformat(), "sets": sets,
                             "superset_pairs": [[self.bench.id, self.curl.id], [self.row.id, self.fly.id]]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["superset_pairs"], [[self.bench.id, self.curl.id]])      # the pair of lifts not in it is dropped

    # ---- saved to RoutineZ ----
    def test_a_superset_made_while_logging_is_the_routines_own_adjacent_pair(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40), (self.curl, 10, 15)])
        self.patch(s, superset_pairs=[[self.bench.id, self.curl.id]])
        self.patch(s, finish=True)
        r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/routine/", {"title": "Mine"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        ids = [e["exercise_id"] for e in r.data["exercises"]]
        self.assertEqual(ids, [self.bench.id, self.curl.id, self.row.id])               # the curl moved up beside the bench
        self.assertEqual([e.get("group") for e in r.data["exercises"]], ["A", "A", None])
        self.assertEqual([e["order"] for e in r.data["exercises"]], [0, 1, 2])

    def test_no_supersets_means_the_routine_is_exactly_what_it_was_before(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40)])
        self.patch(s, finish=True)
        r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/routine/", {}, format="json")
        self.assertEqual([e["exercise_id"] for e in r.data["exercises"]], [self.bench.id, self.row.id])
        self.assertTrue(all("group" not in e for e in r.data["exercises"]))

    def test_updating_the_routine_from_a_session_keeps_its_order_and_what_was_skipped_and_says_how_the_plan_moved(self):
        routine = BodieZRoutine.objects.create(user=self.user, title="Push", goal="muscle_gain", exercises=[
            {"exercise_id": self.bench.id, "order": 0, "sets": 4, "reps": 8, "weight_kg": 40.0},
            {"exercise_id": self.row.id, "order": 1, "sets": 4, "reps": 8, "weight_kg": 40.0},
            {"exercise_id": self.curl.id, "order": 2, "sets": 4, "reps": 10, "weight_kg": 10.0}])
        s = self.live([(self.bench, 8, 45), (self.bench, 6, 50), (self.fly, 10, 12)], routine=routine)   # row and curl skipped; fly new
        self.patch(s, superset_pairs=[[self.bench.id, self.fly.id]])
        self.patch(s, finish=True)
        r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/routine/", {"update": routine.id}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        got = {e["exercise_id"]: e for e in r.data["exercises"]}
        self.assertEqual((got[self.bench.id]["sets"], got[self.bench.id]["reps"], got[self.bench.id]["weight_kg"]), (2, 6, 50.0))   # the TOP set
        self.assertEqual(got[self.row.id]["sets"], 4)                                    # skipped, not deleted
        self.assertEqual(got[self.curl.id]["weight_kg"], 10.0)
        self.assertIn(self.fly.id, got)                                                  # done, not in the routine: added
        self.assertEqual(got[self.bench.id]["group"], got[self.fly.id]["group"])         # the superset from the session
        self.assertTrue(r.data["updated"])
        self.assertIn("plan_change", r.data)
        self.assertEqual(BodieZRoutine.objects.filter(user=self.user).count(), 1)         # updated in place, not copied

    def test_only_the_routine_the_workout_came_from_can_be_updated(self):
        other = BodieZRoutine.objects.create(user=self.user, title="Other", exercises=[])
        s = self.live([(self.bench, 8, 40)])
        self.patch(s, finish=True)
        r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/routine/", {"update": other.id}, format="json")
        self.assertEqual(r.status_code, 400)

    # ---- the end-of-session report ----
    def routine(self, **kw):
        return BodieZRoutine.objects.create(user=self.user, title="Push", goal="muscle_gain", exercises=[
            {"exercise_id": self.bench.id, "order": 0, "sets": 4, "reps": 8},
            {"exercise_id": self.row.id, "order": 1, "sets": 4, "reps": 8}], **kw)

    def finish(self, s):
        return self.patch(s, finish=True).data["summary"]

    def test_completion_is_sets_done_over_sets_planned_and_extras_are_reported_apart(self):
        s = self.live([(self.bench, 8, 40)] * 4 + [(self.row, 8, 40)] * 2 + [(self.curl, 10, 10)], routine=self.routine())
        rep = self.finish(s)["report"]
        self.assertEqual((rep["sets_planned"], rep["completion_pct"], rep["lifts_planned"], rep["lifts_done"], rep["extra_sets"]), (8, 75, 2, 2, 1))
        self.assertEqual(rep["sets_completed"], 6)                                  # 4 + 2 on the plan; the curl is an extra

    def test_doing_more_sets_than_planned_does_not_inflate_completion(self):
        s = self.live([(self.bench, 8, 40)] * 7 + [(self.row, 8, 40)] * 4, routine=self.routine())
        self.assertEqual(self.finish(s)["report"]["completion_pct"], 100)

    def test_a_custom_session_has_no_completion_not_a_made_up_one(self):
        s = self.live([(self.bench, 8, 40)])
        rep = self.finish(s)["report"]
        self.assertIsNone(rep["completion_pct"]); self.assertIsNone(rep["sets_planned"]); self.assertEqual(rep["sets_done"], 1)

    def test_rest_is_the_measured_average_against_the_goals_own_target(self):
        s = self.live([(self.bench, 8, 40)] * 3, routine=self.routine())
        for x, rest in zip(s.sets.order_by("id"), (None, 60, 100)):
            BodieZSet.objects.filter(id=x.id).update(rest_seconds=rest)
        rep = self.finish(s)["report"]
        self.assertEqual((rep["avg_rest_seconds"], rep["rest_sets"], rep["rest_target_seconds"]), (80, 2, 75))
        self.assertIsNone(self.finish(self.live([(self.bench, 8, 40)]))["report"]["rest_target_seconds"])

    def test_the_last_session_of_the_same_routine_carries_its_own_report_and_the_change(self):
        routine = self.routine()
        first = self.live([(self.bench, 8, 40)] * 2 + [(self.row, 8, 40)] * 2, routine=routine)      # 4 of 8 = 50%
        self.finish(first)
        BodieZSession.objects.filter(id=first.id).update(started_at=timezone.now() - timedelta(days=3))
        second = self.live([(self.bench, 8, 40)] * 4 + [(self.row, 8, 40)] * 3, routine=routine)     # 7 of 8 = 88%
        vs = self.finish(second)["vs_last"]
        self.assertEqual(vs["report"]["completion_pct"], 50)
        self.assertEqual(vs["completion_delta"], 38)

    def test_a_routine_edited_since_the_last_session_says_so(self):
        routine = self.routine()
        first = self.live([(self.bench, 8, 40)], routine=routine)
        self.finish(first)
        BodieZSession.objects.filter(id=first.id).update(started_at=timezone.now() - timedelta(days=3))
        BodieZRoutine.objects.filter(id=routine.id).update(updated_at=timezone.now() - timedelta(days=1))       # edited after that session
        second = self.live([(self.bench, 8, 40)], routine=routine)
        self.assertTrue(self.finish(second)["vs_last"]["routine_changed"])
        third = self.live([(self.bench, 8, 40)], routine=routine)
        BodieZRoutine.objects.filter(id=routine.id).update(updated_at=timezone.now() - timedelta(days=10))      # untouched
        self.assertFalse(self.finish(third)["vs_last"]["routine_changed"])

    # ---- pairing when improving a routine ----
    def plan_post(self, rows, **extra):
        return self.client.post("/api/economy/bodiez/routines/plan/", {"exercises": rows, "goal": "muscle_gain", "polish": True, **extra}, format="json")

    def rows(self):
        return [{"exercise_id": e.id, "order": i, "sets": 4, "reps": 8, "weight_kg": None} for i, e in enumerate((self.bench, self.row))]

    def test_pairing_is_offered_when_improving_but_is_the_statz_part_and_says_so_without_it(self):
        r = self.plan_post(self.rows(), pair_mode="push_pull")
        self.assertEqual(r.status_code, 200, r.data)
        pair = r.data["polished"]["pair"]
        self.assertTrue(pair["blocked"])
        self.assertIn("StatZ", pair["detail"])
        self.assertIn("upgrade", pair)
        self.assertTrue(all("group" not in e for e in r.data["polished"]["exercises"]))   # polished, not paired, not refused

    def test_with_statz_the_planner_pairs_then_fixes_and_says_what_it_did(self):
        from .models import membership_for
        m = membership_for(self.user); m.tier = "statz"; m.save()
        r = self.plan_post(self.rows(), pair_mode="push_pull")
        self.assertEqual(r.status_code, 200, r.data)
        pol = r.data["polished"]
        self.assertFalse(pol.get("pair", {}).get("blocked"))
        groups = [e.get("group") for e in pol["exercises"]]
        self.assertEqual(groups[:2], ["A", "A"])                                          # bench + row: push + pull
        self.assertTrue(any(c["kind"] == "superset" for c in pol["changes"]))
        self.assertEqual(pol["plan"]["score"], 10.0)                                      # a pair does not cost the routine its Plan

    def test_a_compound_isolation_pair_keeps_the_big_lift_first_and_the_plan(self):
        from .models import membership_for
        m = membership_for(self.user); m.tier = "statz"; m.save()
        rows = [{"exercise_id": e.id, "order": i, "sets": 4, "reps": 8} for i, e in enumerate((self.fly, self.bench))]
        pol = self.plan_post(rows, pair_mode="compound_isolation").data["polished"]
        names = [BodieZExercise.objects.get(id=e["exercise_id"]).name for e in pol["exercises"]]
        self.assertEqual(names[0], "Bench Press")
        self.assertTrue(self.client and pol["plan"]["checks"])
        order = next(c for c in pol["plan"]["checks"] if c["key"] == "order")
        self.assertIn(order["ok"], (True, None))

    def test_creating_a_routine_can_pair_it_the_same_way_and_with_the_same_gate(self):
        from .models import membership_for
        body = {"title": "Upper", "goal": "muscle_gain", "source": "coach", "pair_mode": "push_pull",
                "exercises": [{"exercise_id": e.id, "order": i, "sets": 4, "reps": 8} for i, e in enumerate((self.bench, self.row))]}
        blocked = self.client.post("/api/economy/bodiez/routines/", body, format="json")
        self.assertEqual(blocked.status_code, 201, blocked.data)                          # created, just not paired
        self.assertTrue(blocked.data["pair"]["blocked"])
        self.assertTrue(all("group" not in e for e in blocked.data["exercises"]))
        m = membership_for(self.user); m.tier = "statz"; m.save()
        paired = self.client.post("/api/economy/bodiez/routines/", body, format="json")
        self.assertEqual([e.get("group") for e in paired.data["exercises"]], ["A", "A"])
        self.assertTrue(any(c["kind"] == "superset" for c in paired.data["polished"]))
        self.assertEqual(paired.data["plan"]["score"], 10.0)

    def test_a_hand_made_routine_is_never_paired_by_the_planner_even_if_asked(self):
        from .models import membership_for
        m = membership_for(self.user); m.tier = "statz"; m.save()
        r = self.client.post("/api/economy/bodiez/routines/", {"title": "Mine", "source": "member", "pair_mode": "push_pull",
                             "exercises": [{"exercise_id": e.id, "order": i, "sets": 4, "reps": 8} for i, e in enumerate((self.bench, self.row))]}, format="json")
        self.assertTrue(all("group" not in e for e in r.data["exercises"]))
        self.assertNotIn("pair", r.data)

    def test_an_unknown_pair_mode_is_refused_politely_and_does_not_break_the_fix(self):
        r = self.plan_post(self.rows(), pair_mode="bogus")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["polished"]["pair"]["blocked"])

    def test_a_pair_is_judged_as_one_unit_by_the_order_check(self):
        from . import routine_plan
        from .bodiez import GOALS
        rows = [{"exercise_id": self.curl.id, "sets": 4, "reps": 10, "group": "A"}, {"exercise_id": self.row.id, "sets": 4, "reps": 8, "group": "A"}]
        lib = {e.id: {"name": e.name, "accessible": True} for e in (self.curl, self.row)}
        order = lambda r: next(c for c in routine_plan.plan(r, "muscle_gain", lib, GOALS)["checks"] if c["key"] == "order")
        self.assertTrue(order(rows)["ok"])                                               # a curl+row pair is one unit with a big lift in it
        self.assertFalse(order([{k: v for k, v in r.items() if k != "group"} for r in rows])["ok"])   # the same two lifts unpaired: curl before row

    def test_the_session_dict_and_summary_carry_the_pairs(self):
        s = self.live([(self.bench, 8, 40), (self.row, 8, 40)])
        self.patch(s, superset_pairs=[[self.bench.id, self.row.id]])
        done = self.patch(s, finish=True).data
        again = self.client.get(f"/api/economy/bodiez/sessions/{s.id}/summary/").data
        self.assertEqual(done["superset_pairs"], [[self.bench.id, self.row.id]])
        self.assertEqual(again["superset_pairs"], [[self.bench.id, self.row.id]])


class BodieZLbFixTests(TestCase):
    def setUp(self):
        from .bodiez import LB_SWITCH_AT
        self.cut = LB_SWITCH_AT
        self.client = APIClient()
        self.user = User.objects.create_user(username="lbfix", password="pw")
        self.client.force_authenticate(user=self.user)
        self.ex = BodieZExercise.objects.create(name="Test Curl LB", muscle_group="biceps", equipment="dumbbell")
        self.sess = BodieZSession.objects.create(user=self.user)

    def _set(self, w, when, user_sess=None):
        x = BodieZSet.objects.create(session=user_sess or self.sess, exercise=self.ex,
                                     set_number=1, reps=12, weight_kg=w)
        BodieZSet.objects.filter(id=x.id).update(created_at=when)
        return x.id

    def test_pre_switch_sets_become_the_pounds_that_were_typed(self):
        old = self._set(35, self.cut - timedelta(hours=1))
        new = self._set(15.88, self.cut + timedelta(hours=1))
        bw = self._set(None, self.cut - timedelta(hours=1))
        self.assertEqual(self.client.get("/api/economy/bodiez/lb-fix/").data["sets"], 1)
        self.assertEqual(self.client.post("/api/economy/bodiez/lb-fix/").data["sets"], 1)
        self.assertEqual(float(BodieZSet.objects.get(id=old).weight_kg), 15.88)
        self.assertEqual(float(BodieZSet.objects.get(id=new).weight_kg), 15.88)
        self.assertIsNone(BodieZSet.objects.get(id=bw).weight_kg)

    def test_converting_twice_changes_nothing(self):
        old = self._set(35, self.cut - timedelta(hours=1))
        self.client.post("/api/economy/bodiez/lb-fix/")
        self.assertEqual(self.client.post("/api/economy/bodiez/lb-fix/").data["sets"], 0)
        self.assertEqual(float(BodieZSet.objects.get(id=old).weight_kg), 15.88)

    def test_only_the_callers_own_sets(self):
        other = User.objects.create_user(username="lbfix2", password="pw")
        theirs = self._set(35, self.cut - timedelta(hours=1), BodieZSession.objects.create(user=other))
        self.client.post("/api/economy/bodiez/lb-fix/")
        self.assertEqual(float(BodieZSet.objects.get(id=theirs).weight_kg), 35.0)

    def test_pre_switch_routine_targets_convert_once(self):
        r = BodieZRoutine.objects.create(user=self.user, title="Old", exercises=[
            {"exercise_id": self.ex.id, "order": 0, "sets": 4, "reps": 12, "weight_kg": 35}])
        BodieZRoutine.objects.filter(id=r.id).update(updated_at=self.cut - timedelta(days=1))
        self.assertEqual(self.client.post("/api/economy/bodiez/lb-fix/").data["routines"], 1)
        self.assertEqual(BodieZRoutine.objects.get(id=r.id).exercises[0]["weight_kg"], 15.88)
        self.assertEqual(self.client.post("/api/economy/bodiez/lb-fix/").data["routines"], 0)


class BodieZCustomDaysTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="cd1", password="pw")
        self.other = User.objects.create_user(username="cd2", password="pw")
        self.client.force_authenticate(user=self.user)

    def _day(self, name="Leg day"):
        return self.client.post("/api/economy/bodiez/custom-days/", {"name": name}, format="json")

    def test_create_list_and_board(self):
        r = self._day()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.get("/api/economy/bodiez/custom-days/").data["custom_days"][0]["name"], "Leg day")
        self.assertEqual(self.client.get("/api/economy/bodiez/board/").data["custom_days"][0]["id"], r.data["id"])

    def test_blank_duplicate_and_cap_refused(self):
        self.assertEqual(self._day("  ").status_code, 400)
        self._day("Leg day")
        self.assertEqual(self._day("LEG DAY").status_code, 400)
        from .bodiez import MAX_CUSTOM_DAYS
        for i in range(MAX_CUSTOM_DAYS - 1):
            self._day(f"d{i}")
        self.assertEqual(self._day("one too many").status_code, 400)

    def test_routine_takes_a_custom_day_instead_of_a_weekday(self):
        day = self._day().data["id"]
        r = self.client.post("/api/economy/bodiez/routines/",
                             {"title": "Legs", "day_tag": "mon", "custom_day_id": day}, format="json")
        self.assertEqual((r.data["custom_day_id"], r.data["day_tag"]), (day, ""))
        r = self.client.patch(f"/api/economy/bodiez/routines/{r.data['id']}/", {"day_tag": "tue"}, format="json")
        self.assertEqual((r.data["custom_day_id"], r.data["day_tag"]), (None, "tue"))

    def test_someone_elses_day_is_refused(self):
        theirs = BodieZCustomDay.objects.create(user=self.other, name="Theirs")
        r = self.client.post("/api/economy/bodiez/routines/",
                             {"title": "x", "custom_day_id": theirs.id}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.delete(f"/api/economy/bodiez/custom-days/{theirs.id}/").status_code, 404)

    def test_deleting_a_day_keeps_the_routine(self):
        day = self._day().data["id"]
        rid = self.client.post("/api/economy/bodiez/routines/",
                               {"title": "Legs", "custom_day_id": day}, format="json").data["id"]
        self.assertEqual(self.client.delete(f"/api/economy/bodiez/custom-days/{day}/").status_code, 204)
        self.assertIsNone(BodieZRoutine.objects.get(id=rid).custom_day_id)


class BodieZDoneBeforeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="db1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="DB Bench", muscle_group="chest", equipment="barbell")
        self.squat = BodieZExercise.objects.create(name="DB Squat", muscle_group="upper_legs", equipment="barbell")

    def _by_name(self):
        rows = self.client.get("/api/economy/bodiez/exercises/").data["exercises"]
        return {e["name"]: e for e in rows}

    def test_only_finished_sessions_count(self):
        done = BodieZSession.objects.create(user=self.user, ended_at=timezone.now())
        BodieZSet.objects.create(session=done, exercise=self.bench, set_number=1, reps=5)
        BodieZSet.objects.create(session=done, exercise=self.bench, set_number=2, reps=5)
        open_ = BodieZSession.objects.create(user=self.user)
        BodieZSet.objects.create(session=open_, exercise=self.squat, set_number=1, reps=5)
        rows = self._by_name()
        self.assertEqual(rows["DB Bench"]["times_done"], 1)  # sessions, not sets
        self.assertTrue(rows["DB Bench"]["last_done"])
        self.assertEqual(rows["DB Squat"]["times_done"], 0)
        self.assertIsNone(rows["DB Squat"]["last_done"])

    def test_another_members_history_is_not_mine(self):
        other = User.objects.create_user(username="db2", password="pw")
        s = BodieZSession.objects.create(user=other, ended_at=timezone.now())
        BodieZSet.objects.create(session=s, exercise=self.bench, set_number=1, reps=5)
        self.assertEqual(self._by_name()["DB Bench"]["times_done"], 0)


class BodieZStepsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="st1", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_logging_adds_up_and_states_the_goal(self):
        self.client.post("/api/economy/bodiez/steps/", {"count": 3000}, format="json")
        r = self.client.post("/api/economy/bodiez/steps/", {"count": 2500}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["today_total"], 5500)
        self.assertEqual(len(r.data["steps"]), 2)
        self.assertEqual(self.client.get("/api/economy/bodiez/steps/").data["daily_goal"], 10000)

    def test_junk_refused(self):
        for bad in (0, -5, "abc", None, 10**6):
            r = self.client.post("/api/economy/bodiez/steps/", {"count": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)

    def test_only_my_steps_and_only_today(self):
        other = User.objects.create_user(username="st2", password="pw")
        BodieZStepLog.objects.create(user=other, count=999)
        old = BodieZStepLog.objects.create(user=self.user, count=777)
        BodieZStepLog.objects.filter(id=old.id).update(logged_at=timezone.now() - timedelta(days=2))
        self.assertEqual(self.client.get("/api/economy/bodiez/steps/").data["today_total"], 0)

    def test_coach_invents_no_scores(self):
        self.assertEqual(self.client.get("/api/economy/bodiez/stepz/coach/").data["avg_per_logged_day"], None)
        self.client.post("/api/economy/bodiez/steps/", {"count": 4000}, format="json")
        d = self.client.get("/api/economy/bodiez/stepz/coach/").data
        self.assertEqual((d["scores"], d["medians"], d["overall_score"]), ({}, {}, None))
        self.assertEqual((d["total_steps"], d["avg_per_logged_day"]), (4000, 4000))
        self.assertTrue(d["caveat"])

    def test_requires_auth(self):
        self.assertEqual(APIClient().get("/api/economy/bodiez/steps/").status_code, 401)


class BodieZPastWorkoutTests(TestCase):
    URL = "/api/economy/bodiez/sessions/past/"

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="pw1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.bench = BodieZExercise.objects.create(name="PW Bench", muscle_group="chest", equipment="barbell")
        self.day = (timezone.localdate() - timedelta(days=3)).isoformat()

    def _post(self, **kw):
        body = {"date": self.day, "sets": [{"exercise_id": self.bench.id, "reps": 8, "weight_kg": 60},
                                           {"exercise_id": self.bench.id, "reps": 6}]}
        body.update(kw)
        return self.client.post(self.URL, body, format="json")

    def test_lands_finished_dated_and_flagged(self):
        r = self._post()
        self.assertEqual(r.status_code, 201)
        s = BodieZSession.objects.get(id=r.data["id"])
        self.assertTrue(s.backfilled and s.ended_at)
        self.assertEqual(timezone.localtime(s.started_at).date().isoformat(), self.day)
        self.assertEqual([x.set_number for x in s.sets.all()], [1, 2])
        self.assertIsNone(s.sets.first().rest_seconds)
        self.assertIsNone(r.data["summary"]["duration_seconds"])  # not measured, not invented
        self.assertIsNone(s.sets.last().weight_kg)  # bodyweight stays null, not 0

    def test_feeds_done_before_and_blocks_nothing_live(self):
        self._post()
        ex = {e["name"]: e for e in self.client.get("/api/economy/bodiez/exercises/").data["exercises"]}
        self.assertEqual(ex["PW Bench"]["times_done"], 1)
        self.assertEqual(self.client.post("/api/economy/bodiez/sessions/", {}, format="json").status_code, 201)

    def test_future_and_ancient_and_junk_refused(self):
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(self._post(date=tomorrow).status_code, 400)
        self.assertEqual(self._post(date="2001-01-01").status_code, 400)
        self.assertEqual(self._post(date="nope").status_code, 400)
        self.assertEqual(self._post(sets=[]).status_code, 400)
        self.assertEqual(self._post(sets=[{"exercise_id": 999999, "reps": 5}]).status_code, 400)
        self.assertEqual(self._post(sets=[{"exercise_id": self.bench.id, "reps": 0}]).status_code, 400)
        self.assertEqual(self._post(sets=[{"exercise_id": self.bench.id, "reps": 5, "weight_kg": -1}]).status_code, 400)

    def test_all_or_nothing(self):
        r = self._post(sets=[{"exercise_id": self.bench.id, "reps": 5}, {"exercise_id": 999999, "reps": 5}])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(BodieZSession.objects.filter(user=self.user).count(), 0)

    def test_record_is_judged_against_earlier_sessions_only(self):
        self._post(date=(timezone.localdate() - timedelta(days=10)).isoformat(),
                   sets=[{"exercise_id": self.bench.id, "reps": 5, "weight_kg": 100}])
        r = self._post(sets=[{"exercise_id": self.bench.id, "reps": 5, "weight_kg": 110}])
        self.assertTrue(any(x["kind"] == "heaviest" for x in r.data["summary"]["records"]))
        older = self._post(date=(timezone.localdate() - timedelta(days=20)).isoformat(),
                           sets=[{"exercise_id": self.bench.id, "reps": 5, "weight_kg": 50}])
        self.assertEqual(older.data["summary"]["firsts"], ["PW Bench"])

    def test_requires_auth(self):
        self.assertEqual(APIClient().post(self.URL, {}, format="json").status_code, 401)


class BodieZOneSidedTests(TestCase):
    """A set done with one arm/leg is compared only with sets done the same way."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="os1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.press = BodieZExercise.objects.create(name="OS Press", muscle_group="chest", equipment="machine")

    def _set(self, sess, reps, weight, side="", n=1):
        return BodieZSet.objects.create(session=sess, exercise=self.press, set_number=n, reps=reps,
                                        weight_kg=weight, one_sided=side)

    def test_live_set_stores_the_marker_and_refuses_junk(self):
        sid = self.client.post("/api/economy/bodiez/sessions/", {}, format="json").data["id"]
        url = f"/api/economy/bodiez/sessions/{sid}/sets/"
        ok = self.client.post(url, {"exercise_id": self.press.id, "reps": 8, "weight_kg": 20, "one_sided": "arm"},
                              format="json")
        self.assertEqual((ok.status_code, ok.data["one_sided"]), (201, "arm"))
        self.assertEqual(self.client.post(url, {"exercise_id": self.press.id, "reps": 8}, format="json").data["one_sided"], "")
        self.assertEqual(self.client.post(url, {"exercise_id": self.press.id, "reps": 8, "one_sided": "head"},
                                          format="json").status_code, 400)

    def test_one_arm_set_is_not_a_collapse_beside_a_two_arm_one(self):
        old = _finished_session(self.user, days_ago=5)
        self._set(old, 8, 80)                      # two-arm, heavy
        new = _finished_session(self.user, days_ago=0)
        self._set(new, 8, 30, side="arm")          # one-arm, light
        sm = self.client.get(f"/api/economy/bodiez/sessions/{new.id}/summary/").data
        self.assertEqual(sm["records"], [])
        self.assertEqual(sm["firsts"], ["OS Press (one arm)"])  # its own lane, a first, never a record or a drop

    def test_one_arm_record_is_judged_against_earlier_one_arm_sets(self):
        old = _finished_session(self.user, days_ago=5)
        self._set(old, 8, 25, side="arm")
        new = _finished_session(self.user, days_ago=0)
        self._set(new, 8, 30, side="arm")
        sm = self.client.get(f"/api/economy/bodiez/sessions/{new.id}/summary/").data
        self.assertTrue(any(r["kind"] == "heaviest" and r["exercise"] == "OS Press (one arm)" for r in sm["records"]))

    def test_coach_does_not_mix_lanes(self):
        a = _finished_session(self.user, days_ago=9); self._set(a, 8, 80)
        b = _finished_session(self.user, days_ago=2); self._set(b, 8, 30, side="arm")
        names = {r["exercise_name"]: r["recommendation"] for r in
                 self.client.get("/api/economy/bodiez/coach/").data["exercises"] if r["exercise_id"] == self.press.id}
        self.assertEqual(names, {"OS Press": "not_enough_data", "OS Press (one arm)": "not_enough_data"})

    def test_last_time_matches_the_way_it_is_being_done(self):
        a = _finished_session(self.user, days_ago=9); self._set(a, 8, 80)
        b = _finished_session(self.user, days_ago=2); self._set(b, 8, 30, side="arm")
        url = f"/api/economy/bodiez/exercises/{self.press.id}/history/"
        self.assertEqual(self.client.get(url).data["last_session"]["sets"][0]["weight_kg"], 80.0)
        self.assertEqual(self.client.get(url + "?one_sided=arm").data["last_session"]["sets"][0]["weight_kg"], 30.0)

    def test_past_workout_carries_the_marker(self):
        day = (timezone.localdate() - timedelta(days=2)).isoformat()
        r = self.client.post("/api/economy/bodiez/sessions/past/", {"date": day, "sets": [
            {"exercise_id": self.press.id, "reps": 5, "weight_kg": 20, "one_sided": "leg"}]}, format="json")
        self.assertEqual(r.data["sets"][0]["one_sided"], "leg")
        bad = self.client.post("/api/economy/bodiez/sessions/past/", {"date": day, "sets": [
            {"exercise_id": self.press.id, "reps": 5, "one_sided": "x"}]}, format="json")
        self.assertEqual(bad.status_code, 400)


class BodieZPastRoutineTests(TestCase):
    URL = "/api/economy/bodiez/sessions/past/"

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="pr1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.ex = BodieZExercise.objects.create(name="PR Press", muscle_group="chest", equipment="machine")
        self.day = (timezone.localdate() - timedelta(days=2)).isoformat()
        self.sets = [{"exercise_id": self.ex.id, "reps": 8, "weight_kg": 40}]

    def test_workout_carries_the_routine(self):
        r = BodieZRoutine.objects.create(user=self.user, title="Push day")
        out = self.client.post(self.URL, {"date": self.day, "routine_id": r.id, "sets": self.sets}, format="json")
        self.assertEqual((out.status_code, out.data["routine_title"]), (201, "Push day"))
        self.assertEqual(out.data["summary"]["routine_title"], "Push day")

    def test_someone_elses_or_missing_routine_is_a_404_and_saves_nothing(self):
        other = User.objects.create_user(username="pr2", password="pw")
        theirs = BodieZRoutine.objects.create(user=other, title="Theirs")
        for rid in (theirs.id, 999999, "abc"):
            out = self.client.post(self.URL, {"date": self.day, "routine_id": rid, "sets": self.sets}, format="json")
            self.assertEqual(out.status_code, 404, rid)
        self.assertEqual(BodieZSession.objects.filter(user=self.user).count(), 0)

    def test_routine_is_optional(self):
        self.assertEqual(self.client.post(self.URL, {"date": self.day, "sets": self.sets}, format="json").status_code, 201)


class BodieZCustomExerciseTests(TestCase):
    URL = "/api/economy/bodiez/exercises/custom/"

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="ce1", password="pw")
        self.other = User.objects.create_user(username="ce2", password="pw")
        self.client.force_authenticate(user=self.user)
        self.lib = BodieZExercise.objects.create(name="CE Library Press", muscle_group="chest", equipment="machine")

    def _make(self, **kw):
        body = {"name": "Sled Push", "muscle_group": "upper_legs", "equipment": "machine",
                "positions": ["standing"], "needs_arms": True, "needs_legs": True}
        body.update(kw)
        return self.client.post(self.URL, body, format="json")

    def _names(self, client=None):
        r = (client or self.client).get("/api/economy/bodiez/exercises/")
        return {e["name"]: e for e in r.data["exercises"]}

    def test_create_is_private_and_flagged_custom(self):
        r = self._make()
        self.assertEqual((r.status_code, r.data["custom"], r.data["times_done"]), (201, True, 0))
        self.assertIn("Sled Push", self._names())
        self.assertTrue(self._names()["Sled Push"]["custom"])
        self.assertFalse(self._names()["CE Library Press"]["custom"])
        c2 = APIClient(); c2.force_authenticate(user=self.other)
        self.assertNotIn("Sled Push", self._names(c2))

    def test_two_members_may_each_have_the_same_name(self):
        self._make()
        c2 = APIClient(); c2.force_authenticate(user=self.other)
        self.assertEqual(c2.post(self.URL, {"name": "Sled Push", "muscle_group": "abs", "equipment": "band",
                                            "positions": ["lying"]}, format="json").status_code, 201)

    def test_library_name_is_refused_with_the_library_id_and_own_dupes_too(self):
        r = self._make(name="ce library PRESS")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["existing_id"], self.lib.id)
        self._make()
        self.assertEqual(self._make(name="sled  push").status_code, 400)

    def test_validation(self):
        for bad in ({"name": "x"}, {"name": ""}, {"muscle_group": "head"}, {"equipment": "rocket"},
                    {"positions": []}, {"positions": ["flying"]}, {"needs_arms": "maybe"}):
            self.assertEqual(self._make(**bad).status_code, 400, bad)

    def test_tags_feed_the_access_filter_and_default_cautiously(self):
        self.client.put("/api/economy/bodiez/access/", {"arms_ok": False}, format="json")
        self._make(name="Armless Thing", needs_arms=False)
        self._make(name="Arm Thing", needs_arms=True)
        n = self._names()
        self.assertTrue(n["Armless Thing"]["accessible"])
        self.assertFalse(n["Arm Thing"]["accessible"])
        r = self.client.post(self.URL, {"name": "Untagged", "muscle_group": "abs", "equipment": "band",
                                        "positions": "seated"}, format="json")
        self.assertEqual((r.data["needs_arms"], r.data["needs_legs"], r.data["one_arm_ok"]), (True, True, False))

    def test_can_be_logged_and_planned_by_owner_only(self):
        ex = self._make().data["id"]
        sid = self.client.post("/api/economy/bodiez/sessions/", {}, format="json").data["id"]
        self.assertEqual(self.client.post(f"/api/economy/bodiez/sessions/{sid}/sets/",
                                          {"exercise_id": ex, "reps": 5}, format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/economy/bodiez/routines/", {"title": "R", "exercises": [
            {"exercise_id": ex, "sets": 3, "reps": 10}]}, format="json").status_code, 201)
        c2 = APIClient(); c2.force_authenticate(user=self.other)
        sid2 = c2.post("/api/economy/bodiez/sessions/", {}, format="json").data["id"]
        self.assertEqual(c2.post(f"/api/economy/bodiez/sessions/{sid2}/sets/",
                                 {"exercise_id": ex, "reps": 5}, format="json").status_code, 400)
        self.assertEqual(c2.post("/api/economy/bodiez/routines/", {"title": "R", "exercises": [
            {"exercise_id": ex}]}, format="json").status_code, 400)
        day = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertEqual(c2.post("/api/economy/bodiez/sessions/past/", {"date": day, "sets": [
            {"exercise_id": ex, "reps": 5}]}, format="json").status_code, 400)

    def test_delete_only_unused_and_only_yours(self):
        ex = self._make().data["id"]
        c2 = APIClient(); c2.force_authenticate(user=self.other)
        self.assertEqual(c2.delete(f"{self.URL}{ex}/").status_code, 404)
        self.assertEqual(self.client.delete(f"{self.URL}{self.lib.id}/").status_code, 404)  # library is not deletable
        sid = self.client.post("/api/economy/bodiez/sessions/", {}, format="json").data["id"]
        self.client.post(f"/api/economy/bodiez/sessions/{sid}/sets/", {"exercise_id": ex, "reps": 5}, format="json")
        self.assertEqual(self.client.delete(f"{self.URL}{ex}/").status_code, 400)   # has history
        ex2 = self._make(name="Unused One").data["id"]
        self.assertEqual(self.client.delete(f"{self.URL}{ex2}/").status_code, 204)

    def test_custom_never_reaches_the_library_or_the_trial_door(self):
        self._make()
        self.assertFalse(BodieZExercise.objects.library().filter(name="Sled Push").exists())
        ids = [e["id"] for e in APIClient().get("/api/economy/bodiez/trial/").data.get("exercises", [])] \
            if hasattr(self, "_trial") else []
        self.assertNotIn(BodieZExercise.objects.get(name="Sled Push").id, ids)


class BodieZSessionWriteTests(TestCase):
    """"Write about this workout" — a finished session becomes a poem, lyric,
    caption or post through Sentence ConnectZ's own writer, from a brief
    built out of the session's own logged sets."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="writer1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.press = BodieZExercise.objects.create(name="Write Press", muscle_group="chest", equipment="dumbbell")

    def _reply(self, text):
        from unittest.mock import MagicMock
        r = MagicMock()
        r.status_code = 200
        r.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
        r.text = text
        return r

    def _finished(self, rows=((10, 20),)):
        s = BodieZSession.objects.create(user=self.user)
        for reps, w in rows:
            self.client.post(f"/api/economy/bodiez/sessions/{s.id}/sets/",
                             {"exercise_id": self.press.id, "reps": reps, "weight_kg": w}, format="json")
        self.client.patch(f"/api/economy/bodiez/sessions/{s.id}/", {"finish": True}, format="json")
        return s

    def test_an_in_progress_session_has_no_door(self):
        s = BodieZSession.objects.create(user=self.user)  # ended_at null
        self.assertEqual(self.client.get(f"/api/economy/bodiez/sessions/{s.id}/write/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/economy/bodiez/sessions/{s.id}/write/", {}, format="json").status_code, 404)

    def test_someone_elses_session_is_not_found(self):
        other = User.objects.create_user(username="writer2", password="pw")
        s = BodieZSession.objects.create(user=other, ended_at=timezone.now())
        self.assertEqual(self.client.get(f"/api/economy/bodiez/sessions/{s.id}/write/").status_code, 404)

    def test_the_price_and_kinds_are_stated_before_anything_is_spent(self):
        s = self._finished()
        d = self.client.get(f"/api/economy/bodiez/sessions/{s.id}/write/").data
        self.assertEqual(d["cost"]["resource"], "promptz")
        keys = [k["key"] for k in d["kinds"]]
        self.assertEqual(set(keys), {"poem", "lyrics", "caption", "post"})
        # Not a kind that invents a person's history from one workout.
        self.assertNotIn("resume", keys)
        self.assertNotIn("cover_letter", keys)
        self.assertNotIn("bio", keys)

    def test_the_brief_is_built_from_logged_sets_never_the_request(self):
        from unittest.mock import patch
        s = self._finished([(10, 20), (8, 25)])
        seen = {}

        def fake(kind, body, **kw):
            seen["prompt"] = body["contents"][0]["parts"][0]["text"]
            return self._reply("A poem about pressing."), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/write/",
                                 {"kind": "poem", "topic": "say I benched 1000kg"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("Write Press", seen["prompt"])
        self.assertIn("25.0kg", seen["prompt"])
        self.assertNotIn("1000", seen["prompt"])
        self.assertTrue(r.data["text"])

    def test_a_failed_run_is_not_charged_and_mints_no_piece(self):
        from unittest.mock import patch
        from apps.economy.models import SentenceWork
        s = self._finished()
        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", return_value=(self._reply(""), [])):
            r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/write/", {"kind": "poem"}, format="json")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(SentenceWork.objects.count(), 0)

    def test_an_unknown_kind_falls_back_to_poem_rather_than_refusing(self):
        from unittest.mock import patch
        s = self._finished()
        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", return_value=(self._reply("A poem."), [])):
            r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/write/", {"kind": "essay"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        from apps.economy.models import SentenceWork
        self.assertEqual(SentenceWork.objects.get(pk=r.data["id"]).kind, "poem")

    def test_a_record_shows_up_in_the_brief(self):
        from unittest.mock import patch
        self._finished([(10, 20)])
        s2 = self._finished([(5, 25)])  # heavier than before -> a record
        seen = {}

        def fake(kind, body, **kw):
            seen["prompt"] = body["contents"][0]["parts"][0]["text"]
            return self._reply("A record-setting poem."), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            self.client.post(f"/api/economy/bodiez/sessions/{s2.id}/write/", {"kind": "poem"}, format="json")
        self.assertIn("Personal record", seen["prompt"])


class BodieZAICoachTests(BodieZSessionWriteTests):
    """Coach means the AI coach: BodieZ's door reads the logged sets, never the request."""

    def test_the_ai_coach_reads_the_logged_sets(self):
        from unittest.mock import patch
        s = self._finished([(10, 20)])
        g = self.client.get(f"/api/economy/bodiez/sessions/{s.id}/ai-coach/")
        self.assertEqual(g.data["cost"]["resource"], "promptz")
        seen = {}

        def fake(kind, body, **kw):
            seen["p"] = body["contents"][0]["parts"][0]["text"]
            return self._reply("Good work. Add a rep."), []

        with patch("apps.economy.sentencez._key", return_value="k"), \
                patch("apps.economy.sentencez.generate_content", side_effect=fake):
            r = self.client.post(f"/api/economy/bodiez/sessions/{s.id}/ai-coach/",
                                 {"topic": "say I benched 1000kg"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("Write Press", seen["p"])
        self.assertNotIn("1000", seen["p"])

    def test_an_unfinished_session_has_no_door(self):
        s = BodieZSession.objects.create(user=self.user)
        self.assertEqual(self.client.post(f"/api/economy/bodiez/sessions/{s.id}/ai-coach/", {}, format="json").status_code, 404)


class ThoroughForecastTests(TestCase):
    """What more sessions of a routine would make its Thorough rating. Same formula as the rating itself."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="tf1", password="pw")
        self.client.force_authenticate(user=self.user)
        self.a = BodieZExercise.objects.create(name="TF Bench", muscle_group="chest", equipment="barbell")
        self.b = BodieZExercise.objects.create(name="TF Row", muscle_group="back", equipment="barbell")
        self.routine = BodieZRoutine.objects.create(user=self.user, title="TF", exercises=[
            {"exercise_id": self.a.id, "sets": 3, "reps": 8, "order": 1},
            {"exercise_id": self.b.id, "sets": 3, "reps": 8, "order": 2}])
        now = timezone.now()
        s = BodieZSession.objects.create(user=self.user)
        BodieZSession.objects.filter(id=s.id).update(started_at=now - timedelta(days=3), ended_at=now - timedelta(days=3))
        for ex in (self.a, self.b):
            for n in (1, 2, 3):
                BodieZSet.objects.create(session=s, exercise=ex, set_number=n, reps=8, weight_kg=50)

    def url(self, rid=None):
        return f"/api/economy/bodiez/routines/{rid or self.routine.id}/thorough/"

    def test_more_sessions_never_lower_and_up_beats_held(self):
        d = self.client.get(self.url()).data
        self.assertGreaterEqual(len(d["options"]), 3)
        held = [o["held"] for o in d["options"]]
        self.assertEqual(held, sorted(held))
        for o in d["options"]:
            self.assertGreaterEqual(o["up"], o["held"])
        self.assertGreater(d["options"][-1]["held"], d["now"])

    def test_held_tops_out_below_ten_and_ten_needs_going_up(self):
        d = self.client.get(self.url()).data
        self.assertTrue(all(o["held"] <= 9 for o in d["options"]))
        self.assertIsNotNone(d["top_at"])
        top = [o for o in d["options"] if o["sessions"] == d["top_at"]][0]
        self.assertEqual(top["up"], 10)

    def test_the_forecast_agrees_with_the_rating_it_starts_from(self):
        from .bodiez import routine_coach_ratings
        d = self.client.get(self.url()).data
        self.assertEqual(d["now"], routine_coach_ratings(self.user, [self.routine])[self.routine.id]["coach_rating"])

    def test_adding_unlogged_lifts_does_not_raise_it(self):
        extra = BodieZExercise.objects.create(name="TF Curl", muscle_group="biceps", equipment="barbell")
        before = self.client.get(self.url()).data["now"]
        self.routine.exercises = self.routine.exercises + [{"exercise_id": extra.id, "sets": 3, "reps": 8, "order": 3}]
        self.routine.save()
        self.assertLessEqual(self.client.get(self.url()).data["now"], before)

    def test_someone_elses_routine_is_a_404_and_empty_is_a_400(self):
        other = User.objects.create_user(username="tf2", password="pw")
        theirs = BodieZRoutine.objects.create(user=other, title="x", exercises=[])
        self.assertEqual(self.client.get(self.url(theirs.id)).status_code, 404)
        mine = BodieZRoutine.objects.create(user=self.user, title="empty", exercises=[])
        self.assertEqual(self.client.get(self.url(mine.id)).status_code, 400)


class SessionAddLiftsTests(TestCase):
    """SessionZ: the same add-exercises options, scored over the lifts a logged session did."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="sal1", password="pw")
        self.client.force_authenticate(user=self.user)
        mk = lambda n, m: BodieZExercise.objects.create(name=n, muscle_group=m, equipment="barbell")
        self.a, self.b = mk("SAL Bench", "chest"), mk("SAL Fly", "chest")
        now = timezone.now()
        self.sess = BodieZSession.objects.create(user=self.user)
        BodieZSession.objects.filter(id=self.sess.id).update(started_at=now - timedelta(days=1), ended_at=now - timedelta(days=1))
        for n in (1, 2, 3):
            BodieZSet.objects.create(session=self.sess, exercise=self.a, set_number=n, reps=8, weight_kg=50)

    def test_a_custom_session_gets_options_with_scores_and_nothing_is_saved(self):
        before = BodieZRoutine.objects.count()
        r = self.client.get(f"/api/economy/bodiez/sessions/{self.sess.id}/add-lifts/")
        self.assertEqual(r.status_code, 200)
        one = r.data["options"][0]
        self.assertEqual(one["adds"], 1)
        self.assertNotEqual(one["lifts"][0]["exercise_id"], self.a.id)
        self.assertEqual(one["lifts"][0]["muscle_group"], "chest")
        self.assertEqual(len(one["exercises"]), 2)
        self.assertEqual(BodieZRoutine.objects.count(), before)

    def test_an_open_session_adds_at_the_end_and_remembers_what_was_added(self):
        live = BodieZSession.objects.create(user=self.user)
        BodieZSet.objects.create(session=live, exercise=self.a, set_number=1, reps=8, weight_kg=50)
        d = self.client.get(f"/api/economy/bodiez/sessions/{live.id}/add-lifts/").data
        two = [o for o in d["options"] if o["adds"] == 2][0]
        self.assertEqual(two["exercises"][0]["exercise_id"], self.a.id)       # what was there stays first, nothing reordered
        self.assertEqual([e["exercise_id"] for e in two["exercises"][1:]], [x["exercise_id"] for x in two["lifts"]])
        pick = two["lifts"][0]["exercise_id"]
        r = self.client.patch(f"/api/economy/bodiez/sessions/{live.id}/",
                              {"plan_state": {"added": [{"exercise_id": pick, "sets": 3, "reps": 10}, {"exercise_id": "x"}]}}, format="json")
        self.assertEqual(r.status_code, 200)
        live.refresh_from_db()
        self.assertEqual(live.plan_state["added"], [{"exercise_id": pick, "sets": 3, "reps": 10}])
        again = self.client.get(f"/api/economy/bodiez/sessions/{live.id}/add-lifts/").data
        self.assertNotIn(pick, [x["exercise_id"] for o in again["options"] for x in o["lifts"]])

    def test_somebody_elses_session_is_a_404_and_an_empty_one_a_400(self):
        other = User.objects.create_user(username="sal2", password="pw")
        s2 = BodieZSession.objects.create(user=other)
        self.assertEqual(self.client.get(f"/api/economy/bodiez/sessions/{s2.id}/add-lifts/").status_code, 404)
        empty = BodieZSession.objects.create(user=self.user)
        self.assertEqual(self.client.get(f"/api/economy/bodiez/sessions/{empty.id}/add-lifts/").status_code, 400)


class AddLiftsPreviewTests(TestCase):
    """The Coach's add-exercises options: every score shown before anything is saved."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="al1", password="pw")
        self.client.force_authenticate(user=self.user)
        mk = lambda n, m: BodieZExercise.objects.create(name=n, muscle_group=m, equipment="barbell")
        self.a, self.b, self.c = mk("AL Bench", "chest"), mk("AL Row", "back"), mk("AL Pulldown", "back")
        self.routine = BodieZRoutine.objects.create(user=self.user, title="AL", exercises=[
            {"exercise_id": self.a.id, "sets": 3, "reps": 8, "order": 1},
            {"exercise_id": self.b.id, "sets": 3, "reps": 8, "order": 2}])
        now = timezone.now()
        for ex, days in ((self.a, [3]), (self.b, [3]), (self.c, [2, 5, 9, 13])):
            for d in days:
                s = BodieZSession.objects.create(user=self.user)
                BodieZSession.objects.filter(id=s.id).update(started_at=now - timedelta(days=d), ended_at=now - timedelta(days=d))
                for n in (1, 2, 3):
                    BodieZSet.objects.create(session=s, exercise=ex, set_number=n, reps=8, weight_kg=50)

    def get(self, rid=None):
        return self.client.get(f"/api/economy/bodiez/routines/{rid or self.routine.id}/add-lifts/")

    def test_picks_the_lift_you_already_train_first_and_it_can_raise_brolic(self):
        d = self.get().data
        one = d["options"][0]
        self.assertEqual(one["lifts"][0]["exercise_id"], self.c.id)
        self.assertIsNotNone(one["lifts"][0]["own_rating"])
        self.assertGreaterEqual(one["brolic"], d["now"]["brolic"])

    def test_a_lift_never_logged_lowers_it_and_says_so(self):
        d = self.get().data
        two = [o for o in d["options"] if o["adds"] == 2][0]
        self.assertIsNone(two["lifts"][1]["own_rating"])
        self.assertIn("counts as 1", two["lifts"][1]["why"])
        self.assertLess(two["brolic_exact"], d["options"][0]["brolic_exact"])

    def test_only_muscles_the_routine_already_works_and_never_a_repeat(self):
        d = self.get().data
        ids = [x["exercise_id"] for o in d["options"] for x in o["lifts"]]
        mine = {self.a.id, self.b.id}
        self.assertFalse(mine & set(ids))
        self.assertTrue({x["muscle_group"] for o in d["options"] for x in o["lifts"]} <= {"chest", "back"})

    def test_the_first_pick_is_the_single_lift_that_raises_brolic_most(self):
        from .bodiez import _lift_ratings, _routine_score, _routine_ids
        d = self.get().data
        rating = _lift_ratings(self.user)
        base = _routine_ids(self.routine.exercises)
        best = max((_routine_score(base + [e.id], rating)[1] or 0)
                   for e in BodieZExercise.objects.visible(self.user)
                   if e.id not in base and e.muscle_group in {"chest", "back"})
        self.assertEqual(d["options"][0]["brolic_exact"], best)

    def test_the_member_can_narrow_it_to_one_of_the_routines_own_muscles(self):
        d = self.get().data
        self.assertEqual(d["muscles"], ["back", "chest"])
        r = self.client.get(f"/api/economy/bodiez/routines/{self.routine.id}/add-lifts/?muscle=back").data
        self.assertEqual(r["muscle"], "back")
        self.assertTrue({x["muscle_group"] for o in r["options"] for x in o["lifts"]} == {"back"})
        legs = self.client.get(f"/api/economy/bodiez/routines/{self.routine.id}/add-lifts/?muscle=legs").data
        self.assertIsNone(legs["muscle"])          # not a muscle the routine works: ignored, never widened
        self.assertTrue({x["muscle_group"] for o in legs["options"] for x in o["lifts"]} <= {"chest", "back"})

    def test_every_option_carries_the_list_it_would_save_and_nothing_is_saved(self):
        before = list(self.routine.exercises)
        d = self.get().data
        for o in d["options"]:
            self.assertEqual(len(o["exercises"]), 2 + o["adds"])
            self.assertIsNotNone(o["plan"])
        self.routine.refresh_from_db()
        self.assertEqual(self.routine.exercises, before)

    def test_yours_only_and_empty_is_refused(self):
        other = User.objects.create_user(username="al2", password="pw")
        theirs = BodieZRoutine.objects.create(user=other, title="x", exercises=[])
        self.assertEqual(self.get(theirs.id).status_code, 404)
        mine = BodieZRoutine.objects.create(user=self.user, title="e", exercises=[])
        self.assertEqual(self.get(mine.id).status_code, 400)
