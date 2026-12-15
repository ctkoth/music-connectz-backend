"""Part credits: who made a part of any app's work (a DAW session, a video, a battle entry...), said by the owner, confirmed by the member named.

Held here: naming is not consent (pending until they answer), the answer is theirs to change, a credit moves nothing, the age wall and blocks refuse with
one sentence, and the bounds that keep it from being a way to spam a member.
"""
import inspect
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy import partcredit
from apps.economy.models import Block, Notification, PartCredit, Profile

User = get_user_model()
URL = "/api/economy/partcredit/"


class Base(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="owner1", password="hunter2hunter2")
        self.sam = User.objects.create_user(username="sam", password="hunter2hunter2")
        self.c = APIClient(); self.c.force_authenticate(self.me)
        self.s = APIClient(); self.s.force_authenticate(self.sam)

    def credit(self, who="sam", part="track:t1", **kw):
        body = {"app": "dawz", "work": "ses1", "part": part, "part_name": "Bass", "username": who, **kw}
        return self.c.post(URL, body, format="json")


class Flow(Base):
    def test_naming_is_pending_until_the_member_answers(self):
        r = self.credit()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["credit"]["status"], "pending")
        self.assertEqual(self.s.get(URL).json()["accepted"], [])
        waiting = self.s.get(URL).json()["waiting"]
        self.assertEqual(len(waiting), 1)
        self.assertEqual(waiting[0]["owner"], "owner1")
        cid = waiting[0]["id"]
        ok = self.s.post(f"{URL}{cid}/", {"accept": True}, format="json").json()["credit"]
        self.assertEqual(ok["status"], "accepted")
        self.assertEqual(self.s.get(URL).json()["waiting"], [])
        self.assertEqual(len(self.s.get(URL).json()["accepted"]), 1)
        self.assertEqual(self.c.get(f"{URL}work/dawz/ses1/").json()["credits"][0]["status"], "accepted")

    def test_the_member_may_change_their_mind_and_only_they_answer(self):
        cid = self.credit().json()["credit"]["id"]
        self.assertEqual(self.c.post(f"{URL}{cid}/", {"accept": True}, format="json").status_code, 404, "the owner cannot answer for them")
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.assertEqual(self.s.post(f"{URL}{cid}/", {"accept": False}, format="json").json()["credit"]["status"], "declined")

    def test_the_owner_can_remove_a_credit_and_nobody_else_can(self):
        cid = self.credit().json()["credit"]["id"]
        self.assertEqual(self.s.delete(f"{URL}{cid}/").status_code, 404)
        self.assertEqual(self.c.delete(f"{URL}{cid}/").status_code, 204)
        self.assertEqual(PartCredit.objects.count(), 0)

    def test_naming_the_same_member_again_is_one_credit_and_a_role_change_is_an_update(self):
        a = self.credit().json()
        b = self.credit(role="played").json()
        self.assertTrue(a["created"]); self.assertFalse(b["created"])
        self.assertEqual(PartCredit.objects.count(), 1)
        self.assertEqual(PartCredit.objects.get().role, "played")

    def test_the_member_is_told_once_and_the_owner_hears_the_first_answer(self):
        cid = self.credit().json()["credit"]["id"]
        self.assertEqual(Notification.objects.filter(user=self.sam).count(), 1)
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.s.post(f"{URL}{cid}/", {"accept": False}, format="json")
        self.assertEqual(Notification.objects.filter(user=self.me).count(), 1, "only the first answer is announced")


