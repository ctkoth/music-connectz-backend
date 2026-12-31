"""Lilith's rewards, and the caps that are the only thing between them and a
faucet.

Nothing here tests that a task can be created — that part is a to-do list and
it either works or the screen is empty. What is tested is every place this
feature could quietly become a way to print currency, because that failure has
no error message: the wallet just grows.

The five that matter:

  1. A self-made task pays a token coin, three a day, and the fourth pays XP
     only. (`SELF_TASK_DAILY_CAP`)
  2. A task pointing at a real action pays NO coin here — the action already
     paid, and paying again is paying twice for one piece of work.
  3. An automation pays nothing at all, ever.
  4. A routine milestone pays once for life, not once per rebuild.
  5. Helping pays on the NEWCOMER'S graduation, with somebody else, and DupeZ
     can veto it. All three refusals are pinned, because each is a different
     way of paying yourself.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from . import lilith_taskz as L
from apps.accounts.models import OAuthIdentity
from .models import (LilithPayout, LilithRoutine, LilithSponsorship, LilithTask,
                     wallet_for)

User = get_user_model()
PW = "pw12345!"


def member(name):
    return User.objects.create_user(name, f"{name}@mcz.test", PW)


def link_accounts(a, b, email="shared@mcz.test"):
    """Give two accounts the same linked sign-in — the STRONG DupeZ signal that
    is actually reachable. The same account email is not: `accounts_user_email_
    ci_uniq` forbids it at the database, so the only cross-email duplicate that
    can exist is this one, which is also the case CLAUDE.md says Corey has."""
    for n, u in enumerate((a, b)):
        OAuthIdentity.objects.create(user=u, provider="google",
                                     provider_uid=f"uid-{u.pk}-{n}", email=email)


def task(user, **kw):
    kw.setdefault("title", "a thing")
    kw.setdefault("source", "self")
    return LilithTask.objects.create(user=user, **kw)


class SelfTaskCapTests(TestCase):
    """The cap is load-bearing: without it, typing is a wage."""

    def setUp(self):
        self.u = member("capper")

    def test_a_self_task_pays_one_coin(self):
        out = L.complete(task(self.u))
        self.assertEqual(out["spinaz"], L.SELF_TASK_SPINAZ)
        self.assertEqual(wallet_for(self.u).spinaz, L.SELF_TASK_SPINAZ)

    def test_the_fourth_one_today_pays_no_coin_and_says_so(self):
        for _ in range(L.SELF_TASK_DAILY_CAP):
            L.complete(task(self.u))
        out = L.complete(task(self.u))
        self.assertEqual(out["spinaz"], 0)
        # The XP still lands — the member did the work, the coin is what is
        # rationed. And they are TOLD, rather than left to notice.
        self.assertTrue(out["xp"])
        self.assertEqual(out["note"], L.VOICE["capped"])
        self.assertEqual(wallet_for(self.u).spinaz, L.SELF_TASK_DAILY_CAP)

    def test_no_energy_on_a_self_task(self):
        """Two currencies for one unverified checkbox is two faucets."""
        self.assertEqual(L.SELF_TASK_ENERGY, 0)
        self.assertEqual(L.complete(task(self.u))["energy"], 0)

    def test_ticking_twice_pays_once(self):
        t = task(self.u)
        L.complete(t)
        again = L.complete(t)
        self.assertTrue(again["already"])
        self.assertEqual(wallet_for(self.u).spinaz, L.SELF_TASK_SPINAZ)

    def test_a_platform_task_pays_its_own_small_coin_once_and_capped(self):
        """A verified task is proven by the platform's own record, so it pays (more than a typed one), once, and under a daily cap."""
        out = L.complete(task(self.u, source="platform", action="post_made", app_key="singz", target="singz:coach"))
        self.assertEqual(out["spinaz"], L.PLATFORM_TASK_SPINAZ)
        self.assertTrue(out["xp"])
        self.assertEqual(L.complete(L.LilithTask.objects.get(user=self.u))["already"], True)
        for _ in range(L.PLATFORM_TASK_DAILY_CAP):
            last = L.complete(task(self.u, source="platform", action="post_made", app_key="singz", target="singz:coach"))
        self.assertEqual(last["spinaz"], 0)               # the day's number is spent: XP still counts, coin does not

    def test_an_automation_pays_nothing_at_all(self):
        out = L.complete(task(self.u, source="auto", kind="auto"))
        self.assertEqual(out["spinaz"], 0)
        self.assertEqual(out["energy"], 0)
        self.assertEqual(out["xp"], 0)
        self.assertEqual(wallet_for(self.u).spinaz, 0)


