"""Lilith wave 15: open tasks are never cut off the board, the Logbook pages, and a tick can be taken back once paid."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy.lilith_logbook import PAGE, REPEAT_OFF
from apps.economy.models import LilithCheckItem, LilithPayout, LilithTask, membership_for, wallet_for
from apps.skillz.models import TrainingProfile

B = "/api/economy/lilith/"
U = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.u = U.objects.create_user("logger", password="pw12345!x")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def task(self, title="a", **kw):
        return LilithTask.objects.create(user=self.u, title=title, **{"bucket": "today", **kw})

    def done(self, title="d", ago=1, **kw):
        return self.task(title, bucket="logbook", done_at=timezone.now() - timedelta(hours=ago), **kw)

    def board(self):
        return self.c.get(B).json()

    def tick(self, t):
        return self.c.post(f"{B}tasks/{t.pk}/complete/", {}, format="json")

    def reopen(self, t):
        return self.c.post(f"{B}tasks/{t.pk}/reopen/", {}, format="json")

    def xp(self):
        p = TrainingProfile.objects.filter(user=self.u, app_key="lilith").first()
        return p.xp if p else 0


class BoardTests(Base):
    def test_a_long_history_never_hides_an_open_task(self):
        """In production 500 finished tasks emptied Today. Run on Postgres as well: SQLite never showed it."""
        LilithTask.objects.bulk_create([LilithTask(user=self.u, title=f"d{i}", bucket="logbook", done_at=timezone.now()) for i in range(520)])
        self.task("still to do")
        b = self.board()
        self.assertEqual([t["title"] for t in b["buckets"]["today"]], ["still to do"])
        self.assertEqual(len(b["buckets"]["logbook"]), PAGE)
        self.assertEqual((b["logbook"]["total"], b["logbook"]["more"], b["logbook"]["next_offset"]), (520, True, PAGE))

    def test_open_tasks_read_soonest_due_first_and_undated_last(self):
        n = timezone.now()
        self.task("undated old"); self.task("undated new"); self.task("later", due=n + timedelta(days=9)); self.task("soon", due=n + timedelta(days=1))
        self.assertEqual([t["title"] for t in self.board()["buckets"]["today"]], ["soon", "later", "undated new", "undated old"])

    def test_the_logbook_is_newest_first(self):
        self.done("old", 50); self.done("new", 1); self.done("mid", 9)
        self.assertEqual([t["title"] for t in self.board()["buckets"]["logbook"]], ["new", "mid", "old"])

    def test_the_board_costs_the_same_for_one_task_or_many(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost():
            with CaptureQueriesContext(connection, ) as q:
                self.board()
            return len(q)
        self.task(); self.done()
        self.board()
        few = cost()
        for i in range(20):
            self.task(f"o{i}"); self.done(f"d{i}")
        self.assertEqual(cost(), few)

    def test_a_new_task_is_never_born_finished_or_trashed(self):
        for tab in ("logbook", "trash"):
            t = self.c.post(B + "tasks/", {"title": tab, "bucket": tab}, format="json").json()
            self.assertEqual(t["bucket"], "inbox")

    def test_an_unfinished_task_stuck_in_the_logbook_is_brought_back(self):
        self.task("stuck", bucket="logbook")
        b = self.board()["buckets"]
        self.assertEqual(([t["title"] for t in b["inbox"]], b["logbook"]), (["stuck"], []))


class PageTests(Base):
    def get(self, **q):
        return self.c.get(B + "logbook/", q)

    def test_pages_cover_everything_once(self):
        for i in range(PAGE + 7):
            self.done(f"d{i}", i + 1)
        a = self.get().json()
        b = self.get(offset=a["next_offset"]).json()
        self.assertEqual((len(a["tasks"]), len(b["tasks"]), b["more"], b["next_offset"]), (PAGE, 7, False, None))
        self.assertEqual(len({t["id"] for t in a["tasks"] + b["tasks"]}), PAGE + 7)

    def test_search_reads_title_note_and_checklist_and_only_mine(self):
        self.done("Mix the vocal"); self.done("x", note="call the VOCAL coach"); c = self.done("y"); self.done("z")
        LilithCheckItem.objects.create(user=self.u, task=c, text="double the vocal")
        self.task("open vocal"); self.done("binned vocal").__class__.objects.filter(title="binned vocal").update(bucket="trash")
        other = U.objects.create_user("other", password="pw12345!x")
        LilithTask.objects.create(user=other, title="their vocal", bucket="logbook", done_at=timezone.now())
        r = self.get(q="vocal").json()
        self.assertEqual({t["title"] for t in r["tasks"]}, {"Mix the vocal", "x", "y"})
        self.assertEqual([t["title"] for t in self.get(q="mix vocal").json()["tasks"]], ["Mix the vocal"])

    def test_junk_offsets_are_refused(self):
        for bad in ("-1", "abc", "1.5", "9" * 30, "²"):
            self.assertEqual(self.get(offset=bad).status_code, 400, bad)
        self.assertEqual(self.get(offset=9999).json()["tasks"], [])
        self.assertIn(APIClient().get(B + "logbook/").status_code, (401, 403))


class ReopenTests(Base):
    def test_it_goes_back_to_today_and_never_pays_twice(self):
        t = self.task("oops", kind="boss")
        self.assertGreater(self.tick(t).json()["spinaz"], 0)
        coins, xp, rows = wallet_for(self.u).spinaz, self.xp(), LilithPayout.objects.count()
        for _ in range(4):
            out = self.reopen(t).json()["task"]
            self.assertEqual((out["bucket"], out["done_at"], out["reopened"]), ("today", None, True))
            self.assertEqual(out["pays"], {"spinaz": 0, "energy": 0, "xp": 0}, "the row says it pays nothing before it is ticked")
            again = self.tick(t).json()
            self.assertEqual((again["spinaz"], again["xp"]), (0, 0))
            self.assertNotIn("sweep", again)
            self.assertNotIn("combo", again)
        self.assertEqual((wallet_for(self.u).spinaz, self.xp(), LilithPayout.objects.count()), (coins, xp, rows))

    def test_a_when_date_still_ahead_goes_to_upcoming(self):
        t = self.done(start=timezone.now().date() + timedelta(days=5))
        self.assertEqual(self.reopen(t).json()["task"]["bucket"], "upcoming")

    def test_a_repeat_is_carried_by_the_copy_and_never_doubles(self):
        t = self.task("water", repeat="weekly")
        self.assertIn("next", self.tick(t).json())
        r = self.reopen(t).json()
        self.assertEqual((r["repeat_off"], r["task"]["repeat"]), (REPEAT_OFF, ""))
        self.assertNotIn("next", self.tick(t).json())
        self.assertEqual(LilithTask.objects.filter(title="water").count(), 2)

    def test_a_reopened_task_set_to_repeat_again_still_makes_its_next_one(self):
        t = self.done()
        self.reopen(t)
        self.assertEqual(self.c.patch(f"{B}tasks/{t.pk}/", {"repeat": "daily"}, format="json").status_code, 200)
        self.assertIn("next", self.tick(t).json())

    def test_what_lilith_ticked_herself_stays_ticked(self):
        t = self.done(action="post_made", source="platform", app_key="postz")
        row = next(x for x in self.board()["buckets"]["logbook"] if x["id"] == t.pk)
        self.assertFalse(row["can_reopen"])
        self.assertEqual(self.reopen(t).status_code, 409)
        t.refresh_from_db()
        self.assertIsNotNone(t.done_at)

    def test_refusals(self):
        self.assertEqual(self.reopen(self.task("open")).status_code, 400)
        binned = self.done()
        LilithTask.objects.filter(pk=binned.pk).update(bucket="trash")
        self.assertEqual(self.reopen(binned).status_code, 400)
        other = U.objects.create_user("other", password="pw12345!x")
        theirs = LilithTask.objects.create(user=other, title="t", bucket="logbook", done_at=timezone.now())
        self.assertEqual(self.reopen(theirs).status_code, 404)

    def test_the_plans_open_tasks_still_bound_it(self):
        m = membership_for(self.u)
        m.tier = "free"
        m.save()
        cap = self.board()["limits"]["active_tasks"]
        t = self.done()
        LilithTask.objects.bulk_create([LilithTask(user=self.u, title=str(i), bucket="today") for i in range(cap)])
        r = self.reopen(t)
        self.assertEqual((r.status_code, r.json()["at_limit"]), (402, True))


class TrashTests(Base):
    def move(self, t, to):
        return self.c.post(B + "move/", {"kind": "task", "id": t.pk, "to": to}, format="json")

    def test_a_finished_task_goes_to_the_trash_and_comes_back_finished(self):
        t = self.done()
        self.assertEqual(self.move(t, "trash").json()["moved"], "trash")
        b = self.board()
        self.assertEqual((len(b["buckets"]["trash"]), b["logbook"]["total"]), (1, 0))
        self.assertEqual(self.move(t, "today").json()["moved"], "logbook")
        t.refresh_from_db()
        self.assertEqual((t.bucket, t.trashed_at), ("logbook", None))
        self.assertIsNotNone(t.done_at)

    def test_no_side_door_moves_a_finished_task_or_files_an_open_one(self):
        t, o = self.done(), self.task()
        self.assertEqual(self.move(t, "today").status_code, 400)
        self.assertEqual(self.c.patch(f"{B}tasks/{t.pk}/", {"bucket": "today"}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(f"{B}tasks/{o.pk}/", {"bucket": "logbook"}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(f"{B}tasks/{t.pk}/", {"title": "renamed"}, format="json").status_code, 200)
