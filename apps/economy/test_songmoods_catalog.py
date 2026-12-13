from django.test import TestCase


class MoodCatalogTests(TestCase):
    def test_served_open(self):
        r = self.client.get("/api/economy/moods/")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(len(d["list"]), 50)
        self.assertEqual(d["song_max"], 3)
        self.assertTrue(set(d["quick"]) <= {m["key"] for m in d["list"]})
