"""What happens to live lessons by themselves: money that is due moves, and people are reminded.

The hourly cron runs all of it (`run_lessonz`), and opening My lessons runs the money part for your own, so nobody looks at a
lesson that should have been settled an hour ago.
"""
import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import money
from .models import STATUS_ACCEPTED, STATUS_DECLINED, STATUS_REQUESTED, LessonBooking

log = logging.getLogger(__name__)


def tidy(rows, now=None):
    """Give back what nobody answered and pay what is due. Returns (given back, paid)."""
    from apps.economy.models import notify
    now, back, paid = now or timezone.now(), 0, 0
    rows = rows.filter(money="held").select_related("offer__teacher", "student")
    for b in rows.filter(status=STATUS_REQUESTED).filter(Q(created_at__lte=now - timedelta(hours=money.ANSWER_HOURS)) | Q(starts_at__lte=now)):
        if money.refund(b, STATUS_DECLINED):
            back += 1
            notify(b.student, "lesson", f"{b.offer.title[:80]}: the teacher didn't answer, so ${b.held_cents / 100:.2f} is back in your "
                                        "wallet.", item_id=f"lesson:{b.id}")
    for b in rows.filter(status=STATUS_ACCEPTED, problem="", starts_at__lte=now - timedelta(hours=money.SETTLE_HOURS)):
        if money.pays_at(b) <= now and money.pay(b):
            paid += 1
            notify(b.offer.teacher, "lesson", f"{b.offer.title[:80]}: ${(b.held_cents - b.fee_cents) / 100:.2f} is in your wallet.",
                   item_id=f"lesson:{b.id}")
    return back, paid


def remind(now=None):
    """Tell both of them the day before and in the hour before. Once each, never after it began."""
    from apps.economy.models import UserPreferences, notify
    from apps.economy.push import tz_of
    now, told = now or timezone.now(), 0
    soon = LessonBooking.objects.filter(status=STATUS_ACCEPTED, starts_at__gt=now, starts_at__lte=now + timedelta(hours=24))
    for b in soon.exclude(reminded="hour").select_related("offer__teacher", "student"):
        stage = "hour" if b.starts_at - now <= timedelta(minutes=75) else "day"
        if stage == b.reminded or not LessonBooking.objects.filter(pk=b.pk, reminded=b.reminded).update(reminded=stage):
            continue
        for who, other in ((b.student, b.offer.teacher), (b.offer.teacher, b.student)):
            prefs, _ = UserPreferences.objects.get_or_create(user=who)
            at = b.starts_at.astimezone(tz_of(prefs))
            clock = at.strftime("%I:%M %p").lstrip("0")
            notify(who, "lesson", f"{b.offer.title[:80]} with @{other.username}: {at:%A} at {clock}.", item_id=f"lesson:{b.id}")
            told += 1
    return told


def run():
    back, paid = tidy(LessonBooking.objects.all())
    return {"given back": back, "paid": paid, "reminders": remind()}
