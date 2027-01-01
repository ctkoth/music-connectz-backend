"""Somebody always answers: who is asked, who isn't, when the owner hears, and what brings a new member back."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import models as E
from apps.economy import push, unanswered as A

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.now = timezone.now().replace(hour=17, minute=0)         # noon in New York: nobody's quiet hours
        self.boss = User.objects.create_superuser(username="boss", password="hunter2hunter2", email="boss@x.test")
        self.new = self.member("newbie", days=0)
        self.all = [self.member(f"m{i}") for i in range(8)]

    def member(self, name, days=90, seen=1, skills=()):
        u = User.objects.create_user(username=name, password="hunter2hunter2", email=f"{name}@x.test")
        User.objects.filter(pk=u.pk).update(date_joined=self.now - timedelta(days=days, hours=2))
        u.refresh_from_db()
        m = E.membership_for(u)
        E.Membership.objects.filter(pk=m.pk).update(last_seen=self.now - timedelta(hours=seen))
        p = E.profile_for(u)
        p.personas = [{"name": "Independent Artist", "skills": [{"name": s} for s in skills]}] if skills else []
        p.save()
        return u

    def post(self, who=None, ago=0, **more):
        p = E.Post.objects.create(author=who or self.new, title=more.pop("title", "My verse"), **more)
        p.created_at = self.now - timedelta(hours=ago)
        p.save(update_fields=["created_at"])
        return p

    def run_at(self, hours=0):
        return A.run_due(self.now + timedelta(hours=hours))

    def asked(self, key=None):
        q = E.Notification.objects.filter(kind="ask").exclude(user=self.boss)
        return [n.user.username for n in (q.filter(item_id=key) if key else q)]

    def stamp(self, hours=0):
        """Notices are stamped by the real clock; put the latest ones where this test's clock is."""
        E.Notification.objects.filter(kind="ask", created_at__gte=timezone.now() - timedelta(minutes=5)).update(
            created_at=self.now + timedelta(hours=hours))

    def get(self, who, path):
        c = APIClient()
        c.force_authenticate(who)
        return c.get("/api/economy/answers/" + path)


