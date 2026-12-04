"""Parcel Primate wave 5: results over a window and a file of them. Counts of people, never who; free."""
import csv
import io
import json
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.economy import parcel as P
from apps.economy.models import (
    Follow, Membership, ParcelCampaign, ParcelClick, ParcelGroup, ParcelLink, membership_for,
)

User = get_user_model()
REPORT = "/api/economy/parcel/report/"
EXPORT = "/api/economy/parcel/export/"


def tier(u, t):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=t)


class Base(APITestCase):
    def setUp(self):
        self.me = User.objects.create_user("w5_owner", "o@e.com", "pw12345!")
        tier(self.me, "statz")
        self.c = APIClient(); self.c.force_authenticate(self.me)
        self.n = 0

    def person(self):
        self.n += 1
        return User.objects.create_user(f"w5_p{self.n}", f"p{self.n}@e.com", "pw12345!")

    def campaign(self, ago=timedelta(days=1), subject="Hi", reached=40, clickers=10, link="https://x.example/a",
                 channels=("message",), audience="followers", user=None, **kw):
        user = user or self.me
        c = ParcelCampaign.objects.create(
            sender=user, subject=subject, body="b", audience=audience, channels=list(channels), recipients=reached,
            messaged=reached if "message" in channels else 0, emailed=0, status="sent",
            sent_at=timezone.now() - ago, **kw)
        if link:
            l = ParcelLink.objects.create(campaign=c, idx=0, url=link)
            for _ in range(clickers):
                ParcelClick.objects.create(link=l, recipient=self.person(), via="message")
        return c


class WindowTests(Base):
    def test_the_window_is_a_closed_list_and_junk_is_the_default(self):
        self.assertEqual(self.c.get(REPORT).data["days"], 30)
        self.assertEqual(self.c.get(REPORT + "?days=9999").data["days"], 30)
        self.assertEqual(self.c.get(REPORT + "?days=abc").data["days"], 30)
        self.assertEqual(self.c.get(REPORT + "?days=7").data["days"], 7)
        self.assertEqual(self.c.get(REPORT + "?days=90").data["days"], 90)

    def test_a_campaign_outside_the_window_is_not_in_it(self):
        self.campaign(ago=timedelta(days=3), subject="in")
        self.campaign(ago=timedelta(days=20), subject="out")
        r7 = self.c.get(REPORT + "?days=7").data
        r30 = self.c.get(REPORT + "?days=30").data
        self.assertEqual([x["subject"] for x in r7["campaigns"]], ["in"])
        self.assertEqual(r30["totals"]["campaigns"], 2)
        self.assertEqual(self.c.get(REPORT + "?days=all").data["totals"]["campaigns"], 2)

    def test_drafts_and_scheduled_are_not_results(self):
        ParcelCampaign.objects.create(sender=self.me, subject="d", body="b", audience="followers", status="draft")
        ParcelCampaign.objects.create(sender=self.me, subject="s", body="b", audience="followers",
                                      status="scheduled", send_at=timezone.now() + timedelta(days=1))
        self.assertEqual(self.c.get(REPORT).data["totals"]["campaigns"], 0)