class RoutineTests(TestCase):
    def setUp(self):
        self.u = member("streaker")
        self.r = LilithRoutine.objects.create(user=self.u, title="warm up")

    def _run_to(self, days):
        """Walk a streak forward without waiting `days` real days."""
        for n in range(days):
            self.r.last_done = timezone.localdate() - timedelta(days=1) if n else None
            self.r.streak = n
            self.r.save(update_fields=["last_done", "streak"])
            out = L.keep_routine(self.r)
        return out

    def test_keeping_it_twice_in_a_day_does_not_advance(self):
        L.keep_routine(self.r)
        out = L.keep_routine(self.r)
        self.assertTrue(out["already"])
        self.assertEqual(self.r.streak, 1)

    def test_seven_days_pays_the_milestone(self):
        out = self._run_to(7)
        self.assertEqual(out["milestone"]["spinaz"], L.ROUTINE_MILESTONES[7])
        self.assertEqual(out["milestone"]["energy"], L.ROUTINE_MILESTONE_ENERGY[7])
        self.assertEqual(wallet_for(self.u).spinaz, L.ROUTINE_MILESTONES[7])

    def test_a_milestone_pays_once_for_life_not_once_per_rebuild(self):
        """Break a run and rebuild it and 7 does not pay again — otherwise the
        optimal play is to break every streak on day eight."""
        self._run_to(7)
        before = wallet_for(self.u).spinaz
        self._run_to(7)
        self.assertEqual(wallet_for(self.u).spinaz, before)

    def test_a_broken_streak_restarts_at_one(self):
        self.r.last_done = timezone.localdate() - timedelta(days=3)
        self.r.streak = 12
        self.r.save(update_fields=["last_done", "streak"])
        self.assertEqual(L.keep_routine(self.r)["streak"], 1)


class BeginnerTests(TestCase):
    def setUp(self):
        self.new = member("newbie")
        self.old = member("veteran")

    def test_a_fresh_account_is_a_beginner(self):
        self.assertTrue(L.is_beginner(self.new))

    def test_a_battle_entry_graduates_you(self):
        from .models import Battle, BattleEntry
        b = Battle.objects.create(host=self.old, title="b")
        BattleEntry.objects.create(battle=b, user=self.new, title="t")
        self.assertFalse(L.is_beginner(self.new))


class GraduationTests(TestCase):
    """Three refusals, three different ways of paying yourself."""

    def setUp(self):
        self.helper = member("helper")
        self.new = member("rookie")
        self.third = member("third")

    def _sponsor(self):
        return L.sponsor(self.helper, self.new)

    def test_sponsoring_pays_nothing_yet(self):
        self._sponsor()
        self.assertEqual(wallet_for(self.helper).spinaz, 0)

    def test_graduating_with_somebody_else_pays_the_helper(self):
        self._sponsor()
        paid = L.graduate(self.new, partner=self.third)
        self.assertEqual(len(paid), 1)
        self.assertEqual(wallet_for(self.helper).spinaz, L.SPONSOR_GRADUATION_SPINAZ)
        self.assertEqual(wallet_for(self.helper).energy, L.SPONSOR_GRADUATION_ENERGY)

    def test_graduating_WITH_the_helper_pays_nothing(self):
        """A pair cannot be its own loop."""
        self._sponsor()
        self.assertEqual(L.graduate(self.new, partner=self.helper), [])
        self.assertEqual(wallet_for(self.helper).spinaz, 0)
        self.assertEqual(LilithSponsorship.objects.get().refused, "graduated with the helper")

    def test_the_helper_being_one_of_several_partners_still_refuses(self):
        """A two-person circle must not become payable by inviting a third."""
        self._sponsor()
        self.assertEqual(L.graduate(self.new, partners=[self.third, self.helper]), [])
        self.assertEqual(wallet_for(self.helper).spinaz, 0)

    def test_a_strong_dupez_link_refuses(self):
        """Same sign-in behind both accounts is one person paying themselves."""
        link_accounts(self.helper, self.new)
        self._sponsor()
        self.assertEqual(L.graduate(self.new, partner=self.third), [])
        self.assertIn("linked", LilithSponsorship.objects.get().refused)

    def test_a_stale_sponsorship_refuses(self):
        row = self._sponsor()
        LilithSponsorship.objects.filter(pk=row.pk).update(
            created_at=timezone.now() - timedelta(days=L.NEW_FOR_DAYS + 1))
        self.assertEqual(L.graduate(self.new, partner=self.third), [])
        self.assertIn("older", LilithSponsorship.objects.get().refused)

    def test_it_pays_once(self):
        self._sponsor()
        L.graduate(self.new, partner=self.third)
        L.graduate(self.new, partner=self.third)
        self.assertEqual(wallet_for(self.helper).spinaz, L.SPONSOR_GRADUATION_SPINAZ)

    def test_you_cannot_sponsor_somebody_already_graduated(self):
        from .models import Battle, BattleEntry
        b = Battle.objects.create(host=self.third, title="b")
        BattleEntry.objects.create(battle=b, user=self.new, title="t")
        self.assertIsNone(L.sponsor(self.helper, self.new))

    def test_you_cannot_sponsor_yourself(self):
        self.assertIsNone(L.sponsor(self.helper, self.helper))


