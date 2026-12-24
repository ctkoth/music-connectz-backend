"""New features are told to everybody once, one a day, and never before the screen is up."""
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.economy import push, voicez, whatsnew
from apps.economy.models import FeatureNotice, Notification, voice_prefs_for

U = get_user_model()
NOW = timezone.now()


def feats(*keys, live=NOW - timedelta(days=1)):
    return [{"key": k, "tab": k, "live": live, "lines": {"standard": f"New: {k}", "corey": f"Corey: {k}", "lilith": f"Lilith: {k}"}} for k in keys]


class ListTests(SimpleTestCase):
    def test_the_list_is_well_formed(self):
        keys = [f["key"] for f in whatsnew.FEATURES]
        self.assertEqual(len(keys), len(set(keys)))
        for f in whatsnew.FEATURES:
            self.assertRegex(f["key"], r"^[a-z0-9_]{1,40}$")
            self.assertRegex(f["tab"], r"^[a-z0-9]{2,30}$")
            self.assertEqual(set(f["lines"]), {"standard", *voicez.BUILT_INS})
            facts = re.findall(r"\d+", f["lines"]["standard"])
            for voice, line in f["lines"].items():
                self.assertLessEqual(len(line), 240, (f["key"], voice))
                self.assertEqual(re.findall(r"\d+", line), facts, (f["key"], voice))
                self.assertEqual("free" in line.lower(), "free" in f["lines"]["standard"].lower(), (f["key"], voice))
            self.assertTrue(timezone.is_aware(f["live"]))
        self.assertIn("bookz", keys)
        self.assertTrue(push.KINDS[whatsnew.KIND][1])


class AnnounceTests(TestCase):
    def setUp(self):
        self.old = [U.objects.create_user(username=n, password="hunter2hunter2") for n in ("ann", "bob")]
        self.fresh = U.objects.create_user(username="cat", password="hunter2hunter2")
        self.gone = U.objects.create_user(username="dan", password="hunter2hunter2", is_active=False)
        U.objects.exclude(pk=self.fresh.pk).update(date_joined=NOW - timedelta(days=9))

    def run_with(self, rows, at=NOW):
        with mock.patch.object(whatsnew, "FEATURES", rows):
            return whatsnew.run_due(at)

    def test_everybody_settled_is_told_once_with_a_button(self):
        self.assertEqual(self.run_with(feats("bookz")), ("bookz", 2))
        self.assertEqual(set(Notification.objects.values_list("user__username", "item_id", "kind")),
                         {("ann", "new:bookz:bookz", "whatsnew"), ("bob", "new:bookz:bookz", "whatsnew")})
        self.assertEqual(self.run_with(feats("bookz"), NOW + timedelta(days=3)), ("", 0))
        self.assertEqual(FeatureNotice.objects.get().told, 2)

    def test_it_speaks_in_the_voice_each_member_picked(self):
        for u, pick in zip(self.old, ("preset:lilith", "custom:999")):
            p = voice_prefs_for(u)
            p.surface_voices = {"guide": pick}
            p.save()
        self.run_with(feats("bookz"))
        said = dict(Notification.objects.values_list("user__username", "text"))
        self.assertEqual(said["ann"], "Lilith: bookz")
        self.assertEqual(said["bob"], "Corey: bookz")        # a voice that isn't theirs falls back to the default
        with mock.patch.object(voicez, "resolve", return_value=mock.Mock(kind="custom", key="7")):
            self.assertEqual(whatsnew.line_for(feats("x")[0], self.old[0]), "New: x")

    def test_the_phone_opens_the_app(self):
        n = Notification(user=self.old[0], kind="whatsnew", item_id="new:sentencez_import:sentencez")
        self.assertEqual(push.url_for(n), "/sentence")

    def test_one_a_day_in_order(self):
        rows = feats("one", "two")
        self.assertEqual(self.run_with(rows)[0], "one")
        self.assertEqual(self.run_with(rows, NOW + timedelta(hours=5))[0], "")
        self.assertEqual(self.run_with(rows, NOW + timedelta(hours=21))[0], "two")

    def test_not_before_the_screen_is_up_and_it_does_not_hold_the_next_one(self):
        rows = feats("later", live=NOW + timedelta(hours=2)) + feats("ready")
        self.assertEqual(self.run_with(rows)[0], "ready")
        self.assertEqual(self.run_with(rows, NOW + timedelta(days=1))[0], "later")

    def test_a_second_run_at_the_same_moment_tells_nobody(self):
        FeatureNotice.objects.create(key="bookz", sent_at=NOW - timedelta(days=2))
        with mock.patch.object(FeatureNotice.objects, "values_list", return_value=[]):
            self.assertEqual(self.run_with(feats("bookz")), ("", 0))
        self.assertFalse(Notification.objects.exists())

    def test_the_command_runs(self):
        call_command("announce_features", stdout=mock.Mock())
        self.assertTrue(Notification.objects.filter(kind="whatsnew").exists() or not FeatureNotice.objects.exists())
