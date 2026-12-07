"""Instant messages: edited for (tier number x 10) minutes, reacted to, pinned, quoted, reported, and Seen."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import moods
from apps.economy.catalog import DM_EDIT_TIER_NUMBER, DM_PIN_MAX, dm_edit_window_for
from apps.economy.models import (PROMPT_ALLOWANCE, Message, MessageReaction, Notification, Report,
                                 membership_for, profile_for, wallet_for)

User = get_user_model()
PW = "pw-Long-enough-1"


class Base(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("ann", "a@e.com", PW)
        self.b = User.objects.create_user("ben", "b@e.com", PW)
        self.x = User.objects.create_user("xan", "x@e.com", PW)
        for u in (self.a, self.b, self.x):
            membership_for(u); profile_for(u)
            w = wallet_for(u); w.energy = 500; w.save(update_fields=["energy"])     # a cold first message costs ⚡
        self.ca = self.client_for(self.a); self.cb = self.client_for(self.b); self.cx = self.client_for(self.x)

    def client_for(self, u):
        c = APIClient(); c.force_authenticate(u); return c

    def send(self, frm, to, body="hi", **kw):
        r = self.client_for(frm).post("/api/economy/messages/", {"to": to.username, "body": body, **kw}, format="json")
        self.assertEqual(r.status_code, 201, getattr(r, "data", None))
        return r.json()["id"]

    def tier(self, u, tier):
        m = membership_for(u); m.tier = tier; m.save(update_fields=["tier"])

    def age(self, mid, minutes):
        Message.objects.filter(pk=mid).update(created_at=timezone.now() - timedelta(minutes=minutes))


class EditWindowIsTheTierNumberTimesTenMinutes(Base):
    def test_the_numbers_are_the_ladders_numbers(self):
        for t in ("free", "premium"):
            self.assertEqual(DM_EDIT_TIER_NUMBER[t], PROMPT_ALLOWANCE[t])     # 3 / 6 / 12, one source of truth
        self.assertEqual([dm_edit_window_for(t) // 60 for t in ("free", "premium")], [30, 60])
        self.assertEqual(dm_edit_window_for("statz"), 12 * 3600)   # Corey: twelve hours

    def edit(self, mid, body="edited"):
        return self.ca.post("/api/economy/messages/", {"edit_id": mid, "body": body}, format="json")

    def test_free_can_edit_inside_thirty_minutes_and_not_after(self):
        mid = self.send(self.a, self.b)
        self.age(mid, 29); self.assertEqual(self.edit(mid).status_code, 200)
        self.age(mid, 31)
        r = self.edit(mid, "late")
        self.assertEqual(r.status_code, 403)
        self.assertIn("30 minutes", r.json()["message"])

    def test_premium_gets_sixty_and_statz_gets_twelve_hours(self):
        self.tier(self.a, "premium"); mid = self.send(self.a, self.b)
        self.age(mid, 59); self.assertEqual(self.edit(mid).status_code, 200)
        self.age(mid, 61); self.assertEqual(self.edit(mid).status_code, 403)
        self.tier(self.a, "statz"); mid2 = self.send(self.a, self.b)
        self.age(mid2, 11 * 60); self.assertEqual(self.edit(mid2).status_code, 200)
        self.age(mid2, 13 * 60); self.assertEqual(self.edit(mid2).status_code, 403)

    def test_the_time_left_is_served_before_the_member_tries(self):
        mid = self.send(self.a, self.b); self.age(mid, 10)
        left = [m for m in self.ca.get("/api/economy/messages/?with=ben").json()["messages"] if m["id"] == mid][0]["edit_seconds_left"]
        self.assertTrue(19 * 60 <= left <= 20 * 60, left)
        theirs = [m for m in self.cb.get("/api/economy/messages/?with=ann").json()["messages"] if m["id"] == mid][0]
        self.assertIsNone(theirs["edit_seconds_left"])

    def test_nobody_else_can_edit_it(self):
        mid = self.send(self.a, self.b)
        r = self.cb.post("/api/economy/messages/", {"edit_id": mid, "body": "x"}, format="json")
        self.assertEqual(r.status_code, 404)


class Reactions(Base):
    def react(self, c, mid, mood):
        return c.post(f"/api/economy/messages/{mid}/react/", {"mood": mood}, format="json")

    def test_set_change_clear_and_the_same_again_clears(self):
        mid = self.send(self.a, self.b)
        self.assertEqual(self.react(self.cb, mid, "fire").json()["reactions"], {"counts": {"fire": 1}, "mine": "fire"})
        self.react(self.cb, mid, "cozy")
        self.assertEqual(MessageReaction.objects.get(user=self.b).mood, "cozy")
        self.react(self.cb, mid, "cozy")
        self.assertFalse(MessageReaction.objects.exists())

    def test_any_of_the_fifty_works_and_a_made_up_one_is_refused(self):
        mid = self.send(self.a, self.b)
        for k in moods.KEYS:
            self.assertEqual(self.react(self.cb, mid, k).status_code, 200, k)
        self.assertEqual(self.react(self.cb, mid, "vibes").status_code, 400)

    def test_the_author_is_told_on_the_first_reaction_only_and_never_for_their_own(self):
        mid = self.send(self.a, self.b)
        self.react(self.cb, mid, "fire"); self.react(self.cb, mid, "cozy")
        n = Notification.objects.filter(user=self.a, text__contains="reacted")
        self.assertEqual(n.count(), 1)
        self.assertIn("🔥", n.first().text)
        self.react(self.ca, mid, "love")
        self.assertEqual(Notification.objects.filter(user=self.b, text__contains="reacted").count(), 0)

    def test_a_stranger_cannot_react_or_learn_it_exists(self):
        mid = self.send(self.a, self.b)
        self.assertEqual(self.react(self.cx, mid, "fire").status_code, 404)

    def test_the_thread_shows_counts_and_mine(self):
        mid = self.send(self.a, self.b); self.react(self.cb, mid, "fire"); self.react(self.ca, mid, "love")
        m = [m for m in self.cb.get("/api/economy/messages/?with=ann").json()["messages"] if m["id"] == mid][0]
        self.assertEqual(m["reactions"], {"counts": {"fire": 1, "love": 1}, "mine": "fire"})

    def test_the_thread_serves_the_quick_row_and_groups(self):
        d = self.ca.get("/api/economy/messages/?with=ben").json()
        self.assertEqual(d["quick_moods"], list(moods.QUICK))
        self.assertEqual(len(d["moods"]), 50)
        self.assertTrue(all(m["group"] for m in d["moods"]))


class Pins(Base):
    def pin(self, c, mid, on=True):
        return c.post(f"/api/economy/messages/{mid}/pin/", {"pinned": on}, format="json")

    def test_either_person_can_pin_it_shows_for_both_and_the_other_is_told(self):
        mid = self.send(self.a, self.b)
        self.assertTrue(self.pin(self.cb, mid).json()["pinned"])
        self.assertEqual([m["id"] for m in self.ca.get("/api/economy/messages/?with=ben").json()["pinned"]], [mid])
        self.assertEqual(Notification.objects.filter(user=self.a, text__contains="pinned").count(), 1)
        self.assertFalse(self.pin(self.ca, mid, False).json()["pinned"])

    def test_a_conversation_holds_three_and_says_so(self):
        ids = [self.send(self.a, self.b, f"m{i}") for i in range(DM_PIN_MAX + 1)]
        for i in ids[:DM_PIN_MAX]:
            self.assertEqual(self.pin(self.ca, i).status_code, 200)
        r = self.pin(self.ca, ids[-1])
        self.assertEqual(r.status_code, 409)
        self.assertIn("Unpin one first", r.json()["detail"])

    def test_a_stranger_cannot_pin(self):
        self.assertEqual(self.pin(self.cx, self.send(self.a, self.b)).status_code, 404)


class Quoting(Base):
    def test_a_reply_carries_the_quoted_words_and_who_said_them(self):
        first = self.send(self.a, self.b, "are you free friday")
        reply = self.send(self.b, self.a, "yes", reply_to=first)
        m = [m for m in self.ca.get("/api/economy/messages/?with=ben").json()["messages"] if m["id"] == reply][0]
        self.assertEqual((m["reply_to"]["from"], m["reply_to"]["body"]), ("ann", "are you free friday"))

    def test_you_cannot_quote_a_message_from_a_conversation_you_are_not_in(self):
        secret = self.send(self.a, self.b, "private plans")
        r = self.cx.post("/api/economy/messages/", {"to": "ann", "body": "x", "reply_to": secret}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Message.objects.filter(sender=self.x).exists())

    def test_deleting_the_quoted_senders_account_keeps_the_reply(self):
        first = self.send(self.a, self.b, "q")
        reply = self.send(self.b, self.x, "r") if False else self.send(self.b, self.a, "r", reply_to=first)
        Message.objects.filter(pk=first).delete()
        self.assertIsNone(Message.objects.get(pk=reply).reply_to_id)


class Reports(Base):
    def report(self, c, mid, **kw):
        return c.post(f"/api/economy/messages/{mid}/report/", {"reason": "harassment", **kw}, format="json")

    def test_reported_quietly_to_the_same_queue_and_the_sender_is_not_told(self):
        mid = self.send(self.a, self.b, "nasty")
        r = self.report(self.cb, mid, note="threatening")
        self.assertTrue(r.json()["reported"])
        rep = Report.objects.get()
        self.assertEqual((rep.item_id, rep.reason, rep.reporter_id), (f"message:{mid}", "harassment", self.b.id))
        self.assertEqual(Notification.objects.filter(user=self.a).count(), 0)

    def test_reporting_twice_is_one_report(self):
        mid = self.send(self.a, self.b)
        self.report(self.cb, mid); self.report(self.cb, mid)
        self.assertEqual(Report.objects.count(), 1)

    def test_you_cannot_report_your_own_message_or_one_you_are_not_in(self):
        mid = self.send(self.a, self.b)
        self.assertEqual(self.report(self.ca, mid).status_code, 400)
        self.assertEqual(self.report(self.cx, mid).status_code, 404)

    def test_editing_after_a_report_cannot_erase_what_was_said(self):
        mid = self.send(self.a, self.b, "the abusive words")
        self.report(self.cb, mid)
        self.ca.post("/api/economy/messages/", {"edit_id": mid, "body": "sorry"}, format="json")
        self.assertEqual(Message.objects.get(pk=mid).edit_history[0]["body"], "the abusive words")


class SeenAndSent(Base):
    def status_of(self, mid, viewer_client, peer):
        return [m for m in viewer_client.get(f"/api/economy/messages/?with={peer}").json()["messages"] if m["id"] == mid][0]["status"]

    def test_sent_until_they_open_it_then_seen_with_when(self):
        mid = self.send(self.a, self.b)
        self.assertEqual(self.status_of(mid, self.ca, "ben")["state"], "sent")
        self.cb.get("/api/economy/messages/?with=ann")
        s = self.status_of(mid, self.ca, "ben")
        self.assertEqual(s["state"], "seen"); self.assertTrue(s["at"])

    def test_you_only_see_a_status_on_your_own_messages(self):
        mid = self.send(self.a, self.b)
        self.assertIsNone(self.status_of(mid, self.cb, "ann"))

    def test_turning_receipts_off_hides_seen_both_ways(self):
        mid = self.send(self.a, self.b)
        self.cb.post("/api/economy/messages/receipts/", {"on": False}, format="json")
        self.cb.get("/api/economy/messages/?with=ann")
        self.assertEqual(self.status_of(mid, self.ca, "ben")["state"], "sent")       # their reading is hidden
        mid2 = self.send(self.b, self.a); self.ca.get("/api/economy/messages/?with=ben")
        self.assertEqual(self.status_of(mid2, self.cb, "ann")["state"], "sent")      # and so is the view of theirs
        self.cb.post("/api/economy/messages/receipts/", {"on": True}, format="json")
        self.assertEqual(self.status_of(mid, self.ca, "ben")["state"], "seen")

    def test_the_setting_is_readable_and_defaults_on(self):
        self.assertTrue(self.ca.get("/api/economy/messages/receipts/").json()["on"])


class ThreadCostIsFlat(Base):
    def queries(self, n):
        for i in range(n):
            mid = self.send(self.a if i % 2 else self.b, self.b if i % 2 else self.a, f"m{i}")
            MessageReaction.objects.get_or_create(message_id=mid, user=self.b, defaults={"mood": "fire"})
        with CaptureQueriesContext(connection) as ctx:
            self.ca.get("/api/economy/messages/?with=ben")
        return len(ctx)

    def test_a_long_thread_costs_the_same_queries_as_a_short_one(self):
        short = self.queries(3)
        long = self.queries(30)
        self.assertLessEqual(long, short + 1, (short, long))