class WorkingTogetherTests(TestCase):
    def setUp(self):
        self.a = member("alfa")
        self.b = member("bravo")

    def test_collabing_with_a_beginner_pays_energy_not_coin(self):
        got = L.collabed_with_beginner(self.a, self.b, beginner=True)
        self.assertEqual(got["energy"], L.COLLAB_WITH_BEGINNER_ENERGY)
        self.assertEqual(wallet_for(self.a).energy, L.COLLAB_WITH_BEGINNER_ENERGY)
        self.assertEqual(wallet_for(self.a).spinaz, 0)

    def test_it_caps_per_day(self):
        for _ in range(L.COLLAB_WITH_BEGINNER_DAILY_CAP):
            L.collabed_with_beginner(self.a, self.b, beginner=True)
        self.assertTrue(L.collabed_with_beginner(self.a, self.b, beginner=True)["capped"])
        self.assertEqual(wallet_for(self.a).energy,
                         L.COLLAB_WITH_BEGINNER_ENERGY * L.COLLAB_WITH_BEGINNER_DAILY_CAP)

    def test_a_strongly_linked_pair_is_paid_nothing(self):
        link_accounts(self.a, self.b)
        self.assertIsNone(L.collabed_with_beginner(self.a, self.b, beginner=True))

    def test_helping_somebody_established_pays_less(self):
        got = L.helped_graduated(self.a, self.b, beginner=False)
        self.assertEqual(got["spinaz"], L.HELP_GRADUATED_SPINAZ)
        self.assertLess(L.HELP_GRADUATED_SPINAZ, L.SPONSOR_GRADUATION_SPINAZ)

    def test_beginners_are_read_before_the_thing_completes(self):
        """The ordering trap this whole design turns on: after a battle entry
        exists, nobody in it is new, so a caller asking afterwards pays zero
        forever with nothing to notice."""
        from .models import Battle, BattleEntry
        before = L.beginners_among([self.a, self.b])
        self.assertEqual(before, {self.a.pk, self.b.pk})
        bt = Battle.objects.create(host=self.a, title="b")
        BattleEntry.objects.create(battle=bt, user=self.b, title="t")
        self.assertNotIn(self.b.pk, L.beginners_among([self.a, self.b]))
        # And with the pre-read set, the payout still lands.
        L.settle_together([self.a, self.b], before)
        self.assertEqual(wallet_for(self.a).energy, L.COLLAB_WITH_BEGINNER_ENERGY)

    def test_settle_never_takes_the_feature_down_with_it(self):
        """A bonus must never be the reason escrow fails to release."""
        self.assertEqual(L.settle_together([None, None], set()),
                         {"beginner": [], "help": [], "graduated": []})


