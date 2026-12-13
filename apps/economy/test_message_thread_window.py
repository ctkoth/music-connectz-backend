from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Message


class ThreadShowsTheNewestTests(TestCase):
    def test_a_long_chat_keeps_the_newest_messages_oldest_first(self):
        User = get_user_model()
        a, b = User.objects.create_user("ta", password="x"), User.objects.create_user("tb", password="x")
        Message.objects.bulk_create([Message(sender=a, recipient=b, body=str(i)) for i in range(205)])
        client = APIClient()
        client.force_authenticate(a)
        got = [m["body"] for m in client.get("/api/economy/messages/?with=tb").json()["messages"]]
        self.assertEqual((len(got), got[0], got[-1]), (200, "5", "204"))