class CountsTests(Base):
    def test_people_clicked_over_people_reached(self):
        self.campaign(reached=40, clickers=10)
        t = self.c.get(REPORT).data["totals"]
        self.assertEqual((t["reached"], t["clicked"], t["pct"]), (40, 10, 25.0))

    def test_no_link_means_no_percentage_not_zero(self):
        self.campaign(reached=40, link=None, subject="plain")
        r = self.c.get(REPORT).data
        row = r["campaigns"][0]
        self.assertIsNone(row["pct"])
        self.assertFalse(row["tracked"])
        self.assertIsNone(r["totals"]["pct"])

    def test_nobody_reached_is_none_not_zero(self):
        self.campaign(reached=0, clickers=0, subject="empty")
        self.assertIsNone(self.c.get(REPORT).data["campaigns"][0]["pct"])

    def test_a_link_nobody_clicked_is_a_real_zero(self):
        self.campaign(reached=40, clickers=0)
        row = self.c.get(REPORT).data["campaigns"][0]
        self.assertEqual((row["tracked"], row["clicked"], row["pct"]), (True, 0, 0.0))

    def test_a_person_who_clicked_twice_is_one_person_in_the_distinct_count(self):
        a = self.campaign(subject="a", clickers=0, reached=40)
        b = self.campaign(subject="b", clickers=0, reached=40)
        p = self.person()
        for c in (a, b):
            ParcelClick.objects.create(link=c.links.first(), recipient=p, via="message")
        t = self.c.get(REPORT).data["totals"]
        self.assertEqual((t["clicked"], t["distinct_clicked"]), (2, 1))

    def test_email_only_campaign_reaches_the_people_emailed(self):
        c = self.campaign(reached=0, channels=("email",), clickers=0)
        ParcelCampaign.objects.filter(id=c.id).update(emailed=12, recipients=40)
        self.assertEqual(self.c.get(REPORT).data["campaigns"][0]["reached"], 12)

    def test_the_report_never_names_a_person(self):
        self.campaign()
        text = json.dumps(self.c.get(REPORT).data, default=str)
        for u in User.objects.exclude(id=self.me.id):
            self.assertNotIn(u.username, text)
            self.assertNotIn(u.email, text)

    def test_only_my_campaigns(self):
        other = User.objects.create_user("w5_other", "x@e.com", "pw12345!")
        self.campaign(user=other, subject="theirs")
        self.assertEqual(self.c.get(REPORT).data["totals"]["campaigns"], 0)
        self.assertNotIn("theirs", self.c.get(EXPORT).data["text"])

    def test_a_group_audience_is_named_and_a_deleted_one_says_so(self):
        g = ParcelGroup.objects.create(user=self.me, name="Superfans")
        self.campaign(audience=f"group:{g.id}", subject="g1")
        self.campaign(audience="group:999999", subject="g2")
        rows = {r["subject"]: r["audience_label"] for r in self.c.get(REPORT).data["campaigns"]}
        self.assertEqual(rows["g1"], "Group: Superfans")
        self.assertEqual(rows["g2"], "A group (since deleted)")


class BestTests(Base):
    def test_best_needs_enough_people_behind_it(self):
        self.campaign(reached=10, clickers=9, subject="tiny")
        self.assertIsNone(self.c.get(REPORT).data["best"])
        self.campaign(reached=P.BEST_MIN_REACHED, clickers=6, subject="big")
        b = self.c.get(REPORT).data["best"]
        self.assertEqual(b["subject"], "big")
        self.assertIn("6 of 30", b["line"])

    def test_best_is_the_highest_rate_and_says_it_is_not_a_judgement(self):
        self.campaign(reached=40, clickers=4, subject="low")
        self.campaign(reached=40, clickers=20, subject="high")
        r = self.c.get(REPORT).data
        self.assertEqual(r["best"]["subject"], "high")
        self.assertIn("not which was best written", r["best_note"])


class BucketsTests(Base):
    def test_a_week_is_seven_days_and_quiet_days_are_present(self):
        self.campaign(ago=timedelta(minutes=5), subject="today")
        r = self.c.get(REPORT + "?days=7").data
        self.assertEqual((r["unit"], len(r["buckets"])), ("day", 7))
        self.assertEqual(r["buckets"][-1]["campaigns"], 1)
        self.assertEqual(sum(b["campaigns"] for b in r["buckets"]), 1)

    def test_thirty_days_is_weekly_and_buckets_add_up(self):
        for d in (1, 9, 16, 27):
            self.campaign(ago=timedelta(days=d), subject=f"d{d}")
        r = self.c.get(REPORT + "?days=30").data
        self.assertEqual((r["unit"], len(r["buckets"])), ("week", 5))
        self.assertEqual(sum(b["campaigns"] for b in r["buckets"]), 4)
        self.assertEqual(sum(b["clicked"] for b in r["buckets"]), r["totals"]["clicked"])

    def test_all_time_has_no_buckets(self):
        self.campaign()
        self.assertNotIn("buckets", self.c.get(REPORT + "?days=all").data)


class FollowerAndSequenceTests(Base):
    def test_followers_gained_in_the_window_and_no_net_claim(self):
        a = self.person(); b = self.person()
        Follow.objects.create(follower=a, following=self.me)
        old = Follow.objects.create(follower=b, following=self.me)
        Follow.objects.filter(id=old.id).update(created_at=timezone.now() - timedelta(days=60))
        f = self.c.get(REPORT + "?days=30").data["followers"]
        self.assertEqual((f["now"], f["gained"]), (2, 1))
        self.assertIn("not recorded", f["note"])
        self.assertIsNone(self.c.get(REPORT + "?days=all").data["followers"]["gained"])

    def test_sequences_are_counted_all_time(self):
        s = self.c.get(REPORT).data["sequences"]
        self.assertEqual((s["count"], s["enrolled"], s["sent"]), (0, 0, 0))
        self.assertIn("All time", s["note"])


