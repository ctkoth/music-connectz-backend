"""Write, read and delete one tiny file through the storage now in force, and say what failed.

    python manage.py check_storage

A member's "We couldn't store that picture (error: HTTPClientError)" names only the outermost exception. This walks the cause
chain and names the endpoint HOST (never a key or the bucket's secret), so a bad S3_ENDPOINT_URL, a TLS failure and a refused
credential read as three different answers. Run it in the Render shell; it leaves nothing behind on success.
"""
import os
from urllib.parse import urlparse

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Round-trip one tiny file through the media storage and report the real error."

    def handle(self, *args, **opts):
        ep = os.environ.get("S3_ENDPOINT_URL") or ""
        u = urlparse(ep)
        self.stdout.write(f"backend: {type(default_storage).__name__}")
        if os.environ.get("S3_BUCKET_NAME"):
            self.stdout.write(f"bucket set: yes · endpoint: {u.scheme}://{u.netloc}{u.path or ''}" if ep else
                              "bucket set: yes · endpoint: (none — AWS S3 default)")
            if u.path not in ("", "/"):
                self.stdout.write(self.style.WARNING("endpoint has a PATH — R2/S3 endpoints are host only, and the bucket goes in "
                                                     "S3_BUCKET_NAME. That alone produces HTTPClientError."))
        name = None
        try:
            name = default_storage.save("healthcheck/check_storage.txt", ContentFile(b"ok"))
            assert default_storage.exists(name), "saved, but exists() says no"
            with default_storage.open(name) as fh:
                assert fh.read() == b"ok", "read back different bytes"
            self.stdout.write(self.style.SUCCESS(f"OK — wrote, read and will delete {name}"))
        except Exception as exc:
            self.stdout.write(self.style.ERROR(f"FAILED: {type(exc).__name__}"))
            cause, depth = exc, 0
            while cause is not None and depth < 6:
                self.stdout.write(f"  {'caused by ' if depth else ''}{type(cause).__module__}.{type(cause).__name__}: {str(cause)[:200]}")
                cause = cause.__cause__ or cause.__context__ or (getattr(cause, "kwargs", {}) or {}).get("error")
                depth += 1
        finally:
            if name:
                try:
                    default_storage.delete(name)
                except Exception:
                    pass
