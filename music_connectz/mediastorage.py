"""Where member uploads go when there is a bucket: the S3 backend, set up so a large file is really kept.

Found Dec 26, 2026: small files saved and big ones did not (a member's 1.6 GB session: "That file didn't save on our side").
Anything over 8 MB is sent in parts, and since boto3 1.36 every part also carries a checksum of its own, which buckets that are not
Amazon's have refused. boto3 is not pinned, so a deploy can bring that in with no change of ours. Two things, because which one it
was could not be read from outside the server:

- those extra checksums are only sent when the request needs one (the connection is still TLS, and the upload view still compares the
  stored size with the size sent);
- a file that fails in parts is sent once more in one piece, which every S3 service takes up to 5 GB.
"""
import copy
import logging

from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from storages.backends.s3 import S3Storage

logger = logging.getLogger(__name__)

MB = 1024 * 1024
ONE_PIECE_MAX = 5000 * MB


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
