"""Where member uploads go when there is a bucket: the S3 backend, set up so a large file is really kept.

Found Dec 26, 2026: every upload was refused ("That file didn't save on our side") because a storage key had been pasted with a line
break at its end. The key goes into a request header, a header can't hold a line break, and boto3 reports only "HTTPClientError". So
the settings are read through `env`, which takes out what a paste adds.

Two more things are here from before that was known, and stay because they do no harm: boto3's newer extra checksums, which some
buckets that aren't Amazon's have refused, are only sent when needed; and a file that fails in parts is sent once more in one piece.
"""
import copy
import logging
import os

from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from storages.backends.s3 import S3Storage

logger = logging.getLogger(__name__)

MB = 1024 * 1024
ONE_PIECE_MAX = 5000 * MB


def env(name, default=""):
    """A storage setting without the spaces, line breaks or quotes a paste adds. None of these values can hold one."""
    return "".join((os.environ.get(name) or "").split()).strip("\"'") or default


def client_config(signature_version="s3v4"):
    return Config(signature_version=signature_version, request_checksum_calculation="when_required",
                  response_checksum_validation="when_required", retries={"max_attempts": 5, "mode": "standard"})


def why(exc):
    """What the storage itself said, short: the error's name and its own code, never an address or a key."""
    seen, cause, depth = [], exc, 0
    while cause is not None and depth < 5:
        err = (getattr(cause, "response", None) or {}).get("Error") or {}
        part = " ".join(str(x) for x in (type(cause).__name__, err.get("Code") or "", (err.get("Message") or "")[:120]) if x)
        if part not in seen:
            seen.append(part)
        cause, depth = cause.__cause__ or cause.__context__, depth + 1
    return " <- ".join(seen)[:300]


class MediaStorage(S3Storage):
    def _save(self, name, content):
        try:
            return super()._save(name, content)
        except Exception as first:
            size = getattr(content, "size", 0) or 0
            if size > ONE_PIECE_MAX or not hasattr(content, "seek"):
                raise
            logger.warning("storage: a file of %s bytes failed (%s); sending it in one piece", size, why(first))
            content.seek(0)
            # A copy, so another upload going on at the same time keeps the usual way of sending.
            whole = copy.copy(self)
            whole.transfer_config = TransferConfig(multipart_threshold=ONE_PIECE_MAX + MB, use_threads=False)
            return S3Storage._save(whole, name, content)
