"""
LessonZ — skill lessons in collab fashion, with one-directional payment.

Rules (CollabZ-style, adapted):
- Only users whose rating for a skill is >= 6 can TEACH that skill.
- Any persona can teach any of the user's qualifying skillz.
- Student pays the teacher's price. The teacher NEVER pays the student
  (unlike CollabZ's two-way split) — payment flows one way only.
- Teacher and student agree on the pricing mode: per hour or per lesson.
- Offers carry a location (lat/lng + city) and a remote flag so lessons can be
  filtered by distance like CollabZ, or taken remotely.
- LessonZ is AGE-GATED at the view layer (platform child-safety model:
  paid 1:1 contact between users is adult-verified only, snapshot pattern
  preserved by the existing gate).

Money: a live lesson is paid for when it is asked for and held here until it has happened (`money.py`). Times are in
`times.py`, what counts as a teaching rating is in `skills.py`, the files of a recorded lesson are in `files.py`.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

APP_KEY = "lessonz"
MIN_TEACH_RATING = 6

MODE_HOUR = "per_hour"
MODE_LESSON = "per_lesson"
MODE_CHOICES = [(MODE_HOUR, "Per hour"), (MODE_LESSON, "Per lesson")]

STATUS_REQUESTED = "requested"
STATUS_ACCEPTED = "accepted"
STATUS_DECLINED = "declined"
STATUS_COMPLETED = "completed"
STATUS_CANCELLED = "cancelled"
STATUS_CHOICES = [
    (STATUS_REQUESTED, "Requested"),
    (STATUS_ACCEPTED, "Accepted"),
    (STATUS_DECLINED, "Declined"),
    (STATUS_COMPLETED, "Completed"),
    (STATUS_CANCELLED, "Cancelled"),
]

METHOD_IN_PERSON = "in_person"
METHOD_REMOTE = "remote"
METHOD_CALLZ = "callz"
METHOD_CHOICES = [
    (METHOD_IN_PERSON, "In person"),
    (METHOD_REMOTE, "Remote"),
    (METHOD_CALLZ, "CallZ video (StatZ)"),
]


class TeacherSkillRating(models.Model):
    """Local rating store (0-10). Synced from RateZ later or set via admin."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessonz_ratings"
    )
    skill = models.CharField(max_length=60, db_index=True)  # e.g. "mimez", "directz", "singz"
    rating = models.PositiveSmallIntegerField(default=0)  # 0-10
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "skill")

    def __str__(self):
        return f"{self.user}·{self.skill}={self.rating}"


def get_skill_rating(user, skill: str) -> int:
    """The member's rating in a skill, 0-10, rounded down. What counts is in `skills.py`."""
    from .skills import standing
    return int(standing(user, skill)["rating"])


class LessonOffer(models.Model):
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_offers"
    )
    persona = models.CharField(max_length=60, blank=True, default="")  # any persona may teach
    skill = models.CharField(max_length=60, db_index=True)
    title = models.CharField(max_length=140)
    description = models.TextField(blank=True, default="")
    pricing_mode = models.CharField(max_length=12, choices=MODE_CHOICES, default=MODE_HOUR)
    price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("25.00"))
    currency = models.CharField(max_length=8, default="USD")
    # location for distance filtering (CollabZ-style)
    city = models.CharField(max_length=80, blank=True, default="")
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    remote_ok = models.BooleanField(default=True)
    in_person_ok = models.BooleanField(default=True)
    # Who may book: the same five exclusive range gates as CollabZ/BattleZ.
    gates = models.JSONField(default=dict, blank=True)
    callz_ok = models.BooleanField(
        default=False,
        help_text="Deliver over CallZ video. StatZ-exclusive on both sides.",
    )
    rating_snapshot = models.PositiveSmallIntegerField(default=0)  # rating at publish time
    minutes = models.PositiveSmallIntegerField(default=60)  # how long one lesson is (a per-hour price is worked out from it)
    # When this teacher teaches: [{"d": 0-6 (Monday 0), "from": "16:00", "to": "20:00"}] on the clock of `tz`. Empty: the student
    # proposes any time.
    weekly = models.JSONField(default=list, blank=True)
    tz = models.CharField(max_length=64, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.teacher}·{self.skill}·{self.price}/{self.pricing_mode}"


