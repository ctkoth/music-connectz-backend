"""A big file is kept: extra checksums off, and one that fails in parts is sent again in one piece."""
from unittest.mock import patch

from botocore.exceptions import ClientError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TransactionTestCase
from rest_framework.test import APIClient
from storages.backends.s3 import S3Storage

from apps.economy.models import Upload
from music_connectz.mediastorage import MediaStorage, client_config, env, why

REFUSED = ClientError({"Error": {"Code": "InvalidRequest", "Message": "checksum type not supported"}}, "UploadPart")


class MediaStorageTests(SimpleTestCase):
    def storage(self):
        return MediaStorage(bucket_name="b", access_key="k", secret_key="s", client_config=client_config())

    def test_a_pasted_line_break_never_reaches_a_header(self):
        with patch.dict("os.environ", {"S3_ACCESS_KEY_ID": ' "abc123"\r\n', "S3_REGION": "\n"}):
            self.assertEqual(env("S3_ACCESS_KEY_ID"), "abc123")
            self.assertEqual(env("S3_REGION", "auto"), "auto")
            self.assertIsNone(env("S3_NOT_SET", None))

    def test_no_extra_checksum_is_sent(self):
        c = self.storage().client_config
        self.assertEqual((c.request_checksum_calculation, c.response_checksum_validation, c.signature_version),
                         ("when_required", "when_required", "s3v4"))

    def test_a_file_refused_in_parts_goes_again_whole_from_its_start(self):
        st, seen = self.storage(), []

        def save(self, name, content):
            seen.append((self is st, self.transfer_config.multipart_threshold, content.read()))
            if len(seen) == 1:
                raise REFUSED
            return name
        with patch.object(S3Storage, "_save", save), self.assertLogs("music_connectz.mediastorage", "WARNING") as log:
            self.assertEqual(st._save("a.wav", ContentFile(b"sound")), "a.wav")
        self.assertEqual([x[2] for x in seen], [b"sound", b"sound"])
        self.assertTrue(seen[0][0]); self.assertFalse(seen[1][0])
        self.assertGreater(seen[1][1], 5000 * 1024 * 1024)
        self.assertLess(st.transfer_config.multipart_threshold, 100 * 1024 * 1024)      # everybody else's sending is unchanged
        self.assertIn("InvalidRequest", log.output[0])

    def test_refused_both_ways_is_still_an_error(self):
        with patch.object(S3Storage, "_save", side_effect=REFUSED), self.assertLogs("music_connectz.mediastorage", "WARNING"):
            with self.assertRaises(ClientError):
                self.storage()._save("a.wav", ContentFile(b"x"))

    def test_why_names_the_storages_own_code(self):
        self.assertEqual(why(REFUSED), "ClientError InvalidRequest checksum type not supported")


class OnlyTheOwnerIsToldWhyTests(TransactionTestCase):
    def send(self, name):
        user = get_user_model().objects.create_user(name, password="x"); c = APIClient(); c.force_authenticate(user)
        with patch("django.core.files.storage.FileSystemStorage._save", side_effect=REFUSED), self.assertLogs("apps.economy.views", "ERROR"):
            r = c.post("/api/economy/uploads/", {"file": SimpleUploadedFile("a.wav", b"1234")}, format="multipart")
        self.assertEqual(r.status_code, 503); self.assertFalse(Upload.objects.exists())
        return r.data["detail"]

    def test_member_and_owner(self):
        self.assertNotIn("InvalidRequest", self.send("sam"))
        with patch("apps.economy.views.is_owner", return_value=True):
            self.assertIn("InvalidRequest", self.send("boss"))