class AskingTests(Base):
    def test_three_are_asked_once_then_three_others_and_no_more(self):
        p = self.post()
        self.assertEqual(self.run_at()["asked"], 3)
        self.stamp()
        self.assertEqual(self.run_at(1)["asked"], 0)
        self.assertEqual(self.run_at(7)["asked"], 3)
        self.assertEqual(len(set(self.asked(f"post:{p.pk}"))), 6)
        self.stamp(7)
        self.assertEqual(self.run_at(50)["asked"], 0)
        self.assertEqual(E.AskWatch.objects.get().asked, 6)

    def test_the_same_skill_comes_first_and_is_said(self):
        rapper = self.member("rapper", seen=200, skills=["Rapper"])
        self.post(skills_used=[{"name": "Rapper"}])
        self.run_at()
        self.assertIn("rapper", self.asked())
        said = E.Notification.objects.get(user=rapper, kind="ask").text
        self.assertIn("You do this too", said)
        self.assertNotIn("You do this too", E.Notification.objects.filter(kind="ask").exclude(user=rapper)[0].text)

    def test_a_job_only_goes_to_who_can_do_it(self):
        self.member("drummer", skills=["Drums"])
        o = E.Opportunity.objects.create(owner=self.new, title="Drums on a ballad", skill="drumz" if "drumz" in _keys() else "drums", pay="free",
                                         up_since=self.now)
        E.Opportunity.objects.filter(pk=o.pk).update(created_at=self.now)
        self.run_at()
        self.assertEqual(self.asked(), ["drummer"])

    def test_who_is_never_asked(self):
        for u in self.all[4:]:
            E.Membership.objects.filter(user=u).update(last_seen=self.now - timedelta(days=40))
        teen, blocker, muted, quiet = self.all[:4]
        E.Profile.objects.filter(user=teen).update(birthday=(self.now - timedelta(days=15 * 365)).date())
        E.Block.objects.create(blocker=blocker, blocked=self.new)
        E.UserPreferences.objects.update_or_create(user=muted, defaults={"push_muted": ["ask"]})
        E.UserPreferences.objects.update_or_create(user=quiet, defaults={"push_tz": "UTC", "quiet_start": 16, "quiet_end": 18})
        self.post()
        self.assertEqual(self.run_at()["asked"], 0)
        self.assertEqual(self.run_at(2)["asked"], 1)                 # the quiet one, once it isn't quiet
        self.assertEqual(self.asked(), [quiet.username])

    def test_nobody_is_asked_twice_in_a_day_and_new_members_go_first(self):
        old = self.post(self.all[0], ago=1, title="Old hand")
        new = self.post(ago=2)
        self.run_at()
        names = self.asked()
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(self.asked(f"post:{new.pk}")), 3)
        ids = list(E.Notification.objects.filter(kind="ask").order_by("id").values_list("item_id", flat=True))
        self.assertEqual(ids[:3], [f"post:{new.pk}"] * 3)
        self.assertIn(f"post:{old.pk}", ids)

    def test_an_answer_ends_it_and_a_like_or_their_own_word_does_not(self):
        p = self.post()
        key = f"post:{p.pk}"
        E.SocialComment.objects.create(user=self.new, item_id=key, body="link in bio")
        E.MoodReaction.objects.create(user=self.all[0], item_id=key, mood="love")
        E.PostContributor.objects.create(post=p, user=self.all[1])
        E.ItemRating.objects.create(user=self.all[1], item_id=key, score=10)
        self.assertEqual(self.run_at()["asked"], 3)
        self.assertNotIn("m1", self.asked())
        E.ItemRating.objects.create(user=self.all[0], item_id=key, score=8)
        self.assertEqual(self.run_at(8)["asked"], 0)
        self.assertIsNotNone(E.AskWatch.objects.get().answered_at)

    def test_private_anonymous_old_and_the_owners_own_are_left_alone(self):
        self.post(visibility="private")
        self.post(self.all[0], anonymous=True)
        self.post(self.all[1], ago=100)
        self.post(self.all[2], not_mine=True)
        self.post(self.boss)
        self.assertEqual(self.run_at(), {"asked": 0, "owner": 0, "back": 0})
        self.assertFalse(E.AskWatch.objects.exists())

    def test_thirty_tracks_are_one_ask(self):
        for i in range(30):
            self.post(title=f"T{i}", ago=i / 100)
        self.run_at()
        self.assertEqual(list(E.AskWatch.objects.values_list("key", flat=True)), [f"post:{E.Post.objects.get(title='T0').pk}"])

    def test_taken_down_stops_it(self):
        p = self.post()
        self.run_at()
        E.Post.objects.filter(pk=p.pk).update(visibility="private")
        self.stamp()
        self.assertEqual(self.run_at(30), {"asked": 0, "owner": 0, "back": 0})


class OwnerTests(Base):
    def test_told_once_after_a_day(self):
        p = self.post()
        self.assertEqual(self.run_at()["owner"], 0)
        self.assertEqual(self.run_at(25)["owner"], 1)
        self.assertEqual(self.run_at(26)["owner"], 0)
        n = E.Notification.objects.get(user=self.boss, kind="ask")
        self.assertEqual(n.item_id, f"post:{p.pk}")
        self.assertIn("@newbie", n.text)

    def test_a_minors_thread_is_not_opened_for_him(self):
        E.Profile.objects.filter(user=self.new).update(birthday=(self.now - timedelta(days=15 * 365)).date())
        t = E.BoardPost.objects.create(board="general", user=self.new, title="Which mic?", body="help", adult_group=False)
        E.BoardPost.objects.filter(pk=t.pk).update(created_at=self.now)
        self.run_at()
        self.assertEqual(self.asked(), [])                           # everybody else here is an adult
        self.run_at(25)
        self.assertEqual(E.Notification.objects.get(user=self.boss, kind="ask").item_id, "answers:waiting")

    def test_the_numbers(self):
        a, b = self.post(ago=30), self.post(self.all[0], ago=48, title="Waiting")
        self.run_at()
        r = E.ItemRating.objects.create(user=self.all[3], item_id=f"post:{a.pk}", score=7)
        E.ItemRating.objects.filter(pk=r.pk).update(created_at=self.now - timedelta(hours=20))
        d = self.get(self.boss, "").data
        self.assertEqual((d["asks"], d["answered"], d["median_hours"], d["in_a_day"], d["day_old"], d["pct"]), (2, 1, 10.0, 1, 2, 50))
        self.assertEqual([w["item"] for w in d["waiting"]], [f"post:{b.pk}"])
        self.assertEqual(self.get(self.new, "").status_code, 403)


