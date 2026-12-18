from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from .models import Membership, OccFile, OccTask, OccOutput, Post


def make(name, tier=None):
    u = get_user_model().objects.create_user(name, f"{name}@x.com", "pw-Strong-123!")
    if tier:
        m, _ = Membership.objects.get_or_create(user=u)
        m.tier = tier
        m.save()
    c = APIClient()
    c.force_authenticate(u)
    return u, c


class EditorTests(APITestCase):
    def test_write_read_list_delete_and_traversal_refused(self):
        u, c = make("ed1")
        self.assertEqual(c.put("/api/economy/occ/files/", {"path": "src/a.py", "content": "x=1"}, format="json").status_code, 200)
        self.assertEqual(c.get("/api/economy/occ/files/?path=src/a.py").data["content"], "x=1")
        self.assertEqual(len(c.get("/api/economy/occ/files/").data["files"]), 1)
        self.assertEqual(c.put("/api/economy/occ/files/", {"path": "../x", "content": ""}, format="json").status_code, 400)
        self.assertEqual(c.delete("/api/economy/occ/files/?path=src/a.py").status_code, 204)

    def test_other_members_files_are_invisible(self):
        a, ca = make("ed2"); b, cb = make("ed3")
        OccFile.objects.create(user=a, project="main", path="s.py", content="secret")
        self.assertEqual(cb.get("/api/economy/occ/files/?path=s.py").status_code, 404)

    def test_new_file_over_the_count_refused_but_existing_editable(self):
        u, c = make("ed4")
        from .catalog import OCC_PROJECT_FILES, TIER_FREE
        for i in range(OCC_PROJECT_FILES[TIER_FREE]):
            OccFile.objects.create(user=u, project="main", path=f"f{i}.py")
        self.assertEqual(c.put("/api/economy/occ/files/", {"path": "new.py", "content": ""}, format="json").status_code, 402)
        self.assertEqual(c.put("/api/economy/occ/files/", {"path": "f0.py", "content": "ok"}, format="json").status_code, 200)


class SearchConsoleTellzTests(APITestCase):
    def test_search_finds_own_rows_only(self):
        a, ca = make("se1"); b, cb = make("se2")
        OccTask.objects.create(user=a, title="zebra build")
        OccTask.objects.create(user=b, title="zebra other")
        r = ca.get("/api/economy/occ/search/?q=zebra").data["results"]
        self.assertEqual([x["title"] for x in r], ["zebra build"])
        self.assertEqual(ca.get("/api/economy/occ/search/?q=z").status_code, 400)

    def test_console_shows_output(self):
        a, c = make("co1")
        OccTask.objects.create(user=a, title="run", status="done", detail="hello out")
        self.assertEqual(c.get("/api/economy/occ/console/").data["lines"][0]["output"], "hello out")

    def test_tellz_is_premium(self):
        a, c = make("te1")
        r = c.get("/api/economy/occ/tellz/")
        self.assertEqual(r.status_code, 403)
        # The screen renders `detail` as text; an object there crashed OCC for every Free member.
        self.assertIsInstance(r.data["detail"], str)
        self.assertEqual(r.data["feature"], "tellz")
        p, cp = make("te2", "premium")
        OccOutput.objects.create(user=p, input_text="make a beat", tab="chat")
        Post.objects.create(author=p, title="My post")
        kinds = {e["kind"] for e in cp.get("/api/economy/occ/tellz/").data["entries"]}
        self.assertEqual(kinds, {"prompt", "post"})


class GitzTests(APITestCase):
    def setUp(self):
        self.u, self.c = make("gi1", "statz")
        OccFile.objects.create(user=self.u, project="main", path="a.py", content="1")

    def post(self, **d):
        return self.c.post("/api/economy/occ/gitz/", d, format="json")

    def test_free_member_locked(self):
        u, c = make("gi2")
        self.assertEqual(c.get("/api/economy/occ/gitz/").status_code, 403)

    def test_commit_makes_a_task_and_empty_commit_refused(self):
        r = self.post(action="commit", message="first")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(OccTask.objects.filter(user=self.u, kind="git").exists())
        self.assertEqual(self.post(action="commit", message="again").status_code, 409)

    def test_branch_checkout_restores_and_protects_changes(self):
        self.post(action="commit", message="first")
        self.assertEqual(self.post(action="branch", name="dev").status_code, 201)
        OccFile.objects.filter(user=self.u).update(content="2")
        self.post(action="commit", message="dev change")
        self.assertEqual(self.post(action="checkout", name="main").status_code, 200)
        self.assertEqual(OccFile.objects.get(user=self.u).content, "1")
        OccFile.objects.filter(user=self.u).update(content="dirty")
        self.assertEqual(self.post(action="checkout", name="dev").status_code, 409)
        self.assertEqual(self.post(action="checkout", name="dev", force=True).status_code, 200)
        self.assertEqual(OccFile.objects.get(user=self.u).content, "2")
        self.assertEqual(self.post(action="checkout", name="../x").status_code, 400)
