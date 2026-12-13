"""A pooled DATABASE_URL must not break the app (see dbconfig.py)."""
import dj_database_url
from django.test import SimpleTestCase

from music_connectz.dbconfig import is_pooled, make_pool_safe

DIRECT = "postgresql://u:p@ep-twilight-art-1234.c-16.us-east-1.aws.neon.tech/neondb?sslmode=require"
POOLED = "postgresql://u:p@ep-twilight-art-1234-pooler.c-16.us-east-1.aws.neon.tech/neondb?sslmode=require"


class IsPooledTests(SimpleTestCase):
    def test_neon_pooler_host_is_pooled(self):
        self.assertTrue(is_pooled(POOLED))

    def test_direct_host_is_not(self):
        self.assertFalse(is_pooled(DIRECT))

    def test_other_hosts_are_not(self):
        self.assertFalse(is_pooled("postgres://u:p@dpg-abc-a.oregon-postgres.render.com/db"))
        self.assertFalse(is_pooled("postgres://u:p@localhost:5432/db"))
        self.assertFalse(is_pooled(""))

    def test_pooler_only_counts_in_the_first_label(self):
        self.assertFalse(is_pooled("postgres://u:p@db.my-pooler.example.com/db"))


class MakePoolSafeTests(SimpleTestCase):
    def _db(self, url, options=None):
        db = dj_database_url.parse(url, conn_max_age=600, ssl_require=True)
        if options is not None:
            db.setdefault("OPTIONS", {})["options"] = options
        return db

    def test_server_side_cursors_are_turned_off(self):
        db = self._db(POOLED)
        make_pool_safe(db)
        self.assertTrue(db["DISABLE_SERVER_SIDE_CURSORS"])

    def test_statement_timeout_is_not_sent(self):
        db = self._db(POOLED, "-c statement_timeout=30000")
        make_pool_safe(db)
        self.assertNotIn("options", db["OPTIONS"])

    def test_other_startup_settings_are_kept(self):
        db = self._db(POOLED, "-c statement_timeout=30000 -c search_path=public")
        make_pool_safe(db)
        self.assertEqual(db["OPTIONS"]["options"], "-c search_path=public")

    def test_ssl_and_connect_timeout_are_untouched(self):
        db = self._db(POOLED)
        db["OPTIONS"]["connect_timeout"] = 10
        make_pool_safe(db)
        self.assertEqual(db["OPTIONS"]["sslmode"], "require")
        self.assertEqual(db["OPTIONS"]["connect_timeout"], 10)