class RewardsTableTests(TestCase):
    """The cost/gain rule: every number stated before anything is pressed."""

    def test_every_payer_in_the_module_appears_in_the_table(self):
        keys = {r["key"] for r in L.rewards_table()}
        for k in ("self_task", "platform_task", "auto_task", "collab_beginner",
                  "sponsor_graduation", "help_graduated"):
            self.assertIn(k, keys)
        for cadence, rungs in L.CADENCE_MILESTONES.items():      # every cadence's every rung is published
            for d in rungs:
                self.assertIn(f"routine_{cadence}_{d}", keys)

    def test_the_table_states_the_caps(self):
        by = {r["key"]: r for r in L.rewards_table()}
        self.assertIn(str(L.SELF_TASK_DAILY_CAP), by["self_task"]["cap"])
        self.assertIn(str(L.COLLAB_WITH_BEGINNER_DAILY_CAP), by["collab_beginner"]["cap"])

    def test_the_table_carries_the_numbers_the_code_pays(self):
        """One place, so the screen cannot state a price the server won't pay."""
        by = {r["key"]: r for r in L.rewards_table()}
        self.assertEqual(by["self_task"]["spinaz"], L.SELF_TASK_SPINAZ)
        self.assertEqual(by["collab_beginner"]["energy"], L.COLLAB_WITH_BEGINNER_ENERGY)
        self.assertEqual(by["sponsor_graduation"]["spinaz"], L.SPONSOR_GRADUATION_SPINAZ)


class TierTests(TestCase):
    def test_a_tier_says_how_many_never_whether(self):
        """catalog.py's rule: a limit that answers 'nothing' is a door out."""
        free = L.tier_limits("free")
        self.assertGreater(free["active_tasks"], 0)
        self.assertGreater(free["routines"], 0)

    def test_automations_are_statz(self):
        """Corey: every automation is StatZ's, whatever the app. The counts still ladder."""
        free, prem, statz = L.tier_limits("free"), L.tier_limits("premium"), L.tier_limits("statz")
        for lim in (free, prem):
            self.assertEqual(lim["auto_schedule_days"], 0)
            self.assertEqual(lim["automation_rules"], 0)
        self.assertGreater(statz["auto_schedule_days"], 0)
        self.assertEqual(statz["automation_rules"], 12)
        self.assertEqual((free["routines"], prem["routines"], statz["routines"]), (3, 6, 12),
                         "Corey's numbers: Free 3, Premium 6, StatZ 12 (Nov 2026)")
        for key in ("recurring_quests", "active_tasks"):
            self.assertGreater(free[key], 0, f"free gets no {key}")
            self.assertGreater(statz[key], free[key], f"{key} does not ladder")

    def test_nothing_here_is_refused_outright(self):
        for t in ("free", "premium", "statz"):
            lim = L.tier_limits(t)
            self.assertTrue(lim["ai_breakdown"], t)
            self.assertTrue(lim["priority_sort"], t)

    def test_priority_is_a_sort_and_never_a_score(self):
        """A single blended number from deadline, money impact and "growth
        value" is computed off fields the member typed and handed back as
        judgement — which teaches padding, not work."""
        self.assertNotIn("smart_priority", L.tier_limits("statz"))
        self.assertTrue(L.tier_limits("free")["priority_sort"])