class LessonBooking(models.Model):
    offer = models.ForeignKey(LessonOffer, on_delete=models.CASCADE, related_name="bookings")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_bookings"
    )
    pricing_mode = models.CharField(max_length=12, choices=MODE_CHOICES)
    hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.00"))
    agreed_total = models.DecimalField(max_digits=9, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=8, default="USD")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_REQUESTED)
    method = models.CharField(max_length=12, choices=METHOD_CHOICES, default=METHOD_IN_PERSON)
    note = models.CharField(max_length=280, blank=True, default="")
    starts_at = models.DateTimeField(null=True, blank=True, db_index=True)   # null: booked before lessons had a time
    minutes = models.PositiveSmallIntegerField(default=60)
    where = models.CharField(max_length=300, blank=True, default="")         # address or link: the two of them only
    # "": nothing was taken (booked before money was held) · held · paid (the teacher has it) · refunded (the student has it)
    money = models.CharField(max_length=8, blank=True, default="", db_index=True)
    held_cents = models.PositiveIntegerField(default=0)
    fee_cents = models.PositiveIntegerField(default=0)       # the platform's part of it, fixed when it was booked
    problem = models.CharField(max_length=500, blank=True, default="")       # the student said something went wrong
    lesson_notes = models.TextField(blank=True, default="")  # what the teacher wrote down for the student
    reminded = models.CharField(max_length=4, blank=True, default="")        # "" · day · hour
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    @property
    def ends_at(self):
        from datetime import timedelta
        return self.starts_at + timedelta(minutes=self.minutes) if self.starts_at else None

    def compute_total(self) -> Decimal:
        if self.pricing_mode == MODE_HOUR:
            return (self.offer.price * self.hours).quantize(Decimal("0.01"))
        return self.offer.price.quantize(Decimal("0.01"))


def lesson_link(a, b):
    """A lesson the teacher said yes to, between these two, either way round."""
    from django.db.models import Q
    return LessonBooking.objects.filter(Q(student=a, offer__teacher=b) | Q(student=b, offer__teacher=a),
                                        status__in=(STATUS_ACCEPTED, STATUS_COMPLETED)).exists()


def lesson_now(a, b):
    """Is a lesson over CallZ between them on now (or about to be)? It is already paid for, so the call itself is free."""
    from datetime import timedelta

    from django.db.models import Q
    from django.utils import timezone
    now = timezone.now()
    rows = LessonBooking.objects.filter(Q(student=a, offer__teacher=b) | Q(student=b, offer__teacher=a), method=METHOD_CALLZ,
                                        status=STATUS_ACCEPTED, starts_at__lte=now + timedelta(minutes=15),
                                        starts_at__gt=now - timedelta(hours=3))
    return any(r.ends_at + timedelta(minutes=30) > now for r in rows)


class LessonPayment(models.Model):
    """One-directional: student -> teacher. Teacher never pays the student.

    This records the charge; actual money movement hooks into the platform
    wallet/Stripe defensively (apps.common.wallet.charge) when available.
    """

    booking = models.OneToOneField(
        LessonBooking, on_delete=models.CASCADE, related_name="payment"
    )
    payer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_payments_made"
    )
    payee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_payments_received"
    )
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    currency = models.CharField(max_length=8, default="USD")
    settled = models.BooleanField(default=False)
    external_ref = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.payer} -> {self.payee}: {self.amount} {self.currency}"


# ------------------------------------------------------------ Lesson Posts
# Recorded lessons uploaded as POSTS. Owner sets visibility; anyone who can see
# a post may pay to unlock it. TEACHERS MUST BE ADULTS (enforced at the view
# layer with the platform adult gate). STUDENTS MAY BE MINORS here because a
# post is one-to-many recorded content with no contact channel — unlike live
# 1:1 bookings, which remain adult-only (ScoutZ rule: no adult-to-minor
# contact channels).

VIS_PUBLIC = "public"
VIS_PREMIUM = "premium"
VIS_STATZ = "statz"
VIS_PRIVATE = "private"
VISIBILITY_CHOICES = [
    (VIS_PUBLIC, "Public"),
    (VIS_PREMIUM, "Premium tier"),
    (VIS_STATZ, "StatZ tier"),
    (VIS_PRIVATE, "Only me"),
]


TOP = ("statz", "debug")          # the owner's own tier opens everything StatZ does


