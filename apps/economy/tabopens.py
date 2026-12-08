"""Anonymous per-day counts of which tabs get opened (feature-use ranking).

POST takes ONE slug and adds one to that day's counter. Nothing identifies the
sender. A cap on distinct slugs per day stops a script filling the table with
junk names; the owner reads the totals, never a person.
"""
import re
from datetime import timedelta

from django.db.models import F, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import TabDay

SLUG = re.compile(r"^[a-z0-9_-]{1,24}$")
MAX_KEYS_PER_DAY = 400
NOTE = ("Counts of opens per tab, per day. Nobody is identified: no account, "
        "browser or device is stored. The same tab within 30 minutes on one "
        "device is counted once.")


class TabOpenView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def post(self, request):
        slug = request.data.get("app") if hasattr(request.data, "get") else None
        if not isinstance(slug, str) or not SLUG.match(slug):
            return Response({"detail": "Not a tab name."}, status=status.HTTP_400_BAD_REQUEST)
        day = timezone.now().date()
        rows = TabDay.objects.filter(day=day)
        if (not rows.filter(app_key=slug).exists()
                and rows.count() >= MAX_KEYS_PER_DAY):
            return Response(status=status.HTTP_204_NO_CONTENT)
        row, _ = TabDay.objects.get_or_create(day=day, app_key=slug)
        TabDay.objects.filter(pk=row.pk).update(opens=F("opens") + 1)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TabOpenSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .views import is_owner
        if not is_owner(request.user):
            return Response({"detail": "Only the platform owner sees this."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            days = int(request.query_params.get("days", 30))
        except (TypeError, ValueError):
            days = 30
        days = days if days in (7, 30, 90) else 30
        since = timezone.now().date() - timedelta(days=days - 1)
        qs = (TabDay.objects.filter(day__gte=since).values("app_key")
              .annotate(n=Sum("opens")).order_by("-n", "app_key"))
        rows = [{"app": r["app_key"], "opens": r["n"]} for r in qs]
        return Response({"days": days, "total": sum(r["opens"] for r in rows),
                         "rows": rows, "note": NOTE})
