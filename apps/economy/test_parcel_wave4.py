"""Parcel Primate wave 4: merge fields (facts the reader already shows, filled in per reader, refused where they
cannot be true) and groups (a hand-picked slice of FOLLOWERS, only ever narrower than followers)."""
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.economy import parcel as P
from apps.economy.models import (
    Block, Follow, Membership, Message, ParcelGroup, ParcelGroupMember, Post, UserPreferences, membership_for,
)

User = get_user_model()
URL = "/api/economy/parcel/"


def tier(u, t):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=t)


class Base(APITestCase):
    def setUp(self):
        self.me = User.objects.create_user("w4_owner", "o@e.com", "pw12345!")
        tier(self.me, "statz")
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def person(self, name, follows=True, ago=timedelta(0)):
        u = User.objects.create_user(name, f"{name}@e.com", "pw12345!")
        if follows:
            f = Follow.objects.create(follower=u, following=self.me)
            Follow.objects.filter(id=f.id).update(created_at=timezone.now() - ago)
        return u

    def send(self, **kw):
        body = {"subject": "Hi", "body": "Hello", "audience": "followers", "channels": ["message"], **kw}
        return self.c.post(URL, body, format="json")


class MergeFieldsTests(Base):
    def test_a_dm_is_filled_in_for_each_reader(self):
        a = self.person("amy", ago=timedelta(days=400))
        b = self.person("bo")
        r = self.send(subject="Hey {username}", body="{sender} here. You've been with me since {following_since}.")
        self.assertEqual(r.status_code, 201, r.data)
        da = Message.objects.get(recipient=a).body
        db = Message.objects.get(recipient=b).body
        self.assertIn("Hey amy", da)
        self.assertIn("w4_owner here", da)
        self.assertIn((timezone.now() - timedelta(days=400)).strftime("%B %Y"), da)
        self.assertIn("Hey bo", db)
        self.assertNotIn("{", da + db)

    def test_an_email_is_filled_in_per_reader_subject_and_body(self):
        a = self.person("amy")
        UserPreferences.objects.update_or_create(user=a, defaults={"campaign_email": True, "notifications_enabled": True})
        with override_settings(EMAIL_HOST="smtp.test", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            r = self.send(channels=["email"], subject="For {username}", body="Hi {username}")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "For amy")
        self.assertIn("Hi amy", mail.outbox[0].body)

    def test_a_field_naming_a_reader_cannot_go_in_the_public_post(self):
        self.person("amy")
        r = self.send(channels=["post", "message"], body="Hi {username}")
        self.assertEqual(r.status_code, 400)
        self.assertIn("public post", r.data["detail"])
        self.assertFalse(Post.objects.filter(author=self.me, media_type="campaign").exists())

    def test_sender_is_fine_in_the_post_and_is_filled_in(self):
        self.person("amy")
        r = self.send(channels=["post"], body="Straight from {sender}")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Post.objects.get(author=self.me, media_type="campaign").description, "Straight from w4_owner")

    def test_an_unknown_field_is_refused_at_send_and_schedule_but_a_draft_may_hold_it(self):
        self.person("amy")
        r = self.send(body="Hi {first_name}")
        self.assertEqual(r.status_code, 400)
        self.assertIn("{first_name}", r.data["detail"])
        self.assertEqual(Message.objects.count(), 0)
        when = (timezone.now() + timedelta(days=1)).isoformat()
        self.assertEqual(self.send(body="Hi {first_name}", action="schedule", send_at=when).status_code, 400)
        self.assertEqual(self.send(body="Hi {first_name}", action="draft").status_code, 201)

    def test_text_in_braces_that_is_not_a_field_name_is_left_alone(self):
        self.person("amy")
        r = self.send(body="Set it to {A, B} and {1}")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("{A, B} and {1}", Message.objects.get().body)

    def test_the_preview_is_filled_in_with_a_real_reader_and_says_which(self):
        self.person("amy")
        r = self.c.post(URL + "preview/", {"subject": "Hi {username}", "body": "x", "channels": ["message"],
                                           "audience": "followers"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("Hi amy", r.data["message"])
        self.assertEqual(r.data["reader"], {"username": "amy", "example": False})

    def test_the_preview_with_nobody_to_show_says_it_is_an_example(self):
        r = self.c.post(URL + "preview/", {"subject": "Hi {username}", "body": "", "channels": ["message"],
                                           "audience": "followers"}, format="json")
        self.assertIn("Hi sam", r.data["message"])
        self.assertTrue(r.data["reader"]["example"])

    def test_the_preview_reports_what_would_stop_a_send(self):
        r = self.c.post(URL + "preview/", {"subject": "Hi", "body": "{username}", "channels": ["post"],
                                           "audience": "followers"}, format="json")
        self.assertIn("public post", r.data["problem"])

    def test_a_link_with_a_field_in_it_is_not_counted(self):
        self.assertEqual(P.links_in("see https://x.com/{username} and https://y.com/a"), ["https://y.com/a"])

    def test_the_offered_fields_are_only_facts_a_reader_already_shows(self):
        self.assertEqual(set(P.MERGE_FIELDS), {"username", "following_since", "sender"})
        r = self.c.get(URL)
        self.assertEqual([f["key"] for f in r.data["merge_fields"]], ["username", "following_since", "sender"])
        self.assertIn("merge_note", r.data)

    def test_sequences_fill_in_too_and_refuse_an_unknown_field(self):
        from apps.economy import parcel_sequences as ps
        steps, err = ps.clean_steps([{"day": 0, "subject": "Hi {first_name}", "body": ""}], "statz")
        self.assertIsNone(steps)
        self.assertIn("{first_name}", err)
        steps, err = ps.clean_steps([{"day": 0, "subject": "Hi {username}", "body": "from {sender}"}], "statz")
        self.assertEqual(err, "")
        r = self.c.post(ps_url("preview/"), {"steps": steps, "channels": ["message"]}, format="json")
        self.assertIn("Hi sam", r.data["steps"][0]["message"])
        self.assertTrue(r.data["reader"]["example"])


def ps_url(tail=""):
    return "/api/economy/parcel/sequences/" + tail


class GroupTests(Base):
    def make(self, name="Inner circle", add=()):
        r = self.c.post(URL + "groups/", {"name": name, "add": list(add)}, format="json")
        return r

    def test_a_group_is_made_from_followers_and_reaches_them(self):
        a, b, _c = self.person("amy"), self.person("bo"), self.person("cy")
        r = self.make(add=["amy", "bo"])
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["group"]["held"], 2)
        s = self.send(audience=f"group:{r.data['group']['id']}")
        self.assertEqual(s.status_code, 201, s.data)
        self.assertEqual(sorted(m.recipient.username for m in Message.objects.all()), ["amy", "bo"])

    def test_somebody_who_does_not_follow_cannot_be_added_and_a_blocked_one_reads_the_same(self):
        self.person("amy")
        stranger = self.person("sue", follows=False)
        blocked = self.person("bad")
        Block.objects.create(blocker=self.me, blocked=blocked)
        r = self.make(add=["amy", "sue", "bad", "nobody"])
        self.assertEqual(sorted(r.data["refused"]), ["bad", "nobody", "sue"])
        self.assertEqual(r.data["group"]["held"], 1)

    def test_a_group_never_reaches_somebody_who_stopped_following(self):
        a, b = self.person("amy"), self.person("bo")
        g = self.make(add=["amy", "bo"]).data["group"]
        Follow.objects.filter(follower=b).delete()
        d = self.c.get(f"{URL}groups/{g['id']}/").data["group"]
        self.assertEqual((d["held"], d["reachable"]), (2, 1))
        self.send(audience=g["key"])
        self.assertEqual([m.recipient.username for m in Message.objects.all()], ["amy"])

    def test_a_block_after_joining_stops_the_reach(self):
        a = self.person("amy")
        g = self.make(add=["amy"]).data["group"]
        Block.objects.create(blocker=a, blocked=self.me)
        self.send(audience=g["key"])
        self.assertEqual(Message.objects.count(), 0)

    def test_another_members_group_is_not_an_audience_and_not_found(self):
        other = User.objects.create_user("w4_other", "x@e.com", "pw12345!")
        theirs = ParcelGroup.objects.create(user=other, name="Theirs")
        self.person("amy")
        self.assertEqual(self.send(audience=f"group:{theirs.id}").status_code, 400)
        self.assertEqual(self.c.get(f"{URL}groups/{theirs.id}/").status_code, 404)
        self.assertEqual(self.c.delete(f"{URL}groups/{theirs.id}/").status_code, 404)
        self.assertTrue(ParcelGroup.objects.filter(id=theirs.id).exists())

    def test_a_junk_group_audience_is_refused(self):
        for a in ("group:", "group:x", "group:999999", "group:-1"):
            self.assertEqual(self.send(audience=a).status_code, 400, a)

    def test_the_plan_sets_how_many_groups_and_over_the_count_every_group_stays(self):
        tier(self.me, "free")
        for i in range(3):
            self.assertEqual(self.make(name=f"g{i}").status_code, 201)
        r = self.make(name="fourth")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data["group_limit"], 3)
        # A lapse from StatZ leaves all of them.
        tier(self.me, "statz")
        for i in range(3, 12):
            self.assertEqual(self.make(name=f"g{i}").status_code, 201)
        tier(self.me, "free")
        self.assertEqual(self.c.get(URL + "groups/").data["groups"].__len__(), 12)
        self.assertEqual(self.make(name="more").status_code, 403)

    def test_names_are_unique_and_required(self):
        self.assertEqual(self.make(name="").status_code, 400)
        self.assertEqual(self.make(name="A").status_code, 201)
        self.assertEqual(self.make(name="A").status_code, 400)

    def test_edit_adds_removes_and_renames(self):
        self.person("amy"); self.person("bo")
        g = self.make(add=["amy"]).data["group"]
        r = self.c.patch(f"{URL}groups/{g['id']}/", {"name": "Core", "add": ["bo"], "remove": ["amy"]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["group"]["name"], "Core")
        self.assertEqual([m["username"] for m in r.data["group"]["members"]], ["bo"])

    def test_the_list_says_held_and_reachable_and_the_campaign_screen_offers_it(self):
        self.person("amy")
        gone = self.person("bo")
        g = self.make(add=["amy", "bo"]).data["group"]
        Follow.objects.filter(follower=gone).delete()
        r = self.c.get(URL)
        row = next(x for x in r.data["groups"] if x["id"] == g["id"])
        self.assertEqual((row["held"], row["reachable"]), (2, 1))
        self.assertEqual(r.data["audiences"][g["key"]], 1)
        self.assertEqual(r.data["reach"][g["key"]]["people"], 1)
        self.assertEqual(r.data["group_limit"], 12)
        self.assertIn("groups_note", r.data)

    def test_a_group_can_be_a_draft_audience_and_the_row_fits(self):
        self.person("amy")
        g = self.make(add=["amy"]).data["group"]
        r = self.send(audience=g["key"], action="draft")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["campaign"]["audience"], g["key"])

    def test_a_group_key_fits_the_audience_column(self):
        from apps.economy.models import ParcelCampaign
        self.assertGreaterEqual(ParcelCampaign._meta.get_field("audience").max_length, len("group:") + 9)

    def test_deleting_removes_the_group_and_its_rows_and_not_the_followers(self):
        a = self.person("amy")
        g = self.make(add=["amy"]).data["group"]
        r = self.c.delete(f"{URL}groups/{g['id']}/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ParcelGroupMember.objects.exists())
        self.assertTrue(Follow.objects.filter(follower=a).exists())

    def test_a_deleted_member_just_leaves_the_group(self):
        a = self.person("amy")
        g = self.make(add=["amy"]).data["group"]
        a.delete()
        self.assertEqual(self.c.get(f"{URL}groups/{g['id']}/").data["group"]["held"], 0)

    def test_the_picker_offers_only_followers(self):
        self.person("amy"); self.person("amber"); self.person("zed", follows=False)
        b = self.person("blocked")
        Block.objects.create(blocker=self.me, blocked=b)
        r = self.c.get(URL + "followers/?q=am")
        self.assertEqual(r.data["followers"], ["amber", "amy"])
        self.assertEqual(self.c.get(URL + "followers/").data["total"], 2)

    def test_a_group_holds_at_most_the_bound(self):
        with mock.patch.object(P, "MAX_GROUP_MEMBERS", 2):
            for n in ("a1", "a2", "a3"):
                self.person(n)
            r = self.make(add=["a1", "a2", "a3"])
            self.assertEqual(r.data["group"]["held"], 2)
            self.assertEqual(r.data["refused"], ["a3"])

    def test_the_anonymous_cannot_touch_any_of_it(self):
        anon = APIClient()
        for u in ("groups/", "groups/1/", "followers/"):
            self.assertIn(anon.get(URL + u).status_code, (401, 403))


class SpendsNothingTests(APITestCase):
    def test_the_module_names_no_spend_primitive(self):
        src = Path(P.__file__).read_text()
        for name in ("spend_spinaz", "charge_ai_usage", "award_spinaz", "award_energy", "_bill("):
            self.assertNotIn(name, src)
