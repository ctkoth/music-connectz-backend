"""An opt-in "your next take" note, with no streak and no guilt.

Off by default and the member's to switch on. When on, and a member's last scored take is at least
`QUIET_DAYS` old, they get ONE in-app note naming that take and the way back to it. The next note needs a
NEWER take first (`sent_for`), so a long absence earns exactly one and never a countdown. It pays nothing
and measures nothing; it says what was last done and where to go, never what was lost.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import NextTakeNudge, TakeScore, notify

QUIET_DAYS = 4
KIND = "next_take"
NOTE = ("Off unless you switch it on. If you do, and it has been about four days since your last scored take, "
        "you get one note in the app saying so. Never a streak, a countdown or a second note until you have "
        "scored another take. It pays nothing and changes no score.")


def _row(user):
    row, _ = NextTakeNudge.objects.get_or_create(user=user)
    return row


def state(user):
    return {"on": _row(user).on, "quiet_days": QUIET_DAYS, "note": NOTE}


def run_due(now=None):
    """Send every note that has come due. Returns how many went."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=QUIET_DAYS)
    sent = 0
    for row in NextTakeNudge.objects.filter(on=True).select_related("user"):
        last = TakeScore.objects.filter(user=row.user).order_by("-created_at").first()
        if not last or last.created_at > cutoff:
            continue
        if row.sent_for and row.sent_for >= last.created_at:
            continue
        # Claim before sending, so two sweeps cannot send one twice.
        n = NextTakeNudge.objects.filter(pk=row.pk).exclude(sent_for=last.created_at).update(sent_for=last.created_at)
        if not n:
            continue
        days = max(QUIET_DAYS, (now - last.created_at).days)
        try:
            notify(row.user, KIND, f"Your last scored take was {days} days ago. Whenever you are ready, "
                                   f"the coach is here for the next one.", item_id=f"app:{last.app_key}")
            sent += 1
        except Exception:
            pass
    return sent


class NextTakeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(state(request.user))

    def post(self, request):
        on = request.data.get("on")
        if not isinstance(on, bool):
            return Response({"detail": "Send on: true or false."}, status=400)
        NextTakeNudge.objects.update_or_create(user=request.user, defaults={"on": on})
        return Response(state(request.user))
