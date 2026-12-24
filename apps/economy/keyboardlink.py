"""The KeyConnectZ keyboard on a phone, linked to the member's own account.

An Android keyboard runs outside the app, so it cannot borrow the app's session. It pairs the way the steps screen does
(healthsync), and for the same reason:

* **Pair**: the signed-in member asks for a short code (`keyz/keyboard/pair/`), valid ten minutes, single use.
* **Link**: the keyboard exchanges the code for a long token (`keyz/keyboard/link/`). Only the token's hash is kept.
* **Use**: the keyboard sends `X-Keyboard-Token` to the KeyConnectZ translate, voice and state endpoints. The token
  authenticates as that member and nothing else; it cannot reach any other part of the platform.
* **Unlink**: the phone can unlink itself (`DELETE keyz/keyboard/link/`), or the member can from the website
  (`DELETE keyz/keyboard/state/`). Either kills the token at once.

Nothing here spends, earns or meters anything. The allowances are the KeyConnectZ ones (translate free, voice clips and
server-spoken characters per day), counted by the views the token reaches, exactly as they are for a browser session.
A keyboard token is a member's login for the keyboard's own endpoints, so it is shown in the settings with the date it
was linked and is one tap to remove.
"""
import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from apps.accounts import ratelimit

from .clientip import client_ip
from .models import KeyboardLink

CODE_MINUTES = 10
CODE_LEN = 8
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: read off one screen, typed on another
TOKEN_HEADER = "HTTP_X_KEYBOARD_TOKEN"
LINK_FAIL_KIND = "keyboardlink"
TOUCH_EVERY = timedelta(hours=1)


def _h(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def new_code():
    return "".join(secrets.choice(_ALPHABET) for _ in range(CODE_LEN))


def state_for(user):
    link = KeyboardLink.objects.filter(user=user).first()
    linked = bool(link and link.token_hash)
    return {
        "linked": linked,
        "linked_at": link.linked_at.isoformat() if linked and link.linked_at else None,
        "last_used_at": link.last_used_at.isoformat() if linked and link.last_used_at else None,
        "code_minutes": CODE_MINUTES,
        "note": ("Your phone's KeyConnectZ keyboard signs in as you for translating and voice only. It can't see "
                 "anything else on your account, and removing it below stops it at once."),
    }


class KeyboardTokenAuthentication(BaseAuthentication):
    """Authenticates `X-Keyboard-Token` as the member the phone was linked to.

    No header → None, so the next authenticator (the member's session or login token) is tried as before. A header that
    matches nothing is a 401 rather than falling through to anonymous, so a stale phone is told to link again.
    """

    def authenticate(self, request):
        token = request.META.get(TOKEN_HEADER, "")
        if not token:
            return None
        link = KeyboardLink.objects.select_related("user").filter(token_hash=_h(token)).first()
        if not link or not link.user.is_active:
            raise AuthenticationFailed("This phone is not linked to KeyConnectZ any more. Link it again.")
        now = timezone.now()
        if not link.last_used_at or now - link.last_used_at > TOUCH_EVERY:
            KeyboardLink.objects.filter(pk=link.pk).update(last_used_at=now)
        return (link.user, None)

    def authenticate_header(self, request):
        return "X-Keyboard-Token"


# The four KeyConnectZ views that a phone reaches use the member's usual authentication AND the keyboard's token. A
# view that lists only the defaults would answer a phone's token with 401, so the list is built from the project's own
# defaults rather than typed here.
KEYBOARD_AUTH = [*api_settings.DEFAULT_AUTHENTICATION_CLASSES, KeyboardTokenAuthentication]


class KeyboardPairView(APIView):
    """The signed-in member asks for a pairing code to type on the phone."""

    permission_classes = [IsAuthenticated]
    authentication_classes = [SessionAuthentication, *api_settings.DEFAULT_AUTHENTICATION_CLASSES]

    def post(self, request):
        code = new_code()
        link, _ = KeyboardLink.objects.get_or_create(user=request.user)
        link.code_hash = _h(code)
        link.code_expires = timezone.now() + timedelta(minutes=CODE_MINUTES)
        link.save(update_fields=["code_hash", "code_expires"])
        return Response({"code": code, "minutes": CODE_MINUTES,
                         "how": "In any app, switch to the KeyConnectZ keyboard, tap the link key, and type this code."})


class KeyboardLinkView(APIView):
    """POST: the phone swaps a pairing code for its token (open, because the phone has no login; the code is the proof,
    and wrong guesses are counted per connection). DELETE: the phone unlinks itself, using its own token."""

    def get_permissions(self):
        return [AllowAny()] if self.request.method == "POST" else [IsAuthenticated()]

    def get_authenticators(self):
        if self.request.method == "POST":
            return []
        return [KeyboardTokenAuthentication()]

    def post(self, request):
        ip = client_ip(request)
        if ratelimit.failures(LINK_FAIL_KIND, ip) >= ratelimit.PER_IDENTIFIER:
            return Response({"detail": "Too many wrong codes. Wait a few minutes and ask for a new one."},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        code = str(request.data.get("code") or "").strip().upper().replace(" ", "").replace("-", "")
        link = (KeyboardLink.objects.filter(code_hash=_h(code), code_expires__gt=timezone.now()).first()
                if code else None)
        if not link:
            ratelimit.note_failure(LINK_FAIL_KIND, ip)
            return Response({"detail": "That code is wrong or has run out. Ask for a new one in your account."},
                            status=status.HTTP_400_BAD_REQUEST)
        token = secrets.token_urlsafe(32)
        link.token_hash, link.linked_at, link.last_used_at = _h(token), timezone.now(), timezone.now()
        link.code_hash, link.code_expires = "", None
        link.save(update_fields=["token_hash", "linked_at", "last_used_at", "code_hash", "code_expires"])
        return Response({"token": token, "username": link.user.username})

    def delete(self, request):
        KeyboardLink.objects.filter(user=request.user).update(token_hash="", linked_at=None, last_used_at=None)
        return Response({"linked": False})


class KeyboardStateView(APIView):
    """The member's own view of their linked phone, and the way to remove it from the website."""

    permission_classes = [IsAuthenticated]
    authentication_classes = [SessionAuthentication, *api_settings.DEFAULT_AUTHENTICATION_CLASSES]

    def get(self, request):
        return Response(state_for(request.user))

    def delete(self, request):
        KeyboardLink.objects.filter(user=request.user).update(token_hash="", linked_at=None, last_used_at=None)
        return Response(state_for(request.user))