class ExportTests(Base):
    def test_csv_carries_one_row_per_campaign_and_counts_only(self):
        self.campaign(subject="Launch", reached=40, clickers=10)
        r = self.c.get(EXPORT + "?file=csv").data
        self.assertEqual(r["content_type"], "text/csv")
        self.assertTrue(r["filename"].startswith("parcel-primate-30d-") and r["filename"].endswith(".csv"))
        rows = list(csv.DictReader(io.StringIO(r["text"])))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["subject"], rows[0]["reached"], rows[0]["people_clicked"], rows[0]["click_pct"]),
                         ("Launch", "40", "10", "25.0"))
        self.assertIn("https://x.example/a (10)", rows[0]["links"])
        for u in User.objects.exclude(id=self.me.id):
            self.assertNotIn(u.username, r["text"])
            self.assertNotIn(u.email, r["text"])

    def test_a_subject_that_would_run_as_a_formula_is_made_a_literal(self):
        self.campaign(subject='=HYPERLINK("http://evil","x")')
        self.campaign(subject="+cmd|calc", link=None)
        self.campaign(subject="@SUM(A1)", link=None)
        rows = list(csv.DictReader(io.StringIO(self.c.get(EXPORT).data["text"])))
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertTrue(r["subject"].startswith("'"), r["subject"])

    def test_untracked_campaign_leaves_the_click_cells_blank_not_zero(self):
        self.campaign(link=None, subject="plain")
        row = list(csv.DictReader(io.StringIO(self.c.get(EXPORT).data["text"])))[0]
        self.assertEqual((row["people_clicked"], row["click_pct"]), ("", ""))

    def test_json_is_the_same_rows(self):
        self.campaign(subject="J")
        r = self.c.get(EXPORT + "?file=json&days=all").data
        self.assertEqual(r["content_type"], "application/json")
        self.assertIn("-all-", r["filename"])
        self.assertEqual(json.loads(r["text"])[0]["subject"], "J")

    def test_unknown_format_is_refused(self):
        self.assertEqual(self.c.get(EXPORT + "?file=pdf").status_code, 400)

    def test_the_export_is_not_capped_at_the_screens_fifty(self):
        ParcelCampaign.objects.bulk_create([
            ParcelCampaign(sender=self.me, subject=f"s{i}", body="b", audience="followers", status="sent",
                           sent_at=timezone.now() - timedelta(hours=i + 1))
            for i in range(P.REPORT_CAMPAIGN_CAP + 5)])
        rep = self.c.get(REPORT).data
        self.assertEqual((len(rep["campaigns"]), rep["more"]), (P.REPORT_CAMPAIGN_CAP, 5))
        self.assertEqual(self.c.get(EXPORT).data["count"], P.REPORT_CAMPAIGN_CAP + 5)

    def test_signed_out_is_refused(self):
        self.assertIn(APIClient().get(REPORT).status_code, (401, 403))
        self.assertIn(APIClient().get(EXPORT).status_code, (401, 403))


class FreeAndOpensTests(Base):
    def test_reading_costs_nothing_and_says_so(self):
        from apps.economy.models import wallet_for
        w = wallet_for(self.me)
        before = (w.spinaz, w.energy)
        r = self.c.get(REPORT).data
        self.c.get(EXPORT)
        w.refresh_from_db()
        self.assertEqual((w.spinaz, w.energy), before)
        self.assertIn("Free", r["cost"])

    def test_each_row_opens_back_in_parcel(self):
        self.campaign()
        self.assertEqual(self.c.get(REPORT).data["campaigns"][0]["open_in"]["tab"], "parcel")

    def test_the_new_code_spends_nothing_and_writes_nothing(self):
        src = Path(P.__file__).read_text()
        block = src[src.index("# ---- Wave 5"):src.index("class ParcelClickView")]
        for name in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "_bill(", "spend_energy",
                     ".create(", ".delete(", ".update(", ".save("):
            self.assertNotIn(name, block)
