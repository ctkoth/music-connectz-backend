"""Shared routines: opt-in, same age group, blocks both ways, weights never copied, an author's own lifts named and left out."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from .models import BodieZExercise, BodieZRoutine, Block, Profile

URL = "/api/economy/bodiez/routines/"


def client(u):
    c = APIClient(); c.force_authenticate(u); return c


class SharedRoutineTests(TestCase):
    def setUp(self):
        self.lib = list(BodieZExercise.objects.filter(created_by__isnull=True)[:3])
        self.author = User.objects.create_user("author", password="x")
        self.reader = User.objects.create_user("reader", password="x")
        self.own = BodieZExercise.objects.create(name="My weird curl", muscle_group="biceps", created_by=self.author)
        self.r = BodieZRoutine.objects.create(user=self.author, title="Push day", description="three lifts", goal="hypertrophy",
                                              exercises=[{"exercise_id": self.lib[0].id, "sets": 4, "reps": 8, "weight_kg": 100, "group": "A"},
                                                         {"exercise_id": self.own.id, "sets": 3, "reps": 12, "group": "A"},
                                                         {"exercise_id": self.lib[1].id, "sets": 3, "reps": 10, "weight_kg": 40}])
        self.a, self.b = client(self.author), client(self.reader)

    def share(self):
        self.assertEqual(self.a.post(f"{URL}{self.r.id}/publish/").status_code, 200)

    def test_nothing_is_shared_until_the_author_says_so_and_the_note_says_what(self):
        self.assertEqual(self.b.get(f"{URL}shared/").json()["routines"], [])
        g = self.a.get(f"{URL}{self.r.id}/publish/").json()
        self.assertFalse(g["published"]); self.assertIn("never your weights", g["note"])
        self.share()
        rows = self.b.get(f"{URL}shared/").json()["routines"]
        self.assertEqual([x["title"] for x in rows], ["Push day"])
        self.assertEqual(rows[0]["author"], "author")
        self.assertEqual(rows[0]["left_out"], 1)                          # the author's own curl is theirs
        self.assertNotIn("weight_kg", rows[0]["lifts"][0])
        self.assertEqual(self.a.get(f"{URL}shared/").json()["routines"], [])   # your own routine is not in the browse list
        self.assertEqual(self.b.post(f"{URL}{self.r.id}/publish/").status_code, 404)  # nobody shares a routine that isn't theirs

    def test_a_copy_is_the_readers_own_without_weights_or_the_authors_lifts(self):
        self.share()
        r = self.b.post(f"{URL}shared/{self.r.id}/copy/")
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual((d["source"], d["left_out"], d["copied_from"]["author"]), ("shared", 1, "author"))
        copy = BodieZRoutine.objects.get(id=d["id"])
        self.assertEqual(copy.user, self.reader)
        self.assertEqual([e["exercise_id"] for e in copy.exercises], [self.lib[0].id, self.lib[1].id])
        self.assertFalse(any("weight_kg" in e for e in copy.exercises))
        self.assertFalse(any(e.get("group") for e in copy.exercises))   # its superset partner did not come across
        self.assertIsNone(copy.published_at)                               # a copy is private until its new owner shares it

    def test_copied_by_counts_distinct_other_members_and_unsharing_keeps_copies(self):
        self.share()
        self.b.post(f"{URL}shared/{self.r.id}/copy/"); self.b.post(f"{URL}shared/{self.r.id}/copy/")
        third = User.objects.create_user("third")
        client(third).post(f"{URL}shared/{self.r.id}/copy/")
        BodieZRoutine.objects.create(user=self.author, title="mine", exercises=[], copied_from=self.r)
        self.assertEqual(client(User.objects.create_user("fourth")).get(f"{URL}shared/").json()["routines"][0]["copies"], 2)
        self.a.delete(f"{URL}{self.r.id}/publish/")
        self.assertEqual(self.b.get(f"{URL}shared/").json()["routines"], [])
        self.assertEqual(BodieZRoutine.objects.filter(copied_from=self.r, user=self.reader).count(), 2)
        self.assertEqual(self.b.post(f"{URL}shared/{self.r.id}/copy/").status_code, 404)

    def test_age_groups_and_blocks_hide_a_shared_routine(self):
        self.share()
        teen = User.objects.create_user("teen")
        Profile.objects.update_or_create(user=teen, defaults={"birthday": f"{date.today().year - 15}-01-01"})
        self.assertEqual(client(teen).get(f"{URL}shared/").json()["routines"], [])
        self.assertEqual(client(teen).post(f"{URL}shared/{self.r.id}/copy/").status_code, 404)
        Block.objects.create(blocker=self.author, blocked=self.reader)
        self.assertEqual(self.b.get(f"{URL}shared/").json()["routines"], [])

    def test_a_routine_of_only_your_own_lifts_cannot_be_shared(self):
        r = BodieZRoutine.objects.create(user=self.author, title="odd", exercises=[{"exercise_id": self.own.id, "sets": 3}])
        self.assertEqual(self.a.post(f"{URL}{r.id}/publish/").status_code, 400)

    def test_search_and_filters(self):
        self.share()
        name = self.lib[0].name.split()[0].lower()
        self.assertEqual(len(self.b.get(f"{URL}shared/?q={name}").json()["routines"]), 1)
        self.assertEqual(self.b.get(f"{URL}shared/?q=zzzz").json()["routines"], [])
        self.assertEqual(len(self.b.get(f"{URL}shared/?muscle={self.lib[0].muscle_group}").json()["routines"]), 1)
        self.assertEqual(self.b.get(f"{URL}shared/?goal=strength").json()["routines"], [])
        self.assertEqual(self.b.get(f"{URL}shared/").json()["routines"][0]["report"], f"routine:{self.r.id}")
