"""Daily habits — the daily return loop that converts trial to active."""
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Habit, UserPreferences

# Reminders a habit may carry per day. Also the most a day can ever send for
# habits (push.HABIT_DAILY_CAP), so a schedule can never be bigger than its cap.
MAX_TIMES = 6
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def clean_weekdays(value):
    """0=Mon..6=Sun, unique, sorted. Empty means every day. None if malformed."""
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        return None
    out = set()
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 6:
            return None
        out.add(v)
    return sorted(out)


def clean_times(value):
    """Local hours 0-23, unique, sorted, at most MAX_TIMES. None if malformed."""
    if not isinstance(value, (list, tuple)) or not value or len(value) > MAX_TIMES:
        return None
    out = set()
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 23:
            return None
        out.add(v)
    return sorted(out)


def schedule_dict(habit):
    return {
        "weekdays": habit.weekdays or [],
        "reminder_times": habit.reminder_times or [],
    }


def _bad_schedule(data):
    """A 400 response when the schedule fields are present but malformed."""
    if "weekdays" in data and clean_weekdays(data.get("weekdays")) is None:
        return Response({"detail": "Days must be 0 (Mon) to 6 (Sun)."}, status=status.HTTP_400_BAD_REQUEST)
    if "reminder_times" in data and clean_times(data.get("reminder_times")) is None:
        return Response(
            {"detail": f"Give 1 to {MAX_TIMES} reminder hours, each 0 to 23."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


class HabitCreateView(APIView):
    """POST /api/economy/habits/ — create a new daily habit for onboarding."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Create a new habit for the user and save onboarding preferences."""
        data = request.data
        title = (data.get("title") or "").strip()
        app_key = (data.get("app_key") or "singz").strip()
        frequency = (data.get("frequency") or "daily").strip()

        if not title:
            return Response(
                {"detail": "Habit needs a title."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if frequency not in ["daily", "weekly"]:
            frequency = "daily"

        bad = _bad_schedule(data)
        if bad is not None:
            return bad
        extra = {}
        if "weekdays" in data:
            extra["weekdays"] = clean_weekdays(data.get("weekdays"))
        if "reminder_times" in data:
            extra["reminder_times"] = clean_times(data.get("reminder_times"))

        habit = Habit.objects.create(
            user=request.user,
            title=title,
            app_key=app_key,
            frequency=frequency,
            **extra,
        )

        # Save onboarding preferences if provided
        if data.get("notifications_enabled") is not None or data.get("language") or data.get("sound_enabled") is not None:
            prefs, _ = UserPreferences.objects.get_or_create(user=request.user)
            if data.get("notifications_enabled") is not None:
                prefs.notifications_enabled = data.get("notifications_enabled")
            if data.get("language"):
                prefs.language = data.get("language")
            if data.get("sound_enabled") is not None:
                prefs.sound_enabled = data.get("sound_enabled")
            prefs.save()

        return Response(
            {
                "id": habit.id,
                "title": habit.title,
                "frequency": habit.frequency,
                "app_key": habit.app_key,
                "created_at": habit.created_at.isoformat(),
                **schedule_dict(habit),
            },
            status=status.HTTP_201_CREATED,
        )


class HabitListView(APIView):
    """GET /api/economy/habits/ — the member's own habits and when they remind."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = []
        for h in Habit.objects.filter(user=request.user).order_by("created_at"):
            rows.append({
                "id": h.id,
                "title": h.title,
                "frequency": h.frequency,
                "app_key": h.app_key,
                "last_completed": h.last_completed.isoformat() if h.last_completed else None,
                **schedule_dict(h),
            })
        return Response({"habits": rows, "max_times": MAX_TIMES, "weekday_names": WEEKDAY_NAMES})


class HabitScheduleView(APIView):
    """PATCH /api/economy/habits/{id}/schedule/ — change which days and times.

    Only the schedule is writable here. Title and frequency keep their own
    rules, and a habit can't be given someone else's id by a request body.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, habit_id):
        try:
            habit = Habit.objects.get(id=habit_id, user=request.user)
        except Habit.DoesNotExist:
            return Response({"detail": "Habit not found."}, status=status.HTTP_404_NOT_FOUND)
        data = request.data
        if "weekdays" not in data and "reminder_times" not in data:
            return Response({"detail": "Send weekdays and/or reminder_times."},
                            status=status.HTTP_400_BAD_REQUEST)
        bad = _bad_schedule(data)
        if bad is not None:
            return bad
        if "weekdays" in data:
            habit.weekdays = clean_weekdays(data.get("weekdays"))
        if "reminder_times" in data:
            habit.reminder_times = clean_times(data.get("reminder_times"))
        habit.save(update_fields=["weekdays", "reminder_times"])
        return Response({"id": habit.id, **schedule_dict(habit)})


class HabitCompleteView(APIView):
    """POST /api/economy/habits/{id}/complete/ — mark a habit as completed today."""
    permission_classes = [IsAuthenticated]

    def post(self, request, habit_id):
        """Mark a habit as completed today and return remaining energy."""
        try:
            habit = Habit.objects.get(id=habit_id, user=request.user)
        except Habit.DoesNotExist:
            return Response(
                {"detail": "Habit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Mark as completed now
        habit.last_completed = timezone.now()
        habit.save()

        return Response(
            {
                "id": habit.id,
                "title": habit.title,
                "last_completed": habit.last_completed.isoformat(),
                "completed_today": True,
            },
            status=status.HTTP_200_OK,
        )