class AnyApp(Base):
    def test_any_listed_app_can_carry_credits_and_the_same_part_key_in_two_apps_is_two_credits(self):
        for app in ("videoz", "collabz", "battlez", "post"):
            self.assertEqual(self.credit(app=app, work="w9", part="clip:1").status_code, 201, app)
        self.assertEqual(PartCredit.objects.filter(credited=self.sam).count(), 4)
        self.assertEqual(self.c.get(f"{URL}work/battlez/w9/").json()["credits"][0]["app"], "battlez")
        self.assertEqual(self.c.get(f"{URL}work/dawz/w9/").json()["credits"], [])

    def test_an_app_that_is_not_listed_is_refused_and_an_old_session_key_still_works_as_a_dawz_work(self):
        self.assertEqual(self.credit(app="whatever").status_code, 400)
        r = self.c.post(URL, {"session": "old1", "part": "track:t1", "username": "sam"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()["credit"]["app"], r.json()["credit"]["work"]), ("dawz", "old1"))

    def test_other_apps_read_only_the_confirmed_credits(self):
        waiting = self.credit(part="clip:a").json()["credit"]["id"]
        done = self.credit(part="clip:b").json()["credit"]["id"]
        self.s.post(f"{URL}{done}/", {"accept": True}, format="json")
        got = partcredit.accepted_for("dawz", "ses1")
        self.assertEqual([c.part for c in got], ["clip:b"])
        self.assertNotIn(waiting, [c.id for c in got])

    def test_lilith_counts_a_confirmed_credit_and_never_a_waiting_one(self):
        from apps.economy import lilith_actions
        qs = lilith_actions._specs()["credit_confirmed"]["qs"]
        cid = self.credit().json()["credit"]["id"]
        self.assertEqual(qs(self.me).count(), 0)
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.assertEqual(qs(self.me).count(), 1)
        self.assertEqual(qs(self.sam).count(), 0, "it is the owner's action, not the confirmer's")


class Refusals(Base):
    def test_self_unknown_and_bad_role(self):
        self.assertEqual(self.credit(who="owner1").status_code, 400)
        self.assertEqual(self.credit(who="nobody").status_code, 404)
        self.assertEqual(self.credit(role="king").status_code, 400)
        self.assertEqual(self.c.post(URL, {"username": "sam"}, format="json").status_code, 400)

    def test_a_block_either_way_and_the_age_wall_refuse_with_the_same_sentence(self):
        Block.objects.create(blocker=self.sam, blocked=self.me)
        a = self.credit()
        Block.objects.all().delete()
        p = Profile.objects.get_or_create(user=self.sam)[0]
        p.birthday = date(date.today().year - 14, 1, 1); p.save()
        b = self.credit()
        self.assertEqual((a.status_code, b.status_code), (403, 403))
        self.assertEqual(a.json()["detail"], b.json()["detail"])
        self.assertEqual(PartCredit.objects.count(), 0)

    def test_the_bounds(self):
        for i in range(partcredit.MAX_PER_PART):
            u = User.objects.create_user(username=f"u{i}", password="hunter2hunter2")
            self.assertEqual(self.credit(who=u.username).status_code, 201)
        extra = User.objects.create_user(username="extra", password="hunter2hunter2")
        self.assertEqual(self.credit(who="extra").status_code, 400, "too many on one part")
        self.assertEqual(self.credit(who="extra", part="track:t2").status_code, 201, "another part is fine")

    def test_waiting_and_daily_ceilings(self):
        old = (partcredit.MAX_WAITING, partcredit.MAX_PER_DAY)
        try:
            partcredit.MAX_WAITING = 2
            for i in range(3):
                User.objects.create_user(username=f"w{i}", password="hunter2hunter2")
            self.assertEqual(self.credit(who="w0", part="p1").status_code, 201)
            self.assertEqual(self.credit(who="w1", part="p2").status_code, 201)
            self.assertEqual(self.credit(who="w2", part="p3").status_code, 429)
            partcredit.MAX_WAITING = 99; partcredit.MAX_PER_DAY = 2
            self.assertEqual(self.credit(who="w2", part="p3").status_code, 429)
        finally:
            partcredit.MAX_WAITING, partcredit.MAX_PER_DAY = old

    def test_it_needs_a_login(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)


