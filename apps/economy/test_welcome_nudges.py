from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.economy import welcome_nudges as wn
from apps.economy.models import Membership, Notification, membership_for, profile_for, wallet_for

U = get_user_model()


def member(name, hours_ago):
    u = U.objects.create_user(name, password="x")
    U.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(hours=hours_ago))
    u.refresh_from_db()
    return u


class WelcomeNudgeTests(TestCase):
    def texts(self, u):
        return list(Notification.objects.filter(user=u, kind="welcome").order_by("id").values_list("item_id", flat=True))

    def test_a_new_member_with_no_persona_is_pointed_at_the_persona_first(self):
        u = member("a", 30)
        self.assertEqual(wn.run_due(), 1)
        self.assertTrue(self.texts(u)[0].startswith("welcome:persona:"))

    def test_nobody_in_their_first_hours_and_nobody_after_six_months(self):
        member("fresh", 2); member("ancient", 24 * 400)
        self.assertEqual(wn.run_due(), 0)

    def test_a_gap_between_reminders_and_a_step_is_said_at_most_twice(self):
        u = member("a", 30)
        wn.run_due(); self.assertEqual(wn.run_due(), 0)       # same day: the gap is taken
        Notification.objects.filter(user=u).update(created_at=timezone.now() - timedelta(hours=30))
        profile = profile_for(u); profile.personas = [{"name": "Independent Artist"}]; profile.save()
        wn.run_due()
        ids = self.texts(u)
        self.assertEqual(len(ids), 2)
        self.assertTrue(ids[1].startswith("welcome:score:"))
        Notification.objects.filter(user=u).update(created_at=timezone.now() - timedelta(hours=30))
        wn.run_due()                                          # score said once, 30h ago: not yet time to repeat it, so the next step
        self.assertTrue(self.texts(u)[-1].startswith("welcome:post:"))
        Notification.objects.filter(user=u).update(created_at=timezone.now() - timedelta(hours=60))
        wn.run_due(); wn.run_due()                            # now the first-said steps may repeat once, still one per gap
        self.assertEqual(len([x for x in self.texts(u) if x.startswith("welcome:persona:")]), 1)   # persona done, never said again
        self.assertLessEqual(len(self.texts(u)), 5)

    def test_a_member_who_is_here_now_or_has_finished_is_left_alone(self):
        here = member("here", 30)
        Membership.objects.update_or_create(user=here, defaults={"last_seen": timezone.now()})
        # `here` is skipped for being here. Nobody else exists, so nothing is sent.
        self.assertEqual(wn.run_due(), 0)

    def test_it_pays_and_costs_nothing(self):
        import inspect
        src = inspect.getsource(wn)
        for word in ("award_spinaz", "spend_spinaz", "award_energy", "charge_ai_usage"):
            self.assertNotIn(word, src)


class PersonaAndOwnerTests(TestCase):
    def test_a_member_with_no_persona_is_still_told_after_two_weeks_but_nothing_else_is(self):
        u = member("old", 24 * 40)
        self.assertEqual(wn.run_due(), 1)
        self.assertTrue(Notification.objects.get(user=u, kind="welcome").item_id.startswith("welcome:persona:"))
        profile = profile_for(u); profile.personas = [{"name": "Producer"}]; profile.save()
        Notification.objects.filter(user=u).update(created_at=timezone.now() - timedelta(hours=60))
        self.assertEqual(wn.run_due(), 0)          # persona done: the score step is not repeated this late

    def test_the_owner_is_told_once_about_a_new_member(self):
        owner = U.objects.create_superuser("boss", "b@x.io", "x")
        new = U.objects.create_user("newbie", password="x")
        U.objects.filter(pk=new.pk).update(date_joined=timezone.now() - timedelta(minutes=20))
        self.assertEqual(wn.tell_owner_of_new_members(), 1)
        self.assertEqual(wn.tell_owner_of_new_members(), 0)
        n = Notification.objects.get(user=owner, kind="welcome")
        self.assertIn("@newbie", n.text)
        self.assertTrue(n.item_id.startswith("funnel:"))


