"""The money of a live lesson: taken when it is asked for, held here, and given to one of the two when it is over.

The screen said "held in escrow" for months while nothing was held: the student was charged when the teacher pressed Complete,
if they still had it. So a teacher could give the lesson and not be paid.

- **Taken when the lesson is asked for.** The whole price leaves the student's wallet, once, in one conditional update.
- **Back in full** when the teacher says no, doesn't answer, or cancels, and when the student cancels a day or more before.
- **To the teacher** when the student says it went well, or by itself `SETTLE_HOURS` after it ended, or when the student cancels
  with less than a day to go (somebody kept that hour for them). All of it is on the screen before the student books.
- **"Something went wrong" stops the clock.** The teacher can give it back, the student can let it go through, and the platform's
  owner can decide.
- **Every move is claimed on the booking first** (`_claim`), so two presses, or a press and the hourly run, move it once.
- The platform's part is the same as on every sale and is fixed when the lesson is booked.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import STATUS_CANCELLED, STATUS_COMPLETED, LessonBooking

CANCEL_HOURS = 24
SETTLE_HOURS = 48
ANSWER_HOURS = 72

RULE = (f"Your money is held here, not paid yet. The teacher gets it {SETTLE_HOURS} hours after the lesson, or sooner if you say it "
        f"went well. All of it comes back if they say no, cancel, or don't answer within {ANSWER_HOURS // 24} days. You can cancel "
        f"for all of it until {CANCEL_HOURS} hours before; after that the teacher is paid.")


def hold(booking, cents):
    """Take the price from the student. False when they don't have it, and then nothing moved."""
    from apps.economy.models import Transaction, Wallet, membership_for, split_cents, wallet_for
    if cents:
        wallet_for(booking.student)
        if not Wallet.objects.filter(user=booking.student, money_cents__gte=cents).update(
                money_cents=F("money_cents") - cents, updated_at=timezone.now()):
            return False
        _line(booking.student, Transaction.KIND_SPEND, -cents, 0, f"LessonZ, held until the lesson: {booking.offer.title}")
    booking.money, booking.held_cents = "held", cents
    booking.fee_cents = split_cents(cents, membership_for(booking.student).dev_tax_rate)[0]
    booking.save(update_fields=["money", "held_cents", "fee_cents"])
    return True


def _line(user, kind, cents, fee, note):
    from apps.economy.models import Transaction
    Transaction.objects.create(user=user, kind=kind, amount_cents=cents, dev_tax_cents=fee, note=note[:200], app_key="lessonz",
                               target="lessonz-bookings")


def _give(user, kind, cents, fee, note):
    from apps.economy.models import Wallet, wallet_for
    if cents:
        wallet_for(user)
        Wallet.objects.filter(user=user).update(money_cents=F("money_cents") + cents, updated_at=timezone.now())
        _line(user, kind, cents, fee, note)


def _claim(booking, to, **fields):
    now = timezone.now()
    if not LessonBooking.objects.filter(pk=booking.pk, money="held").update(money=to, updated_at=now, **fields):
        return False
    for k, v in {"money": to, **fields}.items():
        setattr(booking, k, v)
    return True


@transaction.atomic
def pay(booking, status=STATUS_COMPLETED):
    """The teacher gets it. False if it had already gone somewhere."""
    from apps.economy.models import Transaction
    if not _claim(booking, "paid", status=status):
        return False
    _give(booking.offer.teacher, Transaction.KIND_REWARD, booking.held_cents - booking.fee_cents, booking.fee_cents,
          f"LessonZ: {booking.offer.title} with @{booking.student.username}")
    return True


@transaction.atomic
def refund(booking, status=STATUS_CANCELLED):
    """The student gets all of it back. False if it had already gone somewhere."""
    from apps.economy.models import Transaction
    if not _claim(booking, "refunded", status=status):
        return False
    _give(booking.student, Transaction.KIND_REFUND, booking.held_cents, 0, f"LessonZ, back to you: {booking.offer.title}")
    return True


def late(booking, now=None):
    """Too late for the student to have it back?"""
    return bool(booking.starts_at and (now or timezone.now()) > booking.starts_at - timedelta(hours=CANCEL_HOURS))


def pays_at(booking):
    return booking.ends_at + timedelta(hours=SETTLE_HOURS) if booking.starts_at else None


def answer_by(booking):
    """When a request nobody answered comes back: three days, or two hours before it would have started."""
    t = booking.created_at + timedelta(hours=ANSWER_HOURS)
    return min(t, booking.starts_at) if booking.starts_at else t


def someone_left(sender, instance, origin=None, **kw):
    """An account is being deleted with a lesson's money still held. It goes to the one who is staying."""
    from apps.economy.models import Transaction, notify
    if not isinstance(origin, get_user_model()):
        return
    title = instance.offer.title
    if origin.pk == instance.student_id and instance.status == "accepted" and instance.starts_at and instance.starts_at > timezone.now():
        notify(instance.offer.teacher, "lesson", f"{title}: the student closed their account, so that lesson is off.")
    if instance.money != "held" or not instance.held_cents:
        return
    if origin.pk == instance.offer.teacher_id:
        _give(instance.student, Transaction.KIND_REFUND, instance.held_cents, 0, f"LessonZ, back to you: {title}")
        notify(instance.student, "pay", f"{title}: the teacher closed their account, so your ${instance.held_cents / 100:.2f} is back "
                                        "in your wallet.")
    elif origin.pk == instance.student_id and instance.status != "requested" and late(instance):
        _give(instance.offer.teacher, Transaction.KIND_REWARD, instance.held_cents - instance.fee_cents, instance.fee_cents,
              f"LessonZ: {title}")