class ApiTests(TestCase):
    def setUp(self):
        self.u = member("api")
        self.c = APIClient()
        self.c.force_authenticate(self.u)

    def test_the_board_publishes_the_rewards_before_anything_is_pressed(self):
        r = self.c.get("/api/economy/lilith/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["rewards"])
        self.assertEqual(r.data["today"]["self_cap"], L.SELF_TASK_DAILY_CAP)
        self.assertIn("said", r.data)

    def test_a_task_carries_what_ticking_it_pays(self):
        r = self.c.post("/api/economy/lilith/tasks/", {"title": "sing"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["pays"]["spinaz"], L.SELF_TASK_SPINAZ)

    def test_a_task_naming_an_app_is_a_platform_task_and_a_door(self):
        """The client cannot declare its own source — that flag sets the price."""
        r = self.c.post("/api/economy/lilith/tasks/",
                        {"title": "coach it", "app_key": "singz", "target": "singz:coach",
                         "source": "platform"}, format="json")
        self.assertEqual(r.data["source"], "platform")
        self.assertEqual(r.data["open_in"], {"tab": "singz", "target": "singz:coach"})
        self.assertEqual(r.data["pays"]["spinaz"], 0)

    def test_completing_reports_what_the_server_actually_paid(self):
        t = task(self.u)
        r = self.c.post(f"/api/economy/lilith/tasks/{t.pk}/complete/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["spinaz"], L.SELF_TASK_SPINAZ)
        self.assertEqual(r.data["today"]["self_paid"], 1)

    def test_you_cannot_tick_somebody_else_s_task(self):
        t = task(member("other"))
        self.assertEqual(self.c.post(f"/api/economy/lilith/tasks/{t.pk}/complete/").status_code, 404)

    def test_the_task_ceiling_says_what_a_tier_up_buys(self):
        cap = L.tier_limits("free")["active_tasks"]
        LilithTask.objects.bulk_create([LilithTask(user=self.u, title=f"t{n}")
                                        for n in range(cap)])
        r = self.c.post("/api/economy/lilith/tasks/", {"title": "one more"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertTrue(r.data["at_limit"])
        self.assertIn("tier up", r.data["detail"])

    def test_sponsoring_records_and_states_what_it_will_pay(self):
        other = member("fresh")
        r = self.c.post("/api/economy/lilith/sponsor/", {"username": "fresh"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["spinaz"], L.SPONSOR_GRADUATION_SPINAZ)
        self.assertTrue(LilithSponsorship.objects.filter(helper=self.u, newcomer=other).exists())
        self.assertEqual(wallet_for(self.u).spinaz, 0)

    def test_the_board_needs_an_account(self):
        self.assertEqual(APIClient().get("/api/economy/lilith/").status_code, 401)


class TickedForYouTests(TestCase):
    """The hourly sweep rewards a verified task without anybody opening Lilith, and says why in a notification."""

    def setUp(self):
        self.u = User.objects.create_user(username="doer", password="x-test-only-1")

    def _make(self):
        from apps.economy.models import Post
        t = L.LilithTask.objects.create(user=self.u, title="Post something", kind="task", source="platform", action="post_made", goal=1,
                                        app_key="postz", target="postz:composer")
        Post.objects.create(author=self.u, title="mine", description="x")
        return t

    def test_it_ticks_pays_and_tells_without_the_board_being_opened(self):
        from apps.economy.models import Notification, wallet_for
        t = self._make()
        self.assertEqual(L.sweep_for_everyone(), 1)
        t.refresh_from_db()
        self.assertIsNotNone(t.done_at)
        self.assertEqual(wallet_for(self.u).spinaz, L.PLATFORM_TASK_SPINAZ)
        n = Notification.objects.get(user=self.u, kind="lilith_done")
        self.assertIn("Post something", n.text); self.assertIn("You did it", n.text); self.assertIn(f"+{L.PLATFORM_TASK_SPINAZ}", n.text)
        self.assertTrue(n.item_id.startswith("lilith:"))

    def test_a_second_run_pays_and_tells_nothing_more(self):
        from apps.economy.models import Notification, wallet_for
        self._make(); L.sweep_for_everyone()
        self.assertEqual(L.sweep_for_everyone(), 0)
        self.assertEqual(Notification.objects.filter(kind="lilith_done").count(), 1)
        self.assertEqual(wallet_for(self.u).spinaz, L.PLATFORM_TASK_SPINAZ)

    def test_a_typed_task_and_an_automated_one_are_not_swept_or_minted(self):
        from apps.economy.models import wallet_for
        L.LilithTask.objects.create(user=self.u, title="typed", kind="task", source="self")
        self.assertEqual(L.sweep_for_everyone(), 0)
        self.assertEqual(wallet_for(self.u).spinaz, 0)
        self.assertEqual(L.complete(L.LilithTask.objects.create(user=self.u, title="a", kind="auto", source="auto"))["spinaz"], 0)


class EngagementQuestTests(TestCase):
    """Standing daily rewards: nobody sets anything up, the sweep pays what the records prove, once a day, under one ceiling."""

    def setUp(self):
        from apps.economy.models import Membership
        self.u = User.objects.create_user(username="busy", password="x-test-only-1")
        Membership.objects.update_or_create(user=self.u, defaults={"tier": "free", "last_seen": timezone.now()})

    def _post(self, n=1):
        from apps.economy.models import Post
        for i in range(n):
            Post.objects.create(author=self.u, title=f"p{i}", description="x")

    def test_a_member_with_no_tasks_and_no_lilith_visit_is_paid_and_told(self):
        from apps.economy import lilith_engage as E
        from apps.economy.models import Notification, wallet_for
        self._post()
        self.assertEqual(E.sweep_for_everyone(), 1)
        self.assertEqual(wallet_for(self.u).spinaz, 50)
        n = Notification.objects.get(user=self.u, kind="lilith_done")
        self.assertIn("+50", n.text); self.assertIn("make a post", n.text.lower()); self.assertEqual(n.item_id, "lilith:engage")

    def test_once_a_day_not_twice(self):
        from apps.economy import lilith_engage as E
        from apps.economy.models import wallet_for
        self._post(); E.sweep_for_everyone(); self._post(2)
        self.assertEqual(E.sweep_for_everyone(), 0)
        self.assertEqual(wallet_for(self.u).spinaz, 50)

    def test_a_goal_of_three_needs_three(self):
        from apps.economy import lilith_engage as E
        st = E.state(self.u)
        self.assertEqual([q["done"] for q in st["quests"] if q["key"] == "rate3"], [0])
        self.assertTrue(all(q["spinaz"] and q["open_in"]["tab"] for q in st["quests"]))      # the gain and the door, before it is earned

    def test_one_ceiling_across_quests_and_verified_tasks(self):
        from apps.economy import lilith_engage as E
        from apps.economy.models import LilithPayout, wallet_for
        L.LilithPayout.objects.create(user=self.u, kind=LilithPayout.KIND_VERIFIED, spinaz=E.ENGAGE_DAILY_MAX - 2)
        self._post()
        E.sweep(self.u)
        self.assertEqual(wallet_for(self.u).spinaz, 0)             # 2 left is less than the quest's 50: not paid, not partly paid
        self.assertEqual(E.left_today(self.u), 2)

    def test_the_quest_actions_all_exist(self):
        from apps.economy import lilith_actions as A
        from apps.economy import lilith_engage as E
        self.assertTrue(all(q["action"] in A.specs() for q in E.QUESTS))

    def test_a_door_that_only_names_an_app_pays_nothing(self):
        out = L.complete(task(self.u, source="platform", app_key="singz", target="singz:coach"))
        self.assertEqual(out["spinaz"], 0)


class EveryTierEarnsTests(TestCase):
    def test_free_and_statz_are_paid_the_same_and_toward_is_stated(self):
        from apps.economy import lilith_engage as E
        from apps.economy.models import Membership, Post, wallet_for
        for tier in ("free", "statz"):
            u = User.objects.create_user(username=f"t_{tier}", password="x-test-only-1")
            Membership.objects.update_or_create(user=u, defaults={"tier": tier, "last_seen": timezone.now()})
            Post.objects.create(author=u, title="p", description="x")
            E.sweep(u)
            self.assertEqual(wallet_for(u).spinaz, 50, tier)
            self.assertGreater(E.state(u)["toward"]["statz"], E.state(u)["toward"]["premium"])


class LedgerWordsTests(TestCase):
    """LogZ showed members "Lilith — daily_engage"."""

    def test_every_payout_is_worded_and_old_lines_are_too(self):
        import pathlib
        import re
        from . import lilith_engage as E
        from .models import Transaction
        src = "".join(pathlib.Path(__file__).with_name(n).read_text() for n in ("lilith_taskz.py", "lilith_engage.py"))
        kinds = set(re.findall(r'_pay\([\w.]+, "(\w+)"', src)) | {"task_xp", E.KIND} | {
            v for k, v in vars(LilithPayout).items() if k.startswith("KIND_")}
        self.assertEqual(kinds - set(L.PAID_FOR), set())
        for q in E.QUESTS:
            self.assertIn("daily reward: ", L.paid_note(E.KIND, f"eng:{q['key']}:2026-12-25"))
        u = member("words")
        L._pay(u, E.KIND, spinaz=50, ref="eng:post:2026-12-25")
        Transaction.objects.create(user=u, kind="reward", resource="spinaz", amount=50, amount_cents=0, dev_tax_cents=0, note="Lilith — daily_engage")
        c = APIClient()
        c.force_authenticate(u)
        notes = [e["note"] for e in c.get("/api/economy/logz/").data["entries"]]
        self.assertIn("Lilith — a daily reward", notes)
        self.assertFalse([n for n in notes if "_" in n], notes)
        self.assertEqual(L.readable_note("Bought a beat"), "Bought a beat")