class Moves_nothing(Base):
    def test_the_module_spends_and_earns_nothing(self):
        src = inspect.getsource(partcredit)
        for bad in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "wallet_for"):
            self.assertNotIn(bad, src)

    def test_a_deleted_member_takes_their_credits_with_them(self):
        self.credit()
        self.sam.delete()
        self.assertEqual(PartCredit.objects.count(), 0)


class Crew(Base):
    def url(self, work="ses1"):
        return f"{URL}crew/dawz/{work}/"

    def test_only_confirmed_credits_make_the_crew_and_naming_alone_does_not(self):
        self.credit()
        self.assertEqual(self.c.get(self.url()).json()["crew"], [])
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        crew = self.c.get(self.url()).json()["crew"]
        self.assertEqual([p["username"] for p in crew], ["sam"])
        self.assertEqual(crew[0]["parts"][0]["role_label"], "made it")

    def test_a_declined_or_withdrawn_credit_leaves_the_crew(self):
        self.credit()
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.s.post(f"{URL}{cid}/", {"accept": False}, format="json")
        self.assertEqual(self.c.get(self.url()).json()["crew"], [])

    def test_it_is_the_owners_own_work_only(self):
        self.credit()
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.assertEqual(self.s.get(self.url()).json()["crew"], [], "the credited member is not the owner of that work")

    def test_a_blocked_member_is_not_offered(self):
        self.credit()
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        Block.objects.create(blocker=self.me, blocked=self.sam)
        self.assertEqual(self.c.get(self.url()).json()["crew"], [])

    def test_it_moves_nothing(self):
        src = inspect.getsource(partcredit.crew_for) + inspect.getsource(partcredit.PartCreditCrewView)
        for bad in ("spend_", "award_", "Transaction", ".save("):
            self.assertNotIn(bad, src)

    def test_without_a_work_it_is_every_work_of_mine_once_per_person(self):
        self.credit(part="a"); self.credit(part="b", work="ses2")
        for c in self.s.get(URL).json()["waiting"]:
            self.s.post(f"{URL}{c['id']}/", {"accept": True}, format="json")
        crew = self.c.get(f"{URL}crew/").json()["crew"]
        self.assertEqual(len(crew), 1)
        self.assertEqual(len(crew[0]["parts"]), 2)


class BattleEntryCredits(Base):
    def test_helper_is_one_query_and_confirmed_only(self):
        self.c.post(URL, {"app": "battlez", "work": "7", "part": "e", "part_name": "Beat", "username": "sam", "role": "produced"}, format="json")
        self.assertEqual(partcredit.credits_for_items("battlez", [7], self.me), {})
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        with self.assertNumQueries(4):     # the two block reads, the credits, and the one age check for sam (not one per entry)
            got = partcredit.credits_for_items("battlez", [7, 8], self.me)
        self.assertEqual(got["7"][0]["username"], "sam")
        Block.objects.create(blocker=self.me, blocked=self.sam)
        self.assertEqual(partcredit.credits_for_items("battlez", [7], self.me), {})


class OnABattleEntry(Base):
    def test_a_confirmed_credit_shows_on_the_entry_and_a_pending_one_does_not(self):
        from apps.economy.models import Battle
        host = User.objects.create_user(username="hostb", password="hunter2hunter2")
        b = Battle.objects.create(host=host, title="16 bars")
        e = self.c.post(f"/api/economy/battlez/{b.pk}/enter/", {"title": "mine", "media_type": "audio", "media_url": "https://x.test/a.mp3"}, format="json").json()["entry"]
        self.c.post(URL, {"app": "battlez", "work": str(e["id"]), "part": "entry", "part_name": "Beat", "username": "sam", "role": "produced"}, format="json")
        got = lambda: self.c.get(f"/api/economy/battlez/{b.pk}/").json()["entries"][0]["credits"]
        self.assertEqual(got(), [])
        cid = self.s.get(URL).json()["waiting"][0]["id"]
        self.s.post(f"{URL}{cid}/", {"accept": True}, format="json")
        self.assertEqual(got()[0]["username"], "sam")
        self.assertEqual(got()[0]["role_label"], "produced it")
