"""SentenceZ: a delete is a Trash for 30 days, and a note keeps earlier versions under the plan's number (worksaves.py)."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import worksaves
from apps.economy.catalog import TIER_LIMITS
from apps.economy.models import Membership, WorkSave, WorkVersion

User = get_user_model()
B = "/api/economy/works/"
DAY = 86_400_000


def put(c, wid, text, stamp, app="sentencez"):
    return c.put(f"{B}{app}/{wid}/", {"name": "N", "data": {"text": text}, "updated": stamp}, format="json")


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="writer", password="x-test-only-1")
        Membership.objects.update_or_create(user=self.me, defaults={"tier": "free"})
        self.c = APIClient()
        self.c.force_authenticate(self.me)


class TrashTests(Base):
    def test_delete_moves_to_the_trash_and_it_can_come_back(self):
        put(self.c, "a", "one", 1)
        r = self.c.delete(f"{B}sentencez/a/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["trashed"])
        self.assertEqual(self.c.get(f"{B}?app=sentencez").data["works"], [])
        self.assertEqual(self.c.get(f"{B}?app=sentencez").data["trashed"], 1)
        t = self.c.get(f"{B}?app=sentencez&trash=1").data["works"]
        self.assertEqual([w["wid"] for w in t], ["a"])
        self.assertEqual(self.c.post(f"{B}sentencez/a/restore/").status_code, 200)
        self.assertEqual([w["wid"] for w in self.c.get(f"{B}?app=sentencez").data["works"]], ["a"])
        self.assertEqual(self.c.get(f"{B}sentencez/a/").data["data"], {"text": "one"})

    def test_forever_removes_for_good(self):
        put(self.c, "a", "one", 1)
        self.c.delete(f"{B}sentencez/a/")
        self.assertEqual(self.c.delete(f"{B}sentencez/a/?forever=1").status_code, 204)
        self.assertFalse(WorkSave.objects.exists())

    def test_other_apps_still_delete_outright(self):
        put(self.c, "a", "one", 1, app="journalz")
        self.assertEqual(self.c.delete(f"{B}journalz/a/").status_code, 204)
        self.assertFalse(WorkSave.objects.exists())

    def test_thirty_days_and_it_is_gone_when_next_looked_at(self):
        put(self.c, "a", "one", 1)
        self.c.delete(f"{B}sentencez/a/")
        WorkSave.objects.update(trashed_ms=worksaves._now() - 31 * DAY)
        self.assertEqual(self.c.get(f"{B}?app=sentencez&trash=1").data["works"], [])
        self.assertFalse(WorkSave.objects.exists())

    def test_trash_does_not_use_up_the_live_limit(self):
        for i in range(worksaves.MAX_WORKS_PER_APP):
            put(self.c, f"n{i}", "x", 1)
        self.c.delete(f"{B}sentencez/n0/")
        self.assertEqual(put(self.c, "fresh", "y", 2).status_code, 200)

    def test_restore_is_refused_when_the_live_limit_is_full(self):
        for i in range(worksaves.MAX_WORKS_PER_APP):
            put(self.c, f"n{i}", "x", 1)
        self.c.delete(f"{B}sentencez/n0/")
        put(self.c, "fresh", "y", 2)
        self.assertEqual(self.c.post(f"{B}sentencez/n0/restore/").status_code, 409)

    def test_an_autosave_arriving_late_does_not_pull_it_out_of_the_trash(self):
        put(self.c, "a", "one", 1)
        self.c.delete(f"{B}sentencez/a/")
        put(self.c, "a", "two", 5)
        self.assertIsNotNone(WorkSave.objects.get().trashed_ms)

    def test_someone_elses_trash_is_not_yours(self):
        other = User.objects.create_user(username="other", password="x-test-only-2")
        c2 = APIClient(); c2.force_authenticate(other)
        put(self.c, "a", "one", 1)
        self.c.delete(f"{B}sentencez/a/")
        self.assertEqual(c2.post(f"{B}sentencez/a/restore/").status_code, 404)


class VersionTests(Base):
    def _at(self, ms):
        return mock.patch.object(worksaves, "_now", return_value=ms)

    def test_a_version_is_made_only_when_the_text_changed_and_20_minutes_have_passed(self):
        with self._at(1_000_000):
            put(self.c, "a", "v1", 1)
            put(self.c, "a", "v2", 2)             # first change: nothing earlier, so v1 is kept
        self.assertEqual(WorkVersion.objects.count(), 1)
        with self._at(1_000_000 + 60_000):
            put(self.c, "a", "v3", 3)             # a minute later: no new version
        self.assertEqual(WorkVersion.objects.count(), 1)
        with self._at(1_000_000 + worksaves.VERSION_EVERY_MS + 1):
            put(self.c, "a", "v3", 4)             # nothing changed
            self.assertEqual(WorkVersion.objects.count(), 1)
            put(self.c, "a", "v4", 5)
        self.assertEqual(WorkVersion.objects.count(), 2)
        self.assertEqual(WorkVersion.objects.order_by("stamped_ms").first().data, {"text": "v1"})

    def test_the_plans_number_is_kept_and_the_oldest_automatic_rolls_off(self):
        cap = TIER_LIMITS["free"]["note_versions"]
        t = 1_000_000
        put(self.c, "a", "t0", 1)
        for i in range(cap + 2):
            t += worksaves.VERSION_EVERY_MS + 1
            with self._at(t):
                put(self.c, "a", f"t{i + 1}", i + 2)
        self.assertEqual(WorkVersion.objects.count(), cap)
        self.assertNotIn({"text": "t0"}, [v.data for v in WorkVersion.objects.all()])

    def test_the_numbers_are_the_rung(self):
        self.assertEqual([TIER_LIMITS[t]["note_versions"] for t in ("free", "premium", "statz")], [6, 12, 24])

    def test_a_version_saved_by_hand_never_rolls_off_for_an_automatic_one(self):
        cap = TIER_LIMITS["free"]["note_versions"]
        put(self.c, "a", "base", 1)
        for i in range(cap):
            put(self.c, "a", f"m{i}", i + 2)
            self.assertEqual(self.c.post(f"{B}sentencez/a/versions/", {"label": f"m{i}"}, format="json").status_code, 201)
        self.assertEqual(WorkVersion.objects.filter(auto=False).count(), cap)
        t = 9_000_000
        with self._at(t):
            put(self.c, "a", "later", 99)
        self.assertEqual(WorkVersion.objects.filter(auto=False).count(), cap)
        self.assertEqual(WorkVersion.objects.filter(auto=True).count(), 0)
        put(self.c, "a", "more", 100)
        r = self.c.post(f"{B}sentencez/a/versions/", {}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertIn("delete one first", r.data["detail"])

    def test_saving_a_version_of_what_is_already_the_newest_does_nothing(self):
        put(self.c, "a", "one", 1)
        self.assertEqual(self.c.post(f"{B}sentencez/a/versions/", {}, format="json").status_code, 201)
        r = self.c.post(f"{B}sentencez/a/versions/", {}, format="json")
        self.assertFalse(r.data["saved"])
        self.assertEqual(WorkVersion.objects.count(), 1)

    def test_restore_puts_it_back_and_keeps_what_was_there(self):
        put(self.c, "a", "old", 1)
        self.c.post(f"{B}sentencez/a/versions/", {"label": "good"}, format="json")
        v = WorkVersion.objects.get()
        put(self.c, "a", "newer", 2)
        r = self.c.post(f"{B}sentencez/a/versions/{v.id}/restore/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["data"], {"text": "old"})
        self.assertTrue(r.data["kept_before"])
        self.assertEqual(self.c.get(f"{B}sentencez/a/").data["data"], {"text": "old"})
        self.assertIn({"text": "newer"}, [x.data for x in WorkVersion.objects.all()])
        self.assertGreater(r.data["updated"], 2)

    def test_list_serves_the_limit_and_what_the_next_plan_keeps(self):
        put(self.c, "a", "one", 1)
        r = self.c.get(f"{B}sentencez/a/versions/")
        self.assertEqual(r.data["limit"], 6)
        self.assertIn("12 versions", r.data["next"])

    def test_other_members_and_other_apps_are_not_reachable(self):
        put(self.c, "a", "one", 1)
        self.c.post(f"{B}sentencez/a/versions/", {}, format="json")
        v = WorkVersion.objects.get()
        other = User.objects.create_user(username="other", password="x-test-only-2")
        c2 = APIClient(); c2.force_authenticate(other)
        self.assertEqual(c2.get(f"{B}sentencez/a/versions/{v.id}/").status_code, 404)
        self.assertEqual(c2.post(f"{B}sentencez/a/versions/{v.id}/restore/").status_code, 404)
        put(self.c, "j", "x", 1, app="journalz")
        self.assertEqual(self.c.get(f"{B}journalz/j/versions/").status_code, 404)

    def test_deleting_a_work_for_good_takes_its_versions(self):
        put(self.c, "a", "one", 1)
        self.c.post(f"{B}sentencez/a/versions/", {}, format="json")
        self.c.delete(f"{B}sentencez/a/"); self.c.delete(f"{B}sentencez/a/?forever=1")
        self.assertFalse(WorkVersion.objects.exists())
