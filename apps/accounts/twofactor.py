"""Two-factor sign-in: a six-digit code from an authenticator app, and recovery codes.

Built on the standard (RFC 6238 TOTP, SHA-1, 30 s, six digits) so any authenticator app works and nothing
is sent anywhere: the secret is shared once, on the screen, and the code is computed on both sides.

What it covers, and what it deliberately does not:

- It is asked for at the PASSWORD sign-in. A sign-in through Google, Apple or another provider is that
  provider's to secure (their own two-step), so this does not ask a second time there and the screen says so.
- A wrong code counts as a failed sign-in (the same account and address limits as a wrong password), and a
  correct password does NOT clear the account's failure bucket while this is on, or someone who knew the
  password could guess codes for free.
- A code works once. The last accepted time-step is kept, so a code read over a shoulder cannot be replayed
  inside its own thirty seconds.
- Recovery codes are shown once, stored only as hashes, and each works once. Turning it off needs the
  password AND a current code (or a recovery code), so a stolen session cannot switch it off.
- It costs nothing and pays nothing: a tier says how much, never whether, and a safety control is never gated.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from django.utils import timezone

from .models import TwoFactor

STEP = 30
DIGITS = 6
WINDOW = 1  # one step either side, for a phone clock a few seconds out
RECOVERY_COUNT = 8
ISSUER = "Music ConnectZ"

NOTE = ("Free. When it is on, signing in with your password also asks for the six-digit code from your authenticator app. "
        "Signing in with Google, Apple or another provider is secured by that provider's own sign-in, so it is not asked again. "
        "Keep your recovery codes somewhere safe: each works once, and they are the way back in if the phone is lost.")


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code_at(secret, step):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    n = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(n).zfill(DIGITS)


def current_step(now=None):
    return int((now if now is not None else time.time()) // STEP)


def matching_step(secret, code, now=None, after=0):
    """The time-step `code` is valid for, or None. Steps at or before `after` were already used."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    here = current_step(now)
    for step in range(here - WINDOW, here + WINDOW + 1):
        if step > after and hmac.compare_digest(_code_at(secret, step), code):
            return step
    return None


def otpauth_uri(secret, username):
    label = quote(f"{ISSUER}:{username}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&digits={DIGITS}&period={STEP}"


def _hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _norm_recovery(code):
    return "".join(ch for ch in str(code or "").lower() if ch.isalnum())


def make_recovery():
    """(plain codes to show once, hashes to keep)."""
    plain = []
    for _ in range(RECOVERY_COUNT):
        raw = secrets.token_hex(5)  # 10 characters
        plain.append(f"{raw[:5]}-{raw[5:]}")
    return plain, [_hash(_norm_recovery(c)) for c in plain]


def get(user):
    return TwoFactor.objects.filter(user=user).first()


def is_on(user):
    return TwoFactor.objects.filter(user=user, enabled=True).exists()


def status(user):
    tf = get(user)
    on = bool(tf and tf.enabled)
    return {
        "enabled": on,
        "recovery_left": len(tf.recovery) if on else 0,
        "enabled_at": tf.enabled_at.isoformat() if on and tf.enabled_at else None,
        "note": NOTE,
    }


def begin(user):
    """Start (or restart) setup: a fresh secret, not yet on. None if it is already on."""
    tf = get(user)
    if tf and tf.enabled:
        return None
    if not tf:
        tf = TwoFactor(user=user)
    tf.secret = new_secret()
    tf.last_step = 0
    tf.recovery = []
    tf.enabled = False
    tf.save()
    return {"secret": tf.secret, "uri": otpauth_uri(tf.secret, user.username), "issuer": ISSUER}


def enable(user, code):
    """Turn it on once a code from the app proves the secret was copied right. Recovery codes, or None."""
    tf = get(user)
    if not tf or tf.enabled:
        return None
    step = matching_step(tf.secret, code)
    if step is None:
        return None
    plain, hashes = make_recovery()
    tf.enabled, tf.last_step, tf.recovery, tf.enabled_at = True, step, hashes, timezone.now()
    tf.save()
    return plain


def check(user, code):
    """True when `code` is a current authenticator code (once only) or an unused recovery code."""
    tf = get(user)
    if not tf or not tf.enabled:
        return False
    step = matching_step(tf.secret, code, after=tf.last_step)
    if step is not None:
        # Conditional update: two requests carrying the same code cannot both pass.
        return TwoFactor.objects.filter(pk=tf.pk, last_step__lt=step).update(last_step=step) == 1
    h = _hash(_norm_recovery(code))
    if h in (tf.recovery or []):
        left = [x for x in tf.recovery if x != h]
        return TwoFactor.objects.filter(pk=tf.pk, last_step=tf.last_step).update(recovery=left) == 1
    return False


def disable(user):
    TwoFactor.objects.filter(user=user).delete()
