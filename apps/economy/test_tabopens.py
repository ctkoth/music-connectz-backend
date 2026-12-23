from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import TabDay

U = get_user_model()


class TabOpenTests(APITestCase):
    def test_counts_add_up_and_junk_is_refused(self):
        for _ in range(3):
            self.assertEqual(self.client.post("/api/economy/tabopen/", {"app": "singz"}, format="json").status_code, 204)
        self.assertEqual(TabDay.objects.get(app_key="singz").opens, 3)
        for bad in ("", "Has Space", "x" * 30, None, 5):
            self.assertEqual(self.client.post("/api/economy/tabopen/", {"app": bad}, format="json").status_code, 400)

    def test_stores_no_person(self):
        names = {f.name for f in TabDay._meta.get_fields()}
        self.assertEqual(names, {"id", "day", "app_key", "opens"})

    def test_summary_is_owner_only(self):
        u = U.objects.create_user("plain", password="pw-12345-xyz")
        self.client.force_authenticate(u)
        self.assertEqual(self.client.get("/api/economy/tabopen/summary/").status_code, 403)

    def test_the_owners_signed_in_opens_are_not_counted(self):
        from datetime import timedelta
        from rest_framework_simplejwt.tokens import AccessToken
        owner = U.objects.create_user("boss", password="x", is_staff=True)
        member = U.objects.create_user("fan", password="x")
        fresh, stale = AccessToken.for_user(owner), AccessToken.for_user(owner)
        stale.set_exp(lifetime=-timedelta(minutes=5))
        for token, slug in ((fresh, "funnelz"), (stale, "funnelz"), (AccessToken.for_user(member), "singz"), ("junk", "rapz")):
            r = self.client.post("/api/economy/tabopen/", {"app": slug}, format="json", HTTP_AUTHORIZATION=f"Bearer {token}")
            self.assertEqual(r.status_code, 204)
        self.assertEqual(dict(TabDay.objects.values_list("app_key", "opens")), {"singz": 1, "rapz": 1})