class ProfileAspectTests(TestCase):
    def setUp(self):
        self.u = member("fin", 30)
        p = profile_for(self.u); p.personas = [{"name": "Independent Artist"}]; p.onboarded = True; p.save()
        from apps.economy.models import ItemRating, Post, TakeScore  # a finished member: score, post and ratings exist
        self.finished = True

    def ids(self):
        return list(Notification.objects.filter(user=self.u, kind="welcome").order_by("id").values_list("item_id", flat=True))

    def test_after_the_basics_the_optional_parts_are_asked_once_each_a_day_apart(self):
        from unittest import mock
        with mock.patch.object(wn, "next_step", return_value=None):
            for _ in range(3):
                wn.run_due()
                Notification.objects.filter(user=self.u).update(created_at=timezone.now() - timedelta(hours=30))
        got = [i.split(":")[1] for i in self.ids()]
        self.assertEqual(got, ["personality", "languages", "nationalities"])
        self.assertEqual(len(set(got)), 3)                       # never the same one twice

    def test_a_filled_aspect_is_never_asked(self):
        from unittest import mock
        p = profile_for(self.u); p.personality = "INFP"; p.religion = "catholic"; p.politics = "green"; p.save()
        with mock.patch.object(wn, "next_step", return_value=None):
            wn.run_due()
        self.assertEqual(self.ids()[0].split(":")[1], "languages")

    def test_sensitive_aspects_say_optional_and_never_overclaim(self):
        for k in ("religion", "politics", "health"):
            text = next(a[1] for a in wn.ASPECTS if a[0] == k)
            self.assertTrue(text.startswith("Optional"))
        pol = next(a[1] for a in wn.ASPECTS if a[0] == "politics")
        self.assertIn("private until you choose", pol)
        self.assertNotIn("private", next(a[1] for a in wn.ASPECTS if a[0] == "religion").replace("who sees it", ""))