def get_user_tier(user) -> str:
    """The real tier (free/premium/statz), read from the platform's own
    Membership — never the StatZ free-sample tier. `statz_trial.DRIVERS`
    already lists `lessonz` as `sampled: False`: "Setting a lesson StatZ-only
    changes what OTHER members can see; it must not flip back under them
    when an hour ends." The same reasoning holds for CallZ exclusivity here.

    This used to try `apps.common.tiergate.get_tier` and `apps.common.models.
    UserFlags` first, both inside bare `except Exception: pass` — neither
    module has ever existed in this codebase, so both always raised
    ImportError and every call silently fell through to the hardcoded
    `"free"` at the bottom. That meant CallZ-exclusive offers refused
    EVERY member, StatZ included ("CallZ lessons are StatZ-exclusive" to a
    StatZ member), and a Premium/StatZ-only LessonPost was invisible to the
    people who paid to see it — both looked like intentional gates and were
    actually a dead import nobody noticed because the except swallowed it.
    """
    from apps.economy.models import membership_for

    return membership_for(user).tier


class LessonPost(models.Model):
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_posts"
    )
    persona = models.CharField(max_length=60, blank=True, default="")
    skill = models.CharField(max_length=60, db_index=True)
    title = models.CharField(max_length=140)
    description = models.TextField(blank=True, default="")
    media_ref = models.CharField(
        max_length=255, blank=True, default="",
        help_text="Reference id from the platform upload pipeline.",
    )
    preview_ref = models.CharField(max_length=255, blank=True, default="")
    price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("5.00"))
    currency = models.CharField(max_length=8, default="USD")
    visibility = models.CharField(max_length=10, choices=VISIBILITY_CHOICES, default=VIS_PUBLIC)
    rating_snapshot = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def visible_to(self, user) -> bool:
        if self.teacher_id == getattr(user, "id", None):
            return True
        if not self.is_active:
            return False
        if self.visibility == VIS_PUBLIC:
            return True
        if self.visibility == VIS_PRIVATE:
            return False
        tier = get_user_tier(user)
        if self.visibility == VIS_PREMIUM:
            return tier != "free"
        if self.visibility == VIS_STATZ:
            return tier in TOP
        return False

    def __str__(self):
        return f"post:{self.teacher}·{self.skill}·{self.title[:24]}"


class LessonPostPurchase(models.Model):
    """Student pays to unlock a post. One-directional: student -> teacher."""

    post = models.ForeignKey(LessonPost, on_delete=models.CASCADE, related_name="purchases")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_post_purchases"
    )
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    currency = models.CharField(max_length=8, default="USD")
    settled = models.BooleanField(default=False)
    external_ref = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "student")

    def __str__(self):
        return f"{self.student} unlocked {self.post_id} for {self.amount}"


def part_path(instance, filename):
    """A name nobody can guess: /media/ serves any path it is given, and these files are what people pay for."""
    import os
    import secrets
    return f"lessonz/{instance.user_id}/{secrets.token_urlsafe(24)}{os.path.splitext(filename or '')[1].lower()[:5]}"


class LessonPart(models.Model):
    """One part of a recorded lesson: a video, a recording, a PDF or a picture (`files.py`)."""

    post = models.ForeignKey(LessonPost, on_delete=models.CASCADE, related_name="parts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_parts")
    title = models.CharField(max_length=120, blank=True, default="")
    kind = models.CharField(max_length=5)                        # files.KINDS
    mime = models.CharField(max_length=40, default="")
    file = models.FileField(upload_to=part_path)
    size_bytes = models.PositiveBigIntegerField(default=0)
    seconds = models.PositiveIntegerField(default=0)             # how long it plays, as the teacher's device read it
    position = models.PositiveSmallIntegerField(default=0)
    free = models.BooleanField(default=False)                    # anybody who can see the lesson may open this one
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "id")


class LessonPartDone(models.Model):
    """A student finished a part. It is their own place in the lesson and nothing else reads it."""

    part = models.ForeignKey(LessonPart, on_delete=models.CASCADE, related_name="done_by")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_parts_done")

    class Meta:
        unique_together = ("part", "student")


class LessonReview(models.Model):
    """What a student who had the lesson made of it (`reviews.py`). One each for a listing; writing again replaces it."""

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessonz_reviews")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessonz_reviews_given")
    ref = models.CharField(max_length=24)                        # offer:12 or post:3
    score = models.PositiveSmallIntegerField()                   # 1-10
    text = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("student", "ref")
        indexes = [models.Index(fields=["ref"]), models.Index(fields=["teacher"])]
