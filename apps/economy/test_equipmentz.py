"""EquipmentZ: the ONE inventory list (it replaced the name InVenTorieZ), with where each piece was bought, and a way to bring in a wish that
was got or a reward that was claimed. No second list, nothing spent, and a link is cleaned, never trusted."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .inventoryz import inventory_shown
from .models import LilithReward, WishItem, profile_for
from .social import INVENTORY_MAX, clean_inventory

User = get_user_model()
E, IMP, LINK = "/api/economy/equipmentz/", "/api/economy/equipmentz/import/", "/api/economy/equipmentz/link/"


def member(name):
    return User.objects.create_user(name, f"{name}@mcz.test", "pw12345!")


def api(u):
    c = APIClient(); c.force_authenticate(u); return c


class LinkOnAPieceTests(TestCase):
    def test_the_profile_cleaner_keeps_a_good_link_and_drops_a_bad_one_without_refusing(self):
        out = clean_inventory([
            {"name": "SM7B", "kind": "microphone", "link": "sweetwater.com/store/detail/SM7B"},
            {"name": "Evil", "kind": "other", "link": "javascript:alert(1)"},
            {"name": "Login", "kind": "other", "link": "https://u:p@shop.com/x"},
        ])
        self.assertEqual(out[0]["link"], "https://sweetwater.com/store/detail/SM7B")
        self.assertNotIn("link", out[1])
        self.assertNotIn("link", out[2])
        self.assertEqual(len(out), 3)                              # the piece is kept, only the link goes

    def test_a_link_survives_a_profile_save_that_sends_the_piece_back(self):
        u = member("l1"); c = api(u)
        c.post("/api/economy/profile/", {"inventory": [{"name": "SM7B", "kind": "microphone", "link": "https://shop.example.com/m"}]}, format="json")
        got = c.get(E).data["items"]
        self.assertEqual(got[0]["link"], "https://shop.example.com/m")

    def test_set_change_and_clear_where_it_was_bought(self):
        u = member("l2"); c = api(u)
        p = profile_for(u); p.inventory = [{"name": "SM7B", "kind": "microphone", "where": "studio", "note": ""}]; p.save()
        r = c.patch(LINK, {"name": " sm7b ", "link": "shop.example.com/sm7b"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["items"][0]["link"], "https://shop.example.com/sm7b")
        r = c.patch(LINK, {"name": "SM7B", "link": ""}, format="json")
        self.assertNotIn("link", r.data["items"][0])
        for bad in ("javascript:x", "ftp://a.com/b", "https://u:p@a.com/b", "https://localhost/x"):
            self.assertEqual(c.patch(LINK, {"name": "SM7B", "link": bad}, format="json").status_code, 400, bad)
        self.assertEqual(c.patch(LINK, {"name": "Nope", "link": "https://a.com/b"}, format="json").status_code, 404)

    def test_another_member_sees_the_link_where_they_see_the_piece_and_the_worth_only_if_allowed(self):
        owner = member("l3")
        p = profile_for(owner)
        p.inventory = [{"name": "SM7B", "kind": "microphone", "where": "studio", "note": "", "price_cents": 39900,
                        "link": "https://shop.example.com/m"}]
        p.visibility = {"inventory_value": "private"}
        p.save()
        shown = inventory_shown(profile_for(owner), member("l3b"))
        self.assertEqual(shown[0]["link"], "https://shop.example.com/m")
        self.assertNotIn("price_cents", shown[0])

    def test_equipmentz_is_the_whole_inventory_clothes_included(self):
        u = member("l4")
        p = profile_for(u)
        p.inventory = [{"name": "Strat", "kind": "instrument"}, {"name": "Hoodie", "kind": "clothing"}]; p.save()
        d = api(u).get(E).data
        self.assertEqual([x["name"] for x in d["items"]], ["Strat", "Hoodie"])
        self.assertEqual(d["count"], 2)
        self.assertIn("clothes", d["note"])


class ImportTests(TestCase):
    def setUp(self):
        self.u = member("i1"); self.c = api(self.u)

    def wish(self, **kw):
        return WishItem.objects.create(user=self.u, **{"name": "Boss DS-1", "kind": "gear", "price_cents": 5900,
                                                       "link": "https://shop.example.com/ds1", **kw})

    def test_a_got_wish_is_offered_and_comes_in_with_its_name_and_link_but_not_its_price(self):
        w = self.wish(got_at=timezone.now())
        self.wish(name="Not yet")                                   # not got, no reward: not offered
        d = self.c.get(E).data
        self.assertEqual([x["name"] for x in d["importable"]], ["Boss DS-1"])
        self.assertEqual(d["importable"][0]["source"], "wishlistz")
        r = self.c.post(IMP, {"wish": w.pk, "kind": "outboard", "where": "studio"}, format="json")
        self.assertEqual(r.status_code, 201)
        piece = r.data["items"][0]
        self.assertEqual((piece["name"], piece["kind"], piece["where"], piece["link"]), ("Boss DS-1", "outboard", "studio", "https://shop.example.com/ds1"))
        self.assertNotIn("price_cents", piece)
        self.assertEqual(r.data["importable"], [])                  # now a piece, so no longer offered

    def test_the_price_comes_over_as_worth_only_when_ticked(self):
        w = self.wish(got_at=timezone.now())
        r = self.c.post(IMP, {"wish": w.pk, "with_price": True}, format="json")
        self.assertEqual(r.data["items"][0]["price_cents"], 5900)

    def test_a_claimed_reward_offers_its_wish_and_importing_marks_it_got(self):
        w = self.wish()
        LilithReward.objects.create(user=self.u, title="Boss DS-1", wish=w, goal=1, earned_at=timezone.now(), claimed_at=timezone.now())
        d = self.c.get(E).data
        self.assertEqual(d["importable"][0]["source"], "rewardz")
        self.assertIn("Claimed on ReWardZ", d["importable"][0]["source_label"])
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 201)
        self.assertTrue(WishItem.objects.get(pk=w.pk).got_at)

    def test_a_wish_that_is_neither_got_nor_claimed_is_refused(self):
        w = self.wish()
        r = self.c.post(IMP, {"wish": w.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("what you own", r.data["detail"])
        self.assertEqual(profile_for(self.u).inventory, [])

    def test_a_got_clothes_wish_comes_in_as_clothing(self):
        w = self.wish(kind="merch", got_at=timezone.now(), name="Tour hoodie")
        d = self.c.get(E).data
        self.assertEqual(d["importable"][0]["kind"], "clothing")
        r = self.c.post(IMP, {"wish": w.pk}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["items"][0]["kind"], "clothing")

    def test_twice_is_refused_and_so_is_somebody_elses_wish(self):
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 201)
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 400)
        theirs = WishItem.objects.create(user=member("i2"), name="Theirs", got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": theirs.pk}, format="json").status_code, 400)
        self.assertEqual(self.c.post(IMP, {"wish": "x"}, format="json").status_code, 400)

    def test_bad_kind_or_place_is_refused_not_guessed(self):
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk, "kind": "spaceship"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(IMP, {"wish": w.pk, "where": "moon"}, format="json").status_code, 400)

    def test_a_full_inventory_refuses_a_new_piece(self):
        p = profile_for(self.u)
        p.inventory = [{"name": f"p{i}", "kind": "other"} for i in range(INVENTORY_MAX)]; p.save()
        w = self.wish(got_at=timezone.now())
        self.assertEqual(self.c.post(IMP, {"wish": w.pk}, format="json").status_code, 402)

    def test_it_is_the_one_list_and_spends_nothing(self):
        import inspect
        from . import equipmentz
        src = inspect.getsource(equipmentz)
        for prim in ("spend_spinaz", "award_spinaz", "award_energy", "charge_ai_usage", "wallet_for"):
            self.assertNotIn(prim, src)
        self.assertNotIn("models.Model", src)                      # no table of its own


class SkillTieTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("st1", "st1@mcz.test", "pw12345!")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        p = profile_for(self.u)
        p.personas = [{"name": "Independent Artist", "emoji": "🎤", "skills": [
            {"name": "Singer", "periods": [{"start": "2020-01-01", "end": ""}]}, {"name": "Guitarist"}]}]
        p.inventory = [{"name": "Shure SM7B", "kind": "instrument", "where": "home"}, {"name": "Strat", "kind": "instrument", "where": "home"}]
        p.save()

    def tie(self, name, skills):
        return self.c.patch("/api/economy/equipmentz/skills/", {"name": name, "skills": skills}, format="json")

    def test_a_piece_is_tied_to_skills_the_member_has_and_never_others(self):
        r = self.tie("Shure SM7B", ["Singer"])
        self.assertEqual(r.status_code, 200)
        piece = next(x for x in r.data["items"] if x["name"] == "Shure SM7B")
        self.assertEqual([s["skill"] for s in piece["skills"]], ["Singer"])
        self.assertEqual(self.tie("Strat", ["Drummer"]).status_code, 400)          # not on their profile
        self.assertEqual(self.tie("Nope", ["Singer"]).status_code, 404)
        self.assertEqual(self.tie("Strat", ["Singer", "Guitarist", "Singer"]).status_code, 200)   # repeats fold

    def test_a_tie_moves_no_rating_and_no_experience(self):
        from .ratez import declared_skills
        before = [s for p in declared_skills(self.u) for s in p["skills"]]
        self.tie("Shure SM7B", ["Singer"])
        after = [s for p in declared_skills(self.u) for s in p["skills"]]
        for k in ("rating", "count", "years", "learned"):
            self.assertEqual([s[k] for s in before], [s[k] for s in after], k)

    def test_by_skill_says_the_next_step_for_what_is_missing_and_never_a_zero(self):
        self.tie("Shure SM7B", ["Singer"])
        rows = {r["skill"]: r for r in self.c.get(E).data["by_skill"]}
        self.assertEqual(rows["Singer"]["gear"], ["Shure SM7B"])
        self.assertIsNone(rows["Singer"]["rating"])
        self.assertEqual(rows["Singer"]["cta"]["tab"], "postz")                  # unrated: get it rated
        self.assertIsNone(rows["Guitarist"]["years"])
        self.assertEqual(rows["Guitarist"]["gear"], [])

    def test_a_skill_that_is_removed_stops_showing_and_is_not_remapped(self):
        self.tie("Shure SM7B", ["Singer"])
        p = profile_for(self.u); p.personas = [{"name": "Independent Artist", "emoji": "🎤", "skills": [{"name": "Guitarist"}]}]; p.save()
        piece = next(x for x in self.c.get(E).data["items"] if x["name"] == "Shure SM7B")
        self.assertEqual(piece["skills"], [])

    def test_other_members_never_see_the_tie(self):
        self.tie("Shure SM7B", ["Singer"])
        p = profile_for(self.u)
        stranger = User.objects.create_user("st2", "st2@mcz.test", "pw12345!")
        for viewer in (stranger, None):
            self.assertTrue(all("skills" not in x for x in inventory_shown(p, viewer)))
        self.assertTrue(any("skills" in x for x in inventory_shown(p, self.u)))


class SinceTests(TestCase):
    """The RPG character sheet's 'since you equipped it' — a before-and-after, never a bonus."""
    def setUp(self):
        import datetime
        from .models import SkillRating
        self.u = User.objects.create_user("sn1", "sn1@mcz.test", "pw12345!")
        self.c = APIClient(); self.c.force_authenticate(self.u)
        p = profile_for(self.u)
        p.personas = [{"name": "Artist", "emoji": "🎤", "skills": [{"name": "Singer", "periods": [{"start": "2020-01-01", "end": ""}]}]}]
        p.inventory = [{"name": "SM7B", "kind": "instrument", "where": "home"}]
        p.save()
        self.day = datetime.date.today() - datetime.timedelta(days=30)
        self.mk = SkillRating
        self.n = 0

    def rate(self, scores, when):
        import datetime
        for sc in scores:
            self.n += 1
            r = User.objects.create_user(f"r{self.n}", f"r{self.n}@mcz.test", "pw12345!")
            row = self.mk.objects.create(rater=r, subject=self.u, skill="Singer", item_id=f"post:{self.n}", score=sc)
            self.mk.objects.filter(pk=row.pk).update(created_at=datetime.datetime.combine(when, datetime.time(12), tzinfo=datetime.timezone.utc))

    def tie(self, **kw):
        body = {"name": "SM7B", "skills": ["Singer"], **kw}
        r = self.c.patch("/api/economy/equipmentz/skills/", body, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return next(x for x in r.data["items"] if x["name"] == "SM7B")["skills"][0]["since"]

    def test_a_rise_and_a_fall_are_both_said_with_their_counts(self):
        import datetime
        self.rate([5, 5, 5], self.day - datetime.timedelta(days=10))
        self.rate([8, 8, 8], self.day + datetime.timedelta(days=5))
        s = self.tie(acquired=self.day.isoformat())
        self.assertEqual((s["rating_before"], s["rating_now"], s["rating_change"]), (5, 8, 3))
        self.assertEqual((s["ratings_before"], s["ratings_since"]), (3, 3))
        self.rate([1, 1, 1, 1, 1], self.day + datetime.timedelta(days=6))
        s = self.tie(acquired=self.day.isoformat())
        self.assertLess(s["rating_change"], 0)                 # a decrease is shown, not hidden

    def test_one_vote_is_not_a_trend(self):
        import datetime
        self.rate([5, 5, 5], self.day - datetime.timedelta(days=10))
        self.rate([9], self.day + datetime.timedelta(days=5))
        s = self.tie(acquired=self.day.isoformat())
        self.assertIsNone(s["rating_change"])
        self.assertIn("Not enough ratings", s["rating_why"])

    def test_no_day_no_block_and_the_tie_changes_nothing_it_measures(self):
        self.assertIsNone(self.tie())
        before = self.mk.objects.filter(subject=self.u).count()
        self.tie(acquired=self.day.isoformat())
        self.assertEqual(self.mk.objects.filter(subject=self.u).count(), before)

    def test_future_and_junk_days_are_refused_and_others_cannot_see_the_day(self):
        import datetime
        url = "/api/economy/equipmentz/skills/"
        for bad in ((datetime.date.today() + datetime.timedelta(days=3)).isoformat(), "yesterday"):
            self.assertEqual(self.c.patch(url, {"name": "SM7B", "skills": [], "acquired": bad}, format="json").status_code, 400)
        self.tie(acquired=self.day.isoformat())
        stranger = User.objects.create_user("sn2", "sn2@mcz.test", "pw12345!")
        self.assertTrue(all("acquired" not in x for x in inventory_shown(profile_for(self.u), stranger)))

    def test_importing_a_wish_records_the_day_it_was_got(self):
        w = WishItem.objects.create(user=self.u, name="Rode NT1", got_at=timezone.now())
        r = self.c.post("/api/economy/equipmentz/import/", {"wish": w.pk}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(next(x for x in r.data["items"] if x["name"] == "Rode NT1")["acquired"], timezone.now().date().isoformat())


class CoachSinceTests(SinceTests):  # noqa: runs the parent tests too
    """The coach is the main before-and-after: it hears the take."""
    def take(self, overall, when, **dims):
        import datetime
        from .models import TakeScore
        t = TakeScore.objects.create(user=self.u, app_key="singz", overall=overall, scores=dims)
        TakeScore.everything.filter(pk=t.pk).update(created_at=datetime.datetime.combine(when, datetime.time(12), tzinfo=datetime.timezone.utc))

    def test_the_coach_scores_before_and_since_with_dimensions_and_a_fall_is_shown(self):
        import datetime
        d = self.day
        for i in range(3):
            self.take(5, d - datetime.timedelta(days=5 + i), pitch=4, tone=6)
        for i in range(3):
            self.take(8, d + datetime.timedelta(days=2 + i), pitch=9, tone=5)
        c = self.tie(acquired=d.isoformat())["coach"]
        self.assertEqual(c["app"], "singz")
        self.assertEqual(c["overall"], {"before": 5, "now": 8, "change": 3})
        dims = {x["key"]: x for x in c["dimensions"]}
        self.assertEqual(dims["pitch"]["change"], 5)
        self.assertEqual(dims["tone"]["change"], -1)           # a decrease is a number too
        self.assertEqual((c["takes_before"], c["takes_since"]), (3, 3))

    def test_too_few_takes_is_said_never_a_delta(self):
        import datetime
        self.take(5, self.day - datetime.timedelta(days=3))
        self.take(9, self.day + datetime.timedelta(days=3))
        c = self.tie(acquired=self.day.isoformat())["coach"]
        self.assertIsNone(c["overall"])
        self.assertIn("Not enough coach takes", c["why"])

    def test_a_not_mine_take_is_left_out(self):
        import datetime
        from .models import TakeScore
        for i in range(3):
            self.take(5, self.day - datetime.timedelta(days=4 + i))
            self.take(7, self.day + datetime.timedelta(days=1 + i))
        TakeScore.everything.filter(user=self.u, overall=7).update(not_mine=True)
        c = self.tie(acquired=self.day.isoformat())["coach"]
        self.assertEqual(c["takes_since"], 0)                   # the not-mine takes never count
        self.assertIsNone(c["overall"])
