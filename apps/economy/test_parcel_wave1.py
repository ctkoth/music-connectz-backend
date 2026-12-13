"""Parcel Primate wave 1: drafts, scheduled sends, templates, a preview, and results counted by people who clicked."""
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (TIER_FREE, TIER_PREMIUM, Follow, Membership, Message, ParcelCampaign, ParcelClick, Post,
                     UserPreferences)
from .parcel import SCHEDULE_NOTE, click_token, dm_text, links_in, send_due

User = get_user_model()
URL = "/api/economy/parcel/"


def later(minutes=90):
    return (timezone.now() + timedelta(minutes=minutes)).isoformat()


class Base(TestCase):
    tier = TIER_FREE

    def setUp(self):
        self.me = User.objects.create_user("sender_w", "s@e.com", "pw12345!")
        Membership.objects.create(user=self.me, tier=self.tier)
        self.fan = User.objects.create_user("fan_w", "fan@e.com", "pw12345!")
        Follow.objects.create(follower=self.fan, following=self.me)
        self.c = APIClient(); self.c.force_authenticate(self.me)

    def post(self, **kw):
        return self.c.post(URL, {"subject": "New single", "body": "out friday", "channels": ["post", "message"], **kw},
                           format="json")


class DraftsAndScheduleTests(Base):
    def test_a_draft_holds_nothing_and_is_listed(self):
        r = self.post(action="draft")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["quota"]["left"], 1)
        g = self.c.get(URL).data
        self.assertEqual([d["subject"] for d in g["drafts"]], ["New single"])
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Post.objects.exists())

    def test_an_empty_draft_is_refused(self):
        self.assertEqual(self.post(action="draft", subject="", body="").status_code, 400)

    def test_a_scheduled_send_holds_its_place_in_the_week(self):
        r = self.post(action="schedule", send_at=later())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["quota"]["used"], r.data["quota"]["left"], r.data["quota"]["scheduled"]), (1, 0, 1))
        self.assertEqual(r.data["schedule_note"], SCHEDULE_NOTE)
        self.assertEqual(self.post().status_code, 429)                 # Free sends one a week; the schedule took it
        self.assertEqual(self.post(action="draft").status_code, 201)   # a draft still saves
        self.assertFalse(Message.objects.exists())

    def test_moving_a_scheduled_send_needs_no_second_place(self):
        cid = self.post(action="schedule", send_at=later()).data["campaign"]["id"]
        r = self.post(action="schedule", send_at=later(180), id=cid, subject="Moved")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(ParcelCampaign.objects.get(id=cid).subject, "Moved")

    def test_a_time_too_soon_too_late_or_without_a_zone_is_refused(self):
        self.assertEqual(self.post(action="schedule", send_at=later(1)).status_code, 400)
        self.assertEqual(self.post(action="schedule", send_at=later(60 * 24 * 31)).status_code, 400)
        self.assertEqual(self.post(action="schedule", send_at="2030-01-01T10:00:00").status_code, 400)
        self.assertFalse(ParcelCampaign.objects.exists())

    def test_due_sends_go_once_and_reach_the_audience(self):
        cid = self.post(action="schedule", send_at=later()).data["campaign"]["id"]
        self.assertEqual(send_due(), 0)
        ParcelCampaign.objects.filter(id=cid).update(send_at=timezone.now() - timedelta(minutes=1))
        call_command("send_scheduled_parcels", stdout=open("/dev/null", "w"))
        self.assertEqual(send_due(), 0)
        c = ParcelCampaign.objects.get(id=cid)
        self.assertEqual((c.status, c.messaged), ("sent", 1))
        self.assertIsNotNone(c.sent_at)
        self.assertEqual(Message.objects.filter(recipient=self.fan).count(), 1)

    def test_opening_parcel_sends_your_own_due_campaign(self):
        cid = self.post(action="schedule", send_at=later()).data["campaign"]["id"]
        ParcelCampaign.objects.filter(id=cid).update(send_at=timezone.now() - timedelta(minutes=1))
        g = self.c.get(URL).data
        self.assertEqual([h["id"] for h in g["history"]], [cid])
        self.assertEqual(g["scheduled"], [])

    def test_a_send_that_fails_at_its_time_goes_back_to_the_drafts(self):
        cid = self.post(action="schedule", send_at=later()).data["campaign"]["id"]
        ParcelCampaign.objects.filter(id=cid).update(send_at=timezone.now() - timedelta(minutes=1))
        with mock.patch("apps.economy.parcel.deliver", side_effect=RuntimeError("boom")):
            send_due()
        c = ParcelCampaign.objects.get(id=cid)
        self.assertEqual(c.status, "draft")
        self.assertIn("back in your drafts", c.fail_note)
        self.assertEqual(self.c.get(URL).data["quota"]["left"], 1)

    def test_unschedule_and_delete_free_the_place_and_a_sent_one_stays(self):
        cid = self.post(action="schedule", send_at=later()).data["campaign"]["id"]
        r = self.c.post(f"{URL}{cid}/", {"action": "unschedule"}, format="json")
        self.assertEqual((r.data["campaign"]["status"], r.data["quota"]["left"]), ("draft", 1))
        self.assertEqual(self.c.delete(f"{URL}{cid}/").status_code, 200)
        sent = self.post().data["campaign"]["id"]
        self.assertEqual(self.c.delete(f"{URL}{sent}/").status_code, 404)

    def test_a_draft_sent_by_id_becomes_the_sent_campaign(self):
        cid = self.post(action="draft").data["campaign"]["id"]
        r = self.post(id=cid)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(ParcelCampaign.objects.get(id=cid).status, "sent")
        self.assertEqual(ParcelCampaign.objects.count(), 1)

    def test_somebody_elses_draft_cannot_be_touched(self):
        cid = self.post(action="draft").data["campaign"]["id"]
        other = User.objects.create_user("other_w", "o@e.com", "pw12345!")
        c = APIClient(); c.force_authenticate(other)
        self.assertEqual(c.post(URL, {"subject": "x", "id": cid, "action": "draft"}, format="json").status_code, 404)
        self.assertEqual(c.delete(f"{URL}{cid}/").status_code, 404)


