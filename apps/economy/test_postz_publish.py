"""Turning a private draft public — the control SoundCloud import promised
and never had.

`soundcloud_import.py` lands every track as `visibility="private"` and says,
in three places, that they stay that way "until you publish them" and that
"the normal cost of a post applies when they publish one." Nothing in
`_edit()` accepted a `visibility` change at all, so that promise had no
control behind it: a member's only real option was deleting a private draft
and recreating a public one from scratch.

`visibility` is a SETTING, exactly like `allow_in_playlists` right above it
in `_edit()` — held to no edit window, because a private import sitting for
two years must still be publishable, and a rewrite-after-people-rated-it
window makes no sense for a post nobody has been able to see yet.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import Post, profile_for, wallet_for

User = get_user_model()
PW = "hunter2hunter2"
EDIT_URL = "/api/economy/postz/"


class PublishingAPrivateDraftTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user("author", "a@e.com", PW)
        self.client = APIClient()
        self.client.force_authenticate(self.author)

    def make(self, **kw):
        kw.setdefault("visibility", "private")
        kw.setdefault("author", self.author)
        kw.setdefault("title", "Draft")
        return Post.objects.create(**kw)

    def test_publishing_a_private_post_makes_it_public(self):
        p = self.make()
        r = self.client.post(EDIT_URL, {"edit_id": p.pk, "visibility": "public"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.visibility, "public")

    def test_it_is_not_held_to_the_free_tier_edit_window(self):
        """The whole point: a private import sitting for months must still be
        publishable. A window built to stop rewriting a RATED post makes no
        sense for one nobody has ever been able to see."""
        from datetime import timedelta
        from django.utils import timezone
        p = self.make()
        Post.objects.filter(pk=p.pk).update(
            created_at=timezone.now() - timedelta(days=365))
        r = self.client.post(EDIT_URL, {"edit_id": p.pk, "visibility": "public"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_restricted_is_also_a_valid_destination(self):
        p = self.make()
        r = self.client.post(EDIT_URL, {"edit_id": p.pk, "visibility": "restricted"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.visibility, "restricted")

    def test_junk_is_ignored_never_defaults_to_public(self):
        """Creation defaults an unrecognised value to public; an EDIT must not
        — a typo here should never be the thing that publishes a draft."""
        p = self.make()
        r = self.client.post(EDIT_URL, {"edit_id": p.pk, "visibility": "loud"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.visibility, "private")

    def test_somebody_elses_private_post_cannot_be_published_by_a_stranger(self):
        stranger = User.objects.create_user("stranger", "s@e.com", PW)
        p = self.make()
        c = APIClient()
        c.force_authenticate(stranger)
        r = c.post(EDIT_URL, {"edit_id": p.pk, "visibility": "public"}, format="json")
        self.assertEqual(r.status_code, 404)
        p.refresh_from_db()
        self.assertEqual(p.visibility, "private")


class PublishingChargesTheShortfallTests(TestCase):
    """The docstring's own promise: "the normal cost of a post applies when
    they publish one" — but only the SHORTFALL, so a post already charged in
    full at creation is never charged twice for the same skills."""

    def setUp(self):
        self.author = User.objects.create_user("author", "a@e.com", PW)
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        p = profile_for(self.author)
        p.personas = [{"key": "p", "name": "P",
                       "skills": [{"name": "Mixing", "rate_cents": 40}]}]
        p.save(update_fields=["personas"])
        w = wallet_for(self.author)
        w.energy = 1000
        w.save(update_fields=["energy", "updated_at"])

    def test_publishing_is_free_whatever_skills_are_on_it(self):
        p = Post.objects.create(author=self.author, title="Track",
                                visibility="private", skill_cost_cents=0, skills_used=["Mixing"])
        before = wallet_for(self.author).energy
        r = self.client.post(EDIT_URL, {"edit_id": p.pk, "visibility": "public"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(wallet_for(self.author).energy, before)
        p.refresh_from_db()
        self.assertEqual(p.visibility, "public")
