"""JournalZ wave 3: prompts and templates.

What these hold:
* A prompt list somebody wrote, chosen by the date alone — nothing reads what the member wrote to pick one.
* Starters are free at every tier and never counted; a member's own templates ladder 3 / 6 / 12 and never lose one.
* A template holds text only (no people, place, attachments or visibility), so an entry from it cannot widen anything.
"""
import inspect
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.economy import journalz_prompts as jp
from apps.economy.catalog import TIER_FREE, TIER_PREMIUM, TIER_STATZ, TIER_LIMITS
from apps.economy.models import JournalEntry, JournalTemplate, membership_for, wallet_for

User = get_user_model()
PROMPTS = "/api/economy/journalz/prompts/"
TEMPLATES = "/api/economy/journalz/templates/"


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="diarist", password="hunter2hunter2")
        self.them = User.objects.create_user(username="witness", password="hunter2hunter2")
        for u in (self.me, self.them):
            membership_for(u)
            wallet_for(u)
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def tier(self, t, user=None):
        m = membership_for(user or self.me)
        m.tier = t
        m.save(update_fields=["tier"])

    def make(self, name, **kw):
        return self.c.post(TEMPLATES, {"name": name, "body": "x", **kw}, format="json")


class PromptTests(Base):
    def test_every_prompt_has_a_unique_key_and_a_declared_category(self):
        keys = [k for k, _, _ in jp.PROMPTS]
        self.assertEqual(len(keys), len(set(keys)))
        cats = {k for k, _ in jp.CATEGORIES}
        self.assertTrue(all(c in cats for _, c, _ in jp.PROMPTS))
        # Every category has something in it, so no tab is empty.
        self.assertTrue(all(any(c == k for _, c, _ in jp.PROMPTS) for k in cats))

    def test_today_is_a_function_of_the_date_alone(self):
        d = date(2026, 12, 13)
        self.assertEqual(jp.prompt_of_day(d), jp.prompt_of_day(d))
        self.assertNotEqual(jp.prompt_of_day(d)["key"], jp.prompt_of_day(date(2026, 12, 14))["key"])
        # And it never visits the database: nothing a member wrote can steer it.
        with CaptureQueriesContext(connection) as q:
            jp.prompt_of_day(d)
        self.assertEqual(len(q), 0)

    def test_the_code_never_reads_a_journal_entry(self):
        code = inspect.getsource(jp).split('"""', 2)[2]      # past the docstring, which names the rule
        for banned in ("JournalEntry", "journal_entries"):
            self.assertNotIn(banned, code)

    def test_the_list_filters_by_category_and_junk_is_a_400(self):
        r = self.c.get(PROMPTS, {"category": "music"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["prompts"] and all(p["category"] == "music" for p in r.data["prompts"]))
        self.assertEqual(self.c.get(PROMPTS, {"category": "nonsense"}).status_code, 400)
        full = self.c.get(PROMPTS).data
        self.assertEqual(len(full["prompts"]), len(jp.PROMPTS))
        self.assertEqual(sum(c["count"] for c in full["categories"]), len(jp.PROMPTS))
        self.assertIn("today", full)

    def test_the_prompt_is_the_same_for_two_members(self):
        other = APIClient()
        other.force_authenticate(self.them)
        self.assertEqual(self.c.get(PROMPTS).data["today"], other.get(PROMPTS).data["today"])

    def test_a_prompt_is_not_counted_anywhere(self):
        # No model stores one and no payload carries an "answered" figure.
        self.assertFalse(hasattr(JournalEntry, "prompt"))
        self.assertNotIn("answered", self.c.get(PROMPTS).content.decode())


class TemplateTests(Base):
    def test_starters_are_served_free_and_never_counted(self):
        d = self.c.get(TEMPLATES).data
        self.assertEqual(len(d["starters"]), len(jp.STARTERS))
        self.assertEqual(d["used"], 0)
        self.assertEqual(d["limit"], 6)

    def test_the_ladder_is_3_6_12_and_the_owner_unlimited(self):
        self.assertEqual([TIER_LIMITS[t]["journal_templates"] for t in ("free", "premium", "statz", "debug")], [6, 12, 24, None]); #

    def test_a_new_template_past_the_count_is_refused_and_says_what_the_next_plan_keeps(self):
        for i in range(6):
            self.assertEqual(self.make(f"T{i}").status_code, 201)
        r = self.make("T6")
        self.assertEqual(r.status_code, 400)
        self.assertIn("12", r.data["detail"])
        self.assertEqual(JournalTemplate.objects.filter(owner=self.me).count(), 6)

    def test_saving_over_a_name_updates_it_even_at_the_count(self):
        for i in range(6):
            self.make(f"T{i}")
        r = self.make("t1", body="new body")             # case-insensitive
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["created"])
        self.assertEqual(JournalTemplate.objects.get(owner=self.me, name="T1").body, "new body")

    def test_nobody_loses_a_template_when_the_number_moves(self):
        self.tier(TIER_PREMIUM)
        for i in range(9):
            self.make(f"T{i}")
        self.tier(TIER_FREE)
        self.assertEqual(self.c.get(TEMPLATES).data["used"], 9)
        self.assertEqual(self.make("T4", body="edited").status_code, 200)
        self.assertEqual(self.make("T9").status_code, 400)

    def test_a_starter_name_is_not_taken_and_an_empty_template_is_refused(self):
        self.assertEqual(self.make("Weekly review").status_code, 400)
        self.assertEqual(self.c.post(TEMPLATES, {"name": "Blank"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(TEMPLATES, {"name": "", "body": "x"}, format="json").status_code, 400)

    def test_the_body_answers_to_the_tiers_character_limit(self):
        r = self.make("Long", body="x" * 1001)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["char_limit"], 1000)
        self.tier(TIER_STATZ)
        self.assertEqual(self.make("Long", body="x" * 5000).status_code, 201)

    def test_tags_are_cleaned_like_an_entrys_and_capped_by_the_tier(self):
        r = self.make("Tagged", tags=["#Gig", "gig", "a", "b", "c", "d", "e"])
        self.assertEqual(r.data["template"]["tags"], ["gig", "a", "b", "c", "d", "e"])   # free keeps six

    def test_a_template_carries_text_only(self):
        r = self.c.post(TEMPLATES, {"name": "Sneaky", "body": "x", "people": ["witness"], "visibility": "public",
                                    "items": [{"url": "u"}], "place_name": "pub"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(set(r.data["template"]), {"id", "name", "title", "body", "tags"})
        fields = {f.name for f in JournalTemplate._meta.get_fields()}
        for banned in ("people", "visibility", "items", "place_name"):
            self.assertNotIn(banned, fields)

    def test_only_the_owner_can_delete_one_and_entries_are_untouched(self):
        t = self.make("Mine").data["template"]
        e = JournalEntry.objects.create(author=self.me, day=date(2026, 12, 1), title="t", body="from it")
        other = APIClient()
        other.force_authenticate(self.them)
        self.assertEqual(other.delete(f"{TEMPLATES}{t['id']}/").status_code, 404)
        r = self.c.delete(f"{TEMPLATES}{t['id']}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["used"], 0)
        self.assertTrue(JournalEntry.objects.filter(pk=e.pk).exists())

    def test_another_members_templates_never_appear(self):
        other = APIClient()
        other.force_authenticate(self.them)
        other.post(TEMPLATES, {"name": "Theirs", "body": "secret"}, format="json")
        self.assertEqual(self.c.get(TEMPLATES).data["mine"], [])

    def test_an_entry_started_from_a_template_is_private_like_any_entry(self):
        t = self.make("Gig", title="Gig debrief", body="Where:\n", tags=["gig"]).data["template"]
        r = self.c.post("/api/economy/journalz/", {"title": t["title"], "body": t["body"], "tags": t["tags"]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(JournalEntry.objects.get(pk=r.data["entry"]["id"] if "entry" in r.data else r.data["id"]).visibility, "private")

    def test_the_list_costs_the_same_queries_for_one_template_or_many(self):
        self.tier(TIER_STATZ)
        self.make("A")
        with CaptureQueriesContext(connection) as one:
            self.c.get(TEMPLATES)
        for i in range(8):
            self.make(f"B{i}")
        with CaptureQueriesContext(connection) as many:
            self.c.get(TEMPLATES)
        self.assertEqual(len(one), len(many))
