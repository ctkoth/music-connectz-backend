"""OpportunitieZ postings: pay said up front, answers with evidence, one age group, nothing charged."""
from datetime import date, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.economy import models as E
from apps.economy import opportunitiez as O
from apps.economy.messages_view import is_cold

User = get_user_model()
URL = "/api/economy/opportunitiez/open/"
AD = {"title": "Singer for a hook", "skill": "singz", "pay": "money", "pay_cents": 5000, "pay_unit": "song", "about": "A sad one."}
WHY = "I sing this kind of hook every week."


def person(name, years=None, skills=()):
    u = User.objects.create_user(username=name, password="hunter2hunter2")
    p = E.profile_for(u)
    if years:
        p.birthday = (date.today() - timedelta(days=int(years * 365.25) + 30)).isoformat()
    if skills:
        p.personas = [{"name": "Independent Artist", "emoji": "🎤", "skills": [{"name": s} for s in skills]}]
    p.save()
    return u


class Base(TestCase):
    def setUp(self):
        self.boss, self.sam = person("boss"), person("sam", skills=("vocals",))

    def api(self, who=None):
        c = APIClient()
        if who:
            c.force_authenticate(who)
        return c

    def post(self, who=None, **more):
        r = self.api(who or self.boss).post(URL, {**AD, **more}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def answer(self, pk, who=None, **more):
        return self.api(who or self.sam).post(f"{URL}{pk}/answer/", {"note": WHY, **more}, format="json")

    def pick(self, pk, name, do="choose"):
        a = E.OpportunityAnswer.objects.get(opportunity_id=pk, user__username=name)
        return self.api(self.boss).post(f"{URL}{pk}/people/{a.id}/", {"do": do}, format="json")

    def seen(self, who, query=""):
        return [r["id"] for r in self.api(who).get(URL + query).data["results"]]


class PostingTests(Base):
    def test_it_says_the_pay_and_finds_who_fits(self):
        pk = self.post()
        row = self.api(self.sam).get(URL).data["results"][0]
        self.assertEqual((row["pay_line"], row["fits"], row["mine"]), ("$50 a song", True, False))
        bell = E.Notification.objects.get(user=self.sam, item_id=f"job:{pk}")
        self.assertIn("$50 a song", bell.text)

    def test_what_is_refused(self):
        for bad in ({"pay": None}, {"pay": "money", "pay_cents": 0}, {"pay": "money", "pay_cents": "1e9"}, {"pay": "split"}, {"pay": "split", "split_pct": 101},
                    {"skill": "wizard"}, {"title": "hi"}, {"deadline": "2020-01-01"}, {"deadline": "soon"}, {"spots": 0}, {"spots": True},
                    {"way": "moon"}, {"about": "x" * 4001}, {"pay": "exposure"}):
            r = self.api(self.boss).post(URL, {**AD, **bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        self.assertFalse(E.Opportunity.objects.exists())

    def test_the_filters(self):
        song = self.post()
        free = self.post(title="Drummer for a jam", skill="drumz", pay="free", way="person", place="Denver")
        soon = self.post(title="Beat wanted", skill="producez", pay="split", split_pct=20, deadline=(date.today() + timedelta(days=3)).isoformat())
        big = self.post(title="Whole album mixed", skill="mixing", pay_cents=90000, pay_unit="job")
        for query, want in (("?q=denver", [free]), ("?skill=drumz", [free]), ("?pay=paid", [big, song]), ("?pay=split", [soon]), ("?way=online", [big, soon, song]),
                            ("?sort=soon", [soon]), ("?fit=1", [song]), ("?sort=pay", [big, song]), ("?pay=junk&offset=-4", [big, soon, free, song])):
            self.assertEqual(self.seen(self.sam, query)[:len(want)], want, query)

    def test_a_plan_holds_a_number_and_keeps_what_is_up(self):
        ids = [self.post(title=f"Posting {i}") for i in range(6)]
        r = self.api(self.boss).post(URL, AD, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertIn("Premium keeps 12", r.data["detail"])
        self.assertEqual(len(self.seen(self.sam)), 6)
        self.api(self.boss).patch(f"{URL}{ids[0]}/", {"do": "close"}, format="json")
        self.post(title="One more")
        self.assertEqual(self.api(self.boss).patch(f"{URL}{ids[0]}/", {"do": "open"}, format="json").status_code, 402)

    def test_it_comes_down_by_itself_and_goes_back_up(self):
        pk, old = self.post(deadline=date.today().isoformat()), self.post(title="No closing date")
        E.Opportunity.objects.filter(pk=pk).update(deadline=date.today() - timedelta(days=2))
        E.Opportunity.objects.filter(pk=old).update(up_since=timezone.now() - timedelta(days=61))
        self.assertEqual(self.seen(self.sam), [])
        self.assertEqual(self.api(self.sam).get(f"{URL}{pk}/").status_code, 404)
        r = self.api(self.boss).patch(f"{URL}{pk}/", {"do": "open"}, format="json")
        self.assertTrue(r.data["up"])
        self.assertIsNone(r.data["deadline"])
        self.assertEqual(self.seen(self.sam), [pk])

    def test_the_pay_stays_once_somebody_answered(self):
        pk = self.post()
        self.assertEqual(self.api(self.boss).patch(f"{URL}{pk}/", {"pay": "money", "pay_cents": 6000, "pay_unit": "song"}, format="json").status_code, 200)
        self.answer(pk)
        self.assertEqual(self.api(self.boss).patch(f"{URL}{pk}/", {"pay": "free"}, format="json").status_code, 409)
        r = self.api(self.boss).patch(f"{URL}{pk}/", {"about": "Clearer now.", "pay": "money", "pay_cents": 6000, "pay_unit": "song"}, format="json")
        self.assertEqual((r.status_code, r.data["about"], r.data["pay_cents"]), (200, "Clearer now.", 6000))

    def test_nobody_else_can_touch_it(self):
        pk = self.post()
        c = self.api(self.sam)
        self.assertEqual(c.patch(f"{URL}{pk}/", {"title": "Mine now ok"}, format="json").status_code, 404)
        self.assertEqual(c.delete(f"{URL}{pk}/").status_code, 404)
        self.assertNotIn("people", c.get(f"{URL}{pk}/").data)


class AnswerTests(Base):
    def test_answer_choose_and_talk(self):
        pk, post = self.post(), E.Post.objects.create(author=self.sam, title="My demo")
        for x in (7, 8, 9):
            E.TakeScore.objects.create(user=self.sam, app_key="singz", overall=x)
        self.assertEqual(self.answer(pk, item=f"post:{post.id}").status_code, 201)
        row = self.api(self.boss).get(f"{URL}{pk}/").data["people"][0]
        self.assertEqual((row["by"], row["work"]["title"], row["standing"]["rating"]), ("sam", "My demo", 8.0))
        # The poster may write first; the one who answered may once they were picked out.
        self.assertFalse(is_cold(self.boss, self.sam))
        self.assertTrue(is_cold(self.sam, self.boss))
        r = self.pick(pk, "sam")
        self.assertEqual((r.data["status"], r.data["up"]), ("filled", False))
        self.assertFalse(is_cold(self.sam, self.boss))
        self.assertTrue(E.Notification.objects.filter(user=self.sam, kind="opportunity", text__contains="chose you").exists())
        self.assertEqual(self.api(self.sam).get(URL + "?view=answered").data["results"][0]["my_answer"]["status"], "chosen")

    def test_spots_fill_and_the_rest_are_told_once(self):
        pk, ann = self.post(spots=1), person("ann")
        self.answer(pk), self.answer(pk, ann)
        self.pick(pk, "ann")
        self.assertEqual(E.Notification.objects.filter(user=self.sam, text__contains="filled").count(), 1)
        self.assertEqual(self.pick(pk, "sam").status_code, 409)
        self.assertEqual(self.pick(pk, "ann", "undo").data["status"], "open")
        self.assertEqual(self.pick(pk, "sam").status_code, 200)

    def test_a_pass_is_not_rung(self):
        pk = self.post()
        self.answer(pk)
        n = E.Notification.objects.filter(user=self.sam).count()
        self.pick(pk, "sam", "no")
        self.assertEqual(E.Notification.objects.filter(user=self.sam).count(), n)
        self.assertTrue(is_cold(self.sam, self.boss))

    def test_once_and_taken_back(self):
        pk = self.post()
        self.assertEqual(self.answer(pk).status_code, 201)
        self.assertEqual(self.answer(pk).status_code, 409)
        self.assertEqual(self.api(self.sam).delete(f"{URL}{pk}/answer/").status_code, 200)
        self.assertEqual(self.api(self.boss).get(f"{URL}{pk}/").data["people"], [])
        self.assertEqual(self.answer(pk).status_code, 201)
        self.assertEqual(E.Notification.objects.filter(user=self.boss, kind="opportunity").count(), 1)

    def test_only_your_own_work_and_real_words(self):
        pk, theirs = self.post(), E.Post.objects.create(author=person("ann"), title="Not Sam's")
        self.assertEqual(self.answer(pk, item=f"post:{theirs.id}").status_code, 400)
        self.assertEqual(self.answer(pk, item="post:99999").status_code, 400)
        self.assertEqual(self.answer(pk, note="me").status_code, 400)
        self.assertEqual(self.answer(pk, self.boss).status_code, 403)

    def test_twenty_a_day(self):
        for i in range(20):
            o = E.Opportunity.objects.create(owner=self.boss, title=f"n{i}", skill="singz", pay="free", up_since=timezone.now())
            self.assertEqual(self.answer(o.id).status_code, 201)
        o = E.Opportunity.objects.create(owner=self.boss, title="last", skill="singz", pay="free", up_since=timezone.now())
        self.assertEqual(self.answer(o.id).status_code, 429)

    def test_saving(self):
        pk = self.post()
        self.api(self.sam).post(f"{URL}{pk}/save/", {}, format="json")
        self.assertEqual(self.seen(self.sam, "?saved=1"), [pk])
        self.api(self.sam).post(f"{URL}{pk}/save/", {"on": False}, format="json")
        self.assertEqual(self.seen(self.sam, "?saved=1"), [])


class WallTests(Base):
    def test_age_groups_and_blocks_on_every_door(self):
        kid, pk = person("kid", years=15, skills=("vocals",)), self.post()
        theirs = self.post(kid, title="Another young singer")
        self.assertEqual((self.seen(kid), self.seen(self.sam)), ([theirs], [pk]))
        for who, other in ((kid, pk), (self.sam, theirs)):
            self.assertEqual(self.api(who).get(f"{URL}{other}/").status_code, 404)
            self.assertEqual(self.answer(other, who).status_code, 404)
            self.assertEqual(self.api(who).post(f"{URL}{other}/save/", {}, format="json").status_code, 404)
        self.assertFalse(E.Notification.objects.filter(user=kid).exists())
        E.Block.objects.create(blocker=self.boss, blocked=self.sam)
        self.assertEqual(self.seen(self.sam), [])
        self.assertEqual(self.answer(pk).status_code, 404)

    def test_a_block_after_the_answer_hides_it(self):
        pk = self.post()
        self.answer(pk)
        E.Block.objects.create(blocker=self.sam, blocked=self.boss)
        self.assertEqual(self.api(self.boss).get(f"{URL}{pk}/").data["people"], [])
        self.assertEqual(self.pick(pk, "sam").status_code, 404)

    def test_the_old_notes_have_the_same_wall(self):
        for u in (self.boss, person("teen", years=15)):
            E.Profile.objects.filter(user=u).update(seeking={"active": True, "help_needed": "a drummer"})
        names = [r["username"] for r in self.api(self.sam).get("/api/economy/opportunitiez/").data["results"]]
        self.assertEqual(names, ["boss"])

    def test_signed_out(self):
        pk = self.post()
        self.post(person("kid", years=15), title="A young one's posting")
        d = self.api().get("/api/economy/opportunitiez/public/").data
        self.assertEqual([r["id"] for r in d["results"]], [pk])
        self.assertNotIn("saved", d["results"][0])
        self.assertEqual(len(self.api().get(f"/api/economy/opportunitiez/public/?id={pk}").data["results"]), 1)
        self.assertEqual(self.api().get(URL).status_code, 401)

    def test_taken_down_stays_down(self):
        pk = self.post()
        from apps.economy.owner_moderate import OwnerModerateView
        OwnerModerateView._apply("job", E.Opportunity.objects.get(pk=pk), "delete", {}, timezone.now(), self.boss)
        self.assertEqual(self.seen(self.sam), [])
        self.assertEqual(self.api(self.boss).patch(f"{URL}{pk}/", {"do": "open"}, format="json").status_code, 403)


class CostTests(Base):
    def test_the_lists_cost_the_same_however_long(self):
        def cost(url, who):
            with CaptureQueriesContext(connection, ) as q:
                self.api(who).get(url)
            return len(q)
        pk = self.post(spots=3)
        self.answer(pk)
        one, mine, folk = cost(URL, self.sam), cost(URL + "?view=mine", self.boss), cost(f"{URL}{pk}/", self.boss)
        for i in range(5):
            self.post(person(f"o{i}"), title=f"Posting {i}")
            E.TakeScore.objects.create(user=(u := person(f"a{i}")), app_key="singz", overall=5)
            self.answer(pk, u)
        self.assertEqual((cost(URL, self.sam), cost(URL + "?view=mine", self.boss), cost(f"{URL}{pk}/", self.boss)), (one, mine, folk))

    def test_it_spends_and_earns_nothing(self):
        src = Path(O.__file__).read_text()
        for name in ("spend_", "award_", "_bill", "charge_"):
            self.assertNotIn(name, src)

    def test_which_skill_is_which(self):
        for name, key in (("vocals", "singz"), ("Acoustic Guitar 🎸", "guitarz"), ("social_media_marketing", "promo"), ("React development", "code"),
                          ("underwater basketry", "other")):
            self.assertEqual(O.skill_key(name), key, name)
