"""The one-click stop for getting-started email, and the switch in notification settings. See welcome_nudges.py."""
from django.http import HttpResponse
from django.utils.html import escape
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import welcome_nudges as wn
from .models import UserPreferences

_PAGE = "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><body style='font-family:system-ui;background:#0b0b14;color:#eee;max-width:420px;margin:12vh auto;padding:0 20px'>{body}</body>"


class WelcomeStopView(APIView):
    """GET shows a button and changes nothing (mail scanners open links); POST — the button, or a mail client's one-click — stops it."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def _user(self, request):
        return wn.stop_user(request.query_params.get("t") or (request.data or {}).get("t") or "")

    def get(self, request):
        u = self._user(request)
        if not u:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        t = escape(request.query_params.get("t", ""))
        return HttpResponse(_PAGE.format(body=(
            f"<p>Stop the getting-started emails to @{escape(u.username)}?</p>"
            f'<form method="post"><input type="hidden" name="t" value="{t}"><button type="submit">Stop these emails</button></form>'
            "<p style='opacity:.6;font-size:13px'>Notifications in the app aren't affected.</p>")))

    def post(self, request):
        u = self._user(request)
        if not u:
            return HttpResponse(_PAGE.format(body="<p>That link isn't valid any more.</p>"), status=400)
        p, _ = UserPreferences.objects.get_or_create(user=u)
        if p.welcome_email:
            p.welcome_email = False
            p.save(update_fields=["welcome_email", "updated_at"])
        return HttpResponse(_PAGE.format(body="<p>Done — no more getting-started emails. You can turn them back on in Notification settings.</p>"))


class WelcomeEmailPrefView(APIView):
    """GET/POST {welcome_email} — the member's own switch."""
    permission_classes = [IsAuthenticated]

    def _body(self, request, p):
        return {"welcome_email": p.welcome_email, "has_email": bool(request.user.email), "ready": wn.email_ready(),
                "note": "The same getting-started reminder you see in the bell, by email, with a one-click stop in every message. "
                        "Religion, politics and health are never emailed."}

    def get(self, request):
        p, _ = UserPreferences.objects.get_or_create(user=request.user)
        return Response(self._body(request, p))

    def post(self, request):
        p, _ = UserPreferences.objects.get_or_create(user=request.user)
        p.welcome_email = bool(request.data.get("welcome_email"))
        p.save(update_fields=["welcome_email", "updated_at"])
        return Response(self._body(request, p))


class ProfileChecklistView(APIView):
    """GET /api/economy/profile/checklist/ — the optional profile aspects and which are filled in."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .welcome_nudges import checklist
        return Response(checklist(request.user))
