"""
Django settings for music_connectz — Render-ready scaffold.

This is a clean, working project that wraps the new apps (skillz, accounts,
mimez, directz). It is the FALLBACK to use only if you cannot recover your full
repo from GitHub history (see RECOVER_REPO.md). It will NOT bring back your other
apps (dawz, designz, managez, scoutz, shotz, writez, common) — those live only in
your git history. Your Postgres data is untouched either way.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Which manage.py command (if any) is running. Under gunicorn this is empty.
_MANAGEMENT_ARGV = set(sys.argv[1:2])


def _env_bool(name, default="0"):
    return os.environ.get(name, default).lower() in ("1", "true", "yes", "on")


SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-change-me")
DEBUG = _env_bool("DEBUG", "0")

ALLOWED_HOSTS = [
    "admin.musicconnectz.net",
    "musicconnectz.net",
    "www.musicconnectz.net",
    ".onrender.com",
    "localhost",
    "127.0.0.1",
]
_extra_hosts = os.environ.get("ALLOWED_HOSTS", "")
if _extra_hosts:
    ALLOWED_HOSTS += [h.strip() for h in _extra_hosts.split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "corsheaders",
    "rest_framework",
    # local — skillz first so its tables migrate before the apps that use it
    "apps.skillz",
    "apps.accounts",
    "apps.economy",
    "apps.mimez",
    "apps.directz",
    "apps.lessonz",
    "apps.omviardz",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "music_connectz.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "music_connectz.wsgi.application"

# Database — Neon Postgres via DATABASE_URL (the DIRECT address, not -pooler), else sqlite for local dev.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}
_db_url = os.environ.get("DATABASE_URL", "")
if _db_url:
    import dj_database_url

    # NOTE: no try/except here on purpose. Swallowing a parse error left the
    # sqlite default in place, so production silently booted against an empty,
    # per-deploy-ephemeral database — every existing account "vanished" and
    # login answered "No account matches that login". Fail the boot instead.
    DATABASES["default"] = dj_database_url.parse(
        _db_url, conn_max_age=600, ssl_require=True
    )
    # Persistent connections (conn_max_age) are reused across requests, and
    # Postgres/Render will drop ones that have gone idle. Without a health check
    # the first request on a dead connection 500s; with it, Django reconnects.
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
    # Bound the TCP connect and any single statement. Unbounded, an unreachable
    # or wedged database pins every gunicorn thread until the worker times out,
    # which is what turns a slow database into a site that never responds.
    _db_options = DATABASES["default"].setdefault("OPTIONS", {})
    _db_options.setdefault("connect_timeout", int(os.environ.get("DB_CONNECT_TIMEOUT", "10")))
    # Only for the serving process — migrations and other management commands
    # legitimately run long statements and must not be cut off mid-deploy.
    _serving = not any(
        a in _MANAGEMENT_ARGV for a in ("migrate", "makemigrations", "reset_schema", "seed_skillz", "shell", "dbshell")
    )
    _statement_timeout_ms = int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "30000"))
    if _serving and _statement_timeout_ms > 0:
        _db_options.setdefault(
            "options", f"-c statement_timeout={_statement_timeout_ms}"
        )
    # A pooled address (Neon's `-pooler` host, PgBouncer in transaction mode)
    # breaks `.iterator()` and leaks session settings to other clients.
    # music_connectz/dbconfig.py says why. Use the direct address; if a pooled
    # one is pasted anyway, adapt rather than break.
    from music_connectz.dbconfig import is_pooled, make_pool_safe

    if is_pooled(_db_url):
        make_pool_safe(DATABASES["default"])
        import warnings

        warnings.warn(
            "DATABASE_URL is a pooled (-pooler) address. Server-side cursors and "
            "the statement timeout are off. Use the direct address instead.",
            RuntimeWarning,
        )
elif not DEBUG:
    import warnings

    warnings.warn(
        "DATABASE_URL is not set — falling back to sqlite. On Render this disk "
        "is ephemeral, so accounts will not survive a deploy.",
        RuntimeWarning,
    )

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# User uploads. Render's web filesystem is ephemeral, so in production point
# storage at S3-compatible object storage (AWS S3 or Cloudflare R2) by setting
# S3_BUCKET_NAME + credentials — files then survive deploys. Without those env
# vars we fall back to the local filesystem for dev/tests. Per-tier quota
# enforcement is storage-backend agnostic either way.
MEDIA_URL = "/media/"
# Overridable so a Render PERSISTENT DISK can be mounted at it without touching
# code. A disk is the other way to make uploads durable, and the one that needs
# no bucket and no keys: add a `disk:` to render.yaml, point MEDIA_ROOT at its
# mountPath, and set MEDIA_DURABLE=1 so the app knows the floor is solid.
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT") or (BASE_DIR / "media"))

_static_storage = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}

if os.environ.get("S3_BUCKET_NAME"):
    _s3_options = {
        "bucket_name": os.environ["S3_BUCKET_NAME"],
        "access_key": os.environ.get("S3_ACCESS_KEY_ID"),
        "secret_key": os.environ.get("S3_SECRET_ACCESS_KEY"),
        "region_name": os.environ.get("S3_REGION", "auto"),
        "file_overwrite": False,          # keep distinct uploads distinct
        "default_acl": None,              # R2 rejects ACLs; S3 buckets can be private
        "signature_version": "s3v4",
        # Signed URLs are safe HERE only because nothing stores one any more:
        # every upload is handed out under /api/economy/media/<id>/<name>,
        # which mints a fresh signature per request. Before that route existed
        # a signed URL got written into Post.media_url and the post's audio
        # went dead an hour later — see apps/economy/media.py.
        "querystring_auth": _env_bool("S3_QUERYSTRING_AUTH", "1"),
        "querystring_expire": int(os.environ.get("S3_URL_EXPIRE", "3600")),
    }
    # Cloudflare R2 (or any non-AWS S3) needs an explicit endpoint.
    if os.environ.get("S3_ENDPOINT_URL"):
        # An endpoint is scheme + host and nothing else. Pasting the bucket URL (…/bucket-name), a trailing slash or a bare host
        # makes every request fail inside botocore as HTTPClientError, which reached members as "We couldn't store that picture".
        # Normalised here so the common paste still works; `manage.py check_storage` reports what was done.
        from urllib.parse import urlparse as _urlparse
        _raw_ep = os.environ["S3_ENDPOINT_URL"].strip()
        if "://" not in _raw_ep:
            _raw_ep = "https://" + _raw_ep
        _ep = _urlparse(_raw_ep)
        _s3_options["endpoint_url"] = f"{_ep.scheme}://{_ep.netloc}"
    # Serve via a public CDN/custom domain instead of signed URLs when set.
    if os.environ.get("S3_CUSTOM_DOMAIN"):
        _s3_options["custom_domain"] = os.environ["S3_CUSTOM_DOMAIN"]
        _s3_options["querystring_auth"] = False
    from music_connectz.mediastorage import client_config as _client_config
    _s3_options["client_config"] = _client_config()
    STORAGES = {
        "default": {"BACKEND": "music_connectz.mediastorage.MediaStorage", "OPTIONS": _s3_options},
        "staticfiles": _static_storage,
    }
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": _static_storage,
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# DRF + SimpleJWT (frontend stores access token as `mcz_access`)
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
}

from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=14),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# CORS / CSRF — apps.accounts.ready() also sanitizes these at startup so a
# malformed origin can never trip corsheaders.E013.
CORS_ALLOWED_ORIGINS = [
    "https://musicconnectz.net",
    "https://www.musicconnectz.net",
    "https://ctkoth-music-connectz-frontend-wy3x.vercel.app",
    "http://localhost:5173",
    "https://localhost",
    "capacitor://localhost",
]
CSRF_TRUSTED_ORIGINS = [
    "https://musicconnectz.net",
    "https://www.musicconnectz.net",
    "https://admin.musicconnectz.net",
    "https://ctkoth-music-connectz-frontend-wy3x.vercel.app",
]

# Allow the custom domain (any subdomain) and any Vercel preview deploy of the
# frontend to call the API cross-origin. Regexes are checked in addition to the
# exact-match list above.
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https://([a-z0-9-]+\.)*musicconnectz\.net$",
    r"^https://ctkoth-music-connectz-frontend[a-z0-9-]*\.vercel\.app$",
]

# OAuth provider config (set as Render env vars)
# .strip() is not cosmetic here. `oauth.py` strips before verifying a token,
# and this did not, so a client ID pasted with a trailing space or newline —
# which is what happens when you copy one out of the Google console on a phone —
# left the two paths disagreeing: the ID handed to the sign-in button carried
# the whitespace and Google refused to render it, while the verifier would have
# accepted the very same key. A button that silently never appears, and no error
# anywhere. Both sides strip now.
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GITHUB_OAUTH_CLIENT_ID = os.environ.get("GITHUB_OAUTH_CLIENT_ID", "").strip()
GITHUB_OAUTH_CLIENT_SECRET = os.environ.get("GITHUB_OAUTH_CLIENT_SECRET", "").strip()
APPLE_OAUTH_CLIENT_ID = os.environ.get("APPLE_OAUTH_CLIENT_ID", "").strip()

# Google Gemini — powers Image ConnectZ (image gen) + Video ConnectZ (Veo).
# Set GEMINI_API_KEY on Render; endpoints 503 cleanly until then.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# Malware / phishing scanning for member links (economy/links.py). WidgetZ will
# not frame an outside page until one of these has CLEARED its URL, and the
# +5⚡ link reward is never paid on a flagged link.
#
# Set WEB_RISK_API_KEY. Google's terms put Safe Browsing v4 at "non-commercial
# use only — not for sale or revenue generating purposes" and this platform
# sells subscriptions, so v4 is the wrong product here whatever it costs; it is
# deprecated besides. Web Risk is its commercial successor and is free to
# 100k lookups a month on a Cloud project with billing enabled.
#
# SAFE_BROWSING_API_KEY still works for a non-commercial deployment of this
# code. Web Risk wins when both are set.
#
# **Both of these were read with a getattr default and never defined here**, so
# the lookup returned "" on every deploy regardless of what the dashboard said
# and no link was ever scanned. Adding a key to Render did nothing until this
# line existed.
# Copyright recognition for DirectZ uploads (economy/copyrightz.py). Without
# these a work stays `unscanned` — its own state, which never reads as "clear".
# A language model's opinion about whether audio is copyrighted is the
# number-with-nothing-behind-it the substance rule forbids, attached to a legal
# question; recognition is a fingerprint database or it is nothing.
ACRCLOUD_ACCESS_KEY = os.environ.get("ACRCLOUD_ACCESS_KEY", "").strip()
ACRCLOUD_ACCESS_SECRET = os.environ.get("ACRCLOUD_ACCESS_SECRET", "").strip()
ACRCLOUD_HOST = os.environ.get("ACRCLOUD_HOST", "identify-eu-west-1.acrcloud.com").strip()

WEB_RISK_API_KEY = os.environ.get("WEB_RISK_API_KEY", "").strip()
SAFE_BROWSING_API_KEY = os.environ.get("SAFE_BROWSING_API_KEY", "").strip()

# Modal — the sandbox OCC runs code in. This is the one thing OCC could never
# do: execute a member's code. It needs a container per run, which is real
# infrastructure with a real bill, so it stays off until BOTH tokens are set.
# Get them at modal.com → Settings → API Tokens (or `modal token new`).
#
# Until they're set, /occ/spec/ reports can_execute=False and says exactly why.
# Nothing offers a Run button that does nothing.
MODAL_TOKEN_ID = os.environ.get("MODAL_TOKEN_ID", "")
MODAL_TOKEN_SECRET = os.environ.get("MODAL_TOKEN_SECRET", "")
MODAL_APP_NAME = os.environ.get("MODAL_APP_NAME", "music-connectz-occ")

# Payments (wallet funding). Each provider activates only when its keys are set;
# otherwise the checkout endpoints report it as unavailable and the client hides
# the button. Where the frontend lives, for building return URLs.
FRONTEND_URL = os.environ.get("FRONTEND_URL", "https://musicconnectz.net").rstrip("/")
# Where THIS API is reachable from outside — for links in email sent by a
# cron job, which has no request to build an absolute URL from.
API_PUBLIC_URL = os.environ.get("API_PUBLIC_URL", "https://admin.musicconnectz.net").rstrip("/")

# Platform owner(s) by email — these accounts are auto-promoted to
# staff/superuser + StatZ on first sign-in. Comma-separated; override via env.
OWNER_EMAILS = [
    e.strip().lower()
    for e in os.environ.get("OWNER_EMAILS", "ctkoth@gmail.com").split(",")
    if e.strip()
]
# Also match owner by username (covers a mismatched account email).
OWNER_USERNAMES = [
    u.strip()
    for u in os.environ.get("OWNER_USERNAMES", "K-Oth").split(",")
    if u.strip()
]

# Email (Parcel Primate campaigns + system mail). SMTP activates only when
# EMAIL_HOST is set; otherwise mail is printed to the console so dev never
# crashes and campaigns still record their on-platform posts/DMs.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", "1")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Music ConnectZ <no-reply@musicconnectz.net>")

# Push notifications (apps/economy/push.py). Off until BOTH keys are set.
# Generate the pair once with `npx web-push generate-vapid-keys` and paste
# them into Render; the private key never goes in the repo or the client.
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:ctkoth@gmail.com").strip()
# Send our own loggers to stdout so they land in the Render log stream. Without
# this, a logger outside the "django" namespace falls back to Python's
# last-resort handler: WARNING and above only, no timestamp, no logger name —
# which is a poor way to find out why an email didn't send. LOG_LEVEL=INFO turns
# on the successful-send lines too.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s | %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "loggers": {
        "apps": {
            "handlers": ["console"],
            "level": os.environ.get("LOG_LEVEL", "WARNING").upper(),
            "propagate": False,
        },
    },
}

EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)

# CollabZ escrow: money is held until the payer approves, or auto-releases this
# many days after the deal is fully funded so recipients are never stuck. The
# dispute window (from funding) freezes auto-release when a dispute is opened.
ESCROW_AUTO_RELEASE_DAYS = int(os.environ.get("ESCROW_AUTO_RELEASE_DAYS", "10"))
ESCROW_DISPUTE_DAYS = int(os.environ.get("ESCROW_DISPUTE_DAYS", "10"))
# The floor a badge can shorten the auto-release window to. The window is the
# payer's own last chance to open a dispute before the pot goes, so it is worth
# something even to somebody who has never needed it — a badge that could drive
# it to zero would be a badge for skipping the safety rail.
ESCROW_MIN_RELEASE_DAYS = int(os.environ.get("ESCROW_MIN_RELEASE_DAYS", "3"))
COLLAB_DEFAULT_STAKE_SPINAZ = int(os.environ.get("COLLAB_DEFAULT_STAKE_SPINAZ", "0"))

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

# AdZ — Google AdMob rewarded video. The SSV callback verifies against Google's
# public keys (no secret needed); these ids are what the client SDK needs, and
# their presence switches rewarded ads on. Point AdMob's SSV callback at
# /api/economy/adz/admob-ssv/ and pass the member id as custom_data.
ADMOB_APP_ID = os.environ.get("ADMOB_APP_ID", "")
ADMOB_REWARDED_UNIT_ID = os.environ.get("ADMOB_REWARDED_UNIT_ID", "")

# OfferZ — offerwall (ayeT-Studios). OFFERZ_URL is the offerwall link (member id
# appended as external_identifier). AYET_API_KEY is your ayeT publisher API key,
# used to verify the X-Ayetstudios-Security-Hash HMAC on each S2S callback
# (/api/economy/offerz/callback/). OFFERZ_CALLBACK_SECRET is a legacy generic
# fallback for other providers. OfferZ switches on when OFFERZ_URL + a key are set.
OFFERZ_URL = os.environ.get("OFFERZ_URL", "")
AYET_API_KEY = os.environ.get("AYET_API_KEY", "")
OFFERZ_CALLBACK_SECRET = os.environ.get("OFFERZ_CALLBACK_SECRET", "")

PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "")
PAYPAL_SECRET = os.environ.get("PAYPAL_SECRET", "")
# Webhook id from the PayPal dashboard — required to verify webhook signatures.
PAYPAL_WEBHOOK_ID = os.environ.get("PAYPAL_WEBHOOK_ID", "")
# "sandbox" or "live"
PAYPAL_MODE = os.environ.get("PAYPAL_MODE", "sandbox").lower()
PAYPAL_API_BASE = (
    "https://api-m.paypal.com" if PAYPAL_MODE == "live" else "https://api-m.sandbox.paypal.com"
)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Production is HTTPS-only (Render terminates TLS and redirects http at its edge), so cookies are marked
# Secure and browsers are told to stay on https. HSTS starts at one day with no subdomains and no preload:
# preload cannot be undone quickly, and a subdomain served over plain http would break. Raise it once the
# whole domain is confirmed https. SECURE_SSL_REDIRECT is left to Render's edge: Django redirecting too
# would risk the platform's internal health check (plain http, no forwarded header) answering 301.
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "86400"))
    SECURE_CONTENT_TYPE_NOSNIFF = True