class TemplateTests(Base):
    def save(self, name, **kw):
        return self.c.post(f"{URL}templates/", {"name": name, "subject": "Hi", "body": "b", **kw}, format="json")

    def test_free_keeps_three_and_saving_over_one_is_always_allowed(self):
        for n in ("a", "b", "c"):
            self.assertEqual(self.save(n).status_code, 201)
        r = self.save("d")
        self.assertEqual((r.status_code, r.data["template_limit"]), (403, 3))
        r = self.save("a", body="new")
        self.assertTrue(r.data["updated"])
        self.c.delete(f"{URL}templates/?id={r.data['saved']['id']}")
        self.assertEqual(self.save("d").status_code, 201)

    def test_the_limit_is_served_before_the_button(self):
        self.assertEqual(self.c.get(URL).data["template_limit"], 3)


class PremiumTemplateTests(TemplateTests):
    tier = TIER_PREMIUM

    def test_free_keeps_three_and_saving_over_one_is_always_allowed(self):
        for n in "abcdef":
            self.assertEqual(self.save(n).status_code, 201)
        self.assertEqual(self.save("g").status_code, 403)

    def test_the_limit_is_served_before_the_button(self):
        self.assertEqual(self.c.get(URL).data["template_limit"], 6)


class PreviewTests(Base):
    def test_the_preview_is_the_text_that_goes(self):
        p = self.c.post(f"{URL}preview/", {"subject": "S", "body": "B", "channels": ["post", "message", "email"]},
                        format="json").data
        self.assertEqual(p["message"], dm_text("S", "B"))
        self.assertEqual(p["post"], {"title": "S", "description": "B"})
        self.assertIn("one-click stop link", p["email"]["text"])
        self.assertEqual(p["people"], 1)
        self.assertFalse(ParcelCampaign.objects.exists())


class ClickResultTests(Base):
    tier = TIER_PREMIUM
    BODY = "Listen: https://example.com/song?x=1. And https://example.org/"

    def test_links_are_found_once_and_trailing_punctuation_is_not_part_of_them(self):
        self.assertEqual(links_in(self.BODY + " https://example.com/song?x=1"),
                         ["https://example.com/song?x=1", "https://example.org/"])

    def test_dm_links_count_people_once_and_go_where_the_campaign_said(self):
        r = self.post(body=self.BODY)
        dm = Message.objects.get(recipient=self.fan).body
        self.assertNotIn("example.com", dm)
        self.assertIn("/api/economy/parcel/c/", dm)
        self.assertIn("https://example.com/song?x=1", Post.objects.get().description)   # the public post is as typed
        path = re.search(r"/api/economy/parcel/c/[^/]+/", dm).group(0)
        for _ in range(2):
            hop = self.client.get(path)
            self.assertEqual((hop.status_code, hop["Location"]), (302, "https://example.com/song?x=1"))
        res = self.c.get(URL).data["history"][0]["results"]
        self.assertEqual(res["people"], 1)
        self.assertEqual(res["via"], {"message": 1, "email": 0})
        self.assertEqual([l["people"] for l in res["links"]], [1, 0])
        self.assertEqual(ParcelClick.objects.count(), 1)
        self.assertEqual(r.data["campaign"]["results"]["people"], 0)

    def test_a_forged_or_edited_token_goes_nowhere(self):
        self.post(body=self.BODY)
        self.assertEqual(self.client.get("/api/economy/parcel/c/1.1.m:forged/").status_code, 404)
        good = click_token(1, self.fan.id, "message")
        bad = good.replace(f"1.{self.fan.id}", f"2.{self.fan.id}")
        self.assertEqual(self.client.get(f"/api/economy/parcel/c/{bad}/").status_code, 404)
        self.assertFalse(ParcelClick.objects.exists())

    @override_settings(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_email_links_are_counted_apart_from_dm_links(self):
        UserPreferences.objects.create(user=self.fan, campaign_email=True)
        mail.outbox = []
        self.post(body=self.BODY, channels=["email"])
        body = mail.outbox[0].body
        self.assertNotIn("example.org", body)
        self.assertIn("/api/economy/parcel/unsubscribe/?t=", body)
        path = re.search(r"/api/economy/parcel/c/[^/]+/", body).group(0)
        self.client.get(path)
        self.assertEqual(ParcelClick.objects.get().via, "email")
