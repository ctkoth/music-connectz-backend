from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from . import genredetect
from .models import KeyVoiceUse

URL = "/api/economy/genredetect/"


def reply(text, code=200):
    r = mock.Mock(status_code=code, text=text)
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return r


@mock.patch.object(genredetect, "gemini_key", return_value="k")
class GenreDetectTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("genrefan", password="x-long-enough-1")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def post(self, answer, code=200, mime="audio/wav"):
        with mock.patch.object(genredetect, "generate_content", return_value=(reply(answer, code), ["m"])):
            return self.client.post(URL, {"clip": SimpleUploadedFile("c.wav", b"RIFF1234", content_type=mime)})

    def test_a_listed_genre_comes_back_as_the_picker_spells_it(self, _key):
        res = self.post('```json\n{"genre": "boom bap"}\n```')
        self.assertEqual(res.data["genre"], "Boom Bap")
        self.assertEqual(KeyVoiceUse.objects.filter(user=self.user, kind="genre").count(), 1)

    def test_unsure_or_off_the_list_is_no_genre(self, _key):
        for answer in ('{"genre": ""}', '{"genre": "Sea Shanty"}'):
            self.assertEqual(self.post(answer).data["genre"], "")

    def test_a_failed_run_is_not_counted(self, _key):
        self.assertEqual(self.post("nope").status_code, 502)
        self.assertEqual(self.post('{"genre": "Trap"}', code=500).status_code, 502)
        self.assertEqual(self.post('{"genre": "Trap"}', mime="text/plain").status_code, 400)
        self.assertEqual(KeyVoiceUse.objects.count(), 0)

    def test_the_daily_count_stops_it_without_calling_the_model(self, _key):
        KeyVoiceUse.objects.bulk_create(
            [KeyVoiceUse(user=self.user, kind="genre", units=1) for _ in range(20)])
        with mock.patch.object(genredetect, "generate_content") as gen:
            res = self.client.post(URL, {"clip": SimpleUploadedFile("c.wav", b"RIFF", content_type="audio/wav")})
        self.assertEqual(res.status_code, 429)
        gen.assert_not_called()

    def test_get_states_the_price_and_what_is_left(self, _key):
        res = self.client.get(URL)
        self.assertEqual((res.data["cost_cents"], res.data["remaining"]), (0, 20))