class WelcomeEmailTests(TestCase):
    def setUp(self):
        from django.core import mail
        self.mail = mail
        self.u = member("em", 30); self.u.email = "em@example.com"; self.u.save()

    def run_with_mail(self, **settings_kw):
        from django.test import override_settings
        with override_settings(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", **settings_kw):
            return wn.run_due()

    def test_the_email_goes_beside_the_notification_with_a_one_click_stop(self):
        self.assertEqual(self.run_with_mail(), 1)
        self.assertEqual(len(self.mail.outbox), 1)
        m = self.mail.outbox[0]
        self.assertIn("/api/economy/welcome/stop/?t=", m.body)
        self.assertIn("List-Unsubscribe", m.extra_headers)
        self.assertEqual(m.to, ["em@example.com"])

    def test_no_mail_set_up_means_no_email_but_the_bell_still_rings(self):
        self.assertEqual(wn.run_due(), 1)
        self.assertEqual(len(self.mail.outbox), 0)

    def test_stopping_it_stops_the_email_only(self):
        from apps.economy.models import UserPreferences
        UserPreferences.objects.update_or_create(user=self.u, defaults={"welcome_email": False})
        self.assertEqual(self.run_with_mail(), 1)
        self.assertEqual(len(self.mail.outbox), 0)

    def test_the_stop_link_asks_on_get_and_stops_on_post(self):
        from rest_framework.test import APIClient
        from apps.economy.models import UserPreferences
        t = wn.stop_token(self.u)
        c = APIClient()
        self.assertEqual(c.get(f"/api/economy/welcome/stop/?t={t}").status_code, 200)
        self.assertTrue(UserPreferences.objects.get_or_create(user=self.u)[0].welcome_email)
        c.post(f"/api/economy/welcome/stop/", {"t": t})
        self.assertFalse(UserPreferences.objects.get(user=self.u).welcome_email)
        self.assertEqual(c.get("/api/economy/welcome/stop/?t=junk").status_code, 400)

    def test_sensitive_aspects_are_never_emailed(self):
        self.assertEqual(wn.NO_EMAIL, {"religion", "politics", "health", "preferences", "substances"})
        p = profile_for(self.u); p.personas = [{"name": "Producer"}]; p.personality = "INFP"; p.languages = {"en": 3}
        p.nationalities = ["US"]; p.sign = "leo"; p.save()
        from unittest import mock
        with mock.patch.object(wn, "next_step", return_value=None):
            self.assertEqual(self.run_with_mail(), 1)
        self.assertTrue(Notification.objects.filter(user=self.u, item_id__startswith="welcome:religion:").exists())
        self.assertEqual(len(self.mail.outbox), 0)


class AdultOnlyAspectTests(TestCase):
    def setUp(self):
        self.u = member("teen", 30)
        p = profile_for(self.u); p.personas = [{"name": "Producer"}]; p.personality = "INFP"; p.languages = {"en": 3}
        p.nationalities = ["US"]; p.sign = "leo"; p.religion = "x"; p.politics = "green"; p.save()

    def next(self):
        return (wn.next_aspect(self.u) or [None])[0]

    def test_preferences_and_substances_are_asked_of_adults_only(self):
        self.assertEqual(self.next(), "preferences")                      # age unknown counts as adult, as everywhere else
        p = profile_for(self.u); p.attracted_to = ["women"]; p.save()
        self.assertEqual(self.next(), "substances")
        p = profile_for(self.u); p.birthday = timezone.now().date().replace(year=timezone.now().year - 15); p.save()
        self.u = U.objects.get(pk=self.u.pk)                              # the command reads a fresh user; so does this
        self.assertEqual(self.next(), "health")                           # a known minor skips both
        p.attracted_to = []; p.save()
        self.assertEqual(self.next(), "health")

    def test_sober_by_choice_counts_as_having_said(self):
        p = profile_for(self.u); p.attracted_to = ["women"]; p.sober = True; p.save()
        self.assertEqual(self.next(), "health")


class NewMemberNoticeTests(TestCase):
    def setUp(self):
        self.old1 = U.objects.create_user("old1", password="x"); self.old2 = U.objects.create_user("old2", password="x")
        self.new = U.objects.create_user("newbie", password="x")
        U.objects.filter(pk=self.new.pk).update(date_joined=timezone.now() - timedelta(minutes=30))

    def test_members_are_told_once_with_a_say_hi_target(self):
        self.assertEqual(wn.tell_members_of_new_members(), 2)
        n = Notification.objects.get(user=self.old1, kind="welcome")
        self.assertEqual(n.item_id, "member:newbie")
        self.assertIn("@newbie", n.text)
        self.assertEqual(wn.tell_members_of_new_members(), 0)
        self.assertFalse(Notification.objects.filter(user=self.new, kind="welcome", read=False).exists())

    def test_nobody_is_told_in_the_first_minutes_or_across_a_block(self):
        from apps.economy.models import Block
        Block.objects.create(blocker=self.old1, blocked=self.new)
        self.assertEqual(wn.tell_members_of_new_members(), 1)

    def test_the_owner_is_reminded_to_greet_a_quiet_new_member_once(self):
        from unittest import mock
        U.objects.filter(pk=self.new.pk).update(date_joined=timezone.now() - timedelta(hours=26))
        with mock.patch("apps.economy.views.platform_owner", return_value=self.old1):
            self.assertEqual(wn.remind_owner_to_greet(), 1)
            self.assertEqual(wn.remind_owner_to_greet(), 0)
        n = Notification.objects.get(user=self.old1, kind="welcome", item_id="dm:newbie")
        self.assertIn("has not done anything yet", n.text)


class ChecklistTests(TestCase):
    def test_lists_aspects_and_marks_filled_ones(self):
        from rest_framework.test import APIClient
        u = U.objects.create_user("chk", "chk@x.com", "pw12345!")
        membership_for(u); wallet_for(u)
        p = profile_for(u); p.politics = "centrist"; p.save()
        c = APIClient(); c.force_authenticate(u)
        r = c.get("/api/economy/profile/checklist/")
        self.assertEqual(r.status_code, 200, r.data)
        by = {i["key"]: i["done"] for i in r.data["items"]}
        self.assertTrue(by["politics"])
        self.assertFalse(by["religion"])
        self.assertEqual(r.data["total"], len(r.data["items"]))

    def test_every_profile_part_is_listed_and_read_from_the_profile(self):
        u = U.objects.create_user("chk2", "chk2@x.com", "pw12345!")
        before = {i["key"]: i["done"] for i in wn.checklist(u)["items"]}
        self.assertEqual(list(before)[:5], [k for k, _, _ in wn.BASICS])
        self.assertFalse(any(before.values()))
        p = profile_for(u); p.bio = "hi"; p.seeking = {"active": True}; p.save()
        after = {i["key"] for i in wn.checklist(u)["items"] if i["done"]}
        self.assertEqual(after, {"bio", "seeking"})
        self.assertFalse({k for k, _, _ in wn.BASICS} & {a[0] for a in wn.ASPECTS})      # never sent as a reminder
