"""NationalitieZ as a ProfileZ child: counts of what members DECLARED and let this viewer see, and the member search's
`?heritage=` through the same door. A heritage nobody said has no tile; a private one is neither counted nor matched."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.economy.models import profile_for

User = get_user_model()
M = "/api/economy/metricz/nationalitiez/"


def member(name, nats=None, **vis):
    u = User.objects.create_user(name, f"{name}@e.com", "pw-Long-enough-1")
    p = profile_for(u)
    p.nationalities = nats or []
    if vis:
        p.visibility = vis
    p.save()
    return u


class NationalitieZTests(TestCase):
    def setUp(self):
        self.me = member("me", ["Nigerian", "Irish"])
        member("a", ["Irish"])
        member("b", ["Irish", "Irish", " Irish "])            # repeats fold to one
        member("hidden", ["Irish", "Peruvian"], nationalities="private")
        member("nobody")
        self.c = APIClient()
        self.c.force_authenticate(self.me)

    def opt(self, d, key):
        return next((o for o in d["options"] if o["key"] == key), None)

    def test_options_are_what_somebody_declared_most_common_first(self):
        d = self.c.get(M).data
        self.assertEqual(d["kind"], "nationalitiez")
        self.assertEqual([o["key"] for o in d["options"]], ["Irish", "Nigerian"])
        self.assertEqual(self.opt(d, "Irish")["count"], 3)         # me, a, b — not the member who keeps it private
        self.assertEqual(self.opt(d, "Nigerian")["count"], 1)
        self.assertIsNone(self.opt(d, "Peruvian"))                 # only a private member said it: no tile, no hint
        self.assertEqual(d["mine"], ["Nigerian", "Irish"])
        self.assertTrue(self.opt(d, "Irish")["mine"])
        self.assertFalse(d["adult_only"])
        self.assertEqual(d["set_in"], {"tab": "profilez", "target": "nationalities"})

    def test_a_private_heritage_is_not_counted_so_no_tile_discloses_it(self):
        self.assertEqual(self.opt(self.c.get(M).data, "Irish")["count"], 3)
        # the owner sees their own
        h = APIClient(); h.force_authenticate(User.objects.get(username="hidden"))
        self.assertEqual(self.opt(h.get(M).data, "Peruvian")["count"], 1)

    def test_undeclared_travels_with_the_list(self):
        self.assertEqual(self.c.get(M).data["undeclared"], 2)      # nobody, and the one who keeps it private

    def test_the_member_search_filters_by_heritage_through_the_same_wall(self):
        member("n", ["Nigerian"])
        r = self.c.get("/api/economy/members/?heritage=Irish").data["members"]
        self.assertEqual(sorted(m["username"] for m in r), ["a", "b"])      # the search never lists the caller
        r = self.c.get("/api/economy/members/?heritage=Peruvian").data["members"]
        self.assertEqual(r, [])                                    # declared, but private: not findable by it
        r = self.c.get("/api/economy/members/?heritage=Nigerian,Peruvian").data["members"]
        self.assertEqual([m["username"] for m in r], ["n"])

    def test_a_minor_can_use_it_because_heritage_is_not_substance_or_attraction(self):
        from django.utils import timezone
        kid = member("kid", ["Irish"])
        p = profile_for(kid); p.birthday = f"{timezone.localdate().year - 15}-01-15"; p.save()
        k = APIClient(); k.force_authenticate(kid)
        d = k.get(M).data
        self.assertNotIn("locked", d)
        self.assertTrue(d["options"])
