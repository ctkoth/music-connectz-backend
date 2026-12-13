"""Parcel Primate wave 3: sequences — StatZ's, only people who follow after it is on, once each for life, every step
rechecked, at most once, stoppable by the person who gets it, counts and never names."""
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.economy import parcel_sequences as ps
from apps.economy.models import (
    Block, Follow, Membership, Message, Notification, ParcelSequence, ParcelSequenceRun, Profile, UserPreferences,
    membership_for,
)

User = get_user_model()
STEPS = [{"day": 0, "subject": "Welcome", "body": "Glad you're here."},
         {"day": 3, "subject": "Three days in", "body": "Heard the single yet? https://example.com/x"}]


def tier(u, t):
    membership_for(u)
    Membership.objects.filter(user=u).update(tier=t)


class Base(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("seq_owner", "o@e.com", "pw12345!")
        tier(self.owner, "statz")
        self.c = APIClient(); self.c.force_authenticate(self.owner)
        self.url = "/api/economy/parcel/sequences/"

    def person(self, name, **kw):
        return User.objects.create_user(name, f"{name}@e.com", "pw12345!", **kw)

    def make(self, steps=STEPS, **kw):
        r = self.c.post(self.url, {"name": "Welcome", "steps": steps, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["sequences"][-1]

    def on(self, seq, on=True):
        r = self.c.patch(f"{self.url}{seq['id']}/", {"enabled": on}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def follow(self, who, ago=timedelta(0)):
        f = Follow.objects.create(follower=who, following=self.owner)
        Follow.objects.filter(id=f.id).update(created_at=timezone.now() - ago)
        return f

    def dms(self, who):
        return list(Message.objects.filter(sender=self.owner, recipient=who))


class MakingTests(Base):
    def test_a_new_one_is_off_and_says_so(self):
        s = self.make()
        self.assertEqual(s["state"], "off")
        self.assertEqual(s["channels"], ["message"])

    def test_days_must_climb_and_stay_in_range(self):
        for steps in ([], [{"day": 3, "subject": "a", "body": ""}, {"day": 3, "subject": "b", "body": ""}],
                      [{"day": 61, "subject": "a", "body": ""}], [{"day": 0, "subject": "", "body": "x"}],
                      [{"day": 0, "subject": str(i), "body": ""} for i in range(4)]):
            r = self.c.post(self.url, {"name": "x", "steps": steps}, format="json")
            self.assertEqual(r.status_code, 400, steps)

    def test_a_trigger_outside_the_list_is_refused(self):
        r = self.c.post(self.url, {"name": "x", "steps": STEPS, "trigger": "everyone"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_somebody_without_statz_cannot_make_or_turn_one_on(self):
        free = self.person("seq_free")
        c = APIClient(); c.force_authenticate(free)
        r = c.post(self.url, {"name": "x", "steps": STEPS}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("StatZ", r.data["detail"])
        row = ParcelSequence.objects.create(user=free, name="kept", steps=STEPS, channels=["message"])
        self.assertEqual(c.patch(f"{self.url}{row.id}/", {"enabled": True}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"{self.url}{row.id}/").status_code, 200)

    def test_it_is_mine_alone(self):
        s = self.make()
        other = APIClient(); other.force_authenticate(self.person("seq_other"))
        self.assertEqual(other.patch(f"{self.url}{s['id']}/", {"enabled": True}, format="json").status_code, 404)
        self.assertEqual(other.delete(f"{self.url}{s['id']}/").status_code, 404)

    def test_the_count_is_bounded(self):
        for _ in range(ps.MAX_SEQUENCES):
            ParcelSequence.objects.create(user=self.owner, name="n", steps=STEPS, channels=["message"])
        r = self.c.post(self.url, {"name": "x", "steps": STEPS}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_the_preview_is_the_sends_own_text(self):
        r = self.c.post(self.url + "preview/", {"steps": STEPS, "channels": ["message", "email"]}, format="json")
        self.assertEqual(r.status_code, 200)
        first = r.data["steps"][0]
        self.assertTrue(first["message"].startswith("📣 Welcome"))
        self.assertIn("Stop these messages", first["message"])
        self.assertIn("campaign email", first["email"]["text"])


class WhoItReachesTests(Base):
    def test_only_people_who_follow_after_it_is_turned_on(self):
        old = self.person("seq_old"); self.follow(old, ago=timedelta(days=30))
        s = self.make(); self.on(s)
        new = self.person("seq_new"); self.follow(new)
        ps.sweep()
        self.assertEqual(len(self.dms(new)), 1)
        self.assertEqual(self.dms(old), [])

    def test_turning_it_off_and_on_moves_the_line(self):
        s = self.make(); self.on(s)
        self.on(s, False)
        gap = self.person("seq_gap"); self.follow(gap)
        self.on(s)
        ps.sweep()
        self.assertEqual(self.dms(gap), [])

    def test_nothing_goes_while_it_is_off(self):
        self.make()
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        self.assertEqual(Message.objects.count(), 0)

    def test_once_for_life(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        Follow.objects.filter(follower=p).delete()
        self.follow(p)
        ps.sweep(); ps.sweep()
        self.assertEqual(ParcelSequenceRun.objects.filter(recipient=p).count(), 1)
        self.assertEqual(len(self.dms(p)), 1)

    def test_the_first_step_goes_now_and_the_second_waits_its_days(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        self.assertEqual(len(self.dms(p)), 1)
        ps.sweep()
        self.assertEqual(len(self.dms(p)), 1)
        ps.sweep(now=timezone.now() + timedelta(days=3, minutes=1))
        self.assertEqual(len(self.dms(p)), 2)
        run = ParcelSequenceRun.objects.get(recipient=p)
        self.assertEqual(run.state, "done")
        self.assertEqual(run.sent, [0, 1])

    def test_it_is_at_most_once_even_if_swept_twice_at_once(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.enroll(ParcelSequence.objects.get(id=s["id"]))
        seq = ParcelSequence.objects.get(id=s["id"])
        ps.process(seq); ps.process(seq)
        self.assertEqual(len(self.dms(p)), 1)

    def test_the_dm_says_how_to_stop_and_notifies(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        self.assertIn("Stop these messages", self.dms(p)[0].body)
        self.assertTrue(Notification.objects.filter(user=p, text__contains="Welcome").exists())


class EveryStepIsRecheckedTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make(); self.on(self.s)
        self.p = self.person("seq_p"); self.follow(self.p)
        ps.sweep()
        self.later = timezone.now() + timedelta(days=3, minutes=1)

    def reason(self):
        return ParcelSequenceRun.objects.get(recipient=self.p).stop_reason

    def test_unfollowing_stops_it(self):
        Follow.objects.filter(follower=self.p).delete()
        ps.sweep(now=self.later)
        self.assertEqual(self.reason(), "unfollowed"); self.assertEqual(len(self.dms(self.p)), 1)

    def test_a_block_either_way_stops_it(self):
        Block.objects.create(blocker=self.p, blocked=self.owner)
        ps.sweep(now=self.later)
        self.assertEqual(self.reason(), "blocked"); self.assertEqual(len(self.dms(self.p)), 1)

    def test_the_age_wall_stops_it(self):
        Profile.objects.update_or_create(user=self.p, defaults={"birthday": (timezone.now() - timedelta(days=365 * 14)).date()})
        ps.sweep(now=self.later)
        self.assertEqual(self.reason(), "age")

    def test_a_step_that_is_very_late_is_not_sent(self):
        ps.sweep(now=timezone.now() + timedelta(days=10))
        self.assertEqual(self.reason(), "lapsed"); self.assertEqual(len(self.dms(self.p)), 1)

    def test_somebody_without_statz_rests_and_nothing_goes(self):
        tier(self.owner, "free")
        ps.sweep(now=self.later)
        self.assertEqual(len(self.dms(self.p)), 1)
        self.assertEqual(ParcelSequenceRun.objects.get(recipient=self.p).state, "active")
        r = self.c.get(self.url)
        self.assertEqual(r.data["sequences"][0]["state"], "resting")
        tier(self.owner, "statz")
        ps.sweep(now=self.later)
        self.assertEqual(len(self.dms(self.p)), 2)

    def test_pausing_stops_steps_and_keeps_the_run(self):
        self.on(self.s, False)
        ps.sweep(now=self.later)
        self.assertEqual(len(self.dms(self.p)), 1)


class StoppingTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make(); self.on(self.s)
        self.p = self.person("seq_p"); self.follow(self.p)
        ps.sweep()
        self.token = ps.signing.dumps({"r": ParcelSequenceRun.objects.get(recipient=self.p).id}, salt=ps._STOP_SALT)

    def test_a_visit_changes_nothing_and_a_press_stops_it(self):
        anon = APIClient()
        r = anon.get(f"/api/economy/parcel/sequences/stop/?t={self.token}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ParcelSequenceRun.objects.get(recipient=self.p).state, "active")
        anon.post("/api/economy/parcel/sequences/stop/", {"t": self.token}, format="multipart")
        run = ParcelSequenceRun.objects.get(recipient=self.p)
        self.assertEqual((run.state, run.stop_reason), ("stopped", "asked"))
        ps.sweep(now=timezone.now() + timedelta(days=3, minutes=1))
        self.assertEqual(len(self.dms(self.p)), 1)

    def test_a_bad_token_is_just_invalid(self):
        self.assertEqual(APIClient().get("/api/economy/parcel/sequences/stop/?t=nope").status_code, 400)
        self.assertEqual(APIClient().post("/api/economy/parcel/sequences/stop/", {"t": "nope"}).status_code, 400)


@override_settings(EMAIL_HOST="smtp.test", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailTests(Base):
    def test_email_goes_only_to_people_who_asked(self):
        s = self.make(channels=["email"]); self.on(s)
        yes, no = self.person("seq_yes"), self.person("seq_no")
        UserPreferences.objects.update_or_create(user=yes, defaults={"campaign_email": True, "notifications_enabled": True})
        self.follow(yes); self.follow(no)
        ps.sweep()
        self.assertEqual([m.to for m in mail.outbox], [[yes.email]])
        self.assertIn("List-Unsubscribe", mail.outbox[0].extra_headers)
        self.assertEqual(self.dms(yes), [])
        self.assertEqual(ParcelSequenceRun.objects.get(recipient=no).sent, [])


class CountsTests(Base):
    def test_counts_not_names_and_only_what_went(self):
        s = self.make(); self.on(s)
        a, b = self.person("seq_a"), self.person("seq_b")
        self.follow(a); self.follow(b)
        ps.sweep()
        Follow.objects.filter(follower=b).delete()
        ps.sweep(now=timezone.now() + timedelta(days=3, minutes=1))
        r = self.c.get(self.url)
        st = r.data["sequences"][0]["stats"]
        self.assertEqual((st["enrolled"], st["done"], st["stopped_total"]), (2, 1, 1))
        self.assertEqual(st["sent"], {"0": 2, "1": 1})
        self.assertEqual(st["stopped_why"][0]["key"], "unfollowed")
        text = str(r.data)
        self.assertNotIn("seq_a", text); self.assertNotIn("seq_b", text)

    def test_editing_the_steps_retimes_whoever_is_waiting(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        new = [{"day": 0, "subject": "Welcome", "body": "x"}, {"day": 7, "subject": "A week", "body": "y"}]
        self.c.patch(f"{self.url}{s['id']}/", {"steps": new}, format="json")
        run = ParcelSequenceRun.objects.get(recipient=p)
        self.assertEqual(run.next_at, run.joined_at + timedelta(days=7))

    def test_shortening_the_steps_finishes_whoever_has_nothing_left(self):
        s = self.make(); self.on(s)
        p = self.person("seq_p"); self.follow(p)
        ps.sweep()
        self.c.patch(f"{self.url}{s['id']}/", {"steps": STEPS[:1]}, format="json")
        self.assertEqual(ParcelSequenceRun.objects.get(recipient=p).state, "done")


class ShapeTests(APITestCase):
    def test_it_spends_nothing(self):
        src = Path(ps.__file__).read_text()
        for name in ("spend_spinaz", "charge_ai_usage", "award_spinaz", "award_energy", "_bill"):
            self.assertNotIn(name, src)

    def test_the_sample_covers_it(self):
        from apps.economy.statz_trial import DRIVERS, FEATURES
        self.assertIn("parcel_sequences", {f["key"] for f in FEATURES})
        self.assertIn("parcel_sequences", next(d for d in DRIVERS if d["key"] == "parcel_sequences")["modules"])

    def test_the_command_runs(self):
        call_command("run_parcel_sequences", stdout=open("/dev/null", "w"))

    def test_it_is_on_the_hourly_cron(self):
        self.assertIn("run_parcel_sequences", (Path(__file__).resolve().parents[2] / "render.yaml").read_text())

    def test_the_trigger_list_is_closed_and_the_sample_tab_is_real(self):
        self.assertEqual([t["key"] for t in ps.TRIGGERS], ["new_follower"])