@override_settings(EMAIL_HOST="smtp.x.test", FRONTEND_URL="https://site.test")
class BringBackTests(Base):
    def answered(self, seen_after=False):
        p = self.post(ago=5)
        self.run_at()
        r = E.ItemRating.objects.create(user=self.all[0], item_id=f"post:{p.pk}", score=8)
        E.ItemRating.objects.filter(pk=r.pk).update(created_at=self.now + timedelta(hours=1))
        E.Membership.objects.filter(user=self.new).update(last_seen=self.now + timedelta(hours=2 if seen_after else 0))
        self.run_at(2)
        self.run_at(3)
        self.run_at(4)
        return p

    def test_one_email_with_the_way_out(self):
        p = self.answered()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(f"https://site.test/p/{p.pk}", mail.outbox[0].body)
        self.assertIn("List-Unsubscribe", mail.outbox[0].extra_headers)

    def test_not_if_they_have_been_back_or_stopped_it(self):
        self.answered(seen_after=True)
        E.UserPreferences.objects.update_or_create(user=self.new, defaults={"welcome_email": False})
        E.Post.objects.all().delete()
        E.AskWatch.objects.all().delete()
        self.answered()
        self.assertEqual(mail.outbox, [])


class WaitingTests(Base):
    def rows(self, who):
        return self.get(who, "next/").data["waiting"]

    def test_one_to_answer_with_what_it_pays(self):
        p = self.post()
        self.run_at()
        me = self.all[0]
        self.assertEqual(self.rows(me), [])                          # they haven't done anything themselves yet
        self.post(me)
        row = self.rows(me)[0]
        self.assertEqual((row["item"], row["username"], row["new"], row["pays"]), (f"post:{p.pk}", "newbie", True, {"energy": 1, "spinaz": 10}))
        E.SocialComment.objects.create(user=self.all[1], item_id=f"post:{p.pk}", body="love the hook")
        self.assertEqual(self.rows(me), [])

    def test_blocks_ages_and_my_own_stay_out(self):
        self.post()
        self.run_at()
        self.post(self.all[0])
        self.assertEqual([r["username"] for r in self.rows(self.new)], [])
        E.Block.objects.create(blocker=self.new, blocked=self.all[0])
        self.assertEqual(self.rows(self.all[0]), [])

    def test_the_cost_does_not_grow(self):
        me = self.all[0]
        self.post(me)
        self.post()
        self.run_at()
        with CaptureQueriesContext(connection, ) as one:
            self.rows(me)
        for u in self.all[1:6]:
            self.post(u)
        A.watch_new(self.boss, self.now + timedelta(hours=1))
        with CaptureQueriesContext(connection) as many:
            self.assertGreater(len(self.rows(me)), 3)
        self.assertLessEqual(len(many) - len(one), 4)                # `_eligible` is asked for the new member only; the rest is flat


class DoorTests(Base):
    def test_where_a_tap_lands(self):
        for item, url in (("post:4", "/p/4"), ("job:9", "/opportunitie?o=9"), ("board:3:3", "/board?t=3&r=3"), ("answers:waiting", "/funnel")):
            self.assertEqual(push.url_for(E.Notification(user=self.new, kind="ask", item_id=item)), url)

    def test_it_can_be_switched_off_and_has_its_own_allowance(self):
        self.assertTrue(push.KINDS["ask"][1])
        for _ in range(push.DAILY_CAP):
            E.PushLog.objects.create(user=self.new, kind="message")
        self.assertIsNone(push.should_send(self.new, "ask", self.now))

    def test_what_they_came_for_is_ticked_off(self):
        self.assertFalse(E.onboarding_progress(self.new)["asked"])
        E.Opportunity.objects.create(owner=self.new, title="Need drums", skill="other", pay="free", up_since=self.now)
        self.assertTrue(E.onboarding_progress(self.new)["asked"])


def _keys():
    from apps.economy.opportunitiez import SKILL_KEYS
    return SKILL_KEYS
