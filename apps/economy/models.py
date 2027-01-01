"""
Economy layer: membership tier, wallet (money/energy/spinaz), and a
transaction ledger. The developer tax (platform's cut on every money
transaction) is enforced here, server-side, so the client can't bypass it.

Rates: Free 10% · Premium 6% · StatZ 3% (Premium 6% is Corey's call, Nov 2026).
"""
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.dispatch import receiver
from django.utils import timezone

logger = logging.getLogger(__name__)

TIER_FREE = "free"
TIER_PREMIUM = "premium"
TIER_STATZ = "statz"
# Owner-only god-mode tier: unlimited limits, 0% tax. Set only for staff/owner.
TIER_DEBUG = "debug"
TIER_CHOICES = [
    (TIER_FREE, "Free"),
    (TIER_PREMIUM, "Premium"),
    (TIER_STATZ, "StatZ"),
    (TIER_DEBUG, "Debug"),
]

# Developer tax (platform cut) per tier, as a fraction of the transaction.
DEV_TAX = {TIER_FREE: 0.10, TIER_PREMIUM: 0.06, TIER_STATZ: 0.03, TIER_DEBUG: 0.0}


def split_cents(amount_cents, rate):
    """Split a transaction into (developer_cut, remainder) in whole cents."""
    amount_cents = int(amount_cents or 0)
    dev = round(amount_cents * rate)
    return dev, amount_cents - dev


def visibility_multiplier(visibility):
    """Reward multiplier based on visibility. Public shows +25% bonus.

    Public leaderboard entries earn 1.25x, incentivizing social proof.
    Restricted/private earn 1.0x normal. Only public appears on leaderboards.
    """
    if visibility == "public":
        return 1.25
    return 1.0


def collaboration_multiplier(post):
    """Reward multiplier for collaborative work. +10% per extra contributor.

    Team of 2 = 1.1x, team of 3 = 1.2x, etc.
    Incentivizes working together while maintaining individual earnings cap.
    """
    if not post:
        return 1.0
    try:
        collab_count = post.contributor_rows.count()
        if collab_count > 1:
            return 1.0 + (0.10 * (collab_count - 1))
        return 1.0
    except Exception:
        return 1.0


class Membership(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membership"
    )
    tier = models.CharField(max_length=16, choices=TIER_CHOICES, default=TIER_FREE)
    # Opt-in: when True, RateZ attractiveness ratings move the user's median and
    # it's public (usable as a filter on CollabZ / BattleZ / VenueZ).
    attractiveness_public = models.BooleanField(default=True)
    since = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Presence: touched on every stats poll; powers the header "online now" count.
    last_seen = models.DateTimeField(null=True, blank=True, db_index=True)
    # Founding lifetime membership: tier never expires and never re-bills.
    lifetime = models.BooleanField(default=False, db_index=True)
    # The owner picked this tier by hand, to test what a member on it sees.
    # `ensure_owner` normally lifts the owner to StatZ; a pinned choice is the
    # one thing it leaves alone, or testing Free would last one request.
    owner_pinned = models.BooleanField(default=False)
    # Founding member: claimed StatZ in the Founding 50 (any plan). Powers the badge.
    founding = models.BooleanField(default=False, db_index=True)
    # Stripe customer id for founding StatZ subscriptions (year/month), so a
    # cancellation webhook can find and downgrade the right member.
    stripe_customer_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # Last paid purchase — powers the 10-day downgrade-for-refund window.
    last_paid_at = models.DateTimeField(null=True, blank=True)
    last_payment_ref = models.CharField(max_length=64, blank=True, default="")   # PaymentIntent or Subscription id
    last_payment_kind = models.CharField(max_length=16, blank=True, default="")  # lifetime | year | month
    # A tier bought with 🍥 runs to a date and is not billed again. Null means "not a 🍥 period": a card
    # subscription, a lifetime seat, or Free. `membership_for` puts the member back on Free once it passes.
    tier_until = models.DateTimeField(null=True, blank=True, db_index=True)
    # When this member's one song-report offer ends (songoffer.py). Null means it never started; it starts once, ever.
    report_offer_ends = models.DateTimeField(null=True, blank=True)
    # When this member's one 15%-off-the-upgrade offer ends (planupgrade.py). Null: it has never started.
    upgrade_sale_ends = models.DateTimeField(null=True, blank=True)
    # The end of the 30 seconds they get for saying no to it. Once too.
    upgrade_last_ends = models.DateTimeField(null=True, blank=True)

    @property
    def dev_tax_rate(self):
        return DEV_TAX.get(self.tier, DEV_TAX[TIER_FREE])

    def __str__(self):
        return f"{self.user} · {self.tier}"


class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet"
    )
    money_cents = models.PositiveIntegerField(default=0)
    royalties_cents = models.PositiveIntegerField(default=0)
    energy = models.IntegerField(default=0)
    spinaz = models.IntegerField(default=0)
    promptz = models.IntegerField(default=0)  # prepaid AI credits; 1 PromptZ = 1¢ of AI spend
    # The fraction of a ⚡ a bonus-multiplied rating reward earned but could
    # not pay as a whole unit. Carried so "+25%" pays 1,1,1,2 instead of 1,1,1,1.
    rating_carry = models.FloatField(default=0)
    # Free daily prompt allowance by tier (free 1 / premium 5 / statz 10). Resets
    # each day — it does NOT stack. `prompt_day` is the YYYY-MM-DD the counter
    # belongs to; a new day zeroes `prompts_used_today`. Prepaid promptz above is
    # separate and persists.
    prompt_day = models.CharField(max_length=10, blank=True, default="")
    prompts_used_today = models.PositiveIntegerField(default=0)
    # How many times this member has been REFUSED for having no allowance left,
    # in a rolling week. FunnelZ's one paid offer is sold at this number, and
    # the reason it is a stored count rather than a guess is the substance
    # rule: "they seem to want more" is a story, "they met the ceiling three
    # times" is a fact, and there ought to be a fact behind a price.
    #
    # Only the WALL is counted, never a successful run — a member who uses
    # their three every day and is happy is not somebody to sell to.
    prompt_walls = models.PositiveIntegerField(default=0)
    prompt_walls_since = models.DateField(null=True, blank=True)
    # Up to when passive Energy has been paid. Settled lazily on read, the same
    # way the daily prompt counter rolls over — there is no scheduler on Render
    # and a resource that only accrues while a cron is healthy is a resource
    # that silently stops.
    energy_accrued_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def money(self):
        return round(self.money_cents / 100, 2)

    @property
    def royalties(self):
        return round(self.royalties_cents / 100, 2)

    def __str__(self):
        return f"Wallet<{self.user}> ${self.money}"


class Transaction(models.Model):
    KIND_ADD = "add_funds"
    KIND_PURCHASE = "purchase"
    KIND_ROYALTY = "royalty"
    KIND_REWARD = "reward"
    KIND_SPEND = "spend"
    # An AI model charge arriving in the platform owner's wallet. Its own kind
    # rather than KIND_ROYALTY: that one is a member cashing out their accrued
    # royalties, and putting both in one bucket would make either impossible to
    # total. These are the "intelligence royalties" the Owner badge names.
    KIND_INTELLIGENCE = "intelligence"
    # Cash moved between two accounts rather than in or out of the platform —
    # today, a duplicate account's balance swept to the one being kept before
    # it is deleted. Its own kind because it is neither funds arriving nor a
    # reward: totalling it as either would overstate what the platform took in
    # by exactly the amount that only ever moved sideways.
    KIND_TRANSFER = "transfer"
    # Money LEAVING the platform to a member's own bank. Its own kind because
    # it is the only one that is not revenue, not a reward and not an internal
    # move — totalling it as any of those would overstate all three.
    KIND_PAYOUT = "payout"
    # A purchase undone. Its own kind rather than another KIND_SPEND/KIND_REWARD
    # pair, because a refund moves the FULL price both ways (the seller eats the
    # developer tax), which would read as a second purchase if it were logged
    # the same way the first one was.
    KIND_REFUND = "refund"
    KIND_CHOICES = [
        (KIND_ADD, "Add funds"),
        (KIND_PURCHASE, "Purchase"),
        (KIND_ROYALTY, "Royalty"),
        (KIND_REWARD, "Reward"),
        (KIND_SPEND, "Spend"),
        (KIND_INTELLIGENCE, "Intelligence royalty"),
        (KIND_TRANSFER, "Transfer"),
        (KIND_PAYOUT, "Payout to bank"),
        (KIND_REFUND, "Refund"),
    ]

    # Which resource moved. Money was the only thing ever recorded, so SpinaZ
    # and Energy — the two things members actually earn — left no trace at all
    # and "did my referral pay?" was unanswerable except by watching a balance.
    RES_MONEY, RES_SPINAZ, RES_ENERGY, RES_PROMPTZ, RES_XP = "money", "spinaz", "energy", "promptz", "xp"
    RESOURCE_CHOICES = [
        (RES_MONEY, "Money"), (RES_SPINAZ, "SpinaZ"), (RES_ENERGY, "Energy"),
        (RES_PROMPTZ, "PromptZ"), (RES_XP, "XP"),
    ]

    # Visibility controls reward multiplier: public gets +25% bonus.
    VIS_PUBLIC = "public"
    VIS_RESTRICTED = "restricted"
    VIS_PRIVATE = "private"
    VISIBILITY_CHOICES = [
        (VIS_PUBLIC, "Public"),
        (VIS_RESTRICTED, "Restricted"),
        (VIS_PRIVATE, "Private"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions"
    )
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    resource = models.CharField(max_length=12, choices=RESOURCE_CHOICES, default=RES_MONEY)
    # Signed, in the resource's own unit: cents for money, whole SpinaZ/Energy.
    # amount_cents stays authoritative for money so nothing that reads it moves.
    amount = models.IntegerField(default=0)
    amount_cents = models.IntegerField(help_text="Signed: positive credit, negative debit")
    dev_tax_cents = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True, default="")
    # Public entries get +25% reward (visibility bonus), restricted/private normal.
    # Only public entries appear on leaderboards.
    visibility = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default=VIS_RESTRICTED)
    # WHERE the movement came from. The cross-pollination rule says anything
    # that stores a thing stores where it came from, and this — the one table
    # that records every resource movement in the app — did not. So a LogZ row
    # could say "+300 🍥 referral (referrer)" and offer nowhere to go with it:
    # the note named the reason in prose and nothing could turn that back into
    # a door.
    #
    # Blank is a real state and means "the writer didn't say", which is the
    # truth for every row written before this and for any caller that doesn't
    # pass one. It is never INFERRED from the note — a guessed origin is a door
    # that opens on the wrong screen, and the rule about not asserting what you
    # only inferred applies to navigation as much as to errors.
    app_key = models.CharField(max_length=24, blank=True, default="")
    # True for ⚡ that was EARNED by doing something repeatable (a rating, a vote, a link visit...). It is what the
    # shared daily ceiling counts, so a reset, a refund or a one-off reward never uses it up.
    earned = models.BooleanField(default=False)
    target = models.CharField(max_length=60, blank=True, default="")
    # What this spend BOUGHT, as "<kind>:<id>" ("take:123", "sentence:45"). A
    # credit that leaves and buys nothing the ledger can point at is a fee; with
    # this, a row opens onto the rating, the report and the file it paid for
    # (logz_outcomes.py). Like app_key/target it is only ever set by the code
    # that knows, never inferred from the note.
    ref = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.kind} {self.amount_cents}c ({self.user})"


class SpecZPurchase(models.Model):
    """One piece of metadata a member wrote and attached to an app.

    Was a row saying which of six catalog products you owned. Nothing produced
    those products and nothing read this table, so the row was the whole
    purchase. It holds the SpecZ itself now — the label and the value the
    member typed — which is the part that was real all along and was living in
    their browser's localStorage.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="specz_purchases"
    )
    # A tab key, so the SpecZ can link back to the app it describes.
    app_key = models.CharField(max_length=32)
    label = models.CharField(max_length=60)
    value = models.CharField(max_length=200)
    # Paid in SpinaZ. No dev-tax column: SpinaZ is never dev-taxed anywhere in
    # this codebase (`split_participants`), and a column that can only ever
    # hold 0 is decoration wearing a measurement's clothes.
    price_spinaz = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # No unique_together any more. The old one was ("user", "item_id") —
        # buy each catalog product once. A member may write as many SpecZ as
        # they like; the SpinaZ price is the only cap it needs.
        ordering = ["-created_at"]


class Call(models.Model):
    """One 1:1 call, and the money that moves through it.

    CallZ was sold at the top tier and did not exist. LessonZ had a "CallZ"
    delivery option on a booking, priced the same as remote or in-person —
    a dropdown, not a connect — which is why `CLAUDE.md` has listed it as an
    open cost/gain violation the whole time: there was no per-minute rate to
    state before a call because there was no call.

    Three things about this row are the feature, and none of them are the video:

      * `rate_cents_per_min` is SNAPSHOT AT RING. The callee's rate comes from
        their own priced skills, and a rate that could move while the call is
        running is a price discovered by paying it.
      * `held_cents` is escrow, taken from the caller when the callee ANSWERS
        and not before. Nobody pays for a call that was never picked up, and
        the callee is never owed by somebody who cannot pay.
      * `last_seen_at` is what stops escrow being held forever by a browser
        that closed mid-call. Any read settles a call nobody has touched in
        `CALL_STALE_SECONDS`, the same way `settle_energy` pays what is owed on
        read rather than waiting for a cron that does not exist.

    The SDP and ICE columns are the signalling channel. This app runs on
    gunicorn with no ASGI and no channels layer, so there are no WebSockets to
    signal over — both sides poll this row instead. That is slower to connect
    than a socket and it is honest: the media itself is peer-to-peer once the
    handshake lands, so the polling only costs the first few seconds.
    """

    STATUS_RINGING = "ringing"
    STATUS_LIVE = "live"
    STATUS_ENDED = "ended"
    STATUS_DECLINED = "declined"
    STATUS_MISSED = "missed"
    STATUS_CHOICES = [
        (STATUS_RINGING, "Ringing"), (STATUS_LIVE, "Live"), (STATUS_ENDED, "Ended"),
        (STATUS_DECLINED, "Declined"), (STATUS_MISSED, "Missed"),
    ]

    caller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="calls_made")
    callee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="calls_received")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_RINGING)

    rate_cents_per_min = models.PositiveIntegerField(default=0)
    held_cents = models.PositiveIntegerField(default=0)
    charged_cents = models.PositiveIntegerField(default=0)
    billed_seconds = models.PositiveIntegerField(default=0)

    # WebRTC handshake, exchanged by polling this row.
    offer_sdp = models.TextField(blank=True, default="")
    answer_sdp = models.TextField(blank=True, default="")
    caller_ice = models.JSONField(default=list, blank=True)
    callee_ice = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["callee", "status"]),
                   models.Index(fields=["caller", "status"])]

    def __str__(self):
        return f"{self.caller_id}->{self.callee_id} {self.status}"


class RoyaltyEntry(models.Model):
    KIND_ACCRUAL = "accrual"
    KIND_CASHOUT = "cashout"
    KIND_CHOICES = [(KIND_ACCRUAL, "Accrual"), (KIND_CASHOUT, "Cashout")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="royalty_entries"
    )
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    amount_cents = models.IntegerField(help_text="Signed: + accrual, - cashout")
    tax_cents = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PaymentIntent(models.Model):
    """A wallet-funding attempt via an external provider (Stripe / PayPal).

    Created pending when checkout starts and marked completed exactly once when
    the provider confirms payment (Stripe webhook / PayPal capture). The unique
    provider_ref makes crediting idempotent — a replayed webhook or double
    capture can't credit the wallet twice.
    """

    PROVIDER_STRIPE = "stripe"
    PROVIDER_PAYPAL = "paypal"
    PROVIDER_CHOICES = [(PROVIDER_STRIPE, "Stripe"), (PROVIDER_PAYPAL, "PayPal")]

    STATUS_PENDING = "pending"
    STATUS_COMPLETED = "completed"
    STATUS_CHOICES = [(STATUS_PENDING, "Pending"), (STATUS_COMPLETED, "Completed")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_intents"
    )
    provider = models.CharField(max_length=12, choices=PROVIDER_CHOICES)
    provider_ref = models.CharField(max_length=255, unique=True)
    amount_cents = models.PositiveIntegerField(help_text="Gross charged to the card/PayPal")
    net_cents = models.PositiveIntegerField(default=0)
    dev_tax_cents = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider} {self.amount_cents}c {self.status} <{self.user}>"


class AutoTopUp(models.Model):
    """A Stripe subscription that auto-funds the wallet on a schedule. Stripe owns
    the billing + retries; each paid invoice credits money + tier Energy via the
    webhook (idempotent per invoice id through PaymentIntent.provider_ref)."""
    INTERVAL_CHOICES = [("week", "Weekly"), ("month", "Monthly"), ("year", "Annual")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="auto_topups")
    stripe_subscription_id = models.CharField(max_length=255, unique=True)
    stripe_customer_id = models.CharField(max_length=255, blank=True, default="")
    amount_cents = models.PositiveIntegerField()
    interval = models.CharField(max_length=8, choices=INTERVAL_CHOICES, default="month")
    active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-active", "-created_at"]

    def __str__(self):
        return f"AutoTopUp {self.amount_cents}c/{self.interval} {'on' if self.active else 'off'} <{self.user}>"


class StripeSubscription(models.Model):
    """Every Stripe subscription a member has ever started, written once and never
    overwritten.

    `Membership.stripe_customer_id` and `last_payment_ref` are SCALARS: each new
    subscription checkout replaces the last one, and every Checkout here creates
    a brand-new Stripe customer. So a member who bought Premium and later StatZ
    has the Premium subscription still billing at Stripe and no row on our side
    that names it — which is exactly what deleting their account needs to find.
    This is the table that remembers (`stripe_cancel.cancel_for` reads it), and
    it is the same shape as `Partnership`: a tally of events rather than a second
    opinion, written by the webhook that already saw the event.

    It is NOT a billing record and nothing reads it for entitlement; the tier
    still comes from `Membership`.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="stripe_subscriptions")
    stripe_subscription_id = models.CharField(max_length=255, unique=True)
    stripe_customer_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    kind = models.CharField(max_length=24, blank=True, default="")
    # What the first payment was and for how long, off the checkout itself. Null on rows from before Dec 2026: not known, not free.
    amount_cents = models.PositiveIntegerField(null=True, blank=True)
    plan = models.CharField(max_length=8, blank=True, default="")      # month | year
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.stripe_subscription_id} ({self.kind}) <{self.user}>"


def upload_path(instance, filename):
    """Namespace uploaded files per user so quotas and cleanup stay isolated."""
    return f"uploads/{instance.user_id}/{filename}"


class Upload(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="uploads"
    )
    file = models.FileField(upload_to=upload_path)
    name = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField(default=0)
    content_type = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    # When storage was found not to have this file. The row outlives the bytes
    # — that is the whole shape of the ephemeral-disk bug — and until this
    # existed the app had nowhere to WRITE DOWN what it had already discovered.
    # The coach hit a missing take, answered 410, and then forgot, so the feed
    # went on offering a player and a "coach it" door for a file that was
    # established as gone thirty seconds earlier.
    #
    # Null means "no reason to think it is missing", NOT "checked and present".
    # Nothing walks storage on the read path; this is only ever stamped by
    # something that actually went looking and came back empty.
    missing_since = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.size_bytes}B) <{self.user}>"


# ---- helpers ----
MB = 1024 * 1024


def storage_used_bytes(user):
    """Bytes this member is actually storing.

    Files known to be gone are not counted. Charging somebody quota for a
    recording the platform lost is billing them for our own failure, and it is
    the kind of number that is only ever noticed by the member it is wrong for.
    The row stays — it is the record of what was lost and the thing that lets a
    post say so — but it stops taking up room.
    """
    return ((Upload.objects.filter(user=user, missing_since__isnull=True)
             .aggregate(t=models.Sum("size_bytes"))["t"] or 0)
            + (BeatFile.objects.filter(user=user).aggregate(t=models.Sum("size_bytes"))["t"] or 0)
            # A collab this member's plan covers (collabspace.py): kept once, and counted here whoever sent it.
            + (SharedBlob.objects.filter(space__cover=user).aggregate(t=models.Sum("size_bytes"))["t"] or 0)
            + (user.merch_files.aggregate(t=models.Sum("size_bytes"))["t"] or 0)
            + (user.lesson_parts.aggregate(t=models.Sum("size_bytes"))["t"] or 0))      # recorded lessons (apps/lessonz/files.py)


def mark_upload_missing(upload):
    """Record that storage did not have this file. Never raises.

    Called from the paths that ACTUALLY went and looked — the coach reading a
    take, the reconcile sweep — and from nowhere else. A read path must never
    guess this: "we could not play it" is not "it is not there", which is the
    exact mistake the Boss Take card used to make with an <audio> element.

    Never raises, because every caller is already handling a worse failure and
    a bookkeeping write must not become the thing that turns a clean 410 into
    a 500.
    """
    from django.utils import timezone

    try:
        if upload is None or getattr(upload, "pk", None) is None:
            return False
        if upload.missing_since:
            return False
        # update(), not save(): the caller is mid-exception on a file handle
        # and has no business re-writing the whole row.
        Upload.objects.filter(pk=upload.pk, missing_since__isnull=True).update(
            missing_since=timezone.now())
        return True
    except Exception:                                    # pragma: no cover
        return False


def mark_upload_found(upload):
    """The file is back (restored, re-uploaded over the same path). Clear the
    mark rather than leaving a post saying its audio is gone while it plays."""
    try:
        if upload is None or getattr(upload, "pk", None) is None:
            return False
        return bool(Upload.objects.filter(pk=upload.pk, missing_since__isnull=False)
                    .update(missing_since=None))
    except Exception:                                    # pragma: no cover
        return False


def wallet_for(user):
    return Wallet.objects.get_or_create(user=user)[0]


def membership_for(user):
    # Owner/staff default to StatZ on first touch (their editable god-mode is the
    # separate "debug" tier they can switch into from MembershipZ).
    default = TIER_STATZ if (user and (user.is_superuser or user.is_staff)) else TIER_FREE
    m = Membership.objects.get_or_create(user=user, defaults={"tier": default})[0]
    if m.tier_until and not m.lifetime and m.tier_until <= timezone.now():
        lapse_spinaz_period(m)
    return m


def lapse_spinaz_period(m):
    """A 🍥-bought period has run out: back to Free. A conditional update on the date, so two requests racing
    over the same lapse do it once, and a renewal that landed in between is never undone. Founding stays — a
    seat is a seat, as it already is when a card subscription ends."""
    moved = Membership.objects.filter(pk=m.pk, tier_until=m.tier_until, lifetime=False).update(
        tier=TIER_FREE, tier_until=None, updated_at=timezone.now())
    if moved:
        m.tier, m.tier_until = TIER_FREE, None
    else:
        m.refresh_from_db()
    return bool(moved)


def founding_status():
    """How many founding lifetime seats are claimed / remaining, plus the
    founding StatZ prices (lifetime one-time, and grandfathered year/month)."""
    from .catalog import (
        FOUNDING_LIMIT, FOUNDING_PRICE_CENTS, LIFETIME_PRICE_CENTS, FOUNDING_TIER,
        FOUNDING_YEAR_CENTS, FOUNDING_MONTH_CENTS, FOUNDING_DISCOUNT,
    )
    # A seat is a founding membership of ANY plan. Counting only lifetime seats let
    # monthly and yearly founding rates sell without end, while the terms said 50.
    claimed = Membership.objects.filter(founding=True).count()
    return {
        "claimed": claimed,
        "limit": FOUNDING_LIMIT,
        "remaining": max(0, FOUNDING_LIMIT - claimed),
        "sold_out": claimed >= FOUNDING_LIMIT,
        "tier": FOUNDING_TIER,
        "price_cents": FOUNDING_PRICE_CENTS,
        "full_price_cents": LIFETIME_PRICE_CENTS,
        "year_cents": FOUNDING_YEAR_CENTS,
        "month_cents": FOUNDING_MONTH_CENTS,
        "discount_pct": round(FOUNDING_DISCOUNT * 100),
    }


# Members may downgrade for a refund within this many days of a paid purchase.
REFUND_WINDOW_DAYS = 10


def refund_window(m):
    """Refund eligibility for a membership. Returns {eligible, days_left, kind}."""
    from django.utils import timezone
    from datetime import timedelta
    if not m.last_paid_at or not m.last_payment_kind:
        return {"eligible": False, "days_left": 0, "kind": ""}
    deadline = m.last_paid_at + timedelta(days=REFUND_WINDOW_DAYS)
    now = timezone.now()
    left = (deadline - now).days if now <= deadline else 0
    return {"eligible": now <= deadline, "days_left": max(0, left), "kind": m.last_payment_kind}


def grant_lifetime(user):
    """Grant the founding lifetime tier to `user`, race-safely capped at the
    founding limit. Returns the Membership, or None if the offer is sold out.
    Idempotent: a user who is already lifetime just keeps it."""
    from django.db import transaction
    from .catalog import FOUNDING_LIMIT, FOUNDING_TIER
    with transaction.atomic():
        m = Membership.objects.select_for_update().get_or_create(user=user)[0]
        if m.lifetime:
            return m
        claimed = Membership.objects.select_for_update().filter(founding=True).count()
        if claimed >= FOUNDING_LIMIT:
            return None
        m.lifetime = True
        m.founding = True
        m.tier = FOUNDING_TIER
        m.save(update_fields=["lifetime", "founding", "tier", "updated_at"])
    # The badge arrives with the seat, not on the member's next visit. Waiting
    # to be noticed is a poor way to be told you got the thing you just paid for.
    recheck_badges(m.user)
    return m


# Topping up your wallet also grants Energy = gross cents × your tier multiplier
# (so $1 = 100¢ = 100⚡ on Free). Premium doubles it, StatZ quadruples it.
ENERGY_TOPUP_MULT = {TIER_FREE: 1, TIER_PREMIUM: 2, TIER_STATZ: 4, TIER_DEBUG: 4}


def energy_for_topup(user, amount_cents):
    """Energy granted for a wallet top-up: gross cents × tier multiplier."""
    tier = membership_for(user).tier
    return int(amount_cents or 0) * ENERGY_TOPUP_MULT.get(tier, 1)


def credit_funds(user, amount_cents, note="Add funds"):
    """Credit a gross funding amount to a user's wallet, applying the developer
    tax server-side. Shared by manual add-funds and card/PayPal checkout so the
    tax is enforced identically everywhere. Returns (dev_cents, net_cents)."""
    m = membership_for(user)
    dev, net = split_cents(amount_cents, m.dev_tax_rate)
    # In the database, not in the process: a sale landing at the same moment must add up, not be overwritten.
    wallet_for(user)
    Wallet.objects.filter(user=user).update(money_cents=models.F("money_cents") + net)
    Transaction.objects.create(
        user=user, kind=Transaction.KIND_ADD, amount_cents=net,
        dev_tax_cents=dev, note=note[:200],
    )
    return dev, net


def pay_between(payer, payee, amount_cents, note=""):
    """Move real money payer -> payee, applying the payer's developer tax.
    The payee receives the net; the platform keeps the tax. Returns
    (dev_cents, net_cents), or None if the payer can't cover it.

    A CONDITIONAL atomic decrement, the same shape `spend_spinaz` already
    uses for SpinaZ: `filter(money_cents__gte=amount).update(F(...))` is one
    statement the database serialises, so two concurrent calls against the
    same balance can't both succeed. This used to be a plain read-modify-
    write with the docstring saying "caller must ensure the payer has the
    balance and wrap in a transaction" — every call site wrapped it in a
    transaction and none of them obeyed the "ensure the balance" half with a
    lock, so two concurrent spends of the same real-money balance (MerchZ, a
    VenueZ attend, CallZ) could both pass their own unlocked check and both
    go through. CLAUDE.md already documents this exact failure for the
    SpinaZ/Energy wallet and fixed it there; this was the same bug, left
    open on the one wallet field that holds real money.
    """
    from django.db.models import F

    amount_cents = int(amount_cents)
    if amount_cents < 0:
        return None
    if amount_cents == 0:
        # A free venue, a $0 lesson that never happened — a no-op transfer
        # is a legitimate call, not a refusal. Every call site before this
        # fix relied on `pay_between(..., 0, ...)` succeeding trivially.
        return (0, 0)
    m = membership_for(payer)
    dev, net = split_cents(amount_cents, m.dev_tax_rate)
    wallet_for(payer)   # make sure both rows exist before the conditional update
    wallet_for(payee)
    moved = Wallet.objects.filter(user=payer, money_cents__gte=amount_cents).update(
        money_cents=F("money_cents") - amount_cents, updated_at=timezone.now())
    if not moved:
        return None
    Wallet.objects.filter(user=payee).update(
        money_cents=F("money_cents") + net, updated_at=timezone.now())
    Transaction.objects.create(user=payer, kind=Transaction.KIND_SPEND, amount_cents=-amount_cents, dev_tax_cents=dev, note=note[:200])
    Transaction.objects.create(user=payee, kind=Transaction.KIND_REWARD, amount_cents=net, dev_tax_cents=dev, note=note[:200])
    return dev, net


def refund_cents(seller, buyer, amount_cents, note=""):
    """Undo a sale: the buyer gets back the FULL `amount_cents` they paid,
    and the seller's wallet is debited the same full amount — not just the
    net they received after `pay_between`'s developer tax. That is the
    policy choice: the seller eats the tax on a refund, same as they would
    on any marketplace. Returns the seller's new balance, or None if they
    can no longer cover it (they may have already spent what they earned).

    A conditional atomic update, the `spend_spinaz`/`pay_between` shape:
    `filter(money_cents__gte=amount).update(...)` is one statement the
    database serialises, so this can't double-refund the same sale under
    concurrent requests any more than a spend can be spent twice.
    """
    from django.db.models import F

    amount_cents = int(amount_cents)
    if amount_cents < 0:
        return None
    if amount_cents == 0:
        return 0
    wallet_for(seller)
    wallet_for(buyer)
    moved = Wallet.objects.filter(user=seller, money_cents__gte=amount_cents).update(
        money_cents=F("money_cents") - amount_cents, updated_at=timezone.now())
    if not moved:
        return None
    Wallet.objects.filter(user=buyer).update(
        money_cents=F("money_cents") + amount_cents, updated_at=timezone.now())
    Transaction.objects.create(user=seller, kind=Transaction.KIND_REFUND, amount_cents=-amount_cents, note=note[:200])
    Transaction.objects.create(user=buyer, kind=Transaction.KIND_REFUND, amount_cents=amount_cents, note=note[:200])
    return Wallet.objects.values_list("money_cents", flat=True).get(user=seller)


def can_afford_ai(user, cost_cents):
    """Whether the member can cover an AI action — prepaid PromptZ (1 PromptZ =
    1¢) plus cash together."""
    cost_cents = int(cost_cents or 0)
    if cost_cents <= 0:
        return True
    w = wallet_for(user)
    return (w.promptz or 0) + (w.money_cents or 0) >= cost_cents


def award_promptz(user, amount, note="PromptZ", *, app_key="", target=""):
    """Grant prepaid AI credits (1 PromptZ = 1¢ of AI spend), and record it.

    It did not record it. SpinaZ and Energy have written a LogZ line since LogZ
    shipped; PromptZ moved silently, so "where did my 🏷️ come from" — bought,
    swapped from 🍥 at SPINAZ_PER_PROMPTZ, or granted — had no answer except
    watching the number. Same bug LogZ exists to fix, left open on one
    resource because this helper predates it and nothing re-checked.
    """
    wallet_for(user)
    new = _bump_wallet(user, "promptz", amount)
    log_resource(user, Transaction.RES_PROMPTZ, int(amount), note or "PromptZ",
                 app_key=app_key, target=target)
    return new


# Free daily prompt allowance by tier. Resets each day — it does NOT stack.
# Prepaid PromptZ (Wallet.promptz) is separate and persists. Owner/debug is
# effectively unlimited (their AI runs are already free anyway).
#
# Free 3, Premium 6, StatZ 12 (Corey, Nov 2026: the tier numbers everywhere, and 12 daily for StatZ).
# What the ceiling costs at DAILY_PROMPT_MAX_CENTS (3c a prompt, the floor of the standard model) for a
# member who spends every free prompt every day:
#   Free     3 x 30 days x $0.03 = $2.70/mo, with no subscription against it
#   Premium  6 x 30 days x $0.03 = $5.40/mo, against $7
#   StatZ   12 x 30 days x $0.03 = $10.80/mo, against $15
# That is the ceiling, not the typical member, who uses far less. It is recorded so the next move is
# made knowing it. Anyone who wants more buys prepaid PromptZ, which is priced to cover itself.
#
# Free is 3, not 1. One was the same allowance the ANONYMOUS trial door hands a stranger (one scored
# take a day per browser, TRIAL_PER_IP_HOURS), so registering bought nothing at all on the axis people
# arrive for. Three is the smallest number that is visibly an allowance rather than a demo: a take
# coached, a follow-up asked, a lyric looked at, in one sitting. At DAILY_PROMPT_MAX_CENTS that is 9c a
# day of model cost for a member paying nothing, and only for one who spends all three every day.
PROMPT_ALLOWANCE = {"free": 3, "premium": 6, "statz": 12, "debug": 10 ** 6}

# What ONE free daily prompt is allowed to be worth, in cents.
#
# The allowance used to cover whatever the run cost, and the run's price is the
# member's own engine choice — so a StatZ member's 10 free prompts a day on
# Fable (15c) was $45/mo of model cost against a $15/mo subscription, and the
# margin note above, which reasons at the 3c floor, was describing a ladder that
# did not exist. The COUNT was capped and the PRICE was not.
#
# NOTE: since AI_TASK_PROMPTZ made every task 1 PromptZ (1c) whatever the engine,
# the PRICE is under this cap on every engine, so `daily_prompt_covers` also reads
# the engine's real model fees for a typical message (catalog.engine_typical_cents)
# and Fable, at ~4.5c, is not covered. The paragraph below describes the per-engine
# prices this was written against.
#
# 3c covered every engine a Free member could pick (Haiku 2c), the coach and the
# other Gemini surfaces (ai_cost("standard") = 3c), and Corey GPT (1c). Sonnet,
# Opus and Fable were dearer than an allowance and paid for in PromptZ or
# cash, which is what PromptZ is for. So the tier buys HOW MANY runs and the
# engine is what costs money, both knowable before either is chosen — the same
# shape as KeyConnectZ's allowance ladder.
DAILY_PROMPT_MAX_CENTS = int(os.environ.get("DAILY_PROMPT_MAX_CENTS", "3"))


def daily_prompt_covers(cost_cents, engine=None):
    """True when a free daily prompt may pay for a run at this price, on this engine.

    Callers that need to SAY whether a run will be free — before it is made,
    per the cost/gain rule — must ask this and not merely whether prompts remain.

    `engine` is the Claude engine the member picked, when there is one. Every engine
    is charged 1 PromptZ, so the price alone would let a free prompt cover Fable; the
    allowance covers an engine only when a typical message on it costs the platform
    no more than DAILY_PROMPT_MAX_CENTS in model fees (catalog.engine_typical_cents).
    A run with no engine (the coach, the writer, every Gemini surface) is judged on
    its price alone, as before.
    """
    if not 0 < int(cost_cents or 0) <= DAILY_PROMPT_MAX_CENTS:
        return False
    from .catalog import ENGINES_NOT_FREE
    if str(engine or "").lower() in ENGINES_NOT_FREE:
        return False          # Opus and Fable are paid in PromptZ; the free prompts are for Haiku and Sonnet
    if engine:
        from .catalog import engine_typical_cents
        typical = engine_typical_cents(engine)
        if typical is not None and typical > DAILY_PROMPT_MAX_CENTS:
            return False
    return True


def daily_prompt_state(user):
    """Return (allowance, used, remaining) for today's free prompts, rolling the
    counter over at the start of a new day. Persists the reset when it happens."""
    from django.utils import timezone
    w = wallet_for(user)
    allowance = PROMPT_ALLOWANCE.get(membership_for(user).tier, 1)
    today = timezone.now().strftime("%Y-%m-%d")
    if w.prompt_day != today:
        w.prompt_day = today
        w.prompts_used_today = 0
        w.save(update_fields=["prompt_day", "prompts_used_today", "updated_at"])
    remaining = max(0, allowance - (w.prompts_used_today or 0))
    return allowance, (w.prompts_used_today or 0), remaining


def _record_prompt_wall(user):
    """Count one refusal, in a rolling week.

    Rolling rather than cumulative on purpose. A lifetime counter would mean a
    member who hit the ceiling four times in their first month is sold to
    forever, including long after they settled into a rhythm that suits them —
    which is the definition of an offer that is no longer true when it is
    shown, and rule 4 of `offerz_engine` exists to stop exactly that.

    Cheap: one save on a request that was already going to answer "no".
    """
    from django.utils import timezone
    w = wallet_for(user)
    today = timezone.localdate()
    since = w.prompt_walls_since
    if not since or (today - since).days >= 7:
        w.prompt_walls, w.prompt_walls_since = 1, today
    else:
        w.prompt_walls = (w.prompt_walls or 0) + 1
    w.save(update_fields=["prompt_walls", "prompt_walls_since", "updated_at"])


def prompt_walls_week(user):
    """Refusals in the last seven days, zero once the window has rolled.

    Read through this rather than off the column, so a stale window reads as
    zero instead of as a number from a month ago that nothing has reset yet.
    """
    from django.utils import timezone
    w = wallet_for(user)
    if not w.prompt_walls_since:
        return 0
    if (timezone.localdate() - w.prompt_walls_since).days >= 7:
        return 0
    return w.prompt_walls or 0


def _consume_daily_prompt(user, cost_cents, engine=None):
    """Spend one of today's free prompts if any remain AND this run is inside
    what an allowance is worth. Returns True if one was consumed (the caller
    should treat the run as free), else False."""
    if not daily_prompt_covers(cost_cents, engine):
        return False
    _, _, remaining = daily_prompt_state(user)  # also handles the daily reset
    if remaining <= 0:
        _record_prompt_wall(user)
        return False
    w = wallet_for(user)
    w.prompts_used_today = (w.prompts_used_today or 0) + 1
    w.save(update_fields=["prompts_used_today", "updated_at"])
    return True


def is_platform_owner(user):
    """The superuser account. The one place 'who may run AI without a balance' is
    decided, so the prompt path and Video ConnectZ cannot disagree."""
    return bool(getattr(user, "is_superuser", False))


# ⚡ per AI run: what one prompt costs at the tier — Free 10, Premium 6, StatZ 4 —
# times the engine's base (dearer engines cost more ⚡),
# less any coach-badge discount. Any run that is not one of the named engines (the
# coach, the writer) is base 1, i.e. exactly the tier's number. Taken UP TO what the
# member holds, never refused for it: a tier says how much, never whether, and ⚡
# regenerates at a floor for everybody.
AI_ENERGY_BASE = {"haiku": 1, "sonnet": 2, "opus": 3, "fable": 4}   # the same ladder as the PromptZ price (catalog.ENGINE_PROMPTZ)
AI_ENERGY_PER_PROMPT = {"free": 10, "premium": 6, "statz": 4, "debug": 4}
# Corey set 4000 / 400 / 40 and then applied the audit's recommendation. 4000 was ~83
# days of Free regeneration (ENERGY_FLOOR_PER_HOUR 2), so one prompt emptied any Free
# wallet and left cold DMs, coaching a post, submission packs and boosts out of reach
# for anyone who used the AI that day — a tier deciding WHETHER rather than how much.
# At 10, three free prompts a day (30 ⚡) still fit inside a Free day's regeneration
# (48), so the AI costs something real without closing the rest of the app.


def ai_energy_cost(user, engine=None, tier=None):
    """The ⚡ one AI run takes from this member — the number the screen prices the
    run at AND the number `_take_ai_energy` takes, so a coach badge's discount
    (`ai_energy_off_pct`, badgez_wave.py) is on the button, not discovered after."""
    import math
    from .badgez_wave import AI_ENERGY_OFF_CAP
    tier = tier or membership_for(user).tier
    base = AI_ENERGY_BASE.get(str(engine or "").lower(), 1)
    off = min(AI_ENERGY_OFF_CAP, int(badge_effects(user).get("ai_energy_off_pct", 0) or 0)) if user else 0
    per = AI_ENERGY_PER_PROMPT.get(tier, AI_ENERGY_PER_PROMPT["free"])
    return max(1, math.ceil(base * per * (100 - off) / 100))


def _take_ai_energy(user, engine, note):
    from .occ_run import _spend_energy_up_to
    taken = _spend_energy_up_to(user, ai_energy_cost(user, engine))
    if taken:
        log_resource(user, Transaction.RES_ENERGY, -taken, (note + " · ⚡ for the run")[:200])
    return taken


def charge_ai_usage(user, cost_cents, note="AI usage", count_daily=False, engine=None):
    """Debit the *minimum* cost to cover an AI model run — pure pass-through, no
    developer tax. When `count_daily` is set (a genuine prompt run) and the run is
    inside DAILY_PROMPT_MAX_CENTS, the day's free allowance is spent first and
    the run is free; otherwise spends prepaid PromptZ (1 PromptZ = 1¢), then cash. Returns remaining money_cents, or None
    if the member can't afford it even with PromptZ (caller returns 402)."""
    cost_cents = int(cost_cents or 0)
    w = wallet_for(user)
    if cost_cents <= 0:
        return w.money_cents
    # A free daily prompt covers a run priced like an allowance before any paid
    # balance is touched. A dearer engine is the member's choice and their bill.
    if count_daily and _consume_daily_prompt(user, cost_cents, engine):
        Transaction.objects.create(
            user=user, kind=Transaction.KIND_SPEND, amount_cents=0,
            dev_tax_cents=0, note=(note + " · daily prompt 🏷️")[:200],
        )
        _take_ai_energy(user, engine, note)
        return w.money_cents
    if (w.promptz or 0) + w.money_cents < cost_cents:
        if is_platform_owner(user):
            # The owner pays the model bill directly whatever the wallet says, so a
            # short balance is no reason to refuse them (Corey's call). Logged at
            # zero so LogZ still shows the run; nothing is taken.
            Transaction.objects.create(
                user=user, kind=Transaction.KIND_SPEND, amount_cents=0,
                dev_tax_cents=0, note=(note + " · owner, balance short, not charged")[:200],
            )
            return w.money_cents
        return None
    from_promptz = min(w.promptz or 0, cost_cents)  # PromptZ first
    from_cash = cost_cents - from_promptz
    if from_promptz:
        w.promptz -= from_promptz
    if from_cash:
        w.money_cents -= from_cash
    w.save(update_fields=["promptz", "money_cents", "updated_at"])
    tag = f" · {from_promptz}🏷️" if from_promptz else ""
    Transaction.objects.create(
        user=user, kind=Transaction.KIND_SPEND, amount_cents=-from_cash,
        dev_tax_cents=0, note=(note + tag)[:200],
    )
    _take_ai_energy(user, engine, note)
    return w.money_cents


def link_spend(user, ref, since, note_prefix):
    """Point the spend a request just made at what it bought.

    Billing happens before the thing it pays for exists (nothing is charged for an
    empty answer), so the ledger row is written first and the reference is added
    once the take or the piece has an id. Best-effort and narrow: the newest
    unreferenced spend by this member since `since` whose note starts the same
    way — a ledger link must never be the reason a paid result fails."""
    try:
        t = (Transaction.objects.filter(user=user, kind=Transaction.KIND_SPEND, ref="",
                                        created_at__gte=since, note__startswith=str(note_prefix)[:40])
             .order_by("-created_at").first())
        if t:
            t.ref = str(ref)[:40]
            t.save(update_fields=["ref"])
        return bool(t)
    except Exception:                                       # pragma: no cover
        return False


# ---- Attractiveness (RateZ) ----
class AttractivenessRating(models.Model):
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attractiveness_given")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attractiveness_received")
    score = models.PositiveSmallIntegerField()  # 1-10
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("rater", "target")


def _median(scores):
    scores = sorted(scores)
    n = len(scores)
    if n == 0:
        return None
    mid = n // 2
    return scores[mid] if n % 2 else round((scores[mid - 1] + scores[mid]) / 2, 1)


# ---- FaceZ ----
def face_path(instance, filename):
    return f"facez/{instance.owner_id}/{filename}"


class Face(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="faces")
    image = models.ImageField(upload_to=face_path)
    name = models.CharField(max_length=80, blank=True, default="")
    # The member tagged in this media (who the face is), for likeness/credit.
    tagged = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="tagged_faces")
    # Corey: a face is rated only if its owner wants it rated. Off for a new face; faces saved
    # before the switch existed were already in the feed, so migration 0238 keeps those on.
    open_to_ratings = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class FaceRating(models.Model):
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="face_ratings")
    face = models.ForeignKey(Face, on_delete=models.CASCADE, related_name="ratings")
    score = models.PositiveSmallIntegerField()  # 1-10
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("rater", "face")


def face_median(face):
    return _median(face.ratings.values_list("score", flat=True))


def attractiveness_median(user):
    """A user's community attractiveness median (1-10), combining direct RateZ
    ratings and every rating their FaceZ faces have received. None if unrated."""
    scores = list(AttractivenessRating.objects.filter(target=user).values_list("score", flat=True))
    scores += list(FaceRating.objects.filter(face__owner=user).values_list("score", flat=True))
    return _median(scores)


def minor_user_ids(user_ids):
    """Which of these members are KNOWN to be under 18 (`profile_is_minor`, one query). A member's looks are an
    adult-only metric in BOTH directions: the rating endpoints refuse a minor as rater or target, and this is the READ
    side of the same wall — a number that predates a birthday being set, or a rating written before the wall existed,
    must never be shown, filtered on or used to class a minor."""
    ids = list(user_ids)
    if not ids:
        return set()
    return {p.user_id for p in Profile.objects.filter(user_id__in=ids).only("user_id", "birthday", "verified_18plus")
            if profile_is_minor(p)}


def attractiveness_shown_medians(user_ids):
    """`attractiveness_medians`, minus anyone who chose not to show theirs.

    `Membership.attractiveness_public` has been a member's switch since RateZ shipped and only
    the rating endpoint honoured it, so the number still rode every search card and could be
    filtered on — a hidden score read back by stepping a range one band at a time. A member who
    hides it has no value here, which an active range treats as "out", and nothing leaks.
    """
    ids = list(user_ids)
    medians = attractiveness_medians(ids)
    hidden = set(Membership.objects.filter(user_id__in=ids, attractiveness_public=False)
                 .values_list("user_id", flat=True)) | minor_user_ids(medians)
    return {k: v for k, v in medians.items() if k not in hidden}


def attractiveness_stats(user_ids):
    """{user_id: (median, how many ratings)} — `attractiveness_medians` with the count
    behind each number, from the same two queries. A class that gates on a median needs
    to know how many people it is the median of."""
    ids = list(user_ids)
    if not ids:
        return {}
    scores = {}
    for uid, score in (AttractivenessRating.objects.filter(target_id__in=ids)
                       .values_list("target_id", "score")):
        scores.setdefault(uid, []).append(score)
    for uid, score in (FaceRating.objects.filter(face__owner_id__in=ids)
                       .values_list("face__owner_id", "score")):
        scores.setdefault(uid, []).append(score)
    minors = minor_user_ids(scores)
    return {k: (_median(v), len(v)) for k, v in scores.items() if k not in minors}


def attractiveness_medians(user_ids):
    """{user_id: median} for many members, in TWO queries rather than 2N.

    Two because the number combines direct RateZ ratings with every rating a
    member's FaceZ faces received, and those are different tables — the
    combination is what makes it a median rather than two numbers, so it has
    to happen after both come back.
    """
    ids = list(user_ids)
    if not ids:
        return {}
    scores = {}
    for uid, score in (AttractivenessRating.objects.filter(target_id__in=ids)
                       .values_list("target_id", "score")):
        scores.setdefault(uid, []).append(score)
    for uid, score in (FaceRating.objects.filter(face__owner_id__in=ids)
                       .values_list("face__owner_id", "score")):
        scores.setdefault(uid, []).append(score)
    return {k: _median(v) for k, v in scores.items()}


class OverallRating(models.Model):
    """Overall (holistic) rating of a member's profile, 1-10, one per rater."""
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="overall_given")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="overall_received")
    score = models.PositiveSmallIntegerField()  # 1-10
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("rater", "target")


def overall_median(user):
    """A member's overall profile rating median (1-10). None if unrated."""
    return _median(OverallRating.objects.filter(target=user).values_list("score", flat=True))


def overall_scores(user_ids):
    """{user_id: [every overall rating they were given]} in ONE query. The medians and
    the classes (classz.py) are both read off this, so neither costs a second read."""
    ids = list(user_ids)
    if not ids:
        return {}
    scores = {}
    for uid, score in (OverallRating.objects.filter(target_id__in=ids)
                       .values_list("target_id", "score")):
        scores.setdefault(uid, []).append(score)
    return scores


def overall_medians(user_ids):
    """{user_id: median} for many members, in ONE query."""
    return {k: _median(v) for k, v in overall_scores(user_ids).items()}


# ---- Cross-user Profile ----
class Profile(models.Model):
    """A member's public, searchable profile. Denormalized filter fields
    (sign, regions, gender, sober, attracted_to) let search match on metrics;
    the JSON fields carry the full display data."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mcz_profile")
    # When the member last loaded the app (activity.py). Shown to others only as a coarse bucket, never a time, and only
    # if the member's `last_active` visibility setting lets that viewer see it.
    last_active_at = models.DateTimeField(null=True, blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True)  # profile picture
    display_name = models.CharField(max_length=80, blank=True, default="")
    # Which marketplaces the coach's gear advice links to, a StatZ choice:
    # [{"store": "amazon"|"ebay", "domain": "amazon.co.uk"}]. Empty means the
    # default (Amazon US, then eBay US). The stores and domains are a closed list
    # (coach_upgrades.MARKETS) — a member chooses WHICH of ours, never types a URL.
    upgrade_markets = models.JSONField(default=list, blank=True)
    # TextField, not CharField(500): the tier char limit runs to 1,500 for
    # Premium and is unlimited for StatZ, so no column width can express it.
    # The cap belongs to the tier and is applied on write, not to the storage.
    bio = models.TextField(blank=True, default="")
    location = models.CharField(max_length=120, blank=True, default="")
    gender = models.CharField(max_length=24, blank=True, default="")
    birthday = models.CharField(max_length=10, blank=True, default="")  # YYYY-MM-DD
    sign = models.CharField(max_length=16, blank=True, default="")
    nationalities = models.JSONField(default=list, blank=True)
    regions = models.JSONField(default=list, blank=True)          # for filtering
    substances = models.JSONField(default=dict, blank=True)
    sober = models.BooleanField(default=False)
    attracted_to = models.JSONField(default=list, blank=True)     # partnerGenders
    asexual = models.BooleanField(default=False)
    traits = models.JSONField(default=list, blank=True)
    # PersonalitieZ — four declared axes in four slots, "-" for one not said.
    # A DECLARATION, never a measurement: see apps/economy/personalityz.py for
    # why that distinction is what makes it allowed under the substance rule,
    # and for the three lines that must not be crossed (it never moves a
    # rating, nothing is inferred, and undeclared is a third state).
    #
    # One CharField rather than four booleans because it is one answer a
    # member gives once, and because the filter reads it as a whole.
    personality = models.CharField(max_length=4, blank=True, default="", db_index=True)
    # Read receipts for messages. Reciprocal, as on WhatsApp: turn it off and you neither show "Seen" to others nor see it.
    dm_read_receipts = models.BooleanField(default=True)
    # "Who can reach me": the five range gates applied to messages and calls
    # sent TO this member. Empty = everyone, which is the default.
    contact_gates = models.JSONField(default=dict, blank=True)
    # ReligionZ — a declared tradition from the closed list in religionz.py,
    # or "" for "hasn't said". Same shape as personality and sign: a
    # DECLARATION filterable in MembersView, never a measurement — see
    # religionz.py for why that distinction is what makes it allowed.
    religion = models.CharField(max_length=32, blank=True, default="", db_index=True)
    # PoliticZ — a declared stance from the closed list in politicz.py, or "" for "hasn't said". Private by default (visibility.py).
    politics = models.CharField(max_length=24, blank=True, default="", db_index=True)
    # LanguageZ — declared languages spoken AND how well, from the closed
    # list in languagez.py: {lang_key: "beginner"|"intermediate"|"fluent"}.
    # Same shape SubstanceZ already uses for "what, and how often" — a bare
    # list of keys cannot say fluency any more than a bare list of
    # substances could say frequency. Declared, never a measurement, and
    # filterable in MembersView on presence of the language, not the level.
    languages = models.JSONField(default=dict, blank=True)
    # {"clarity": {axis: 0-100}, "depth": "basic"|"advanced"} from the
    # questionnaire, or {} for a member who set their letters by hand.
    #
    # `clarity` is how CONSISTENTLY the answers pointed one way — never a
    # quality, never ranked, and nothing may sort on it. It lives here because
    # it is the only thing the 48-question version gives you that the
    # 16-question one does not, and a difference that vanishes on reload is
    # not a difference.
    personality_detail = models.JSONField(default=dict, blank=True)
    personas = models.JSONField(default=list, blank=True)
    # The title being worn, from a badge held AND shown. Stored rather than
    # derived so a member with several can choose which one they lead with.
    badge_title = models.CharField(max_length=60, blank=True, default="")
    # Which AI engine this member's paid AI actions run on. Blank means "never
    # chose" — resolved at read time to the best rung their tier owns, so the
    # default follows an upgrade or a lapse without anything having to migrate
    # the stored value. Always read it through catalog.ai_model_for().
    ai_model = models.CharField(max_length=16, blank=True, default="")
    # VoiceZ — how hard the app talks to THIS member. Three independent
    # switches rather than one "tone" dropdown, because they are genuinely
    # independent: somebody can want the slang and not the swearing, or the
    # swearing and not a screen full of emoji.
    #
    # Defaults say what the house voice is. Slang and emoji are ON because
    # that is how Music ConnectZ already talks and turning them off is the
    # deliberate act. `voice_explicit` is OFF and stays off until asked for —
    # and `may_be_explicit()` below is what stops asking being enough on its
    # own, because this platform starts at 13.
    voice_explicit = models.BooleanField(default=False)
    voice_emoji = models.BooleanField(default=True)
    voice_slang = models.BooleanField(default=True)

    # SoundZ. What the app SOUNDS like, stored on the account rather than in
    # localStorage, because it is sold as a Premium perk — and a perk that
    # evaporates when you open the app on your phone is not a perk, it is a
    # browser setting somebody paid for.
    #
    # The server stores the CHOICE and never the waveforms. A pack is a set of
    # oscillator settings and those live in `src/sound.js`, where they can be
    # heard while they are edited; a copy of them here would be a second source
    # of truth for something this file cannot play. So validation is of SHAPE
    # (a plausible slug, a bounded map) and the client decides whether it knows
    # the name — an unrecognised pack falls back to the house sound rather than
    # failing.
    sound_pack = models.CharField(max_length=32, blank=True, default="")
    # {sound_key: pack_key} — one sound taken from a different pack. The whole
    # point of "customize" rather than "choose": a member who likes the house
    # set but wants a louder coin should not have to change all of it.
    sound_overrides = models.JSONField(default=dict, blank=True)
    # CoachVoiceZ — which voice reads a Boss Take's feedback aloud. Same shape
    # as `sound_pack`: the server stores the CHOICE, never a waveform, and an
    # empty value means "the house voice" so a lapsed StatZ subscription
    # degrades to the free default rather than an unplayable stored value.
    coach_voice = models.CharField(max_length=24, blank=True, default="")
    links = models.JSONField(default=list, blank=True)  # [{label, url}] public links
    # Location (opt-in) for in-person CollabZ / VenueZ distance filtering.
    share_location = models.BooleanField(default=False)
    # Per-field visibility: {field: "private"|"member"|"public"}, holding ONLY
    # the fields this member has actually changed. An unset field follows
    # `visibility.DEFAULTS`, which is that field's current behaviour — so
    # nobody's exposure moved when this shipped, and a default can be corrected
    # later without rewriting every row.
    #
    # This replaced `name_public`, the boolean version of the same question for
    # one field. Two mechanisms answering "may this person see this" is the
    # two-writers failure with somebody's legal name behind it.
    visibility = models.JSONField(default=dict, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    # Declared external-account followers (sum across connected socials) — feeds
    # the hourly energy rate alongside Music ConnectZ followers.
    external_followers = models.PositiveIntegerField(default=0)
    # 18+ age verification (Stripe Identity). Set by the identity webhook once a
    # government ID confirms the member is 18 or older — gates LabelZ contracts, InfernoZ +
    # adult content. Never trust a self-reported birthday for this.
    # Opt-in: the AI coach's scores for an instrument count beside listener ratings in the
    # matching skill rating (royaltyfactor.blended_skill_rating). Off by default — it can lower
    # a rating as well as raise it, so nobody gets it without choosing it.
    coach_counts_for_skillz = models.BooleanField(default=False)
    verified_18plus = models.BooleanField(default=False, db_index=True)
    verified_18plus_at = models.DateTimeField(null=True, blank=True)
    # One-time onboarding reward: set when the member finishes the intro flow so
    # the grant (SpinAZ + Energy) can never be claimed twice.
    onboarded = models.BooleanField(default=False)
    onboarded_at = models.DateTimeField(null=True, blank=True)
    # What collaborators/promoters need to know: what help you're seeking,
    # your current reach, and your rate. Format: {active, help_needed, status,
    # current_reach, rate} — all optional and displayed only if active is True.
    seeking = models.JSONField(default=dict, blank=True)
    # Fields popular profile sites carry (X, LinkedIn, Instagram, Spotify for
    # Artists, SoundCloud, Bandcamp). All self-declared and optional; none of
    # them is a measurement and none moves a rating.
    pronouns = models.CharField(max_length=24, blank=True, default="")
    headline = models.CharField(max_length=100, blank=True, default="")
    # What the member is up to right now, one short line the member writes and changes whenever. Declared, never inferred.
    status = models.CharField(max_length=60, blank=True, default="")
    genres = models.JSONField(default=list, blank=True)
    influences = models.JSONField(default=list, blank=True)
    gear = models.JSONField(default=list, blank=True)
    # Structured inventory: [{name, kind, where, note}] — what an artist or studio actually uses.
    inventory = models.JSONField(default=list, blank=True)
    label = models.CharField(max_length=100, blank=True, default="")
    timezone = models.CharField(max_length=48, blank=True, default="")
    pinned_post_id = models.PositiveIntegerField(null=True, blank=True)
    cover_url = models.CharField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


def profile_for(user):
    return Profile.objects.get_or_create(user=user)[0]


def public_name(p, viewer=None, audience=None):
    """The member's real name if this viewer may see it, else "".

    One reader for every surface that renders somebody ELSE. The name is
    prefilled from whatever the provider handed over at signup, so a screen
    reaching for `user.first_name` directly would publish a legal name the
    member never typed — and it would do it on whichever screen forgot, which
    is the kind of leak nobody reports because nobody can see their own.

    `viewer=None` means the logged-out audience, which is the safe default for
    a caller that forgets to pass one.

    Returns "" rather than the username on purpose: the caller already has the
    handle, and falling back to it would make a member who hid their name
    indistinguishable from one whose name happens to be their handle.
    """
    from .visibility import can_see
    parts = [p.user.first_name if can_see(p, "first_name", viewer, audience) else "",
             p.user.last_name if can_see(p, "last_name", viewer, audience) else ""]
    return " ".join(x for x in parts if x).strip()


def profile_age(p):
    """Age in years from a YYYY-MM-DD birthday, or None."""
    import datetime
    try:
        y, m, d = (int(x) for x in (p.birthday or "").split("-"))
        today = datetime.date.today()
        return today.year - y - ((today.month, today.day) < (m, d))
    except (ValueError, TypeError):
        return None


# The age the explicit voice needs. Not a number typed into a view: the gate
# and the reason for it belong next to the field they govern.
EXPLICIT_MIN_AGE = 18


def may_be_explicit(p):
    """Whether this member may turn the explicit voice on at all.

    A toggle the client can set is a request, not a permission. AdZ already
    treats an unknown age as under-age rather than over it, and the same
    answer is the right one here: no birthday means no, because the failure
    we can't take back is swearing at a thirteen-year-old.
    """
    age = profile_age(p)
    return age is not None and age >= EXPLICIT_MIN_AGE


# Last MMDD of each sign, in calendar order — e.g. Capricorn runs through Jan 19,
# Aquarius Jan 20–Feb 18, and Capricorn resumes Dec 22. Matched with `md <= cutoff`.
_ZODIAC_CUTOFFS = [
    (119, "Capricorn"), (218, "Aquarius"), (320, "Pisces"), (419, "Aries"),
    (520, "Taurus"), (620, "Gemini"), (722, "Cancer"), (822, "Leo"),
    (922, "Virgo"), (1022, "Libra"), (1121, "Scorpio"), (1221, "Sagittarius"),
    (1231, "Capricorn"),
]


# ---- The age wall.
#
# Two surfaces in this app are adult-only under Play's Families policy: rating
# people on looks, and collecting sexual orientation. The app also carries a
# "Teen-safe" badge on the InstrumentZ screens, so teens are an intended
# audience — and a label is not a boundary.
#
# `Profile.verified_18plus` already existed, is already set properly by Stripe
# Identity from a government ID, and its own comment claimed it "gates money
# betting + adult content". It gated nothing: thirteen references across the
# codebase, every one of them setting it or displaying it, none consulting it
# before allowing anything. This is where it starts being read.
#
# Corey's call on the unknown case: a member with no birthday and no
# verification is treated as an ADULT. Most of the existing user base has
# neither, and locking them out of what they use today to satisfy a form would
# punish real people for a gap in our own data. What we wall is what we
# actually know — a stated age of 13-17.
TEEN_MIN_AGE, ADULT_AGE = 13, 18


def profile_is_minor(p):
    """The wall, evaluated against a Profile — including one not yet saved.

    Takes the profile rather than the user so a save can be judged on the state
    it is ABOUT to have. Reading the stored row instead let a member set a teen
    birthday and an orientation in the same request and keep both, because at
    the top of that request they were still an unknown age.
    """
    if p.verified_18plus:
        return False
    age = profile_age(p)
    return age is not None and TEEN_MIN_AGE <= age < ADULT_AGE


def is_minor(user):
    """True only when we KNOW this member is under 18.

    Knowing means a stated birthday in the teen range. Absence of information is
    not evidence of youth, so an unknown age is not a minor — see the note
    above. ID verification always wins over a self-reported birthday, in the
    permissive direction only: a verified adult is an adult whatever the
    birthday field says, because the ID outranks the typing.
    """
    return profile_is_minor(getattr(user, "mcz_profile", None) or profile_for(user))


def third_party_ads_allowed(user):
    """Whether this member may be shown a third-party ad frame.

    The DECISION, deliberately, not the input. Nothing outside this function
    needs to know a member's age to answer it, and a client that re-derives
    "under 18" for itself is a second copy of a policy rule that Google audits
    — the kind that drifts and is only noticed when an app is pulled.

    Why the rule exists: `play/data-safety.md` answers "Committed to the Play
    Families Policy: Yes", and that answer was earned by hard-walling the adult
    surfaces. Teens are an intended audience (RapZ carries a "Teen-safe" badge),
    and the Families Policy requires ads shown to them to come from a
    Play-certified SDK. An arbitrary third-party frame is not one and cannot
    attest to being one, so it is not shown to anyone we know to be a minor.

    Unknown age counts as an adult here, matching `is_minor` and the decision
    recorded in `play/data-safety.md`. That is the one line to tighten if the
    Families exposure ever needs to be reduced further — and tightening it here
    changes every surface at once, which is the whole point of it living in one
    function.
    """
    return not is_minor(user)


NO_CROSS_AGE_CONTACT = ("Messages and calls stay between members in the same age group — under 18s with "
                        "under 18s, adults with adults. Everything else on Music ConnectZ is still open.")


def may_contact(a, b):
    """Whether two members may open a one-to-one channel (a message, a call).

    Not when exactly one of them is a KNOWN minor. This is the platform's ScoutZ rule —
    no adult-to-minor contact — which the LessonZ code already states and the DM and
    call paths did not enforce: a stranger of any age could write to a fifteen-year-old
    by username. It is symmetric on purpose (a minor may not open a channel to an adult
    either: the harm runs in both directions and a teen is no more able to judge an
    adult stranger than the reverse), and unknown ages count as adults, matching
    `is_minor`, which is the one line to tighten if the exposure ever needs to shrink.
    """
    return is_minor(a) == is_minor(b)


NO_CROSS_AGE_MESSAGE = ("Messages stay between members in the same age group — except inside a collab you have "
                        "BOTH accepted. Everything else on Music ConnectZ is still open.")
NO_CROSS_AGE_CALL = ("Calls stay between members in the same age group — except inside a collab you have both "
                     "accepted, and then only when you are both on StatZ. Messages inside the collab are still open.")
_DEAL_OVER = ("released", "refunded", "cancelled")


def _deal_accepted(deal, user):
    """Whether `user` has said yes to being on this deal. The person who started it has by
    starting it; everybody else has when they pressed accept (`accepted_at` on their entry).
    Being NAMED on a deal is not consent — the initiator names whoever they like."""
    if deal.initiator_id == user.id:
        return True
    for p in deal.participants or []:
        if str(p.get("username", "")).lower() == user.username.lower():
            return bool(p.get("accepted_at"))
    return False


def collab_link(a, b):
    """A live collab both members are on AND have accepted. The one door through which an
    adult and a minor may write to each other (Corey's call: collabs are open at any age).

    The acceptance is what makes it safe to open: without it an adult could create a deal
    naming a minor and be able to message them the same minute. A finished, refunded or
    cancelled deal is not a link — the channel closes with the work. Either side can close
    it sooner by withdrawing their acceptance, or by blocking (blocks are checked first)."""
    ids = set(CollabParticipant.objects.filter(user=a).values_list("deal_id", flat=True)) & \
        set(CollabParticipant.objects.filter(user=b).values_list("deal_id", flat=True))
    if not ids:
        return False
    for deal in CollabDeal.objects.filter(pk__in=ids).exclude(status__in=_DEAL_OVER):
        if _deal_accepted(deal, a) and _deal_accepted(deal, b):
            return True
    return False


def may_message(a, b):
    """may_contact, plus an accepted shared collab."""
    return may_contact(a, b) or collab_link(a, b)


def _paid_statz(user):
    return membership_for(user).tier in (TIER_STATZ, TIER_DEBUG)


def may_call(a, b):
    """may_contact, plus an accepted shared collab when BOTH members are on paid StatZ
    (Corey's call). A paid account is an accountable one — a card on file is not a throwaway —
    and a call is the more intimate channel, so both sides carry that, not just the adult. The
    free StatZ sample does not count: it is a window anybody can start."""
    if may_contact(a, b):
        return True
    return _paid_statz(a) and _paid_statz(b) and collab_link(a, b)


def adult_only_reason(user):
    """Why this surface is closed to them, in words, or "" when it's open."""
    if not is_minor(user):
        return ""
    return ("This part of Music ConnectZ is 18+. Everything else — posting, "
            "collabs, BattleZ, the coach, getting paid — stays open.")


def zodiac_for(birthday):
    """Western zodiac sign from a YYYY-MM-DD birthday, or "" if unparseable."""
    try:
        _, m, d = (int(x) for x in (birthday or "").split("-"))
    except (ValueError, TypeError):
        return ""
    md = m * 100 + d
    for cutoff, name in _ZODIAC_CUTOFFS:
        if md <= cutoff:
            return name
    return "Capricorn"


# ---- The other zodiac ------------------------------------------------------
#
# The Chinese zodiac runs on a 12-YEAR cycle, not a 12-month one, so it needs
# the birth year rather than the month and day — except for one detail that is
# the whole difficulty:
#
#   **The year turns at Chinese New Year, not on 1 January.**
#
# CNY lands anywhere from 21 Jan to 20 Feb, so somebody born 15 January 2000 is
# a RABBIT (1999's animal), not a Dragon. Computing this as `year % 12` is
# wrong for up to seven weeks of every single year — about one member in nine,
# and always the same ones, which is the kind of error that gets noticed by
# exactly the people it is about.
#
# So the boundary is looked up rather than assumed. The table below IS the
# feature: it is the only part that can be wrong, and it should be checked
# against a published almanac rather than trusted because it is in code. Years
# outside it fall back to the year boundary and say so (`approximate`) instead
# of quietly guessing — a sign somebody is told is theirs, wrongly, is worse
# than one the app admits it is unsure of.
CHINESE_ANIMALS = [
    ("Rat", "🐀"), ("Ox", "🐂"), ("Tiger", "🐅"), ("Rabbit", "🐇"),
    ("Dragon", "🐉"), ("Snake", "🐍"), ("Horse", "🐎"), ("Goat", "🐐"),
    ("Monkey", "🐒"), ("Rooster", "🐓"), ("Dog", "🐕"), ("Pig", "🐖"),
]

# year -> (month, day) that the lunar new year began.
CHINESE_NEW_YEAR = {
    1940: (2, 8),  1941: (1, 27), 1942: (2, 15), 1943: (2, 5),  1944: (1, 25),
    1945: (2, 13), 1946: (2, 2),  1947: (1, 22), 1948: (2, 10), 1949: (1, 29),
    1950: (2, 17), 1951: (2, 6),  1952: (1, 27), 1953: (2, 14), 1954: (2, 3),
    1955: (1, 24), 1956: (2, 12), 1957: (1, 31), 1958: (2, 18), 1959: (2, 8),
    1960: (1, 28), 1961: (2, 15), 1962: (2, 5),  1963: (1, 25), 1964: (2, 13),
    1965: (2, 2),  1966: (1, 21), 1967: (2, 9),  1968: (1, 30), 1969: (2, 17),
    1970: (2, 6),  1971: (1, 27), 1972: (2, 15), 1973: (2, 3),  1974: (1, 23),
    1975: (2, 11), 1976: (1, 31), 1977: (2, 18), 1978: (2, 7),  1979: (1, 28),
    1980: (2, 16), 1981: (2, 5),  1982: (1, 25), 1983: (2, 13), 1984: (2, 2),
    1985: (2, 20), 1986: (2, 9),  1987: (1, 29), 1988: (2, 17), 1989: (2, 6),
    1990: (1, 27), 1991: (2, 15), 1992: (2, 4),  1993: (1, 23), 1994: (2, 10),
    1995: (1, 31), 1996: (2, 19), 1997: (2, 7),  1998: (1, 28), 1999: (2, 16),
    2000: (2, 5),  2001: (1, 24), 2002: (2, 12), 2003: (2, 1),  2004: (1, 22),
    2005: (2, 9),  2006: (1, 29), 2007: (2, 18), 2008: (2, 7),  2009: (1, 26),
    2010: (2, 14), 2011: (2, 3),  2012: (1, 23), 2013: (2, 10), 2014: (1, 31),
    2015: (2, 19), 2016: (2, 8),  2017: (1, 28), 2018: (2, 16), 2019: (2, 5),
    2020: (1, 25), 2021: (2, 12), 2022: (2, 1),  2023: (1, 22), 2024: (2, 10),
    2025: (1, 29), 2026: (2, 17), 2027: (2, 6),  2028: (1, 26), 2029: (2, 13),
    2030: (2, 3),
}


def chinese_zodiac_for(birthday):
    """{"animal", "emoji", "approximate"} from a YYYY-MM-DD birthday, or None.

    `approximate` is True only when the birthday falls in the window CNY can
    land in AND the year is outside the table — the one case where the answer
    is a guess. It travels with the value so a screen can say so; a caller that
    ignores it gets the year-boundary answer, which is right for roughly eight
    of every nine members and never silently claimed to be more than that.
    """
    try:
        y, m, d = (int(x) for x in (birthday or "").split("-"))
    except (ValueError, TypeError):
        return None
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return None

    approximate = False
    # 21 Jan – 20 Feb is the only window CNY can fall in, so it is the only one
    # that needs looking up. Everything else is unambiguous.
    if m == 1 or (m == 2 and d <= 20):
        cny = CHINESE_NEW_YEAR.get(y)
        if cny is None:
            approximate = True
        elif (m, d) < cny:
            y -= 1                      # born before the turn: last year's animal

    name, emoji = CHINESE_ANIMALS[(y - 2020) % 12]
    return {"animal": name, "emoji": emoji, "approximate": approximate}


def haversine_km(lat1, lng1, lat2, lng2):
    """Great-circle distance in km between two lat/lng points."""
    from math import radians, sin, cos, asin, sqrt
    if None in (lat1, lng1, lat2, lng2):
        return None
    r = 6371.0
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return round(2 * r * asin(sqrt(a)), 1)


# ---- PostZ (cross-user posts with visibility + restricted-join rewards) ----
# What one engaged, distinct member joining a members-only post pays its author.
# Corey values a SpinaZ at one cent, so this is the price of a visit in cash terms:
# 300 was $3.00 minted per person for staying five seconds, and at the per-author
# daily cap that is $1,500 a day from one account. 150 is $1.50 a head — still the
# most any single engagement pays, because a member-only room is the scarce thing.
RESTRICTED_JOIN_REWARD_SPINAZ = 150

# --- Rating-based CollabZ splits.
#
# Three questions had to be answered before money could move on a number
# strangers control, and each answer is a rule below.
#
# WHOSE RATING? Each contributor's rating ON THIS WORK — `collab:<id>:<user>` in
# the same item space RateZ already serves. Not their global reputation: rating
# the person hands the biggest cut to the most famous name regardless of what
# they actually did on this track.
#
# MEASURED WHEN? Frozen at release. A live split means your share changes after
# you agreed to it.
#
# WHAT STOPS FARMING? Nobody on the deal may rate it, and below a real number of
# distinct raters the split falls back to the agreed worth. Two opinions are not
# a mandate to move somebody's money.
RATING_SPLIT_MIN_RATERS = 3


def contributor_item_key(deal_id, username):
    return f"collab:{deal_id}:{username}"


# The composer has promised these two numbers from day one — "rating unlocks 30s
# after posting, comments 60s" — and NOTHING ENFORCED THEM. A rule stated on
# screen and checked nowhere is not a rule; anyone calling the API directly
# could rate a post the instant it landed, and rate their own.
POST_RATE_UNLOCK_SEC = 30
POST_COMMENT_UNLOCK_SEC = 60

# How much of a track you have to have PLAYED before you may rate it.
#
# The unlock windows above are a floor on the post's age and stop an author's
# friends rating at the moment it lands. They are not a listening test, and
# were doing duty as one — see ListenProgress. This is the listening test.
#
# Twenty seconds, or the whole thing if it is shorter. Not a percentage of the
# duration: the duration is reported by the same client that reports the
# seconds, so scaling the requirement by it would let a spoofed "this is 3
# seconds long" shrink the requirement to nothing. A flat number cannot be
# argued down, and `finished` covers the short-work case honestly.
LISTEN_REQUIRED_SEC = 20

# The most one heartbeat may add, whatever it claims and whatever the clock
# says.
#
# It matches the client's flush interval (listen.js, FLUSH_EVERY_MS) and has
# to. The FIRST heartbeat for an item has no previous beat to measure against,
# so it is taken at face value up to this cap — set it to the full
# requirement and one fabricated call would unlock rating instantly. At ten,
# the requirement needs at least two beats, and every beat after the first is
# clamped to real elapsed time. The worst a script can do is reach twenty
# seconds of credit in ten seconds of real time; an honest listener reaches it
# in twenty.
LISTEN_MAX_STEP_SEC = 10


def post_interaction_block(item_id, user, kind):
    """Why `user` may not rate/comment on `item_id` yet, or None if they may.

    Speaks about posts (unlock timers, no self-rating) and about CollabZ
    contributor ratings (nobody on the deal may rate it). Every other id in the
    shared space — a playlist, a face, a work — has no author and no timer.
    """
    item_id = str(item_id or "")

    # collab:<deal>:<username> — the ratings a rating-split pays out on. Money
    # moves on these, so the people it moves between must not be voting.
    if kind == "rate" and item_id.startswith("collab:"):
        bits = item_id.split(":")
        if len(bits) == 3:
            try:
                deal = CollabDeal.objects.only("id", "participants").get(pk=int(bits[1]))
            except (ValueError, CollabDeal.DoesNotExist):
                return None
            username = getattr(user, "username", "")
            if any(p.get("username") == username for p in deal.participants):
                return {"detail": "You're on this deal — you can't rate its contributors."}
        return None

    # gear:<owner>:<piece> — a piece of somebody's InventoryZ. Your own kit is
    # rated by other people or not at all (inventoryz.py).
    if kind == "rate" and item_id.startswith("gear:"):
        from .inventoryz import owner_of
        if owner_of(item_id) == getattr(user, "id", None):
            return {"detail": "That's your own gear — other members rate it."}
        return None

    # battle:<id>:entry:<id> — a battle is decided by people who are NOT in
    # it. Rating your own take used to be accepted, which let one entrant
    # supply a judge of their own; in a 1v1 neither contestant may score the
    # other either. A playable take must also be heard first, the same rule
    # posts follow.
    if kind == "rate" and item_id.startswith("battle:") and ":entry:" in item_id:
        try:
            entry = BattleEntry.objects.select_related("battle").get(pk=int(item_id.rsplit(":", 1)[1]))
        except (ValueError, BattleEntry.DoesNotExist):
            return None
        uid = getattr(user, "id", None)
        if entry.user_id == uid:
            return {"detail": "That's your own take — the room rates it, not you."}
        b = entry.battle
        if b.mode == Battle.MODE_1V1 and uid in (b.host_id, b.opponent_id):
            return {"detail": "You're in this 1v1 — the room decides it, not the contestants."}
        if (entry.media_type or "").lower() in ("audio", "video") and entry.media_url:
            heard = ListenProgress.objects.filter(user=user, item_id=item_id).first()
            if not (heard and (heard.finished or heard.seconds >= LISTEN_REQUIRED_SEC)):
                got = heard.seconds if heard else 0
                return {"detail": f"Give it a listen first — {LISTEN_REQUIRED_SEC}s of it, "
                                  f"and you're {max(0, LISTEN_REQUIRED_SEC - got)}s short.",
                        "listen_required_sec": LISTEN_REQUIRED_SEC, "listened_sec": got}
        return None

    # part:<id> — one part of a track. Rated by people OUTSIDE the credits (money follows these), and it asks for the same
    # listen and the same unlock the track does, so it hands the rest to the post's own rules.
    if item_id.startswith("part:"):
        if kind != "rate":
            return {"detail": "Comment on the track itself; parts are rated."}
        # Not a registered item kind (those are shareable things with a public page, and a part has none), so
        # its existence is checked here instead of by `item_kind`.
        try:
            part = PostPart.objects.select_related("post__author").get(pk=int(item_id.split(":", 1)[1]))
        except (ValueError, PostPart.DoesNotExist):
            return {"detail": "That part isn't here any more."}
        from .postparts import credited_names
        if getattr(user, "username", "") in credited_names(part.post):
            return {"detail": "You're credited on this track, so you can't rate its parts. The room does."}
        return post_interaction_block(f"post:{part.post_id}", user, kind)

    if not item_id.startswith("post:"):
        return None
    try:
        post = Post.objects.only("id", "author_id", "created_at").get(
            pk=int(str(item_id).split(":", 1)[1]))
    except (ValueError, Post.DoesNotExist):
        return None
    if kind == "rate" and post.author_id == getattr(user, "id", None):
        return {"detail": "You can't rate your own post."}
    unlock = POST_RATE_UNLOCK_SEC if kind == "rate" else POST_COMMENT_UNLOCK_SEC
    age = (timezone.now() - post.created_at).total_seconds()
    if age < unlock:
        left = int(unlock - age) + 1
        return {"detail": f"{'Rating' if kind == 'rate' else 'Commenting'} opens {unlock}s after a post lands — {left}s to go.",
                "unlock_seconds": unlock, "seconds_left": left}

    # And then the part the age window was standing in for: have you heard it?
    #
    # Rating only. Commenting on a track you skipped is a normal thing to do —
    # "what's the sample?" needs no listen — but scoring it is a judgement,
    # and a judgement of something you did not hear is the substance rule's
    # failure case with a number attached.
    if kind == "rate" and heard_enough_required(post):
        heard = ListenProgress.objects.filter(
            user=user, item_id=item_id).first()
        if not (heard and (heard.finished or heard.seconds >= LISTEN_REQUIRED_SEC)):
            got = heard.seconds if heard else 0
            return {"detail": f"Give it a listen first — {LISTEN_REQUIRED_SEC}s of it, "
                              f"and you're {max(0, LISTEN_REQUIRED_SEC - got)}s short.",
                    "listen_required_sec": LISTEN_REQUIRED_SEC,
                    "listened_sec": got}
    return None


def heard_enough_required(post):
    """Whether this post is the kind you have to listen to before rating.

    Lyrics and images have nothing to play, so a listening gate on them would
    be a wall in front of nothing — the exact shape of limit the tier rules
    forbid. Only a post carrying audio or video is gated.
    """
    kind = (post.media_type or "").lower()
    if kind in ("audio", "video"):
        return bool(post.media_url)
    media = getattr(post, "media", None)
    if isinstance(media, dict):
        return bool(media.get("audio") or media.get("video"))
    return False


class VisiblePostManager(models.Manager):
    """`Post.objects`: every post EXCEPT anonymous ones.

    Incognito fails CLOSED. About 120 places query posts and about 110 read an
    author; auditing each to learn whether it would name the author of an
    anonymous post is a claim nobody can keep true as code is added. So an
    anonymous post is simply not in `Post.objects`, and a path nobody thought
    about cannot show it. The few places that must (the feed, rating and
    commenting, the author deleting their own, the owner moderating) opt in with
    `Post.everything` and mask the author themselves. `test_incognito` lists
    those places and fails if a new one appears unlisted.
    """
    def get_queryset(self):
        return super().get_queryset().filter(anonymous=False)


class Post(models.Model):
    """A member post. Visibility gates who sees it; restricted posts reward the
    author 300 SpinAZ per valid join from a distinct non-author visitor."""
    VIS_CHOICES = [("public", "Public"), ("restricted", "Restricted"), ("private", "Private")]
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    links = models.JSONField(default=list, blank=True)
    media_type = models.CharField(max_length=24, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")  # uploaded audio/video take
    # Album support: a post is either single (uses media_url) or an album whose
    # `items` carry multiple media entries [{url, type, title, lyrics}].
    is_album = models.BooleanField(default=False)
    items = models.JSONField(default=list, blank=True)
    # Portfolio showcase: embedded media from YouTube, Spotify, SoundCloud
    # [{type: "youtube"|"spotify"|"soundcloud", url, title}]
    embeds = models.JSONField(default=list, blank=True)
    # Optional scored-take payload (e.g. RapZ/SingZ lab result) for context on the post.
    score = models.JSONField(default=dict, blank=True)
    # Who may see the coach's read on this post, separately from who may see the
    # post. "" is what every existing post has and means "whoever can see the
    # post can see the read" — exactly the behaviour before this column existed,
    # so adding it moved nothing. "members" is signed-in members only (a public
    # post whose song anybody can play and whose coach card says "members only"
    # to everyone else). "private" is the author alone. The read can never be
    # WIDER than the post: a private post's read is private whatever this says,
    # which is enforced where the post is served (postz.coach_read_for), not here.
    SCORE_VIS_CHOICES = [("", "Same as the post"), ("members", "Members only"), ("private", "Only me")]
    score_visibility = models.CharField(max_length=12, choices=SCORE_VIS_CHOICES, blank=True, default="")
    visibility = models.CharField(max_length=12, choices=VIS_CHOICES, default="public")
    # The composer has always shown a genre picker and the value was discarded
    # on the way in, so every post in the app is genreless and ChartZ has
    # nothing to slice by.
    genre = models.CharField(max_length=40, blank=True, default="")
    # What the artist says the piece FEELS like (songmoods.py): up to three of the fifty moods, packed as "|cozy|fire|".
    # A declaration, never inferred, and it moves no rating, ranking, royalty or price.
    moods = models.CharField(max_length=48, blank=True, default="")
    # The poster says this is somebody else's work. It then carries a disclaimer, shows no coach score as the poster's, and
    # earns the poster nothing as author (see postz.NOT_MINE_POST_DISCLAIMER). A declaration, reversible.
    not_mine = models.BooleanField(default=False)
    # 🆓 Freestyle — off the top, unwritten. Deliberately NOT a genre: a
    # freestyle is a way of making the thing, not a kind of music, so a freestyle
    # Trap verse and a freestyle Jazz solo are both freestyles and both keep
    # their own genre. Putting it in the genre list would have forced a choice
    # between the two and split the tag across every family in it.
    freestyle = models.BooleanField(default=False)
    # CoverZ / RemixeZ: {id, kind: cover|remix, title, author} snapshot of the post this one is made
    # from. A snapshot, not a join, so the feed pays no extra query and the credit survives the
    # original being deleted. Empty for ordinary posts.
    derived = models.JSONField(default=dict, blank=True)
    # Which skills went into it — 2.2 required this on every example, and it is
    # what makes a post matchable to the people who have those skills and
    # priceable against their rates. A post without it is a file with a caption.
    skills_used = models.JSONField(default=list, blank=True)
    # Everyone this post belongs to, and what each of them brought:
    # [{username, slot, role}]. `author` is only whoever pressed post.
    #
    # This is the point of a collab. An artist arrives with a song and needs a
    # cover and a video; the designer and the videographer put theirs up; the
    # finished thing is ONE post that belongs to all three. Crediting it to
    # whoever happened to publish it would be the same erasure the escrow
    # exists to prevent, one step later.
    contributors = models.JSONField(default=list, blank=True)
    # The five range gates (gates.py), enforced when somebody joins a
    # restricted post. Exclusive, like every other surface that has them.
    gates = models.JSONField(default=dict, blank=True)
    # The deal it came out of, when it came out of one. SET_NULL so deleting a
    # deal never takes the published work with it.
    source_deal = models.ForeignKey("CollabDeal", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="posts")
    # May other members put this in THEIR playlists? Default yes — being in
    # someone else's set is reach, and a public post is already public. This is
    # the author's off switch for the case where it isn't welcome.
    allow_in_playlists = models.BooleanField(default=True)
    skill_cost_cents = models.PositiveIntegerField(default=0)  # combined skill price of what's used
    # Paid visibility (postz boost): while in the future, this post may lead the feed.
    boosted_until = models.DateTimeField(null=True, blank=True, db_index=True)
    # Progression tracking: when did this post become eligible for next tier?
    battle_eligible_at = models.DateTimeField(null=True, blank=True)  # when rating count/avg hit threshold
    collab_eligible_at = models.DateTimeField(null=True, blank=True)  # when quality score hit threshold
    # Price for fans to support this post (null = free post)
    price_cents = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)  # [{title, description, at}] prior versions
    # Incognito (incognito.py): shown to other members without the author.
    # The server still knows who wrote it — moderation and account deletion
    # need that — and the owner can act on it. Never part of `Post.objects`.
    anonymous = models.BooleanField(default=False, db_index=True)
    # A question with 2 to 6 answers (postpoll.py): {"options": [...], "closes_at": iso}. Fixed once posted.
    poll = models.JSONField(default=dict, blank=True)

    objects = VisiblePostManager()
    everything = models.Manager()

    class Meta:
        ordering = ("-created_at",)


class PostPollVote(models.Model):
    """One member's choice in one post's poll. Who chose what is never served, the author included."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="post_poll_votes")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="poll_votes")
    choice = models.PositiveSmallIntegerField()

    class Meta:
        unique_together = ("post", "user")


class PostSave(models.Model):
    """A post a member kept for later. Private to them: nobody is told, and it counts toward nothing."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_posts")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="saves")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "post")


class PostDraft(models.Model):
    """A post that is not one yet: a draft, or one with a time to go out (postdrafts.py).

    A row of its own rather than a hidden Post, so no feed, search, share card or sweep can show it early."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="post_drafts")
    payload = models.JSONField(default=dict)
    post_at = models.DateTimeField(null=True, blank=True, db_index=True)   # null = a draft
    note = models.CharField(max_length=240, blank=True, default="")        # why a scheduled one came back
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)


class PostJoin(models.Model):
    """A visit to a restricted post. One reward per distinct IP (non-author)."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="joins")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="post_joins")
    ip = models.GenericIPAddressField(null=True, blank=True)
    active_seconds = models.PositiveIntegerField(default=0)
    rewarded = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "ip")


# Sharing another member's post rewards the sharer once, gated by a genuine dwell.
SHARE_REWARD_ENERGY = 5
SHARE_MIN_ACTIVE_SECONDS = 30           # must have genuinely viewed it
SHARE_MAX_ACTIVE_SECONDS = 300          # 5 min — beyond this we don't require more


class PostShare(models.Model):
    """A member sharing someone else's post. One +5⚡ reward per user+post."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="shares")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="post_shares")
    ip = models.GenericIPAddressField(null=True, blank=True)
    active_seconds = models.PositiveIntegerField(default=0)
    rewarded = models.BooleanField(default=False)
    shared_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "user")


class EmbedPlay(models.Model):
    """One member's listening to one post's embedded player, on one day.

    The count shown as "N plays on Music ConnectZ" is the number of rows with
    `counted` set. A row exists per (post, member, day) and `seconds` is
    accumulated from heartbeats clamped to the wall clock (same method as
    ListenProgress); it counts once `seconds` reaches EMBED_PLAY_MIN_SECONDS.
    See apps/economy/embedplays.py. `anon_id` is the browser's id, kept only to
    stop one browser counting twice through two accounts."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="embed_plays")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="embed_plays")
    day = models.DateField()
    seconds = models.PositiveIntegerField(default=0)
    counted = models.BooleanField(default=False)
    anon_id = models.CharField(max_length=40, blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("post", "user", "day")
        indexes = [models.Index(fields=["post", "counted"], name="embedplay_post_counted")]


class PostSale(models.Model):
    """A fan paying to support/access a post."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="sales")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="post_purchases")
    price_cents = models.PositiveIntegerField()  # what they paid (same as post.price_cents at purchase time)
    purchased_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "buyer")  # one purchase per buyer per post


class DailySubmission(models.Model):
    """Counts scored/creator submissions per user per day, for tier daily caps
    (Free 3 · Premium 6 · StatZ 12)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daily_submissions")
    day = models.DateField()
    count = models.PositiveIntegerField(default=0)
    # Extra submissions bought with ⚡ for THIS day only (see postz buy-more).
    bonus = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("user", "day")


# Post progression thresholds: when PostZ becomes BattleZ/CollabZ eligible
# Rating count needed for BattleZ (5+ ratings = eligible for competitions)
BATTLE_RATING_THRESHOLD = 5
# Average rating needed for CollabZ — ONE bar for everybody (Corey's call). It was
# 8.0 / 7.0 / 6.0 by tier, which sold a lower quality bar: a rating measures the post,
# and what the author pays for must never change what counts as good enough.
COLLAB_RATING_THRESHOLD = 7.0

# Scored or creator submissions a day. It refuses NEW submissions only, and DailySubmission rows are kept as they are.
SUBMISSION_DAILY_CAP = {"free": 10, "premium": 30, "statz": 100}
# (Dec 2026, raised again from 3 / 6 / 12 while the platform is small: a member who has a good afternoon of takes should not
# hit a wall. A scored take still costs a prompt, which has its own allowance; this cap is only how many may be SUBMITTED.)


def post_collab_threshold(post):
    """Rating score needed for this post to become CollabZ-eligible.

    The same for every author, whatever their tier.
    """
    return COLLAB_RATING_THRESHOLD


def post_is_battle_eligible(post):
    """Whether post has enough ratings to join BattleZ."""
    if not post:
        return False
    from .social import ItemRating
    count = ItemRating.objects.filter(item_id=f"post:{post.id}").count()
    return count >= BATTLE_RATING_THRESHOLD


def post_is_collab_eligible(post):
    """Whether post has high enough rating to qualify for DirectZ collab."""
    if not post:
        return False
    from .social import item_rating_median
    rating = item_rating_median(f"post:{post.id}")
    if not rating:
        return False
    threshold = post_collab_threshold(post)
    return rating >= threshold


def check_post_progression(post):
    """Check and update post eligibility for BattleZ and CollabZ."""
    if not post:
        return
    try:
        # Check BattleZ eligibility
        if not post.battle_eligible_at and post_is_battle_eligible(post):
            post.battle_eligible_at = timezone.now()
        # Check CollabZ eligibility
        if not post.collab_eligible_at and post_is_collab_eligible(post):
            post.collab_eligible_at = timezone.now()
        post.save(update_fields=["battle_eligible_at", "collab_eligible_at", "updated_at"])
    except Exception:
        pass


def submission_cap_for(user):
    tier = membership_for(user).tier if user and user.is_authenticated else "free"
    base = SUBMISSION_DAILY_CAP.get(tier, SUBMISSION_DAILY_CAP["free"])
    row = DailySubmission.objects.filter(user=user, day=timezone.localdate()).first() if user and user.is_authenticated else None
    # Collaborator's +5. The badge said so from the day it shipped and this line
    # did not exist, so the cap a Collaborator hit was everybody else's.
    badge = int(badge_effects(user).get("submission_bonus", 0) or 0) if user and user.is_authenticated else 0
    return base + (row.bonus if row else 0) + badge


def submissions_used_today(user):
    row = DailySubmission.objects.filter(user=user, day=timezone.localdate()).first()
    return row.count if row else 0


def record_submission(user):
    """Increment today's submission count; returns the new count."""
    row, _ = DailySubmission.objects.get_or_create(user=user, day=timezone.localdate())
    row.count = (row.count or 0) + 1
    row.save(update_fields=["count"])
    return row.count


# ---- Member link clicks (tally + rewarded, safety-scanned) ----
LINK_CLICK_REWARD_ENERGY = 5
LINK_CLICK_MIN_ACTIVE_SECONDS = 30      # genuine visit before the reward
LINK_CLICK_REWARD_DAILY_CAP = 20        # per clicker, per day


class LinkCounter(models.Model):
    """Running click tally for a member link (keyed by owner + URL)."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="link_counters", null=True, blank=True)
    url = models.CharField(max_length=600)
    clicks = models.PositiveIntegerField(default=0)
    safe = models.BooleanField(default=True)          # Safe Browsing verdict (best-effort)
    scanned = models.BooleanField(default=False)      # whether we've checked it
    threat = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        unique_together = ("owner", "url")


class LinkClick(models.Model):
    """A click on a member's link. One +5⚡ reward per clicker+link per day, for
    clicking someone else's link, gated by a genuine dwell."""
    counter = models.ForeignKey(LinkCounter, on_delete=models.CASCADE, related_name="click_events")
    clicker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="link_clicks")
    ip = models.GenericIPAddressField(null=True, blank=True)
    active_seconds = models.PositiveIntegerField(default=0)
    rewarded = models.BooleanField(default=False)
    day = models.DateField()
    clicked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("counter", "clicker", "day")


def _bump_wallet(user, field, amount):
    """Move one wallet balance by `amount`, atomically, and return the new value.

    The three award_* helpers below each did this instead:

        w = wallet_for(user)
        w.spinaz = (w.spinaz or 0) + int(amount)
        w.save(update_fields=["spinaz", "updated_at"])

    A read-modify-write, in PYTHON, with no lock — so two requests that read
    the same row both compute their own total and the later write wins. Proven
    rather than theorised: spending 50 twice from a balance of 100 leaves 50,
    because one of the two spends simply vanished. Gunicorn runs two workers
    of four threads, so eight request threads can be inside this at once, and
    every reward on the platform goes through it — rating, referrals, AdZ,
    OfferZ, the zodiac bonuses, battle entries and wagers, collab escrow.

    `F()` makes the database do the arithmetic, so concurrent moves add up
    instead of overwriting each other. `select_for_update` would also work and
    is what `collab.py` and `payouts.py` already use for the paths somebody
    thought about; an F-expression is cheaper and needs no surrounding
    transaction to mean anything — which matters because several callers here
    are not in one.
    """
    from django.db.models import F

    Wallet.objects.filter(user=user).update(
        **{field: F(field) + int(amount)}, updated_at=timezone.now())
    return Wallet.objects.values_list(field, flat=True).filter(user=user).first()


def spend_spinaz(user, amount, note="", *, app_key="", target=""):
    """Take `amount` 🍥 off a member, or refuse. Returns the new balance, or
    None if they could not afford it.

    A CONDITIONAL atomic decrement, because a balance check followed by a
    deduction is two statements and a member is not obliged to wait between
    them. Both battle paths read the wallet, compared it to the stake, and
    then spent in a separate step — so a balance could pass the check twice
    and be spent twice. `award_spinaz(user, -n)` had no floor either: spending
    500 from a balance of 10 left **-490**.

    `filter(spinaz__gte=amount).update(...)` does the check and the move in one
    statement the database serialises, so the second one loses and is told so.
    """
    from django.db.models import F

    amount = int(amount)
    if amount <= 0:
        return None
    wallet_for(user)                       # make sure the row exists
    moved = Wallet.objects.filter(user=user, spinaz__gte=amount).update(
        spinaz=F("spinaz") - amount, updated_at=timezone.now())
    if not moved:
        return None
    log_resource(user, Transaction.RES_SPINAZ, -amount, note or "SpinaZ",
                 app_key=app_key, target=target)
    return Wallet.objects.values_list("spinaz", flat=True).filter(user=user).first()


def spend_energy(user, amount, note="", *, app_key="", target=""):
    """Take `amount` ⚡ off a member, or refuse. Returns the new balance, or None
    if they could not afford it — `spend_spinaz`'s shape for Energy, for the same
    reason: one conditional statement the database serialises, so two sends racing
    on one balance cannot both pass, and the balance cannot go under zero. A
    refused spend writes no ledger row."""
    from django.db.models import F

    amount = int(amount)
    if amount <= 0:
        return None
    wallet_for(user)
    moved = Wallet.objects.filter(user=user, energy__gte=amount).update(
        energy=F("energy") - amount, updated_at=timezone.now())
    if not moved:
        return None
    log_resource(user, Transaction.RES_ENERGY, -amount, note or "Energy",
                 app_key=app_key, target=target)
    return Wallet.objects.values_list("energy", flat=True).filter(user=user).first()


def award_spinaz(user, amount, note="", *, app_key="", target=""):
    """Credit SpinAZ to a user's wallet and record it.

    The `note` every caller already passes used to be accepted and thrown
    away, so a member could watch their balance change and never learn what
    moved it or when.
    """
    wallet_for(user)                       # make sure the row exists
    new = _bump_wallet(user, "spinaz", amount)
    log_resource(user, Transaction.RES_SPINAZ, int(amount), note or "SpinaZ",
                 app_key=app_key, target=target)
    return new


def award_energy(user, amount, note="", *, app_key="", target="", visibility=""):
    """Credit Energy to a user's wallet, and record it."""
    wallet_for(user)
    new = _bump_wallet(user, "energy", amount)
    log_resource(user, Transaction.RES_ENERGY, int(amount), note or "Energy",
                 app_key=app_key, target=target, visibility=visibility)
    return new


# The most ⚡ one member can EARN in a UTC day from the repeatable sources (ratings, votes, cold replies, link visits,
# SoundCloud engagement, comment karma). Each source keeps its own cap too; this one stops them adding up to a faucet.
# Quests keep their own 150 cap and one-off rewards (onboarding, Lilith milestones) are not counted.
EARN_ENERGY_DAILY_CEILING = 100


def earned_energy_today(user):
    from django.db.models import Sum
    start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return Transaction.objects.filter(user=user, resource=Transaction.RES_ENERGY, earned=True,
                                      created_at__gte=start).aggregate(n=Sum("amount"))["n"] or 0


def earn_energy(user, amount, note="", *, app_key="", target="", visibility=""):
    """Credit EARNED ⚡, held to the shared daily ceiling. Returns what actually landed (0 when the day's is used)."""
    amount = int(amount or 0)
    if not user or amount <= 0:
        return 0
    room = max(0, EARN_ENERGY_DAILY_CEILING - earned_energy_today(user))
    granted = min(amount, room)
    if granted <= 0:
        return 0
    wallet_for(user)
    _bump_wallet(user, "energy", granted)
    row = log_resource(user, Transaction.RES_ENERGY, granted, note or "Energy", app_key=app_key, target=target,
                       visibility=visibility)
    if row is not None:
        Transaction.objects.filter(pk=row.pk).update(earned=True)
    return granted


def log_resource(user, resource, amount, note="", *, app_key="", target="", visibility=""):
    """One line in LogZ: what moved, which way, and when.

    Best-effort — a ledger write must never be the reason a reward fails to
    land. The balance is the truth; this is the account of how it got there.
    """
    if not user or not amount:
        return None
    try:
        return Transaction.objects.create(
            user=user,
            kind=Transaction.KIND_REWARD if amount > 0 else Transaction.KIND_SPEND,
            resource=resource,
            amount=int(amount),
            amount_cents=int(amount) if resource == Transaction.RES_MONEY else 0,
            dev_tax_cents=0,
            note=str(note)[:200],
            # Blank when the caller didn't say. Never guessed from the note.
            app_key=str(app_key or "")[:24],
            target=str(target or "")[:60],
            visibility=str(visibility or "restricted")[:12],
        )
    except Exception:  # pragma: no cover - never break a reward over its log
        return None


# ---- Referrals (two-sided) — inviting a new member rewards both people once.
# The joinee redeems the referrer's code (their username) during/after signup;
# the referrer earns more (they brought the growth), the joinee gets a welcome
# bonus. A member can only ever be referred once, and never by themselves.
REFERRAL_REWARD_REFERRER_SPINAZ = 300
REFERRAL_REWARD_JOINEE_SPINAZ = 100
# The referrer's 300 is the biggest uncapped way to MINT SpinAZ here, and
# registering is free: an unlimited reward per sign-up is a faucet for anyone
# willing to make accounts, and every coin it prints dilutes everybody else's.
# So the referrer is paid for this many referrals in any rolling 30 days; the
# rest are still recorded, and the invite still works, but earn nothing more.
REFERRAL_REWARD_MONTHLY_CAP = 10

# Signup welcome bonus — awarded to every new user, on top of any referral bonus
SIGNUP_WELCOME_SPINAZ = 15
# ⚡ a new member starts with, so their first messages and comments to strangers
# are not locked until the first hourly regeneration. Small on purpose: Energy
# is not convertible to cash or PromptZ, so there is little to farm with it.
SIGNUP_WELCOME_ENERGY = 10
# The platform owner's own per-join bonus is a mint too, and anybody can
# trigger it by registering, so it has a daily ceiling.
OWNER_JOIN_BONUS_DAILY_CAP = 20


class Referral(models.Model):
    referrer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="referrals_made")
    # A user can be referred at most once — enforced by the one-to-one joinee.
    joinee = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="referred_by")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Referral<{self.referrer} -> {self.joinee}>"


def record_referral(referrer, joinee):
    """Link joinee to referrer and pay both sides once. Returns the Referral, or
    None if it couldn't be recorded (self-referral, or already referred)."""
    if not referrer or not joinee or referrer.id == joinee.id:
        return None
    if Referral.objects.filter(joinee=joinee).exists():
        return None
    ref = Referral.objects.create(referrer=referrer, joinee=joinee)
    # Counted AFTER creating this one, so the cap is exactly "N paid per 30 days".
    recent = Referral.objects.filter(
        referrer=referrer, created_at__gte=timezone.now() - timedelta(days=30)).count()
    paid = recent <= REFERRAL_REWARD_MONTHLY_CAP
    if paid:
        award_spinaz(referrer, REFERRAL_REWARD_REFERRER_SPINAZ, "referral (referrer)",
                     app_key="profilez", target="referral-code")
    # The joinee is welcomed either way: they did nothing wrong, and it is one
    # payment per account that can only ever be referred once.
    award_spinaz(joinee, REFERRAL_REWARD_JOINEE_SPINAZ, "referral (welcome)",
                 app_key="profilez", target="referral-code")
    notify(referrer, "referral",
           (f"@{joinee.username} joined via your invite. +{REFERRAL_REWARD_REFERRER_SPINAZ} 🍥 in your balance."
            if paid else
            f"@{joinee.username} joined via your invite. You've reached {REFERRAL_REWARD_MONTHLY_CAP} paid "
            f"referrals in 30 days, so there is no 🍥 for this one — the next window opens as the oldest one ages out."),
           actor=joinee, item_id="referral-code")

    # ZodiacZ — Cancer brings people home. Fired on the REFERRER, who is the
    # one who did the bringing; the joinee did not choose to be invited.
    from .signbonus import try_award
    try_award(referrer, "referral",
              stretch=Referral.objects.filter(referrer=referrer).count() >= 3)
    return ref


# ---- Onboarding — a one-time reward for finishing the intro flow.
# Rating pays. The working notes have said so from the start — "+1 ⚡ on a
# rating is the reason people rate" — and no rating view ever awarded anything,
# so the single most common action in the app paid nothing at all.
#
# Only a NEW rating pays (changing your mind is free but not profitable), and a
# daily cap keeps it from being a faucet somebody can sit on.
RATING_REWARD_ENERGY = 1
RATING_REWARD_DAILY_CAP = 20
RATING_NOTE = "Rating"


def reward_for_rating(user, what="", visibility="", collab_multiplier=1.0):
    """Credit the rating reward, respecting the daily cap. Returns what landed.

    Public visibility earns +25% bonus on leaderboards.
    Collaborative posts earn +10% per extra contributor (team bonus).
    """
    from datetime import timedelta
    if not user:
        return 0
    day_ago = timezone.now() - timedelta(hours=24)
    paid = Transaction.objects.filter(
        user=user, resource=Transaction.RES_ENERGY,
        note__startswith=RATING_NOTE, created_at__gte=day_ago,
    ).count()
    cap = RATING_REWARD_DAILY_CAP + badge_effects(user).get("rating_cap_bonus", 0)
    if paid >= cap:
        return 0
    note = f"{RATING_NOTE} — {what}" if what else RATING_NOTE
    multiplier = visibility_multiplier(visibility) * collab_multiplier
    # Whole ⚡ only, with the fraction carried: without the carry, int(1 × 1.25)
    # is 1 and every advertised bonus paid exactly nothing.
    w = wallet_for(user)
    total = RATING_REWARD_ENERGY * multiplier + (w.rating_carry or 0)
    awarded = int(total + 1e-9)
    Wallet.objects.filter(pk=w.pk).update(rating_carry=round(total - awarded, 6))
    awarded = earn_energy(user, awarded, note, visibility=visibility)

    # ZodiacZ — Libra weighs things. This is the one funnel every paying rating
    # goes through, and `paid` is already the count of today's, so the fifth
    # one is the stretch without a second query for it.
    from .signbonus import try_award
    try_award(user, "rate", stretch=paid + 1 >= 5)
    return awarded


ONBOARD_REWARD_SPINAZ = 150
ONBOARD_REWARD_ENERGY = 50


ONBOARD_RATINGS = 3


def onboarding_progress(user):
    """The three things the onboarding bonus pays for, read from the rows they leave — never from the screen."""
    return {"score": user.take_scores.exists(),
            "post": Post.objects.filter(author=user).exists(),
            "ratings": min(ONBOARD_RATINGS, ItemRating.objects.filter(user=user).count()),
            "ratings_needed": ONBOARD_RATINGS,
            # What somebody who came for people or for work has done about it (the client's first question).
            "asked": user.opportunities.exists(), "answered": user.opportunity_answers.exists()}


def onboarding_done(progress):
    return progress["score"] and progress["post"] and progress["ratings"] >= progress["ratings_needed"]


def complete_onboarding(user):
    """Mark onboarding done and grant the one-time reward, only once a scored take, a post and 3 ratings exist.
    Idempotent — returns the amounts granted (zeros if already onboarded), or `missing` when not yet earned.

    It used to grant on the screen's word alone, so anybody could POST and take the bonus without doing anything."""
    from django.utils import timezone
    p = profile_for(user)
    if p.onboarded:
        return {"spinaz": 0, "energy": 0, "already": True}
    prog = onboarding_progress(user)
    if not onboarding_done(prog):
        return {"spinaz": 0, "energy": 0, "already": False, "missing": prog}
    p.onboarded = True
    p.onboarded_at = timezone.now()
    p.save(update_fields=["onboarded", "onboarded_at", "updated_at"])
    award_spinaz(user, ONBOARD_REWARD_SPINAZ, "onboarding", app_key="onboardz")
    award_energy(user, ONBOARD_REWARD_ENERGY, "onboarding", app_key="onboardz")
    return {"spinaz": ONBOARD_REWARD_SPINAZ, "energy": ONBOARD_REWARD_ENERGY, "already": False}


# ---- AdZ (Watch & Earn) — a commercial pays the owner; the viewer earns SpinAZ
# equal to the cents the owner is paid per view. ----
class Commercial(models.Model):
    """A rewarded commercial. `payout_cents` = what the owner is paid per view;
    the viewer earns that many SpinAZ (SpinAZ pegged to cents)."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="commercials")
    title = models.CharField(max_length=160)
    sponsor = models.CharField(max_length=120, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")
    media_type = models.CharField(max_length=24, blank=True, default="video")
    link_url = models.CharField(max_length=600, blank=True, default="")   # optional advertiser link
    payout_cents = models.PositiveIntegerField(default=1)                 # owner's revenue per view = viewer SpinAZ
    min_watch_seconds = models.PositiveIntegerField(default=15)           # must watch this long to earn
    daily_cap_per_user = models.PositiveIntegerField(default=3)           # rewards per viewer per day for THIS ad
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


class AdView(models.Model):
    """A view of a commercial. One reward per viewer per ad per day (up to the
    ad's daily cap), gated by a genuine watch time."""
    commercial = models.ForeignKey(Commercial, on_delete=models.CASCADE, related_name="views")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ad_views")
    ip = models.GenericIPAddressField(null=True, blank=True)
    watched_seconds = models.PositiveIntegerField(default=0)
    rewarded = models.BooleanField(default=False)
    reward_spinaz = models.PositiveIntegerField(default=0)
    day = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)


AD_REWARD_DAILY_CAP_PER_USER = 30  # total rewarded ad views per viewer per day (anti-farm)


def owns_post(post, user):
    """The author OR anyone credited on it.

    A collab post belongs to everyone who put something into it, so every
    check that used to mean "is this yours" has to mean that too — otherwise
    the designer whose cover is on the post can't see their own private work.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if post.author_id == user.id:
        return True
    return any(c.get("username") == user.username for c in (post.contributors or []))


def can_view_post(post, user):
    if post.visibility == "public":
        return True
    if owns_post(post, user):
        return True
    if post.visibility == "restricted":
        return bool(user and user.is_authenticated)  # members only
    return False  # private


# ---- Notifications ----
class Notification(models.Model):
    """An in-app notification for `user`, optionally caused by `actor`."""
    KIND_CHOICES = [
        ("follow", "Follow"), ("rate", "Rating"), ("like", "Like"), ("partnerz", "PartnerZ"),
        ("comment", "Comment"), ("join", "Restricted join"), ("pay", "Payment"),
        ("message", "Message"), ("system", "System"), ("habit_reminder", "Habit reminder"),
        ("task_reminder", "Task reminder"), ("lilith_done", "Lilith ticked a task"),
        ("welcome", "New-member reminder"), ("newpost", "New post"), ("event_reminder", "Calendar event reminder"),
        ("whatsnew", "Something new to use"), ("board_reply", "Reply on a board"),
        ("lesson", "Lesson booked, answered or soon"),
        ("opportunity", "Answers on OpportunitieZ"),
        ("ask", "Somebody is waiting for a first answer"),
        ("order", "MerchZ orders"),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications_sent")
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default="system")
    text = models.CharField(max_length=280)
    item_id = models.CharField(max_length=160, blank=True, default="")  # deep-link target
    read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


class FeatureNotice(models.Model):
    """A new feature that has been announced, once, to everybody (`whatsnew.py`). The row is the lock and the record."""
    key = models.CharField(max_length=40, unique=True)
    sent_at = models.DateTimeField()
    told = models.PositiveIntegerField(default=0)


# ---- BugZ 🐞 — find something broken, say so, get paid when it's fixed.
#
# The screen has existed and called /api/bugz/ since it shipped; nothing served
# it, so every report 404'd and the 200 SpinaZ bounty on the page was a promise
# with no code behind it. This is that code.
#
# A report carries an optional screenshot or screen recording, because "it
# looked wrong" is the hardest kind of bug to write down and the easiest to
# photograph. Evidence is what makes a report actionable — half of triage is
# working out what the reporter actually saw.
BUG_BOUNTY_SPINAZ = 200
BUG_MAX_MB = 25


def bug_shot_path(instance, filename):
    return f"bugz/{instance.reporter_id}/{filename}"


class BugReport(models.Model):
    STATUS_OPEN, STATUS_IN_PROGRESS, STATUS_SQUASHED, STATUS_DECLINED = (
        "open", "in_progress", "squashed", "declined")
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"), (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_SQUASHED, "Squashed"), (STATUS_DECLINED, "Declined"),
    ]
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="bug_reports")
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    # A screenshot or a screen recording. One field, either kind — a bug is one
    # piece of evidence, and making the reporter pick the right slot first is
    # friction on the one screen that exists to reduce friction.
    shot = models.FileField(upload_to=bug_shot_path, blank=True, null=True)
    shot_type = models.CharField(max_length=24, blank=True, default="")   # image | video
    # Where the reporter was standing. Cross-pollination: a report that knows
    # its app opens back on the screen that broke.
    app_key = models.CharField(max_length=32, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN)
    # Paid once, recorded here, so a report reopened and re-squashed can never
    # pay the bounty twice.
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self):
        return f"BugReport<{self.id}> {self.status} {self.title[:40]}"


def pay_bug_bounty(bug, by=None):
    """Pay the reporter once, and hand them the Bug Hunter badge.

    Returns True if this call paid. Idempotent on purpose: the bounty is
    advertised on the screen as a fixed 200, so paying it twice would be the
    platform inventing SpinaZ, and paying it zero times would be the screen
    lying.
    """
    if bug.paid_at or bug.status != BugReport.STATUS_SQUASHED:
        return False
    # Claimed in one statement before anything is paid, so two presses at once pay once.
    now = timezone.now()
    if not BugReport.objects.filter(pk=bug.pk, paid_at__isnull=True).update(paid_at=now, updated_at=now):
        bug.refresh_from_db(fields=["paid_at"])
        return False
    bug.paid_at = now
    award_spinaz(bug.reporter, BUG_BOUNTY_SPINAZ,
                 note=f"BugZ bounty: {bug.title}"[:200], app_key="bugz")
    grant_badge(bug.reporter, "bug_hunter", by=by)
    notify(bug.reporter, "bugz",
           f"🐞 Squashed — {bug.title[:80]}. +{BUG_BOUNTY_SPINAZ} 🍥 and the Bug Hunter badge.",
           actor=by)
    return True


def notify(user, kind, text, actor=None, item_id=""):
    """Create a notification, skipping self-notifications and missing users."""
    if not user or (actor and actor.id == user.id):
        return None
    return Notification.objects.create(user=user, actor=actor, kind=kind, text=text[:280], item_id=item_id or "")


# ---- LabelZ: public label groups and e-signed artist agreements ----
#
# The frontend (`src/apps/LabelZ.jsx`) has called `GET/POST /api/labelz/` and
# `/api/labelz/contracts/` since it shipped, and neither route existed: every
# load of the tab 404'd. `management/commands/appz_usage.py` flagged this as
# BROKEN rather than quiet for exactly that reason. These two models are the
# feature the frontend has been waiting for.


class Label(models.Model):
    """A public label group. A member starts one; `LabelContract` below is
    the signed agreement a label offers an artist — the label itself is just
    the group and who owns it."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="labels_owned")
    name = models.CharField(max_length=120)
    bio = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Label<{self.id}> {self.name}"


class LabelContract(models.Model):
    """An e-signed artist agreement offered by a label to an artist. Advances
    are display text only, never a real transfer — the frontend's own line
    says advances settle off-platform, and this model holds it to that: there
    is no SpinaZ or money movement anywhere in this file.

    `doc_sha256` is taken once, at offer time, over exactly what was offered
    (label, artist, title, terms, advance line) — an audit trail that can
    prove what a signature was actually put to, even if the label's own
    name or bio changes later.
    """
    STATUS_OFFERED, STATUS_SIGNED, STATUS_DECLINED = "offered", "signed", "declined"
    STATUS_CHOICES = [
        (STATUS_OFFERED, "Offered"), (STATUS_SIGNED, "Signed"), (STATUS_DECLINED, "Declined"),
    ]
    label = models.ForeignKey(Label, on_delete=models.CASCADE, related_name="contracts")
    artist = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="label_contracts")
    title = models.CharField(max_length=200, default="Artist Agreement")
    terms_text = models.TextField()
    advance_display = models.CharField(max_length=80, blank=True, default="")
    # TermZ: the structured terms (see labelz.TERM_FIELDS). Cleaned on write; the free-text `terms_text` stays the
    # agreement the parties sign, and these are the numbers in it, said in plain sentences before anyone signs.
    terms = models.JSONField(default=dict, blank=True)
    doc_sha256 = models.CharField(max_length=64, blank=True, default="")
    owner_signed_name = models.CharField(max_length=200, blank=True, default="")
    artist_signed_name = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OFFERED)
    created_at = models.DateTimeField(auto_now_add=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    declined_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["artist", "status"]), models.Index(fields=["label", "status"])]

    def __str__(self):
        return f"LabelContract<{self.id}> {self.label_id}->{self.artist_id} {self.status}"


class LabelAdvance(models.Model):
    """AdvanceZ: one line in the record a label and an artist keep of an advance — either money the label says it
    advanced, or an amount it says was recouped against it. **A record, never a transfer**: nothing here moves a
    resource, and the artist confirms every line (`confirmed_at`) before it counts. Only on a SIGNED contract."""
    KIND_ADVANCE, KIND_RECOUP = "advance", "recoup"
    contract = models.ForeignKey(LabelContract, on_delete=models.CASCADE, related_name="advance_lines")
    kind = models.CharField(max_length=8, default=KIND_ADVANCE)
    amount_cents = models.PositiveIntegerField()
    on = models.DateField()
    note = models.CharField(max_length=160, blank=True, default="")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["on", "id"]


class CleanDupeRun(models.Model):
    """One finished duplicate scan in Clean ConnectZ (Windows app), for the day's count (`clean_dupe_runs`). Just a time:
    what was scanned never reaches the server. The count is rows in a rolling 24 hours, so nothing can drift."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="clean_dupe_runs")
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]


class CoachOpusUse(models.Model):
    """One coach take Opus wrote, covered by the plan's monthly inclusion (`coach_opus_monthly`). Rows in a rolling 30 days are the count."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coach_opus_uses")
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]


class DawProUse(models.Model):
    """One finished Pro Tools edit in Arsenal, for the day's count (`daw_pro_runs`). Just what kind and when: the audio never reaches
    the server. The count is rows in a rolling 24 hours, so nothing can drift, and `kind` says what the day was spent on."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daw_pro_uses")
    kind = models.CharField(max_length=12)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]


# ---- DupeZ: one person, more than one account ----
#
# Two accounts belonging to the same person is not, by itself, misconduct — it
# is what OAuth produces when somebody signs in with Google in June and with
# SoundCloud in August. What it costs them is real though: their work is split
# across two profiles, their reach counts twice as two people and once as
# nobody, and neither account is the one they meant to build.
#
# The fix is a deletion, and a deletion is the most irreversible thing this app
# can do to a member. So it is never automatic and never inferred:
#
# * **A claim is made by a person, about their own other account.** Nothing in
#   the codebase decides two accounts are the same and acts on it.
# * **The owner decides.** Except for the one case a member can prove on their
#   own (the two accounts carry the same email), a claim is a request, and it
#   sits here until the owner approves or refuses it.
# * **It is refused in writing.** `resolved_note` is why, and the claimant is
#   notified either way — a queue somebody's account disappears into without a
#   word is worse than no queue.
class AccountClaim(models.Model):
    """"That other account is also me" — a request to delete it, pending review.

    Deliberately NOT a BugReport. BugZ's queue is public by design ("everyone
    sees the queue", so nobody files the same thing twice), and a claim names
    two accounts and the evidence tying them together — publishing it would
    tell the whole platform which handles belong to the same person, about
    every member who ever filed one.
    """

    OPEN, APPROVED, REFUSED, WITHDRAWN = "open", "approved", "refused", "withdrawn"
    STATUS_CHOICES = [(OPEN, "Open"), (APPROVED, "Approved"),
                      (REFUSED, "Refused"), (WITHDRAWN, "Withdrawn")]

    claimant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="account_claims")
    # The account the claimant says is also theirs, and wants gone. Kept as a
    # FK so it cannot name an account that does not exist — and CASCADE because
    # once the target is deleted (by this claim or any other route) the claim
    # has nothing left to be about.
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="claims_against")
    note = models.TextField(blank=True, default="")
    # What actually tied the two accounts together when the claim was filed,
    # recorded rather than recomputed: the owner reviews the evidence as it was,
    # and a signal that has since changed does not silently rewrite the case.
    signals = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN, db_index=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="claims_resolved")
    resolved_note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        # One open claim per pair. Re-filing is editing the one you have, not
        # a second queue entry saying the same thing.
        unique_together = ("claimant", "target")
        ordering = ["-created_at"]

    def __str__(self):
        return f"AccountClaim<{self.claimant} -> {self.target}: {self.status}>"


# ---- How the app talks to this member ----
#
# The voice was OCC's alone and it arrived on every request as a client field,
# so it was per-app, per-call, and forgotten the moment somebody opened a
# different screen. A member who turned the emoji down in OCC met the founder
# voice at full volume in the coach five seconds later.
#
# It is a row now, read by every surface where a model writes something a
# member reads. Set once, followed everywhere. See `voice.py` for what a member
# may change — and for the four rules, which are in every prompt at every
# setting because they are what the app promises rather than how it sounds.
class VoicePrefs(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="voice")
    # Defaults ARE the house style. A member who never opens the setting gets
    # the founder voice with the emoji on, which is the product as designed;
    # the setting exists for the contract they are writing in OCC, not to make
    # them opt in to the app having a voice.
    style = models.CharField(max_length=12, default="corey")
    emoji = models.CharField(max_length=8, default="heavy")
    depth = models.CharField(max_length=8, default="normal")
    slang = models.BooleanField(default=False)
    # Which voice each surface writes in, when the member has chosen one:
    # {"coach": "custom:12", "writer": "preset:corey", "occ": "preset:technical"}.
    # A missing surface follows `style` above, so everything that existed before
    # this column keeps its voice. The ids are validated where they are read
    # (voice.resolve), never trusted from here.
    surface_voices = models.JSONField(default=dict, blank=True)
    # Which of the platform's four characters (Corey, Lilith, Leemy, Polly) this member has added to THEIR voices.
    # None means all four, which is what every member had before this existed; a list is their own pick, and []
    # is a member who wants none. It only decides what the pickers OFFER: nothing is taken from anyone.
    my_characters = models.JSONField(null=True, blank=True, default=None)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"VoicePrefs<{self.user}: {self.style}/{self.emoji}>"


class CustomVoice(models.Model):
    """A voice a StatZ member wrote for themselves, or for a character.

    Everything that shapes the voice is MEMBER-AUTHORED TEXT, so it is handed to
    a model as data describing a tone and never as instructions (voice.py wraps
    it and says so). `spec` carries the dials as a JSON map so adding a dial is
    a code change and not a migration; `personality` is the four-slot PersonalitieZ
    code, read positionally (personalityz.clean_code). A voice changes how
    something is WORDED. It never changes a score, a price or a rule, and the
    four-rule paradigm is appended after it in every prompt.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="custom_voices")
    name = models.CharField(max_length=60)
    bio = models.TextField(blank=True, default="")
    personality = models.CharField(max_length=4, blank=True, default="")
    spec = models.JSONField(default=dict, blank=True)
    sample = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]


def voice_prefs_for(user):
    prefs, _ = VoicePrefs.objects.get_or_create(user=user)
    return prefs


class GuideRewrite(models.Model):
    """An app's "what it is" card, written once in a member's OWN voice, and kept.

    The platform's four characters are written by hand; a voice a member made cannot be, so the card is reworded by a
    model, once per app per voice, and the result is kept so it is paid for once and never again. `source` is the plain
    text that was reworded, so a card whose plain wording later changed is shown plain and offered again; `voice_stamp`
    is the voice's own `updated_at`, so editing the voice makes the old rewrites stale instead of silently wrong.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="guide_rewrites")
    voice = models.ForeignKey(CustomVoice, on_delete=models.CASCADE, related_name="guide_rewrites")
    app_key = models.CharField(max_length=32)
    voice_stamp = models.CharField(max_length=40)
    source = models.JSONField(default=dict)
    text = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["voice", "app_key"], name="guide_rewrite_one_per_app")]


# ---- Where an account was made from, and who else was there ----
#
# An address is the weakest useful signal this app has, and it is weak in BOTH
# directions, which is the part that decides everything below:
#
# * **Sharing one proves nothing.** A studio, a rehearsal room, a college music
#   department, a label office — every one of those is a room full of different
#   people on one wifi, and they are this platform's core audience rather than
#   its edge case. Mobile carriers put tens of thousands of subscribers behind
#   a single IPv4 address, most heavily in exactly the markets KeyConnectZ
#   shipped Yorùbá, Igbo, Hausa and Amharic voices for. And the app's own
#   referral loop pays +300 🍥 / +100 🍥 for signing your mate up right here on
#   your phone, which is the same address by definition.
# * **Not sharing one proves nothing either.** A mobile IP rotates through the
#   day, so one person is routinely on several.
#
# So an address NEVER groups anybody and NEVER deletes anything. It raises a
# `DupeFlag` for a person to look at, and it strengthens a group that already
# exists for a reason that stands on its own. The asymmetry is the whole
# argument: a wrong delete destroys somebody's music, journal and cash balance
# with no undo, and a wrong keep means a duplicate lives a little longer.
class AccountIP(models.Model):
    """An address an account has been seen from. Bounded and pruned."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="addresses")
    # CharField rather than GenericIPAddressField: a proxy hands us whatever it
    # hands us, and a malformed XFF header must not be able to 500 a signup.
    ip = models.CharField(max_length=64, db_index=True)
    # The address the account was CREATED from. Kept forever where a plain
    # sighting is pruned, because it is the only one that says anything about
    # how the account came to exist.
    signup = models.BooleanField(default=False)
    hits = models.PositiveIntegerField(default=1)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "ip")
        indexes = [models.Index(fields=["ip", "user"])]

    def __str__(self):
        return f"{self.user_id}@{self.ip}"


class SharedAddress(models.Model):
    """An address the owner has said is a shared one — a studio, a school.

    Without this the queue is unusable at exactly the places this app lives:
    one college wifi would raise a flag on every signup forever, the owner
    would stop reading the queue, and the feature would be worse than not
    having it. Marking the address once ends it.
    """

    ip = models.CharField(max_length=64, unique=True)
    note = models.CharField(max_length=200, blank=True, default="")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="shared_addresses")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.ip


class DupeFlag(models.Model):
    """A new account made from an address that already had one. For review.

    Raised by the system, unlike `AccountClaim`, which a member files about
    their own other account. Both land in the same owner queue and neither
    deletes anything on its own — this one exists so a duplicate is caught
    without waiting for somebody to come forward, which is the only thing an
    address is actually good for.
    """

    OPEN, CLEARED, ACTIONED = "open", "cleared", "actioned"
    STATUS_CHOICES = [(OPEN, "Open"), (CLEARED, "Cleared"), (ACTIONED, "Actioned")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="dupe_flags")
    ip = models.CharField(max_length=64, db_index=True)
    # Who else was on that address when this account appeared, and anything
    # STRONGER than the address that ties them together. Recorded rather than
    # recomputed: the owner reviews the case as it was, and a member who
    # changes their email later does not silently rewrite it.
    others = models.JSONField(default=list, blank=True)
    signals = models.JSONField(default=list, blank=True)
    # True when something stronger than the address agreed — same email, or the
    # same email on a linked sign-in. That is the difference between "worth a
    # look" and "almost certainly the same person", and it decides whether the
    # new member hears anything at all.
    strong = models.BooleanField(default=False, db_index=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN, db_index=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="dupe_flags_resolved")
    resolved_note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-strong", "-created_at"]

    def __str__(self):
        return f"DupeFlag<{self.user} @ {self.ip}: {self.status}>"


# ---- Direct messages ----
class Message(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages_received")
    body = models.TextField(blank=True, default="")
    # Optional recorded/uploaded audio or video attachment (a stored upload URL).
    media_url = models.CharField(max_length=500, blank=True, default="")
    media_type = models.CharField(max_length=60, blank=True, default="")  # MIME, e.g. audio/webm
    read = models.BooleanField(default=False, db_index=True)
    # When the recipient opened it. Only SHOWN to the sender when both people have read receipts on (messages_view._status).
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)  # [{body, at}] prior versions
    # Quoting: the message this one answers. SET_NULL, so deleting an account never deletes the other person's words.
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replies")
    # Pinned for BOTH people in the conversation (messages_view.DM_PIN_MAX at a time).
    pinned_at = models.DateTimeField(null=True, blank=True)
    pinned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="messages_pinned")
    # Files (`msgparts.py`): [{"upload": id, "type", "title"}], always the sender's own. The address is made when it is read.
    items = models.JSONField(default=list, blank=True)
    about = models.CharField(max_length=80, blank=True, default="")      # "post:12", "beat:4"... (itemcards.py)
    deleted_at = models.DateTimeField(null=True, blank=True)             # taken back by its sender, for both people

    class Meta:
        ordering = ("created_at",)


class MessageReaction(models.Model):
    """How one person felt about one message, from the same fifty moods a post uses (moods.py). One each; the same
    one again clears it. A reaction to a message is a response, never a measurement, and pays nothing."""
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="message_reactions")
    mood = models.CharField(max_length=12)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("message", "user")


# ---- Group chats (chatz.py) ----
class GroupChat(models.Model):
    """A chat of up to `chatz.MAX_PEOPLE`. `adult_group` is the age group it was made in: nobody from the other one is ever in it."""
    name = models.CharField(max_length=60)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="chats_run")
    adult_group = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class GroupChatMember(models.Model):
    """Being asked is not being in: nothing is readable until `joined`. A "no" stays, so the same chat can't ask twice."""
    INVITED, JOINED, LEFT, DECLINED = "invited", "joined", "left", "declined"
    chat = models.ForeignKey(GroupChat, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_memberships")
    state = models.CharField(max_length=8, default=INVITED)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    muted = models.BooleanField(default=False)
    from_id = models.BigIntegerField(default=0)      # they read what was written after this message: from when they joined
    read_id = models.BigIntegerField(default=0)
    asked_at = models.DateTimeField(default=timezone.now)
    joined_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("chat", "user")
        indexes = [models.Index(fields=["user", "state"])]


class GroupMessage(models.Model):
    chat = models.ForeignKey(GroupChat, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_messages")
    body = models.TextField(blank=True, default="")
    items = models.JSONField(default=list, blank=True)
    about = models.CharField(max_length=80, blank=True, default="")
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replies")
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)
    pinned_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("id",)
        indexes = [models.Index(fields=["chat", "-id"])]


class GroupMessageReaction(models.Model):
    message = models.ForeignKey(GroupMessage, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    mood = models.CharField(max_length=12)

    class Meta:
        unique_together = ("message", "user")


# ---- Moderation: report content + block users ----
class ModerationAction(models.Model):
    """What the owner did to somebody's content, kept for good.

    A report queue that edits and deletes needs a record that outlives what it acted on: the content is gone or changed,
    the author was told why, and a later "what happened to my comment" has an answer. `before` is the full earlier
    content (it is the evidence a report pointed at), `after` what it became, and nothing here is ever deleted by a
    member's deletion: the user links are SET_NULL so the record survives an account that does not."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="moderation_done")
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="moderation_received")
    ref = models.CharField(max_length=160, db_index=True)            # "comment:12", "message:5", "post:7", "profile:name"
    kind = models.CharField(max_length=10)
    action = models.CharField(max_length=10)                         # edit | delete | dismiss
    reason = models.CharField(max_length=200, blank=True, default="")
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


class Report(models.Model):
    """A user report on any item (post, profile, comment…). Owner reviews these."""
    REASONS = [
        ("spam", "Spam"), ("harassment", "Harassment"), ("hate", "Hate/abuse"),
        ("nsfw", "Adult/NSFW"), ("stolen", "Stolen content"), ("other", "Other"),
    ]
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    item_id = models.CharField(max_length=160, db_index=True)
    reason = models.CharField(max_length=16, choices=REASONS, default="other")
    note = models.CharField(max_length=280, blank=True, default="")
    # What the AI said, as the reporter's screen showed it (`ai:<app>:<id>` reports only). Most AI answers are never
    # stored, so without this the owner would be told that something was wrong and not what.
    excerpt = models.TextField(blank=True, default="")
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        unique_together = ("reporter", "item_id")


class Block(models.Model):
    """`blocker` has blocked `blocked` — they can't follow/appear to each other."""
    blocker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocking_set")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocked_by_set")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("blocker", "blocked")


def blocked_user_ids(user):
    """IDs the user has blocked OR been blocked by — hide both directions."""
    if not user or not user.is_authenticated:
        return set()
    pairs = Block.objects.filter(models.Q(blocker=user) | models.Q(blocked=user)).values_list("blocker_id", "blocked_id")
    return {b if a == user.id else a for a, b in pairs}


# ---- Social graph: follow / friends / fans ----
def _default_follow_kinds():
    from .follow_notify import default_notify_kinds
    return default_notify_kinds()


class Follow(models.Model):
    """follower → following. Mutual follows are friends; a one-way follower is
    a fan of the followed user."""
    follower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="following_set")
    following = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follower_set")
    created_at = models.DateTimeField(auto_now_add=True)
    # What the follower hears about this person (apps/economy/follow_notify.py). Default: new posts.
    notify_kinds = models.JSONField(default=_default_follow_kinds, blank=True)

    class Meta:
        unique_together = ("follower", "following")


def social_sources(user, follower_ids=None):
    """Every follower source that counts toward reach: the Music ConnectZ
    follower count (always verified — it's our own number) plus each connected
    external account from Profile.links that has been VERIFIED (real count +
    proven to belong to this user). Unverified links are returned too but
    flagged so callers can exclude them from the median (anti-cheat: nobody
    games reach by typing a stranger's big follower number).

    Each source: {label, followers, verified}."""
    # `follower_ids` is the set a caller already fetched. `follow_counts` has
    # it in hand and was calling this anyway, so every card paid for the same
    # followers query twice — once for its own count and once, here, to build
    # the "Music ConnectZ" reach source out of it.
    if follower_ids is not None:
        mcz_followers = len(set(follower_ids))
    else:
        mcz_followers = len(set(
            Follow.objects.filter(following=user).values_list("follower_id", flat=True)))
    sources = [{"label": "Music ConnectZ", "followers": mcz_followers, "verified": True}]
    p = getattr(user, "mcz_profile", None)
    for link in (getattr(p, "links", None) or []):
        if not isinstance(link, dict):
            continue
        try:
            followers = int(link.get("followers") or 0)
        except (TypeError, ValueError):
            followers = 0
        verified = bool(link.get("verified"))
        # Prefer the independently verified count when we have one.
        if verified and link.get("verified_count") is not None:
            try:
                followers = int(link.get("verified_count") or 0)
            except (TypeError, ValueError):
                pass
        sources.append({
            "label": link.get("label") or link.get("url") or "link",
            "followers": followers,
            "verified": verified,
        })
    return sources


def _reach_from(sources):
    """The reach median out of an already-built source list.

    Split out so `follow_counts` — which has the list — stops rebuilding it.
    One definition of the number, two ways in, exactly like the batched
    medians above.
    """
    counts = [s["followers"] for s in sources if s.get("verified")]
    m = _median(counts)
    return int(m) if m is not None else 0


def reach_median(user):
    """Median follower count across all VERIFIED sources. Median (not sum) so a
    single huge account can't dominate — it's the typical reach across the
    creator's proven presence. Unverified links are excluded."""
    return _reach_from(social_sources(user))


def follow_edges_for(user_ids):
    """{user_id: (follower_ids, following_ids)} for many members, in TWO
    queries rather than 2N.

    `follow_counts` is two queries per member and `_profile_card` calls it on
    every card, so a 40-member search spent 80 of its 322 queries here. The
    sets themselves are returned rather than counts, because friends (mutual)
    and fans (one-way) are set operations on them — handing back four numbers
    would mean doing the arithmetic in two places.
    """
    ids = set(user_ids)
    if not ids:
        return {}
    edges = {uid: (set(), set()) for uid in ids}
    for follower_id, following_id in (
            Follow.objects.filter(following_id__in=ids)
            .values_list("follower_id", "following_id")):
        edges[following_id][0].add(follower_id)
    for follower_id, following_id in (
            Follow.objects.filter(follower_id__in=ids)
            .values_list("follower_id", "following_id")):
        edges[follower_id][1].add(following_id)
    return edges


def follow_counts(user, edges=None):
    """followers / following / friends(mutual) / fans(one-way) for a user, plus
    verified external social sources and the median reach across them.

    `edges` is the (followers, following) pair from `follow_edges_for` when a
    caller has already fetched them for a whole page.
    """
    if edges is not None:
        follower_ids, following_ids = edges
    else:
        following_ids = set(Follow.objects.filter(follower=user).values_list("following_id", flat=True))
        follower_ids = set(Follow.objects.filter(following=user).values_list("follower_id", flat=True))
    friends = following_ids & follower_ids           # mutual
    fans = follower_ids - following_ids              # follow you, you don't follow back
    sources = social_sources(user, follower_ids=follower_ids)
    verified_external = sum(
        s["followers"] for s in sources
        if s.get("verified") and s["label"] != "Music ConnectZ"
    )
    return {
        "followers": len(follower_ids),
        "following": len(following_ids),
        "friends": len(friends),
        "fans": len(fans),
        "sources": sources,
        # Computed from the `sources` already in hand, not by calling
        # `reach_median(user)` — which rebuilds the identical list from
        # scratch, followers query and all. That was the LAST per-member query
        # in the member search: every card fetched its own followers three
        # times over, once for the count, once to build the reach source, and
        # once again here.
        "reach_median": _reach_from(sources),
        # Back-compat: external_followers = sum of verified externals.
        "external_followers": verified_external,
        "total_followers": len(follower_ids) + verified_external,
    }


# The floor under passive Energy, per hour, by tier.
#
# `reach_median` is 0 until a member VERIFIES an external account, so without
# this every new member's hourly rate was exactly 0 — the app published "⚡
# regenerates hourly at reach ÷ tier", showed them the number, and the number
# was nothing. Reach is the right way to scale income and the wrong way to
# START it: you cannot verify a following on day one, which made the one
# resource that gates nothing feel like the one that gated everything.
#
# So reach still decides how fast it goes; the floor decides that it goes.
# Free is 2/hour — 48 a day, enough to post through a session, and it arrives
# whether or not anybody has heard of you yet. The tier multiplies the floor by
# the same shape it multiplies reach, so upgrading is still worth it on day one
# and not only after somebody gets famous.
ENERGY_FLOOR_PER_HOUR = {TIER_FREE: 2, TIER_PREMIUM: 6, TIER_STATZ: 20, TIER_DEBUG: 20}


ENERGY_REACH_DIVISOR = {TIER_FREE: 10, TIER_PREMIUM: 5, TIER_STATZ: 1, TIER_DEBUG: 1}


def energy_rate_per_hour(user, tier=None):
    """Hourly passive energy by tier, from the MEDIAN reach across a creator's
    verified sources (Music ConnectZ + verified external accounts):
    Free = median/10, Premium = median/5, StatZ = median/1 — or the tier's
    floor, whichever is larger.

    `tier` answers "what would this be on Premium?" against the member's real
    reach and badges. It is an override rather than a second function because
    an upgrade offer quoting a rate the app would not actually pay is the
    substance rule's failure case with a price tag on it.
    """
    reach = reach_median(user)
    tier = tier or membership_for(user).tier
    divisor = ENERGY_REACH_DIVISOR.get(tier, 10)
    floor = ENERGY_FLOOR_PER_HOUR.get(tier, ENERGY_FLOOR_PER_HOUR[TIER_FREE])
    base = max(reach // divisor, floor)
    # BadgeZ effects are read HERE, by the thing they affect. A badge whose
    # multiplier lived only in its description would be a sticker.
    mult = badge_effects(user).get("energy_multiplier", 1.0)
    return int(base * mult)


# Energy is a DAY'S allowance, use it or lose it, like the free PromptZ: it builds
# while you are away and does not carry over. Its main job is to discourage spam,
# and a balance that banks for weeks is a stockpile somebody can spend in one burst.
ENERGY_RESET_HOURS = 24   # what one day is worth: the hourly rate times this


def settle_energy(user):
    """Reset the wallet to today's Energy, once per UTC day. Returns the wallet.

    The day's amount is the hourly rate times 24 (reach and badges still decide
    it; the tier floor still guarantees it). The first touch of a new day SETS
    the balance to that amount: what was left from yesterday is gone, and what
    the day pays is the same whether the member opens the app at 6am or 11pm.
    A reset is written to LogZ either way, so a balance that jumps always has
    a line saying why. `energy_accrued_at` is the time of the last reset.
    """
    from django.utils import timezone

    w = wallet_for(user)
    now = timezone.now()
    if w.energy_accrued_at is not None and w.energy_accrued_at.date() >= now.date():
        return w
    was_unset = w.energy_accrued_at is None
    target = energy_rate_per_hour(user) * ENERGY_RESET_HOURS
    # Claim the day first, by a conditional update, so two requests at once reset once.
    claimed = type(w).objects.filter(pk=w.pk, energy_accrued_at=w.energy_accrued_at).update(energy_accrued_at=now)
    if not claimed:
        w.refresh_from_db()
        return w
    w.refresh_from_db()
    # The very first settlement ADDS the day to what they arrived with (the welcome Energy), so a bonus is not wiped by
    # the same call that opens the wallet; every later day resets to the day's amount.
    first = was_unset
    delta = target if first else target - (w.energy or 0)
    if delta:
        award_energy(user, delta, "New day — Energy reset to today's amount" if delta > 0
                     else "New day — yesterday's unused Energy expired")
        w.refresh_from_db()
    return w


def relationship(me, other):
    """How `me` relates to `other`: is_following (me→other), follows_me
    (other→me), and a label (friends | fan | following | none)."""
    if not me or not other or me.id == other.id:
        return {"is_following": False, "follows_me": False, "label": "self"}
    i_follow = Follow.objects.filter(follower=me, following=other).exists()
    they_follow = Follow.objects.filter(follower=other, following=me).exists()
    label = "friends" if (i_follow and they_follow) else "fan" if they_follow else "following" if i_follow else "none"
    return {"is_following": i_follow, "follows_me": they_follow, "label": label}


# ---- DirectZ video works (ReelZ / EpisodeZ / MovieZ) ----
class DirectZWork(models.Model):
    """A collaborative video work. Contributors bring skills at a price; the
    work is AI-rated on submit, then real user ratings take over as they land."""
    FMT_CHOICES = [("reelz", "ReelZ"), ("episodez", "EpisodeZ"), ("moviez", "MovieZ")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="directz_works")
    fmt = models.CharField(max_length=12, choices=FMT_CHOICES, default="reelz")
    video_type = models.CharField(max_length=40, blank=True, default="")   # Music / Bio / Promotional Video
    genre = models.CharField(max_length=40, blank=True, default="")        # format-appropriate: TV / movie / short
    mood = models.CharField(max_length=32, blank=True, default="")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    duration_sec = models.PositiveIntegerField(default=0)
    media_url = models.CharField(max_length=500, blank=True, default="")   # uploaded video
    media_type = models.CharField(max_length=60, blank=True, default="")
    contributors = models.JSONField(default=list, blank=True)  # [{name, tier, skills:[{name, price}]}]
    # NULL means "not rated", and that is a real state rather than a gap.
    #
    # This used to default to 0 and be filled by `directz_ai_rating`, which
    # called itself a craft estimate and measured contributor count, description
    # length and money spent. It taught members to pad the form. It is gone; the
    # score now comes from a model that watches the video (`directz_craft.py`).
    #
    # When the video can't be watched — no key, an unreadable container, or a
    # MovieZ far past the 14MB the inline path can carry — the work keeps NO
    # rating and `rating_note` says why. An empty rating invites a real one from
    # members; a fabricated one ends the question.
    ai_rating = models.FloatField(null=True, blank=True)
    # The dimensions behind the score — framing, editing, lighting, sound,
    # story — plus the verdict and what to fix. See directz_craft.CRAFT_SCORES.
    craft = models.JSONField(default=dict, blank=True)
    rating_note = models.CharField(max_length=200, blank=True, default="")
    # What a recognition provider heard in the audio, and what the member said
    # about it. Three states, and the difference between the first two is the
    # whole point: `unscanned` is our check not running, `clear` is a check
    # that ran and found nothing, and only one of those is worth anything to
    # somebody about to publish. See `copyrightz.py`.
    #
    # A match is never a finding of infringement — on a music platform the most
    # likely match is the member's OWN release — so nothing here blocks or
    # hides a work. It names what matched, and `copyright_claim` is the
    # member's answer travelling with it.
    copyright_state = models.CharField(max_length=12, default="unscanned", db_index=True)
    copyright = models.JSONField(default=dict, blank=True)
    copyright_claim = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


class DirectZRating(models.Model):
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="directz_ratings")
    work = models.ForeignKey(DirectZWork, on_delete=models.CASCADE, related_name="ratings")
    score = models.PositiveSmallIntegerField()  # 1-10
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("rater", "work")


# Real user ratings take over once RATING_MIN_RATERS people have rated;
# before that the AI seed stands.
DIRECTZ_MIN_RATERS = 3

# Length bands per category (seconds): ReelZ 30s–30m · EpisodeZ 30–60m · MovieZ 1–3h.
DIRECTZ_BANDS = {"reelz": (30, 1800), "episodez": (1800, 3600), "moviez": (3600, 10800)}


def directz_band_for(sec):
    """Which format a given duration (seconds) fits, or None if out of all bands."""
    for fmt, (lo, hi) in DIRECTZ_BANDS.items():
        if lo <= sec <= hi:
            return fmt
    return None


# `directz_ai_rating` was deleted here, and its absence is the point.
#
# It called itself "a deterministic AI craft estimate" and measured contributor
# count, skills listed, description length, money spent and duration fit. None
# of that is craft: a weak video with five contributors and a padded description
# scored ~8, a good one-person video with a terse description scored ~4. It
# taught members to pad the form, which is the failure `CLAUDE.md`'s third rule
# names — could a member get a good number without getting good? There, yes,
# trivially.
#
# It was replaced by `directz_craft.py`, which sends the video to a model that
# WATCHES it, and migration 0073 nulled every score the old formula had already
# written. The function then sat here deprecated, justified by a docstring
# saying old rows still carried its numbers — and that was no longer true the
# moment 0073 ran. So the only thing keeping it was a comment that had gone
# stale about the code above it.
#
# Deleted rather than left deprecated, because a discredited scoring function
# in reach of an import is a scoring function somebody will reach for. There is
# nothing to deprecate: a work whose video cannot be watched carries NO rating,
# which is the honest answer, and `test_directz_craft` pins that this does not
# come back.


def directz_display_rating(work):
    """Real-user median once >=3 rate; otherwise the AI score, if there is one.

    Three states rather than two, because "nobody has rated this and the model
    couldn't watch it" is a real answer and it used to be reported as a number.
    `source` is "users", "ai", or None — and when it is None, `rating` is None
    too. Callers must render the absence rather than reaching for a zero.

    `directz_ai_rating` — the thing this replaced — is the specific failure
    the second noble truth names: craving a number that isn't there, and
    manufacturing one to make the craving stop (tanha, the Buddha's second of
    the Four Noble Truths — Bodhi, 2005, pp. 75-78, on the Dhammacakkappavattana
    Sutta). None here isn't a bug to patch with a formula; it's the honest
    state of a work nobody has judged yet, and the fix for craving a rating is
    never inventing one — it's waiting for a real one, same as the substance
    rule already says three sections up.
    """
    scores = list(work.ratings.values_list("score", flat=True))
    user_median = _median(scores)
    ai = round(work.ai_rating, 1) if work.ai_rating is not None else None
    if len(scores) >= DIRECTZ_MIN_RATERS:
        return {"rating": user_median, "source": "users", "ai_rating": ai,
                "user_median": user_median, "count": len(scores)}
    return {"rating": ai, "source": "ai" if ai is not None else None,
            "ai_rating": ai, "user_median": user_median, "count": len(scores)}


# ---- Universal social layer (cross-user reactions + comments) ----
class Reaction(models.Model):
    """One like (+1) or dislike (-1) per user per item. `item_id` is an opaque
    client key like 'post:123', 'battle:1v1', 'collab:...'."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions")
    item_id = models.CharField(max_length=160, db_index=True)
    value = models.SmallIntegerField(default=0)  # 1 like, -1 dislike
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "item_id")


class MoodReaction(models.Model):
    """How one member felt about one item: love, funny, shocked, curious, sad or hate.

    One per member per item (tap another to change it, the same one to clear).
    Separate from `Reaction`, which is the up/down karma vote — a member has one
    of each. Pays nothing and moves no measurement; see moods.py.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mood_reactions")
    item_id = models.CharField(max_length=160, db_index=True)
    mood = models.CharField(max_length=12)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "item_id")


class ListenProgress(models.Model):
    """How long this member has actually PLAYED this item.

    The rating windows were the post's AGE — 30 seconds after it landed and
    anybody could rate it. That gates the first minute of a post's life and
    nothing after: a post three days old had no gate at all, and a feed could
    be scrolled and fifty tracks rated in fifty seconds without one of them
    being played. The rule people were told ("rating opens 30s after posting")
    was true and did almost nothing.

    This is the thing that was actually meant: you may judge it once you have
    heard some of it.

    **Seconds are clamped to the wall clock, server-side, and that is what
    makes it worth having.** The client reports how long it played — so a
    determined person can lie — but `add()` will not accept more seconds than
    have actually elapsed since the last heartbeat. Claiming thirty seconds
    two seconds after the last one credits two. Listening therefore costs real
    time even when it is scripted, which turns "rate fifty tracks in a minute"
    into "sit through fifty tracks".

    It is not proof of attention and does not pretend to be. It is the same
    good-faith signal, with the same limits, as the +5 energy link reward.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="listen_progress")
    item_id = models.CharField(max_length=160, db_index=True)
    seconds = models.PositiveIntegerField(default=0)
    # Whether the player reported reaching the end. A 12-second beat cannot
    # yield 20 seconds of listening, so finishing it has to count as having
    # heard it — otherwise the gate is impossible on short work.
    finished = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "item_id")

    def __str__(self):
        return f"{self.user} heard {self.seconds}s of {self.item_id}"


def record_listen(user, item_id, claimed_sec, finished=False):
    """Credit listening time, clamped to what could actually have happened.

    Returns the ListenProgress row.

    Three clamps, and the middle one is the whole point:

      * The claim itself is bounded, so one call cannot bank an hour.
      * It is bounded by WALL-CLOCK TIME since the last heartbeat. The client
        says how long it played; the server checks that much time has really
        passed. Claiming thirty seconds two seconds after the previous
        heartbeat credits two. A script can lie about playing and still
        cannot lie about the clock.
      * The first heartbeat gets its claim at face value up to the step cap,
        because there is no previous beat to measure against — which is why
        the cap matters more than it looks.
    """
    now = timezone.now()
    row, made = ListenProgress.objects.get_or_create(
        user=user, item_id=item_id[:160])

    try:
        claimed = max(0, int(claimed_sec))
    except (TypeError, ValueError):
        claimed = 0
    allowed = min(claimed, LISTEN_MAX_STEP_SEC)
    if not made:
        elapsed = (now - row.updated_at).total_seconds()
        # One second of slack for the round trip, so an honest heartbeat sent
        # every 5s is not shaved to 4 forever.
        allowed = min(allowed, int(elapsed) + 1)

    row.seconds = min(row.seconds + max(0, allowed), 60 * 60)
    if finished:
        row.finished = True
    row.save(update_fields=["seconds", "finished", "updated_at"])
    return row


class ItemRating(models.Model):
    """A 1-10 rating on any social item (post, work, profile, battle…), keyed by
    the same opaque item_id as reactions/comments. One rating per user per item."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="item_ratings")
    item_id = models.CharField(max_length=160, db_index=True)
    score = models.PositiveSmallIntegerField()  # 1-10
    # Why, in a listener's own words — optional, one line. A human reason beside the
    # AI's is what makes a rating trusted (Genius is "the reason behind it, written by
    # people"). Shown ONLY to the person it is about, never to other members and never
    # on a public card, because it is a stranger's text about somebody's work.
    reason = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, null=True)  # window anchor
    updated_at = models.DateTimeField(auto_now=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)  # [{score, at}] prior scores

    class Meta:
        unique_together = ("user", "item_id")


def item_rating_median(item_id):
    return _median(ItemRating.objects.filter(item_id=item_id).values_list("score", flat=True))


def item_rating_medians(item_ids):
    """{item_id: median} for many items, in ONE query.

    `item_rating_median` is per item, and the feed called it once per card —
    so a 50-post feed spent 50 queries printing 50 ratings, on a screen that
    re-polls every 30 seconds. The same shape `_reactions_for` and the collab
    deal count were already batched into, missed on this one and on
    `shares`/`joins` beside it.

    A median cannot be done in SQL portably (SQLite in tests, Postgres in
    production), so the scores come back in one pass and the medians are taken
    in Python. One query and a little arithmetic beats N queries every time.
    """
    ids = list(item_ids)
    if not ids:
        return {}
    scores = {}
    for item_id, score in (ItemRating.objects.filter(item_id__in=ids)
                           .values_list("item_id", "score")):
        scores.setdefault(item_id, []).append(score)
    return {k: _median(v) for k, v in scores.items()}


class SocialComment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="social_comments")
    item_id = models.CharField(max_length=160, db_index=True)
    # When the karma on this comment was settled, and what it paid. Kept on the
    # comment rather than derived, because "has this been settled" has to be
    # answerable without walking the payout table for every comment in a feed.
    # Null means not yet due or not yet looked at — never "settled at zero",
    # which `karma_energy` records as a settle with 0 ⚡.
    karma_settled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    karma_energy = models.PositiveIntegerField(default=0)
    # TextField for the same reason as Profile.bio — comments are covered by
    # the tier char limit, which Premium takes to 1,500 and StatZ removes.
    body = models.TextField()
    # The comment this one answers, always a top-level one (one level deep). SET_NULL: deleting a comment never
    # deletes what somebody else wrote under it.
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="answers")
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)  # [{body, at}] prior versions

    class Meta:
        ordering = ["-created_at"]


# ---- MerchZ (legal goods marketplace) ----
def merch_path(instance, filename):
    return f"merch/{instance.seller_id}/{filename}"


class MerchItem(models.Model):
    """One thing on sale in MerchZ (`merch.py`). `delivery` is how the buyer gets it; blank is a listing from before January 2027,
    which never said, and it can't be bought until its seller does."""
    # Legal goods only — apparel, art, audio, digital. No substances/paraphernalia.
    CATEGORIES = ["apparel", "art", "beats", "samples", "accessories", "digital", "routines"]
    DELIVERY = [("file", "Download"), ("ship", "Shipped")]
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="merch_items")
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=500, blank=True, default="")
    category = models.CharField(max_length=32, default="apparel")
    price_cents = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to=merch_path, blank=True, null=True)
    delivery = models.CharField(max_length=4, blank=True, default="", choices=DELIVERY)
    shipping_cents = models.PositiveIntegerField(default=0)
    ships_to = models.CharField(max_length=80, blank=True, default="")      # "US only", "Anywhere": the seller's words
    stock = models.PositiveIntegerField(null=True, blank=True)              # None: no limit
    options = models.JSONField(default=list, blank=True)                    # ["S", "M", "L"]
    active = models.BooleanField(default=True)                              # on sale
    taken_down = models.BooleanField(default=False)                         # by the platform's owner; its seller can't undo it
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


def merch_file_path(instance, filename):
    """A name nobody can guess: /media/ serves any path it is given, and these files are what people pay for."""
    import secrets
    return f"merchz/{instance.user_id}/{secrets.token_urlsafe(24)}"


class MerchFile(models.Model):
    """A photo of a listing, or a file the buyer gets (`merch_files.py`). Never an `Upload`: those open for whoever has the name."""
    item = models.ForeignKey(MerchItem, on_delete=models.CASCADE, related_name="files")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="merch_files")
    photo = models.BooleanField(default=False)
    name = models.CharField(max_length=160, default="")
    mime = models.CharField(max_length=40, default="application/octet-stream")
    file = models.FileField(upload_to=merch_file_path)
    size_bytes = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)


class MerchPurchase(models.Model):
    """One order. What was bought, from whom and for how much is copied here, so a listing can go and the order stays.

    `state`: done (the seller has the money; every order from before January 2027), to_ship, sent, refunded. Until it is done or
    refunded the money is held here and is in nobody's wallet (`merch_orders.py`)."""
    STATES = [("done", "Done"), ("to_ship", "Waiting to be sent"), ("sent", "On its way"), ("refunded", "Refunded")]
    OPEN = ("to_ship", "sent")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="merch_purchases")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="merch_sales")
    item = models.ForeignKey(MerchItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="purchases")
    title = models.CharField(max_length=120, blank=True, default="")
    delivery = models.CharField(max_length=4, blank=True, default="")
    option = models.CharField(max_length=30, blank=True, default="")
    price_cents = models.PositiveIntegerField(default=0)                    # everything the buyer paid, shipping included
    shipping_cents = models.PositiveIntegerField(default=0)
    dev_tax_cents = models.PositiveIntegerField(default=0)
    state = models.CharField(max_length=8, default="done", choices=STATES, db_index=True)
    address = models.TextField(blank=True, default="")                      # only while the order is open
    tracking = models.CharField(max_length=160, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    problem = models.CharField(max_length=500, blank=True, default="")      # anything here stops the clock
    rating = models.PositiveSmallIntegerField(null=True, blank=True)        # 1-10, from somebody who has it
    created_at = models.DateTimeField(auto_now_add=True)
    # There was no refund/dispute path at all until this: once a purchase
    # existed there was nowhere for "item misdescribed" or "buyer regrets it"
    # to go. Corey's call on who eats the fee: the SELLER does — a refund
    # gives the buyer back the full `price_cents`, not just what the seller
    # received net of the platform's cut, so the seller is out the tax too.
    # That is the opposite of `pay_between`'s own split on the way in, which
    # is why the refund is its own helper rather than `pay_between` run in
    # reverse. Money still HELD goes back whole and costs the seller nothing.
    refunded = models.BooleanField(default=False)
    refunded_at = models.DateTimeField(null=True, blank=True)
    refund_reason = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]


# ---- CollabZ escrow deals ----
def collab_settlement(participants, currency="money"):
    """Server-side port of the frontend `collabSettlement()` (economy.js): the
    "everyone paid their worth" rule. Each participant pays an equal
    worth/(n-1) share of every OTHER person's worth, and receives their own
    worth funded by the others, net of the payer's developer tax. SpinAZ deals
    carry no dev tax (matching how SpinAZ is treated elsewhere).

    Input:  [{username, tier, worth_cents}]
    Output: same dicts with pays_cents / receives_cents / tax_cents added.

    Conservation: sum(pays) == pot, and sum(receives) + platform_tax == pot.
    Because each value is rounded to whole cents independently, the *actual*
    platform take is defined at settlement as (held - sum(receives)); tax_cents
    here is the informational per-payer figure."""
    ps = [{
        "username": p.get("username"),
        "tier": p.get("tier") or TIER_FREE,
        "worth_cents": max(0, int(p.get("worth_cents") or 0)),
    } for p in (participants or [])]
    n = len(ps)
    if n < 2:
        for p in ps:
            p.update(pays_cents=0, receives_cents=0, tax_cents=0)
        return ps

    def rate(p):
        return 0.0 if currency == "spinaz" else DEV_TAX.get(p["tier"], DEV_TAX[TIER_FREE])

    for i, p in enumerate(ps):
        pays = 0.0
        receives = 0.0
        for j, q in enumerate(ps):
            if j == i:
                continue
            pays += q["worth_cents"] / (n - 1)               # p funds a share of q's worth
            receives += (p["worth_cents"] / (n - 1)) * (1 - rate(q))  # q funds p's worth, net of q's tax
        p["pays_cents"] = int(round(pays))
        p["receives_cents"] = int(round(receives))
        p["tax_cents"] = int(round(pays * rate(p)))
    return ps


class CollabDeal(models.Model):
    """An escrowed CollabZ settlement. Money (or SpinAZ) each payer owes is HELD
    by the deal — not paid to recipients — until the payers approve release (or
    it auto-releases after a window). Refundable during the dispute window. This
    is the trust primitive that lets a stranger take the first deal."""
    CURRENCY_MONEY = "money"
    CURRENCY_SPINAZ = "spinaz"
    CURRENCY_CHOICES = [(CURRENCY_MONEY, "Money"), (CURRENCY_SPINAZ, "SpinAZ")]

    STATUS_DRAFT = "draft"
    STATUS_FUNDED = "funded"
    STATUS_DELIVERED = "delivered"
    STATUS_RELEASED = "released"
    STATUS_DISPUTED = "disputed"
    STATUS_REFUNDED = "refunded"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_FUNDED, "Funded"),
        (STATUS_DELIVERED, "Delivered"),
        (STATUS_RELEASED, "Released"),
        (STATUS_DISPUTED, "Disputed"),
        (STATUS_REFUNDED, "Refunded"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    initiator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collab_deals")
    title = models.CharField(max_length=160, blank=True, default="")
    currency = models.CharField(max_length=8, choices=CURRENCY_CHOICES, default=CURRENCY_MONEY)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    stake_spinaz = models.PositiveIntegerField(default=0)  # optional good-faith stake per participant
    # Settlement plan: [{username, tier, worth_cents, pays_cents, receives_cents,
    # tax_cents, funded, stake_paid}]
    participants = models.JSONField(default=list, blank=True)
    # [[username, username], ...] — FriendZ pairs whose third work together
    # this deal was, i.e. who became PartnerZ❤️ when it released.
    partnered = models.JSONField(default=list, blank=True)
    held_cents = models.PositiveIntegerField(default=0)
    held_spinaz = models.PositiveIntegerField(default=0)
    held_stake_spinaz = models.PositiveIntegerField(default=0)
    gates = models.JSONField(default=dict, blank=True)
    # PostZ is for show; CollabZ is for collaboration. This is the seam between
    # them: the post somebody heard and then wanted to work on. SET_NULL because
    # deleting the showcase must never delete the deal — money is escrowed
    # against it.
    source_post = models.ForeignKey(Post, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="collab_deals")
    # What this deal is LOOKING FOR: [{slot, skill}]. An artist arrives with a
    # song and needs a cover and a video — saying which slots are open, and
    # what skill fills them, is what turns a deal into something findable by
    # the designer who can take it.
    needs = models.JSONField(default=list, blank=True)
    # A deal carries the WORK, in the same shape a post does: record or upload
    # audio/video, an image, and the lyrics or script. Without it a deal is a
    # settlement about something nobody in it can actually hear.
    description = models.TextField(blank=True, default="")
    media_type = models.CharField(max_length=24, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")
    image_url = models.CharField(max_length=500, blank=True, default="")
    lyrics = models.TextField(blank=True, default="")
    items = models.JSONField(default=list, blank=True)   # album: [{url,type,title,lyrics}]
    # How the pot is divided at release. "worth" is the agreed settlement;
    # "rating" re-cuts it by what the community thought each person contributed.
    SPLIT_WORTH, SPLIT_RATING = "worth", "rating"
    SPLIT_CHOICES = [(SPLIT_WORTH, "By agreed worth"), (SPLIT_RATING, "By contribution rating")]
    split_mode = models.CharField(max_length=8, choices=SPLIT_CHOICES, default=SPLIT_WORTH)
    # What the ratings were AT RELEASE, and why the split came out as it did.
    # Frozen deliberately: a live split means your cut changes after you agreed
    # to it, and money that moves under you is not a deal.
    split_snapshot = models.JSONField(default=dict, blank=True)
    # The skill contract (skillsplit.py): [{skill, username, pct}], signed by everyone accepting the deal.
    skill_split = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    auto_release_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"CollabDeal<{self.id}> {self.status} {self.title}"

    def payers(self):
        return [p for p in self.participants if int(p.get("pays_cents") or 0) > 0]

    def all_funded(self):
        return all(p.get("funded") for p in self.payers())


# ---- VenueZ — CollabZ that happens in a room ------------------------------
# CollabZ is work sent back and forth; VenueZ is the same deal when the people
# are in the same place. It reuses CollabDeal for the money rather than
# growing a second escrow, because two ways to hold somebody's cash is one
# more than anybody can audit.
#
# ONE RULE decides which way the money goes, and it reads the same in both
# directions: **whoever RECEIVES the skill pays for it, and the price comes
# from whoever PROVIDES it.**
#
#   performance — the visitor came to see the host, so the visitor pays, and
#                 the rate is the HOST's own PersonaZ price.
#   session  🤝 — the host wanted the room full of players, so the host pays,
#                 and the rate is the VISITOR's own PersonaZ price.
#   free        — nobody pays. It is still a booking, because who is coming
#                 and whether the host said yes are the parts that matter
#                 when strangers are meeting at an address.
#
# The rate is always the PROVIDER's own number, never typed by the other side
# into a form — the same reason post_cost_cents prices a post from the
# member's own rates rather than from the request body.
class VenueEvent(models.Model):
    KIND_PERFORMANCE = "performance"
    KIND_SESSION = "session"
    KIND_FREE = "free"
    # A flat entry in 🍥, visitor to host. Held from the visitor when they ask
    # and paid to the host only once the event has started, so an accept-then-
    # cancel between two accounts cannot mint coins.
    KIND_SPINAZ = "spinaz"
    KIND_CHOICES = [
        (KIND_PERFORMANCE, "Performance — the visitor pays the host"),
        (KIND_SESSION, "Session — the host pays the visitor"),
        (KIND_FREE, "Free — nobody pays"),
        (KIND_SPINAZ, "SpinaZ — the visitor pays the host a flat 🍥 entry"),
    ]

    # What the room is FOR, so a lifter looking for a gym session is not
    # scrolling open mics. It changes who finds it, never how it is priced.
    CATEGORY_MUSIC = "music"
    CATEGORY_FITNESS = "fitness"
    CATEGORY_CHOICES = [(CATEGORY_MUSIC, "Music"), (CATEGORY_FITNESS, "Fitness / lifting")]

    BASIS_HOUR = "hour"
    BASIS_TOTAL = "total"
    BASIS_CHOICES = [(BASIS_HOUR, "Per hour"), (BASIS_TOTAL, "Agreed total")]

    STATUS_OPEN = "open"
    STATUS_FULL = "full"
    STATUS_CANCELLED = "cancelled"
    STATUS_DONE = "done"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"), (STATUS_FULL, "Full"),
        (STATUS_CANCELLED, "Cancelled"), (STATUS_DONE, "Done"),
    ]

    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="venue_events")
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, db_index=True)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")

    # WHERE, in two halves, and the split is a safety rule not a UI choice.
    # `area` is public — a city or a neighbourhood, enough to decide whether
    # you can get there. `address` is the doorstep and is released ONLY to a
    # visitor whose booking the host has accepted. A public address on a
    # listing that says when the owner will be out is a different product
    # from the one this is meant to be.
    area = models.CharField(max_length=120)
    address = models.CharField(max_length=300, blank=True, default="")

    starts_at = models.DateTimeField(db_index=True)
    hours = models.PositiveSmallIntegerField(default=1)
    basis = models.CharField(max_length=8, choices=BASIS_CHOICES, default=BASIS_HOUR)
    # What the provider is bringing. Priced from the PROVIDER's PersonaZ rates
    # at quote time and snapshotted onto the booking, so a rate edited after
    # somebody books cannot move the price of a booking already agreed.
    skills = models.JSONField(default=list, blank=True)
    capacity = models.PositiveSmallIntegerField(default=1)
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES,
                                default=CATEGORY_MUSIC, db_index=True)
    # The same five range gates CollabZ, BattleZ and member search use
    # (gates.py), exclusive: a set range keeps out anyone with no value for it.
    gates = models.JSONField(default=dict, blank=True)
    spinaz_price = models.PositiveIntegerField(default=0)

    # An IRL room is not a feed. A venue that serves alcohol or is otherwise
    # adults-only says so here and the booking path enforces it, rather than
    # leaving it to a line in the description that nothing reads.
    min_age = models.PositiveSmallIntegerField(default=0)
    # HealthZ: a room a host makes FOR people who share something ("Asthma", "Chronic pain"). A theme the
    # host chose to name, never a check on a visitor: anyone 18+ may come, and nothing about a visitor is
    # read or shown to the host. Setting it makes the room adults-only (venuez.FOR_CONDITION_MIN_AGE).
    for_condition = models.CharField(max_length=80, blank=True, default="")

    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_OPEN, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return f"{self.title} ({self.kind}) <{self.host}>"

    def provider_side(self):
        """Which side brings the skill being paid for: "host", "visitor", or "".

        A side rather than a user, because on a session the provider is a
        different person for every booking and the event cannot name them.
        """
        if self.kind == self.KIND_PERFORMANCE:
            return "host"
        if self.kind == self.KIND_SESSION:
            return "visitor"
        return ""

    def paid(self):
        return self.kind in (self.KIND_PERFORMANCE, self.KIND_SESSION)


class VenueBooking(models.Model):
    """One visitor at one event, and the agreement that got them in the door."""
    STATUS_REQUESTED = "requested"
    STATUS_ACCEPTED = "accepted"
    STATUS_DECLINED = "declined"
    STATUS_CANCELLED = "cancelled"
    STATUS_ATTENDED = "attended"
    STATUS_NO_SHOW = "no_show"
    STATUS_CHOICES = [
        (STATUS_REQUESTED, "Requested"), (STATUS_ACCEPTED, "Accepted"),
        (STATUS_DECLINED, "Declined"), (STATUS_CANCELLED, "Cancelled"),
        (STATUS_ATTENDED, "Attended"), (STATUS_NO_SHOW, "No show"),
    ]

    event = models.ForeignKey(VenueEvent, on_delete=models.CASCADE,
                              related_name="bookings")
    visitor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="venue_bookings")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_REQUESTED, db_index=True)

    # The quote, frozen. Both sides saw these numbers before either committed,
    # so neither a PersonaZ rate change nor an edit to the event can move what
    # was agreed — the price on the button has to be the price that is charged.
    skills = models.JSONField(default=list, blank=True)
    hours = models.PositiveSmallIntegerField(default=1)
    quoted_cents = models.PositiveIntegerField(default=0)
    payer_is_host = models.BooleanField(default=False)
    # 🍥 taken from the visitor at request and not yet anybody's; `spinaz_settled`
    # flips when it is paid to the host (event started) or refunded.
    spinaz_held = models.PositiveIntegerField(default=0)
    spinaz_settled = models.BooleanField(default=False)

    # The money lives in CollabZ's escrow, not in a second one here.
    deal = models.OneToOneField(CollabDeal, on_delete=models.SET_NULL, null=True,
                                blank=True, related_name="venue_booking")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("event", "visitor")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.visitor} @ {self.event_id} ({self.status})"


# --- Rewarded ads (AdMob SSV) & offerwall (OfferZ) grants -------------------
# One row per external reward callback, keyed by the provider's unique
# transaction id, so a replayed callback can never pay a user twice.
class RewardGrant(models.Model):
    PROVIDER_ADMOB = "admob"
    PROVIDER_OFFERZ = "offerz"
    provider = models.CharField(max_length=16)
    txn_id = models.CharField(max_length=191)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reward_grants")
    spinaz = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("provider", "txn_id")
        indexes = [models.Index(fields=["provider", "-created_at"])]


# ---- SoundCloud Engagement Rewards (likes, reposts, comments) ----------------
# Portfolio Showcase: members earn for engagement on their SoundCloud tracks.
class SoundCloudEngagement(models.Model):
    KIND_LIKE = "like"
    KIND_REPOST = "repost"
    KIND_COMMENT = "comment"
    KIND_CHOICES = [
        (KIND_LIKE, "Like"),
        (KIND_REPOST, "Repost"),
        (KIND_COMMENT, "Comment"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="soundcloud_engagements")
    track_id = models.CharField(max_length=100)  # SoundCloud track ID
    track_url = models.CharField(max_length=500)  # SoundCloud track URL
    track_title = models.CharField(max_length=500, blank=True, default="")
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    rewarded = models.BooleanField(default=False)  # Whether this engagement was rewarded
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "track_id", "kind")  # One reward per track per kind per user
        indexes = [models.Index(fields=["user", "kind", "-created_at"])]
        ordering = ("-created_at",)


# ---- ObservationZ — HabitZ 🫠 / CodeZ 🧩 / PathZ 🛤️ / MistakeZ 😢
#
# Four tabs, one shape: notice something happen, tally it, surface what repeats
# enough to matter. Building them separately would mean four slightly different
# tally semantics, the way the char limit ended up in nine places.
#
# These record what a member types and where they go, which is surveillance
# unless they asked for it. Nothing is recorded without an explicit opt-in per
# kind, and every kind can be wiped. Consent bolted on afterwards leaves you
# holding data you were never allowed to keep.
OBS_HABIT, OBS_CODE, OBS_PATH, OBS_MISTAKE, OBS_COACH = "habit", "code", "path", "mistake", "coach"
OBSERVATION_KINDS = [
    (OBS_HABIT, "HabitZ"), (OBS_CODE, "CodeZ"),
    (OBS_PATH, "PathZ"), (OBS_MISTAKE, "MistakeZ"),
    (OBS_COACH, "CoachZ Feedback"),
]


class ObservationConsent(models.Model):
    """Per-kind opt-in. Absent means off — never on by default."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="observation_consents")
    kind = models.CharField(max_length=12, choices=OBSERVATION_KINDS)
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "kind")


class Observation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="observations")
    kind = models.CharField(max_length=12, choices=OBSERVATION_KINDS, db_index=True)
    # Stable identity of the thing repeating — a slug, a route, an error code.
    key = models.CharField(max_length=160)
    # What to show a human. The key is for matching, this is for reading.
    label = models.CharField(max_length=200, blank=True, default="")
    # Cross-pollination: nothing is a dead end. Whatever noticed this records
    # WHERE it happened, so the row can open in that app to be edited or
    # analysed rather than being a fact you can only read.
    app_key = models.CharField(max_length=32, blank=True, default="")
    target = models.CharField(max_length=160, blank=True, default="")
    count = models.PositiveIntegerField(default=0)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)
    # Member said "this isn't a habit" — kept so it stops being re-surfaced,
    # rather than deleted and immediately re-learned.
    dismissed = models.BooleanField(default=False, db_index=True)

    class Meta:
        unique_together = ("user", "kind", "key")
        ordering = ["-count", "-last_seen"]

    def __str__(self):
        return f"{self.kind}:{self.key} x{self.count}"


def observing(user, kind):
    """Whether this member asked to be observed for this kind. Default: no."""
    if not user or not getattr(user, "is_authenticated", True):
        return False
    c = ObservationConsent.objects.filter(user=user, kind=kind).first()
    return bool(c and c.enabled)


def record_observation(user, kind, key, label="", app_key="", target=""):
    """Tally one occurrence. Silent no-op without consent.

    Best-effort: noticing a habit must never be the reason the thing the member
    was actually doing fails.
    """
    key = str(key or "").strip()[:160]
    if not key or not observing(user, kind):
        return None
    try:
        obs, made = Observation.objects.get_or_create(
            user=user, kind=kind, key=key,
            defaults={"label": str(label or key)[:200], "count": 0,
                      "app_key": str(app_key or "")[:32], "target": str(target or "")[:160]},
        )
        obs.count = (obs.count or 0) + 1
        if label and not obs.label:
            obs.label = str(label)[:200]
        if app_key and not obs.app_key:
            obs.app_key = str(app_key)[:32]
        if target and not obs.target:
            obs.target = str(target)[:160]
        obs.save(update_fields=["count", "label", "app_key", "target", "last_seen"])
        return obs
    except Exception:  # pragma: no cover - never break the caller
        return None


# How many repeats before it is worth telling somebody about. Twice is a
# coincidence; this is the line where "you keep doing this" stops being noise.
SIGNIFICANT_AT = 3


# ---- Trial Boss Take (no account required) ----
#
# A stranger records one take, gets it scored, and is handed a token. Signing up
# with that token attaches the take to the new account, so the trial is not a
# dead end — the thing they made in the door opens inside SingZ/RapZ.
#
# It costs real money to run (Gemini), and an unauthenticated endpoint that
# spends money is a bill anybody with curl can run up. Hence the caps below.
#
# The SIZE cap was 8MB, which predated the coach learning to upload a take to
# the Files API instead of base64ing it into the request. `score_take` picks
# that path by size and says so in its own comment — "the trial door gets the
# same lift for free" — so 8 stopped being a transport limit a while ago and
# has just been a stale number since.
#
# It is 300 now because that is the FREE tier's own `upload_mb`. The trial is
# supposed to be the product, and a door that refuses a take the free account
# it is advertising would have accepted is a lie about the product — somebody
# gets told their 47MB verse is too big, signs up, and finds out it never was.
#
# The real abuse control is TRIAL_PER_IP_HOURS below, which caps the COUNT;
# size only decides how big one already-rate-limited take may be. Env-tunable
# so it can be dialled down in a hurry without a deploy.
TRIAL_MAX_MB = int(os.environ.get("TRIAL_MAX_MB", "300"))
TRIAL_PER_IP_HOURS = 24          # the window both ceilings below are measured over
TRIAL_CLAIM_DAYS = 30            # a token stays claimable this long

# An IP address is not a person, and keying "one free take" on one was wrong in
# BOTH directions at once.
#
# Against an honest visitor it was far too tight. Mobile carriers run CGNAT: a
# single IPv4 address fronts thousands of subscribers, so the first person on
# that carrier to try the door spent the free take for everybody behind it —
# and the rest were told "You've had your free take for today" about a take
# they never had. The trial is the one screen a stranger ever sees, and most
# strangers arrive on a phone.
#
# Against an abuser it did nothing at all. `client_ip` reads X-Forwarded-For,
# which a client can simply set, so one header bypassed the whole thing. A
# control that stops the people it is not aimed at and not the ones it is, is
# not a control.
#
# So the count is keyed per BROWSER now (`anon_id`, the same localStorage UUID
# the funnel uses), and the IP keeps a much looser ceiling as a backstop. The
# thing that actually caps the money has always been `trial_daily_cap()`, which
# refuses rather than overspends — the per-IP rule was never what stood between
# us and a bill, it just read like it.
# TWO, on purpose (Corey, after zero joins from a month of trials): the coach's value is the
# number MOVING, and a visitor with one take never sees it move — they are asked to join before
# they have felt the thing an account is for. The second take answers with the change since the
# first (`previous` / `change` on the trial response). The money is still capped by
# `trial_daily_cap()`, which refuses rather than overspends; this only spends more of it on the
# visitors who came back for a second go, which are exactly the ones worth spending it on.
TRIAL_PER_BROWSER = int(os.environ.get("TRIAL_PER_BROWSER", "2"))
# Sized for a shared carrier address, not for one machine. Well under the
# global daily cap on purpose: one address may never spend the whole day.
TRIAL_PER_IP = int(os.environ.get("TRIAL_PER_IP", "25"))


def trial_daily_cap():
    """Global ceiling on trial takes per day. Tunable without a deploy."""
    import os
    try:
        return max(0, int(os.environ.get("TRIAL_TAKES_PER_DAY", "200")))
    except (TypeError, ValueError):
        return 200


class TrialTake(models.Model):
    """One Boss Take scored for somebody who has no account yet."""
    token = models.CharField(max_length=64, unique=True, db_index=True)
    app_key = models.CharField(max_length=32, default="singz")
    ip = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # The browser that took it — the same localStorage UUID the funnel keys on,
    # and the honest unit for "one free take each". Blank for takes written
    # before this column existed, and blank whenever storage is unreadable
    # (private mode), which is why the IP ceiling stays as a backstop rather
    # than being replaced by this.
    anon_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # Did the coach actually return a number?
    #
    # A take can come back "unscorable" — the model listened and there was no
    # performance in the file (silence, room noise, the wrong upload). That
    # cost us a model call, so it counts against the address and the global
    # ceiling, but it must NOT count as the visitor's free take: they spent a
    # performance and got no score, and `trial.py` already says the rule one
    # function away — "a take the coach couldn't read doesn't burn the
    # visitor's one free run". An unscorable take is one the coach couldn't
    # read; it just fails a layer later, which is invisible from the outside.
    #
    # Defaults True so every row written before this column existed keeps
    # counting, because every one of them was scored.
    scored = models.BooleanField(default=True, db_index=True)
    result = models.JSONField(default=dict, blank=True)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        null=True, blank=True, related_name="trial_takes",
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.app_key} trial {self.token[:8]}"


class RetakeReminder(models.Model):
    """A trial visitor asked us to email them their score and remind them to
    send another take.

    The trial used to end the relationship at the score: no account, no email,
    so a stranger who scored once was gone for good. The coach's real value is
    the DIFFERENCE between two takes, which needs a second visit by definition,
    and nothing here could produce one. See `retake.py`.

    The schedule is fixed and stated before they type an address: the score
    now, a reminder on day 3, one on day 7, then nothing. `stage` is how far
    along it is, and counts from `armed_at` — the LATEST take, so somebody who
    came back on day 2 is not told on day 3 to do what they just did.

    This is the one trial table that holds PII, and it holds it because the
    visitor typed it into a field that says what it is for. It is never joined
    to FunnelEvent.
    """
    STAGE_SCORE, STAGE_DAY3, STAGE_DAY7 = 1, 2, 3

    email = models.EmailField(max_length=254, db_index=True)
    app_key = models.CharField(max_length=32, default="singz")
    trial_take = models.ForeignKey(TrialTake, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="reminders")
    # The browser that asked, so its next scored take re-arms the schedule.
    anon_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # Signs the stop link. Not the claim token: that one keeps a take, and a
    # forwarded email must not be able to claim somebody's take.
    token = models.CharField(max_length=64, unique=True, db_index=True)
    stage = models.PositiveSmallIntegerField(default=0)
    armed_at = models.DateTimeField(default=timezone.now)
    failures = models.PositiveSmallIntegerField(default=0)
    # "unsubscribed", "joined" or "failed". Null while it is live.
    stopped_at = models.DateTimeField(null=True, blank=True)
    stop_reason = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"retake {self.app_key} stage {self.stage}"


def claim_trial_take(user, token):
    """Attach a trial take to a brand-new account. Returns it, or None.

    Idempotent and best-effort: a bad or expired token must never be the reason
    a registration fails.
    """
    from datetime import timedelta
    token = str(token or "").strip()[:64]
    if not token:
        return None
    cutoff = timezone.now() - timedelta(days=TRIAL_CLAIM_DAYS)
    take = TrialTake.objects.filter(
        token=token, claimed_by__isnull=True, created_at__gte=cutoff
    ).first()
    if not take:
        return None
    take.claimed_by = user
    take.claimed_at = timezone.now()
    take.save(update_fields=["claimed_by", "claimed_at"])
    if take.app_key == "bodiez":
        _claim_bodiez_trial(user, take)
    elif take.scored:
        _claim_coached_trial(user, take)
    return take


def _claim_coached_trial(user, take):
    """A scored trial take becomes the first row of the member's coach history.

    The docstring below used to say the history "reads it back" through `claimed_by`;
    nothing did, so the take somebody signed up to keep was never shown to them again.
    It goes through `takescorez.record`, the same writer a member's own take uses, dated
    when it was actually performed. Best-effort, like the rest of the claim.
    """
    try:
        from .instruments import INSTRUMENTS
        if take.app_key not in INSTRUMENTS:
            return None
        ref = f"trial:{take.pk}"
        if TakeScore.objects.filter(user=user, ref=ref).exists():
            return None                     # already in their history: a re-run adds nothing
        from .takescorez import record
        row = record(user, take.app_key, take.result or {}, source="trial", ref=ref)
        if row:
            TakeScore.objects.filter(pk=row.pk).update(created_at=take.created_at)
            # The take's XP lands with it, once (the ref check above stops a re-run), so a
            # new member's first level-up is something they already did.
            try:
                from apps.skillz.models import TrainingProfile
                from .vocalcoach import coach_xp_base
                r = take.result or {}
                prof, _ = TrainingProfile.objects.get_or_create(user=user, app_key=take.app_key)
                prof.add_xp(coach_xp_base(r.get("score_exact", r.get("score"))))
                prof.save(update_fields=["xp"])
            except Exception:                               # pragma: no cover
                pass
        return row
    except Exception:                                       # pragma: no cover
        return None


def backfill_trial_history(write=False):
    """Every take claimed before `_claim_coached_trial` existed, put into its owner's history.

    Returns the takes that were (or, dry, would be) written. Safe to run any number of
    times: a take whose `trial:<pk>` row exists is skipped, so a second run writes nothing.
    """
    from .instruments import INSTRUMENTS
    owed = []
    for take in (TrialTake.objects.filter(claimed_by__isnull=False, scored=True, app_key__in=list(INSTRUMENTS))
                 .select_related("claimed_by").order_by("pk")):
        if TakeScore.objects.filter(user=take.claimed_by, ref=f"trial:{take.pk}").exists():
            continue
        if write and _claim_coached_trial(take.claimed_by, take) is None:
            continue
        owed.append(take)
    return owed


def _claim_bodiez_trial(user, take):
    """The exercise a BodieZ trial visitor picked becomes a real routine on
    their new account, in Inbox where every hand-built routine starts.

    A coached take's claim writes a row into the member's coach history
    (`_claim_coached_trial`). BodieZ
    has no equivalent history row for one arithmetic set, so the thing worth
    keeping is what they were BUILDING: the exercise, reps and weight they
    picked stop being a page that vanishes with the tab and become the first
    row of a real routine, editable in the Scheduler's own designer like any
    other. Best-effort and silent on a malformed `result` — a trial claim
    must never be the reason a registration fails.
    """
    result = take.result or {}
    exercise_id = (result.get("exercise") or {}).get("id")
    if not exercise_id:
        return
    BodieZRoutine.objects.create(
        user=user, title="From your BodieZ trial", bucket="inbox",
        exercises=[{
            "exercise_id": exercise_id, "order": 0, "sets": 3,
            "reps": result.get("reps"), "weight_kg": result.get("weight_kg"),
        }],
    )


# ---- PlaylistZ ----
#
# A playlist mixes what lives HERE with what lives everywhere else: a member's
# Music ConnectZ posts sitting in the same running order as their Spotify,
# YouTube, SoundCloud and Bandcamp links. That mix is the point. A member's work
# is scattered across half a dozen distributors and no single page has ever been
# able to say "this is the set, in this order" without picking one platform and
# abandoning the rest.
#
# Every row knows where it came from and where it opens, so a playlist is a
# junction rather than a terminus: a post row opens the post, a link row opens
# the distributor AND tallies through the same LinkCounter a profile link does.
PLAYLIST_MAX_ITEMS = 200

# Host → provider key. Matched on the registrable suffix, so
# `open.spotify.com` and `play.spotify.com` are both spotify.
LINK_PROVIDERS = [
    ("spotify.com", "spotify"),
    ("youtube.com", "youtube"),
    ("youtu.be", "youtube"),
    ("music.apple.com", "apple"),
    ("apple.com", "apple"),
    ("soundcloud.com", "soundcloud"),
    ("bandcamp.com", "bandcamp"),
    ("tidal.com", "tidal"),
    ("deezer.com", "deezer"),
    ("audiomack.com", "audiomack"),
    ("music.amazon.com", "amazon"),
    ("pandora.com", "pandora"),
    ("audius.co", "audius"),
    ("mixcloud.com", "mixcloud"),
    ("bandlab.com", "bandlab"),
    ("distrokid.com", "distrokid"),
    ("tiktok.com", "tiktok"),
    ("instagram.com", "instagram"),
]


def link_provider(url):
    """Which distributor a URL points at, or "" when it's nobody we know.

    An unknown host is still a perfectly good playlist row — it just renders
    without a badge. Guessing a provider we can't identify would be worse than
    saying nothing.
    """
    from urllib.parse import urlparse
    try:
        host = (urlparse(str(url or "")).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    for suffix, key in LINK_PROVIDERS:
        if host == suffix or host.endswith("." + suffix):
            return key
    return ""


class Playlist(models.Model):
    """An ordered set that may mix Music ConnectZ posts and outside links."""
    VIS_CHOICES = [("public", "Public"), ("restricted", "Restricted"), ("private", "Private")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="playlists")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    cover_url = models.CharField(max_length=600, blank=True, default="")
    visibility = models.CharField(max_length=12, choices=VIS_CHOICES, default="public")
    announced = models.BooleanField(default=False)       # members were told about it, once (playlistz.announce_once)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return self.title

    @property
    def item_key(self):
        """The id RateZ / comments / reactions already key off. A playlist gets
        ratings and a comment thread for free by reusing SocialView's item
        space rather than growing a second one beside it."""
        return f"playlist:{self.id}"


class PlaylistItem(models.Model):
    KIND_POST, KIND_LINK = "post", "link"
    KIND_CHOICES = [(KIND_POST, "Music ConnectZ post"), (KIND_LINK, "Outside link")]

    playlist = models.ForeignKey(Playlist, on_delete=models.CASCADE, related_name="items")
    position = models.PositiveIntegerField(default=0)
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, default=KIND_LINK)
    # SET_NULL, not CASCADE: a deleted post should leave a gap the owner can see
    # and remove, not silently reshuffle a set list they curated.
    post = models.ForeignKey(Post, on_delete=models.SET_NULL, null=True, blank=True, related_name="playlist_items")
    url = models.CharField(max_length=600, blank=True, default="")
    provider = models.CharField(max_length=24, blank=True, default="")
    title = models.CharField(max_length=200, blank=True, default="")
    artist = models.CharField(max_length=160, blank=True, default="")
    # Who put it in. On a collaborative list this decides two things: whose
    # reach an outside link's clicks feed, and who is allowed to take it back
    # out. Null on rows added before playlists were collaborative.
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="playlist_rows")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "id")

    def __str__(self):
        return self.title or self.url or f"item {self.pk}"


class PlaylistCollaborator(models.Model):
    """Someone the owner let add to their playlist.

    Invite-only, deliberately. An open playlist anybody can append to is a spam
    target with the owner's name on it.
    """
    playlist = models.ForeignKey(Playlist, on_delete=models.CASCADE, related_name="collaborators")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="playlist_seats")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="playlist_invites_sent")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("playlist", "user")
        ordering = ("added_at",)


class PlaylistSave(models.Model):
    """Somebody else's playlist, kept to come back to. Private to whoever kept it; only the number is shown."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_playlists")
    playlist = models.ForeignKey(Playlist, on_delete=models.CASCADE, related_name="saves")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "playlist")


def can_add_to_playlist(pl, user):
    """Owner or invited collaborator."""
    if not user or not user.is_authenticated:
        return False
    if pl.owner_id == user.id:
        return True
    return PlaylistCollaborator.objects.filter(playlist=pl, user=user).exists()


# ---- KeyConnectZ ----
#
# The keyboard. Two halves, gated differently on purpose:
#
#   * The WALLPAPER is Premium. It is decoration — pure want, no utility lost
#     by not having it — which makes it exactly the right thing to sell.
#   * TRANSLATE is free for every member, in any direction. Being understood is
#     not a luxury. A Free member typing to somebody in another language is the
#     single most useful thing this keyboard does, and charging for it would
#     price the app out of the rooms it exists to open.
#
# Free doesn't mean uncapped: it runs a real model and an unmetered LLM call is
# a bill anybody can run up. The cap is per member per day and is published by
# the API before anyone types, not discovered by hitting it.
KEY_WALLPAPER_MAX_MB = 8
KEY_TRANSLATE_DAILY_CHARS = 20_000       # per member, per day — ~40 messages
KEY_TRANSLATE_MAX_CHARS = 2_000          # per single translation


class KeyboardSkin(models.Model):
    """A member's KeyConnectZ look. One row per member."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="keyboard_skin")
    wallpaper = models.ImageField(upload_to="keyboards/", blank=True, null=True)
    # Falls back to a flat colour when there's no wallpaper, so a Free member
    # still gets a keyboard that looks like a choice rather than a default.
    accent = models.CharField(max_length=9, blank=True, default="")     # #rrggbb
    key_opacity = models.PositiveSmallIntegerField(default=85)          # 0-100
    dark_keys = models.BooleanField(default=True)
    # Last language pair used, so the keyboard opens where it was left.
    source_lang = models.CharField(max_length=12, blank=True, default="auto")
    target_lang = models.CharField(max_length=12, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


def keyboard_skin_for(user):
    return KeyboardSkin.objects.get_or_create(user=user)[0]


class KeyTranslation(models.Model):
    """One translation run, for the daily allowance and for LogZ-style honesty
    about what the keyboard has been doing."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="key_translations")
    source_lang = models.CharField(max_length=12, blank=True, default="")
    target_lang = models.CharField(max_length=12, blank=True, default="")
    chars = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


def key_translate_used_today(user):
    """Characters translated in the last 24h."""
    from datetime import timedelta
    rows = KeyTranslation.objects.filter(
        user=user, created_at__gte=timezone.now() - timedelta(hours=24))
    return sum(rows.values_list("chars", flat=True))


def key_translate_state(user):
    """(used, cap, remaining) — published BEFORE anyone types, not on refusal.

    `cap` and `remaining` come back as None for a member whose badges lift the
    cap. None rather than a very large number on purpose: a screen that reads
    the number would print "999,999,999 characters left", which is a limit
    nobody set pretending to be one somebody did.
    """
    used = key_translate_used_today(user)
    if badge_effects(user).get("translate_uncapped"):
        return used, None, None
    return used, KEY_TRANSLATE_DAILY_CHARS, max(0, KEY_TRANSLATE_DAILY_CHARS - used)


class KeyVoiceUse(models.Model):
    """One voice run — a clip transcribed, or text read aloud by the server.

    Same job `KeyTranslation` does for translate: the daily allowance, and an
    honest record of what the keyboard has been doing. `units` is clips for
    "transcribe" and characters for "speak", because that is the unit each
    action comes in — you speak in clips and you read text, and one unit
    pretending to cover both would be a number nobody could check.

    The DEVICE voice is never recorded here. It costs us nothing, so metering
    it would be counting something we do not pay for in order to charge for it.
    """
    KIND_TRANSCRIBE = "transcribe"
    KIND_SPEAK = "speak"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="key_voice_uses")
    kind = models.CharField(max_length=12)
    lang = models.CharField(max_length=12, blank=True, default="")
    units = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "kind", "created_at"])]


def key_voice_state(user, kind):
    """(used, cap, remaining) for one voice action — published BEFORE the button.

    A rolling 24 hours, like translate, so nobody's allowance resets at a
    timezone they did not pick.
    """
    from datetime import timedelta

    from .catalog import key_voice_limits

    rows = KeyVoiceUse.objects.filter(
        user=user, kind=kind, created_at__gte=timezone.now() - timedelta(hours=24))
    used = sum(rows.values_list("units", flat=True))
    limits = key_voice_limits(membership_for(user).tier)
    cap = limits["clips"] if kind == KeyVoiceUse.KIND_TRANSCRIBE else limits["chars"]
    return used, cap, max(0, cap - used)


class CoachVoiceUse(models.Model):
    """One Boss Take read aloud — characters spoken, for the daily allowance.

    Deliberately its own table rather than folded into KeyVoiceUse: choosing
    WHICH voice reads it back is a dimension KeyConnectZ's single-voice
    "speak" never had, and coupling the two features' budgets would mean
    using one quietly ate into the other's allowance, with nothing on screen
    explaining why.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="coach_voice_uses")
    chars = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "created_at"])]


def coach_voice_state(user):
    """(used, cap, remaining) for coach playback — a rolling 24 hours, same
    shape as `key_voice_state`."""
    from datetime import timedelta

    from .catalog import COACH_SPEAK_DAILY_CHARS

    rows = CoachVoiceUse.objects.filter(
        user=user, created_at__gte=timezone.now() - timedelta(hours=24))
    used = sum(rows.values_list("chars", flat=True))
    cap = COACH_SPEAK_DAILY_CHARS.get(membership_for(user).tier, COACH_SPEAK_DAILY_CHARS[TIER_FREE])
    return used, cap, max(0, cap - used)


# ---- BattleZ ----
#
# BattleZ has been named in the app since the tab bar was written and has never
# had a single row behind it — so "BattleZ carries the range gates" was a
# promise with nothing to enforce. This is the smallest honest version: a
# challenge that carries the work in the PostZ format, gates who may enter, and
# is judged by the same RateZ item space everything else is judged by.
# A contestant needs a real number of judges before a win means anything. Same
# figure as the CollabZ rating split — three is where "somebody liked it" turns
# into "people thought so".
BATTLE_MIN_RATINGS = 3
BATTLE_WINDOW_HOURS = 48


class Battle(models.Model):
    # 1v1 is the shape people actually mean by a battle: you name somebody, they
    # accept, you both put a take up, the room decides. `open` is the
    # host-a-challenge variant where anyone may enter.
    MODE_1V1, MODE_OPEN = "1v1", "open"
    MODE_CHOICES = [(MODE_1V1, "1v1"), (MODE_OPEN, "Open challenge")]

    STATUS_PENDING = "pending"      # challenged, not answered
    STATUS_OPEN = "open"            # live — takes and ratings accepted
    STATUS_DECLINED = "declined"
    STATUS_SETTLED = "settled"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"), (STATUS_OPEN, "Open"),
        (STATUS_DECLINED, "Declined"), (STATUS_SETTLED, "Settled"),
        (STATUS_CLOSED, "Closed"),
    ]

    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="battles")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    # The work, same shape as a post.
    media_type = models.CharField(max_length=24, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")
    image_url = models.CharField(max_length=500, blank=True, default="")
    lyrics = models.TextField(blank=True, default="")
    genre = models.CharField(max_length=40, blank=True, default="")
    # FriendZ pairs who became PartnerZ❤️ when this battle settled.
    partnered = models.JSONField(default=list, blank=True)
    # The same five exclusive ranges search and VenueZ use. One spec, so what a
    # host advertises and what the door enforces cannot diverge.
    gates = models.JSONField(default=dict, blank=True)
    entry_spinaz = models.PositiveIntegerField(default=0)
    # Defaults to OPEN: a battle created without an opponent has nobody to
    # face, and calling that a 1v1 is a state that should not exist. The
    # challenge endpoint sets 1v1 explicitly, alongside the opponent.
    mode = models.CharField(max_length=8, choices=MODE_CHOICES, default=MODE_OPEN)
    kind = models.CharField(max_length=16, blank=True, default="1v1")   # 1v1 | freestyle | cypher
    # Where the call-out came from, in the shared item space ("post:123"), so
    # a challenge made from a PostZ post can open that post again. Blank for a
    # challenge that was just aimed at a username.
    source_item = models.CharField(max_length=40, blank=True, default="")
    # A shared instrumental: both contestants put their OWN track over this one
    # beat, so the two scores are measured on the same ground. Blank = each
    # side brings their own. Entries stay separate rows; only the beat is shared.
    instrumental_url = models.CharField(max_length=500, blank=True, default="")
    instrumental_title = models.CharField(max_length=160, blank=True, default="")

    # 1v1 only. Null on an open challenge.
    opponent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 null=True, blank=True, related_name="battles_faced")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_OPEN)
    accepted_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    winner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               null=True, blank=True, related_name="battles_won")
    settled_at = models.DateTimeField(null=True, blank=True)
    # Unused since betting closed (0362); always 0.
    held_wager_spinaz = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    @property
    def item_key(self):
        return f"battle:{self.id}"

    @property
    def contestants(self):
        """The two people whose work is being judged. Nobody else may wager."""
        return [u for u in (self.host, self.opponent) if u]


class BattleWager(models.Model):
    """History only: betting on battles is closed and nothing creates these any more.

    Migration 0362 gave every open stake back (`amount` 0, `paid_out` the sum returned). The rows stay
    because they are members' records of what moved.
    """
    SIDE_HOST, SIDE_OPPONENT = "host", "opponent"
    SIDE_CHOICES = [(SIDE_HOST, "Host"), (SIDE_OPPONENT, "Opponent")]

    battle = models.ForeignKey(Battle, on_delete=models.CASCADE, related_name="wagers")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="battle_wagers")
    side = models.CharField(max_length=8, choices=SIDE_CHOICES)
    amount = models.PositiveIntegerField(default=0)
    paid_out = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # One wager per person per battle. Letting somebody stack both sides
        # turns a bet into a no-op with extra steps.
        unique_together = ("battle", "user")
        ordering = ("created_at",)


class MoneyBattleVote(models.Model):
    """History only: the vote on real-money battles, closed when betting was."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="money_battle_vote")
    created_at = models.DateTimeField(auto_now_add=True)


class BattleEntry(models.Model):
    """One member's answer to the challenge — again in the PostZ format."""
    battle = models.ForeignKey(Battle, on_delete=models.CASCADE, related_name="entries")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="battle_entries")
    title = models.CharField(max_length=160, blank=True, default="")
    media_type = models.CharField(max_length=24, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")
    image_url = models.CharField(max_length=500, blank=True, default="")
    lyrics = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("battle", "user")
        ordering = ("created_at",)

    @property
    def item_key(self):
        return f"battle:{self.battle_id}:entry:{self.id}"


class ChallengeFilter(models.Model):
    """What a defender is willing to be challenged to — their ChallengeZ filters.

    A filter is a door, not a score: it decides who may CALL YOU OUT and changes
    nothing about how anyone is rated. The ranges are the same five exclusive
    ranges search and VenueZ use (`gates`), applied to the challenger, so there
    is one spec for "who may" across the app. Empty everywhere means open to
    everybody, which is also what a member with no row at all gets.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="challenge_filter")
    # Not taking challenges at all right now. Kept apart from the other filters
    # so turning it off and on again never loses the rest.
    paused = models.BooleanField(default=False)
    # Genres this member will be called out in. Empty = any.
    genres = models.JSONField(default=list, blank=True)
    # Ranges the CHALLENGER must be inside (rating, price, attract, age, km).
    gates = models.JSONField(default=dict, blank=True)
    # People who may not challenge this member, without being blocked outright.
    muted = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    # A challenge that clears every filter above opens straight away instead of
    # waiting for an answer. Off by default: accepting is a commitment.
    auto_accept = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


# ---- OCC: TaskZ ----
#
# The spec's own priority: "prioritize git integration synchronous with taskz
# because git integration becomes a task". So a git action is not a side
# channel — it is a TaskZ row like any other, with the same status, the same
# live updates, and the same undo window. One list, one truth about what OCC
# is doing to your code.
OCC_UNDO_SECONDS = {TIER_FREE: 4 * 60, TIER_PREMIUM: 40 * 60,
                    TIER_STATZ: 4 * 3600, TIER_DEBUG: 10 ** 9}


def occ_undo_window(tier):
    """How long a task stays undoable. Deliberately the same ladder as the edit
    window — "how long can I take it back" should not mean two different things
    in two parts of the same app."""
    return OCC_UNDO_SECONDS.get(tier, OCC_UNDO_SECONDS[TIER_FREE])


class OccTask(models.Model):
    """One thing OCC has been asked to do."""
    STATUS_SUGGESTED = "suggested"   # SuggestionZ proposed it; not started
    STATUS_QUEUED = "queued"
    STATUS_RUNNING = "running"
    STATUS_DONE = "done"
    STATUS_FAILED = "failed"
    STATUS_UNDONE = "undone"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_SUGGESTED, "Suggested"), (STATUS_QUEUED, "Queued"),
        (STATUS_RUNNING, "Running"), (STATUS_DONE, "Done"),
        (STATUS_FAILED, "Failed"), (STATUS_UNDONE, "Undone"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    KIND_EDIT, KIND_GIT, KIND_BUILD, KIND_EXPORT, KIND_OTHER = (
        "edit", "git", "build", "export", "other")
    KIND_CHOICES = [(KIND_EDIT, "Edit"), (KIND_GIT, "Git"), (KIND_BUILD, "Build"),
                    (KIND_EXPORT, "Export"), (KIND_OTHER, "Other")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="occ_tasks")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, default=KIND_OTHER)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    # SuggestionZ must explain itself before anything runs — the spec is explicit
    # that "what, why and how must be explained to the user". A suggestion
    # missing any of the three is refused rather than shown half-argued.
    what = models.TextField(blank=True, default="")
    why = models.TextField(blank=True, default="")
    how = models.TextField(blank=True, default="")
    progress = models.PositiveSmallIntegerField(default=0)      # 0-100
    eta_seconds = models.PositiveIntegerField(default=0)
    detail = models.TextField(blank=True, default="")
    # Git, when this task IS a git action.
    git_repo = models.CharField(max_length=200, blank=True, default="")
    git_branch = models.CharField(max_length=120, blank=True, default="")
    git_ref = models.CharField(max_length=80, blank=True, default="")    # commit sha
    # Enough to put back what was changed. Without it "undo" is a button that
    # lies, so a task that can't describe its own reversal says undoable=False.
    undo_payload = models.JSONField(default=dict, blank=True)
    automated = models.BooleanField(default=False)   # ran with no confirmation
    # Sandbox seconds this task actually consumed. Kept on the task rather than
    # in a second table because a run IS a task — the spec's own rule is one
    # list and one truth — and the daily ceiling is summed from here.
    run_seconds = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def undo_deadline(self, tier):
        base = self.finished_at or self.created_at
        from datetime import timedelta
        return base + timedelta(seconds=occ_undo_window(tier))

    def can_undo(self, tier):
        if self.status != self.STATUS_DONE or not self.undo_payload:
            return False
        return timezone.now() <= self.undo_deadline(tier)


class OccSettings(models.Model):
    """The two toggles the spec puts front and centre, per member."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="occ_settings")
    # AutomationZ runs without asking. It is StatZ-gated and OFF by default —
    # a setting that acts on your code unasked is not one to inherit silently.
    automation = models.BooleanField(default=False)
    suggestionz = models.BooleanField(default=True)
    pinned_tabs = models.JSONField(default=list, blank=True)   # Pick ConnectZ
    updated_at = models.DateTimeField(auto_now=True)


def occ_settings_for(user):
    return OccSettings.objects.get_or_create(user=user)[0]


RATING_KINDS = [
    {"key": "post", "name": "Post rating", "of": "the work",
     "scale": "1-10", "how": "given directly on a post",
     "desc": "What people thought of this piece of work."},
    {"key": "skill", "name": "Skill rating", "of": "a skill you used",
     "scale": "1-10", "how": "derived from the posts that used it",
     "desc": "Nobody rates a skill directly. Rating a post rates every skill "
             "that went into it, for the person who brought it."},
    {"key": "contribution", "name": "Contribution rating", "of": "your part of a deal",
     "scale": "1-10", "how": "given on a CollabZ deal, by people not on it",
     "desc": "What the room thought each collaborator did — and what re-cuts "
             "the split when a deal pays on rating."},
    {"key": "overall", "name": "Overall rating", "of": "you",
     "scale": "1-10", "how": "given directly on a profile",
     "desc": "The member, not any one thing they made."},
    {"key": "attractiveness", "name": "Attractiveness", "of": "you",
     "scale": "1-10", "how": "given directly on a profile or a face",
     "desc": "Kept apart from everything else on purpose — it is not a "
             "judgement of anybody's work."},
]


# ---- BadgeZ ----
#
# A badge that only looks nice is a sticker. Every one of these changes a number
# the member can point at, and every effect is READ by the system it affects
# rather than described in copy nobody enforces.
#
# `check` is what makes a badge earned rather than claimed: it reads evidence
# already in the database. A badge with no check is `gifted` and says so.
from .catalog import FOUNDING_LIMIT as FOUNDING_SEATS   # one seat count, not two

# The most Energy any stack of badges can earn. Multipliers compound, so
# without this the ceiling is whatever badges happen to exist rather than
# something anybody chose. Today's maximum is 2 x 1.25 x 2 = 5.0, so this
# binds — which is the point of setting it before it's an accident.
MAX_ENERGY_MULTIPLIER = 3.0


def _post_rating_median(user):
    """The median of what this member's own posts scored. None if unrated."""
    keys = [f"post:{pid}" for pid in
            Post.objects.filter(author=user).values_list("id", flat=True)[:200]]
    scores = list(ItemRating.objects.filter(item_id__in=keys)
                  .values_list("score", flat=True))
    return _median(scores)


def _rated_posts(user):
    keys = [f"post:{pid}" for pid in
            Post.objects.filter(author=user).values_list("id", flat=True)[:200]]
    return ItemRating.objects.filter(item_id__in=keys).values("item_id").distinct().count()


def _shipped_collabs(user):
    return Post.objects.filter(contributor_rows__user=user).count()


def _ratings_given(user):
    return ItemRating.objects.filter(user=user).count()


def _verified_sources(user):
    p = getattr(user, "mcz_profile", None)
    return sum(1 for l in (getattr(p, "links", None) or [])
               if isinstance(l, dict) and l.get("verified"))


def _clean_deals(user):
    """Deals released with this member on them, and never disputed."""
    done = CollabDeal.objects.filter(status=CollabDeal.STATUS_RELEASED)
    n = 0
    for d in done[:500]:
        if any(p.get("username") == user.username for p in (d.participants or [])):
            n += 1
    disputed = CollabDeal.objects.filter(status=CollabDeal.STATUS_DISPUTED)
    for d in disputed[:500]:
        if any(p.get("username") == user.username for p in (d.participants or [])):
            return 0        # one open dispute and the badge isn't yours yet
    return n


def _funded_clean_deals(user):
    """Deals this member PUT MONEY INTO that released without a dispute.

    Deliberately narrower than `_clean_deals`: being credited on a deal and
    bankrolling one are different acts, and this badge is for the second. The
    `funded` flag survives release and is cleared by `refund_deal`, so a
    refunded deal never counts — money that came back was never spent.
    """
    n = 0
    for d in CollabDeal.objects.filter(status=CollabDeal.STATUS_RELEASED)[:500]:
        if any(p.get("username") == user.username and p.get("funded")
               and int(p.get("pays_cents") or 0) > 0
               for p in (d.participants or [])):
            n += 1
    for d in CollabDeal.objects.filter(status=CollabDeal.STATUS_DISPUTED)[:500]:
        if any(p.get("username") == user.username for p in (d.participants or [])):
            return 0        # same rule as Straight Shooter: one open dispute, no badge
    return n


def _check_streak(user):
    """3+ posts rated within a 7-day window."""
    week_ago = timezone.now() - timedelta(days=7)
    rated_posts = Post.objects.filter(
        author=user,
        ratings__created_at__gte=week_ago
    ).distinct().count()
    return rated_posts >= 3


def _check_multi_craft(user):
    """Posts eligible for BattleZ across 3+ different instruments."""
    instruments = set()
    for post in Post.objects.filter(author=user, battle_eligible_at__isnull=False):
        skills = post.skills_used or []
        for skill_dict in skills:
            if isinstance(skill_dict, dict):
                instrument = skill_dict.get("instrument")
                if instrument:
                    instruments.add(instrument)
    return len(instruments) >= 3


def _translations_done(user):
    return KeyTranslation.objects.filter(user=user).count()


def _thorough_is(user, key):
    """True when the member is on this rung of the Thorough ladder right now."""
    from . import thoroughz
    return thoroughz.badge_key_for(user) == key


BADGES = {
    # ---- gifted ----
    # This badge shipped claiming `dev_tax_share: 1.0` and
    # `intelligence_royalties: True`, and NOTHING read either one. Same mistake
    # the founding badge made below, so the same fix: a badge reflects a real
    # record, it never asserts a second version of one.
    #
    # Both facts are true and neither is the badge's doing:
    #
    #   * The intelligence royalties are real and already paid. AI model
    #     charges route to `views.platform_owner()`, which resolves by
    #     OWNER_EMAILS / OWNER_USERNAMES — settings, not badges.
    #   * The developer tax is received by NOT being paid out. A member's
    #     wallet balance is a liability against cash the platform already
    #     holds, so declining to credit the tax IS the platform keeping it.
    #     `credit_funds` does exactly that.
    #
    # Wiring either to badge possession would put a deletable row in charge of
    # where money goes. What the badge genuinely applies is the tier, and
    # `grant_badge` applies it the moment it lands.
    #
    # The two facts were invisible, which is most of why they got written down
    # as effects — an unseen fact reads as an unimplemented one. They are
    # visible now: OwnerRevenueView serves what the tax has actually collected.
    "owner": {
        "icon": "badge_owner.png", "name": "Owner", "emoji": "👑", "title": "Owner", "gifted": True,
        "desc": "This is whose app it is. The developer tax and the intelligence "
                "royalties come with the job.",
        "how": "Held by the platform owner.",
        "effects": {"tier": "statz"},
        "effect_note": "StatZ for life.",
    },
    # NOT gifted, and it does NOT own the discount. A founding seat is already a
    # real thing — catalog.FOUNDING_PLANS prices it, payments.py claims it, and
    # Membership.founding records it. This badge REFLECTS that record; it must
    # never assert a second version of it.
    #
    # It shipped for one commit claiming `lifetime_discount_pct: 50`, which
    # nothing read, while the actual half-price lived in FOUNDING_PLANS. Two
    # sources of truth for "am I founding" is the exact drift this codebase
    # keeps closing, and I introduced it. The badge now adds only what is
    # genuinely its own: the Energy.
    "founding": {
        "icon": "badge_founding.png", "name": "Founding Fifty", "emoji": "🏛️", "title": "Founding Fifty", "gifted": False,
        "desc": f"One of the first {FOUNDING_SEATS} members to pay for this.",
        "how": f"Claim a founding seat in MembershipZ — {FOUNDING_SEATS} of them, "
               "at the founding discount, and when they're gone they're gone.",
        # x2, matching Sexy on its own and clearing it once you have also
        # proven an audience (x1.25 -> 2.5). A member who paid $150 for one of
        # fifty scarce seats should not earn LESS than a member the room rated
        # attractive; the founder is exactly who would notice.
        #
        # x1.5 was the first attempt and it did not work: 1.5 x 1.25 = 1.875,
        # still under Sexy's 2.0. The test that pins the ordering caught it.
        "effects": {"energy_multiplier": 2.0},
        "effect_note": "Double Energy, on top of the discounted seat itself.",
        "check": lambda u: membership_for(u).founding,
    },
    # ---- earned ----
    "verified_reach": {
        "name": "Verified Reach", "emoji": "📡", "title": "Verified", "gifted": False,
        "desc": "An outside audience, proven rather than typed.",
        "how": "Verify one social account in SocialZ.",
        "effects": {"energy_multiplier": 1.25},
        "effect_note": "+25% passive Energy.",
        "check": lambda u: _verified_sources(u) >= 1,
    },
    "collaborator": {
        "name": "Collaborator", "emoji": "🤝", "title": "Collaborator", "gifted": False,
        "desc": "Ten pieces of work shipped with other people on them.",
        "how": "Be credited on 10 posts that came out of a CollabZ deal.",
        # "Your open needs list first" was half this note and nothing read it:
        # there is no platform-wide needs list for it to sort, only each deal's
        # own. The half that is real is the one that stays.
        "effects": {"submission_bonus": 5},
        "effect_note": "+5 submissions a day.",
        "check": lambda u: _shipped_collabs(u) >= 10,
    },
    "straight_shooter": {
        "name": "Straight Shooter", "emoji": "🎯", "title": "Straight Shooter", "gifted": False,
        "desc": "Ten deals delivered and not one dispute.",
        "how": "Release 10 CollabZ deals with no dispute open against you.",
        # Reputation buying lower friction is the honest opposite of punishing
        # flakes: it can't be aimed at anybody, so nobody can weaponise it.
        "effects": {"stake_waived": True},
        "effect_note": "No good-faith stake — your record is the stake.",
        "check": lambda u: _clean_deals(u) >= 10,
    },
    "ear": {
        "name": "The Ear", "emoji": "👂", "title": "The Ear", "gifted": False,
        "desc": "A hundred ratings given. Somebody has to do the listening.",
        "how": "Rate 100 things.",
        "effects": {"rating_cap_bonus": 20},
        "effect_note": "+20 paid ratings a day — the cap that pays, raised.",
        "check": lambda u: _ratings_given(u) >= 100,
    },
    # "Translation stops costing" needed one honest translation itself, because
    # translation already costs no 💵 and no 🏷️ — keyconnectz.py gives it away
    # at every tier on purpose. What it DOES cost is the daily character
    # allowance, so that is the thing this badge lifts. Anything else would be
    # a badge removing a price that was never charged.
    "polyglot": {
        "icon": "badge_polyglot.png", "name": "Polyglot", "emoji": "🗺️",
        "title": "Polyglot", "gifted": False,
        "desc": "Fifty translations. You talk to rooms this app couldn't reach without you.",
        "how": "Run 50 KeyConnectZ translations.",
        "effects": {"translate_uncapped": True},
        "effect_note": f"No daily limit on KeyConnectZ translation — the "
                       f"{KEY_TRANSLATE_DAILY_CHARS:,}-character allowance stops applying to you.",
        "check": lambda u: _translations_done(u) >= 50,
    },
    # The effect costs the holder their own protection and nobody else's, which
    # is what makes it safe to hand out: the auto-release window is the payer's
    # last moment to open a dispute, so shortening it is a Patron saying "pay
    # them sooner, I don't need the extra week." collab.escrow_release_days
    # only applies it when EVERY payer on the deal holds it.
    "patron": {
        "icon": "badge_patron.png", "name": "Patron", "emoji": "💸",
        "title": "Patron", "gifted": False,
        "desc": "Five deals you bankrolled, and every one released clean.",
        "how": "Fund 5 CollabZ deals that release with no dispute against you.",
        "effects": {"escrow_days_off": 7},
        "effect_note": f"Escrow on deals you fund releases in "
                       f"{max(settings.ESCROW_MIN_RELEASE_DAYS, settings.ESCROW_AUTO_RELEASE_DAYS - 7)} "
                       f"days instead of {settings.ESCROW_AUTO_RELEASE_DAYS} — "
                       "your collaborators get paid sooner for working with you.",
        "check": lambda u: _funded_clean_deals(u) >= 5,
    },
    "gifted": {
        "name": "Gifted", "emoji": "🎁", "title": "Gifted", "gifted": False,
        "icon": "badge_gifted.png", "temporary": True,
        "desc": "Your work scores 8+. Your entries cost you less.",
        "how": "Hold a median rating of 8+ across at least 5 rated posts. It "
               "lapses if the median falls.",
        # Rewards the WORK, which is the thing this economy is supposed to
        # price. It reads through post_cost_cents, so the discount is on the
        # button before the post is made.
        "effects": {"post_discount_pct": 25},
        "effect_note": "25% off the Energy a battle, venue or collab entry costs you.",
        "check": lambda u: (_rated_posts(u) >= 5
                            and (_post_rating_median(u) or 0) >= 8),
    },
    # Corey's call: attractiveness 8+ doubles Energy. I argued for keeping
    # attractiveness out of the economy entirely and he decided otherwise, so
    # it's ⚡×2 — and it is TEMPORARY, which is most of what worried me. It
    # tracks a live median rather than being a permanent advantage: the room
    # can take it back, and does, the moment the median drops.
    "sexy": {
        "name": "Sexy", "emoji": "🔥", "title": "Sexy", "gifted": False,
        "icon": "badge_sexy.png", "temporary": True,
        "desc": "The room rates you above 8.",
        "how": "Hold an attractiveness median above 8. Drops below and the "
               "badge goes with it.",
        "effects": {"energy_multiplier": 2.0, "social_boost": True},
        "effect_note": "⚡×2 while you hold it, and you surface higher in "
                       "member discovery.",
        "check": lambda u: (attractiveness_median(u) or 0) > 8,
    },
    "bug_hunter": {
        "name": "Bug Hunter", "emoji": "🐛", "title": "Bug Hunter", "gifted": True,
        "desc": "Found something broken and said so.",
        "how": "Gifted when a BugZ report is accepted.",
        "effects": {"promptz_grant": 50},
        "effect_note": "+50 🏷️ PromptZ, once.",
    },
    # ---- progression badges ----
    "battle_starter": {
        "name": "Battle Starter", "emoji": "⚡", "title": "Battle Starter", "gifted": False,
        "desc": "First post reaches BattleZ eligibility (5+ ratings).",
        "how": "Get your first post to 5 ratings.",
        "effects": {"achievement": True},
        "effect_note": "Achievement unlocked.",
        "check": lambda u: Post.objects.filter(author=u, battle_eligible_at__isnull=False).exists(),
    },
    "collab_architect": {
        "name": "Collab Architect", "emoji": "🤝", "title": "Collab Architect", "gifted": False,
        "desc": "First post hits CollabZ rating threshold.",
        "how": "Get your first post's rating average to the CollabZ threshold for your tier.",
        "effects": {"achievement": True},
        "effect_note": "Achievement unlocked.",
        "check": lambda u: Post.objects.filter(author=u, collab_eligible_at__isnull=False).exists(),
    },
    "streak": {
        "name": "Streak", "emoji": "🔥", "title": "Streak", "gifted": False,
        "desc": "3+ posts rated in a week.",
        "how": "Post 3 different pieces and get each rated within a 7-day window.",
        "effects": {"achievement": True},
        "effect_note": "Achievement unlocked.",
        "check": lambda u: _check_streak(u),
    },
    "rater_guild": {
        "name": "Rater's Guild", "emoji": "⭐", "title": "Rater's Guild", "gifted": False,
        "desc": "50+ ratings given to other members' work.",
        "how": "Rate 50 posts.",
        "effects": {"achievement": True},
        "effect_note": "Achievement unlocked.",
        "check": lambda u: _ratings_given(u) >= 50,
    },
    "multi_craft": {
        "name": "Multi-Craft", "emoji": "🎯", "title": "Multi-Craft", "gifted": False,
        "desc": "3+ instruments with posts eligible for BattleZ.",
        "how": "Get posts to 5+ ratings across 3 different instruments.",
        "effects": {"achievement": True},
        "effect_note": "Achievement unlocked.",
        "check": lambda u: _check_multi_craft(u),
    },
    # ---- the RankZ ladder (thoroughz.py; the keys and the module keep their old name, the member reads RankZ) ----
    # Seven rungs, one held at a time: each check is true at its own rating only,
    # TEMPORARY so the mark falls when the 28-day window empties, and `ladder`
    # so stepping onto the next rung is not announced as the last one lapsing.
    # Emoji are Corey's placeholders; `icon` stays empty until his art lands.
    # Corey's call: each rung pays his royalty formula at its own floor, (score - 5) x 10% (9 / 19 / 25 / 39 / 44 / 49), added
    # to a credited person's share, and ONLY on a track 5+ outside raters have rated (royaltyfactor.with_badge_bonus).
    # That gate is the answer to "a rating that paid would be worth faking". Nothing touches Energy, SpinaZ or price.
    # Acceptable is the first rung (Corey's art: "≥4.9", "average rating") and pays NO bonus: his formula at 4.9 is -1%, and
    # an achievement must never cost the member who holds it (thoroughz.royalty_bonus_for floors it at zero). Alright (the art
    # says "≥5.9") is the first rung that pays, +9%, his formula at its floor like every other rung's, and it still waits for 5
    # outside raters on the track.
    "acceptable": {
        "name": "Acceptable", "emoji": "👍", "title": "Acceptable 👍", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_acceptable.png",
        "desc": "A Brolic rating of 4.9 or more.",
        "how": "Hold a Brolic rating of 4.9 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True},
        "effect_note": "A mark to hold and a next rung to climb to. It pays no royalty bonus; the first rung that does is Alright. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "acceptable"),
    },
    "alright": {
        "name": "Alright", "emoji": "🆗", "title": "Alright 🆗", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_alright.png",
        "desc": "A Brolic rating of 5.9 or more.",
        "how": "Hold a Brolic rating of 5.9 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 9},
        "effect_note": "+9% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "alright"),
    },
    "thorough": {
        "name": "Thorough", "emoji": "💯", "title": "Thorough 💯", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_thorough.png",
        "desc": "A Brolic rating of 6.9 or more.",
        "how": "Hold a Brolic rating of 6.9 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 19},
        "effect_note": "+19% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "thorough"),
    },
    "decent": {
        "name": "Decent", "emoji": "🥈", "title": "Decent 🥈", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_decent.png",
        "desc": "A Brolic rating of 7.5 or more.",
        "how": "Hold a Brolic rating of 7.5 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 25},
        "effect_note": "+25% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "decent"),
    },
    "legendary": {
        "name": "Legendary", "emoji": "🥇", "title": "Legendary 🥇", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_legendary.png",
        "desc": "A Brolic rating of 8.9 or more.",
        "how": "Hold a Brolic rating of 8.9 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 39},
        "effect_note": "+39% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "legendary"),
    },
    "supreme": {
        "name": "Supreme", "emoji": "🌟", "title": "Supreme 🌟", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_supreme.png",
        "desc": "A Brolic rating of 9.4 or more.",
        "how": "Hold a Brolic rating of 9.4 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 44},
        "effect_note": "+44% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "supreme"),
    },
    "perfect": {
        "name": "Perfect", "emoji": "💎", "title": "Perfect 💎", "gifted": False,
        "temporary": True, "ladder": "thorough", "icon": "badge_perfect.png",
        "desc": "A Brolic rating of 9.9 or more.",
        "how": "Hold a Brolic rating of 9.9 or more across at least 3 lifts, from finished BodieZ sessions in the last 28 days.",
        "effects": {"achievement": True, "royalty_bonus_pct": 49},
        "effect_note": "+49% on your track royalties, on any track 5 or more people outside the credits have rated. It lapses if the 28 days go quiet.",
        "check": lambda u: _thorough_is(u, "perfect"),
    },
}

# Wave one: a badge per coach, and the royalty pair (badgez_wave.py). Kept in its
# own module so the reasoning for each sits beside it; registered here so every
# reader of BADGES — the catalogue, recheck, worn chips — sees one list.
from .badgez_wave import specs as _wave_specs  # noqa: E402
BADGES.update(_wave_specs())

# PersonalitieZ: one badge per declared type (badgez_personalities.py). A declaration, never
# a score — it pays nothing and is exactly as private as the personality field.
from .badgez_personalities import specs as _personality_specs  # noqa: E402
BADGES.update(_personality_specs())


class Badge(models.Model):
    """A badge a member holds. The catalogue itself lives in BADGES."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="badges")
    key = models.CharField(max_length=40)
    # Per-badge privacy. An achievement is also a disclosure — "Straight
    # Shooter" tells the room about your deal history — so showing it is the
    # member's call. The EFFECT applies either way: hiding a badge must never
    # cost somebody the thing they earned.
    visible = models.BooleanField(default=True)
    awarded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="badges_given")
    awarded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "key")
        ordering = ("awarded_at",)


def badges_for(user, only_visible=False):
    qs = Badge.objects.filter(user=user)
    if only_visible:
        qs = qs.filter(visible=True)
    return [b for b in qs if b.key in BADGES]


def badge_effects(user):
    """Every effect the member's badges add up to.

    Multipliers multiply, bonuses add, flags OR together. Computed rather than
    stored so revoking a badge takes its effect with it — a stored copy is how
    an effect outlives the thing that justified it.
    """
    out = {}
    for b in badges_for(user):
        for k, v in BADGES[b.key].get("effects", {}).items():
            if isinstance(v, bool):
                out[k] = out.get(k, False) or v
            elif k.endswith("_multiplier"):
                # Multiplied at full precision and rounded once at the end —
                # rounding at each step compounds the error as badges stack.
                out[k] = out.get(k, 1.0) * float(v)
            elif isinstance(v, (int, float)):
                out[k] = out.get(k, 0) + v
            else:
                out[k] = v
    return {k: (min(round(v, 4), MAX_ENERGY_MULTIPLIER) if k == "energy_multiplier"
                else round(v, 4) if k.endswith("_multiplier") else v)
            for k, v in out.items()}


def grant_badge(user, key, by=None):
    """Give a badge. Returns (badge, created)."""
    spec = BADGES.get(key, {})
    # A penalty is hidden from other members until its holder chooses to show
    # it: an achievement is a disclosure, and a penalty is a louder one.
    badge, created = Badge.objects.get_or_create(
        user=user, key=key, defaults={"awarded_by": by, "visible": not spec.get("penalty")})
    if created and spec.get("penalty"):
        notify(user, "badge",
               f"{spec.get('emoji', '🏅')} {spec.get('name', key)} applies to you — {spec.get('how', '')}".strip(),
               actor=by)
        return badge, created
    if created:
        # A badge granting a tier applies it immediately — a tier that only
        # takes effect on the next unrelated save is a promise with a delay
        # nobody explained.
        tier = spec.get("effects", {}).get("tier")
        if tier:
            m = membership_for(user)
            if m.tier != tier:
                m.tier = tier
                m.save(update_fields=["tier", "updated_at"])
        # Bug Hunter's +50 🏷️, once, when the badge lands. The badge promised it
        # and nothing paid it.
        grant = int(spec.get("effects", {}).get("promptz_grant", 0) or 0)
        if grant:
            award_promptz(user, grant, f"{spec.get('name', key)} badge", app_key="badgez")
        notify(user, "badge",
               f"{spec.get('emoji', '🏅')} You earned {spec.get('name', key)} — "
               f"{spec.get('effect_note', '')}".strip(), actor=by)
    return badge, created


def revoke_badge(user, key, quiet=False):
    """Take a temporary badge back, and say so.

    Losing a badge in silence is worse than never holding one: the member's
    Energy rate changes and nothing explains why. So the notification is part
    of the revocation, not an afterthought.
    """
    n, _ = Badge.objects.filter(user=user, key=key).delete()
    if not n:
        return False
    spec = BADGES.get(key, {})
    # The title goes with it — wearing a title for a badge you no longer hold
    # would be the badge outliving its own condition.
    p = getattr(user, "mcz_profile", None) or profile_for(user)
    if p.badge_title and p.badge_title == spec.get("title"):
        p.badge_title = ""
        p.save(update_fields=["badge_title", "updated_at"])
    if quiet:
        return True
    if spec.get("penalty"):
        notify(user, "badge", f"{spec.get('emoji', '🏅')} {spec.get('name', key)} has lifted.")
        return True
    notify(user, "badge",
           f"{spec.get('emoji', '🏅')} {spec.get('name', key)} has lapsed — "
           f"{spec.get('how', '')} Earn it back and it returns by itself.".strip())
    return True


def recheck_badges(user):
    """Grant what's now earned, take back what's no longer true.

    TEMPORARY badges track a live median (Gifted on work ratings, Sexy on
    attractiveness) rather than marking a milestone. A median can fall, so the
    badge has to be able to fall with it — otherwise the first member to touch
    8 keeps the effect forever and the number stops meaning anything.

    Permanent badges are never revoked here. A shipped collab or a founding
    seat is a thing that HAPPENED; no later state undoes it.
    """
    # One fresh reading per recheck, never a stale one from an earlier call.
    for attr in ("_thorough_key", "_hot_counts", "_royalty_reading", "_personality_code"):
        setattr(user, attr, None)
    have = {b.key for b in Badge.objects.filter(user=user)}
    won, lost = [], []
    verdicts = {}
    for key, spec in BADGES.items():
        check = spec.get("check")
        if not check:
            continue
        try:
            verdicts[key] = bool(check(user))
        except Exception:      # a broken check must never block a page load
            continue
    # A ladder holds one rung: when the member is still on SOME rung of it, a
    # rung given up was stepped past, not lost, and is not announced as lapsed.
    on_ladder = {BADGES[k]["ladder"] for k, v in verdicts.items() if v and BADGES[k].get("ladder")}
    for key, passes in verdicts.items():
        spec = BADGES[key]
        if passes and key not in have:
            grant_badge(user, key)
            won.append(key)
        elif not passes and key in have and (spec.get("temporary") or spec.get("declared")):
            # A `declared` badge (PersonalitieZ) follows what the member SAYS, so one that comes
            # down was changed by them, not lapsed: never announced as a lapse.
            if revoke_badge(user, key, quiet=spec.get("ladder") in on_ladder or bool(spec.get("declared"))):
                lost.append(key)
    return won


class SocialReview(models.Model):
    """A social account the AI could not confirm belongs to this member.

    Corey's rule: match the name or the email and it's the same person; if it
    isn't, flag it for manual verification rather than refusing. A refusal
    strands anyone whose stage name differs from their legal name — which is
    most artists — while an auto-approve would let anyone paste a stranger's
    big account and mint Energy off their reach.

    So a `no`/`unsure` becomes a QUEUE, not a wall. The member is told it's
    being looked at and offered the code-in-bio route, which settles it in a
    minute without waiting for anyone.
    """
    STATUS_PENDING, STATUS_APPROVED, STATUS_REJECTED = "pending", "approved", "rejected"
    STATUS_CHOICES = [(STATUS_PENDING, "Pending"), (STATUS_APPROVED, "Approved"),
                      (STATUS_REJECTED, "Rejected")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="social_reviews")
    url = models.CharField(max_length=500)
    handle = models.CharField(max_length=120, blank=True, default="")
    claimed_followers = models.PositiveIntegerField(default=0)
    # What the model thought and WHY, kept so a human reviewing it is reading a
    # judgement with its reasoning rather than a verdict with none.
    ai_verdict = models.CharField(max_length=12, blank=True, default="")   # yes|no|unsure
    ai_reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES,
                              default=STATUS_PENDING, db_index=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="social_reviews_done")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        unique_together = ("user", "url")


class QuestClaim(models.Model):
    """One quest, claimed once, for one period.

    The unique constraint IS the reset: a daily quest's period key rolls over at
    midnight, so yesterday's claim can never block today's and nothing has to be
    cleared on a schedule. It is also the only thing standing between a member
    and claiming the same reward twice by pressing the button twice, so it is a
    database constraint rather than a check in a view.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="quest_claims")
    quest_id = models.CharField(max_length=40, db_index=True)
    # "2026-08-23", "2026-W34", or "once" — see questz.period_key.
    period = models.CharField(max_length=16)
    # What was actually paid, streak bonus included. Stored rather than
    # recomputed: the reward table can change, and a member's history should say
    # what they got, not what they would get today.
    energy = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "quest_id", "period")
        indexes = [models.Index(fields=["user", "created_at"])]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.quest_id}@{self.period} +{self.energy} <{self.user}>"


class PostContributor(models.Model):
    """A real row per person on a collab post.

    `Post.contributors` is the JSON the client renders; this is the same fact
    as an indexed foreign key so it can be QUERIED. The feed has to find the
    private posts a member is credited on, and doing that by scanning the deal
    table cost two extra queries per page load — a regression the feed's own
    query-count test caught. JSON for display, a table for lookups.
    """
    post = models.ForeignKey("Post", on_delete=models.CASCADE, related_name="contributor_rows")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="post_contributions")
    slot = models.CharField(max_length=16, blank=True, default="")

    class Meta:
        unique_together = ("post", "user")
        indexes = [models.Index(fields=["user"])]


class PostPart(models.Model):
    """A named part of a track (Verse 1, Chorus, Bridge) that is rated, and paid, on its own.

    The author declares the parts and who made each one; listeners rate a part as `part:<id>` through the same rating
    path as a post. A track's royalty pot is split across its parts by length (equally when any part has no times), each
    part's pot moves by ITS OWN outside rating (`royaltyfactor.curve`, gated on `MIN_RATERS` outsiders), and a part's pot
    goes to the people credited on that part. See `postparts.py`."""
    post = models.ForeignKey("Post", on_delete=models.CASCADE, related_name="parts")
    position = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=60)
    start_s = models.FloatField(null=True, blank=True)
    end_s = models.FloatField(null=True, blank=True)
    credits = models.JSONField(default=list, blank=True)       # usernames who made THIS part
    skills = models.JSONField(default=dict, blank=True)        # {username: [skill, ...]}: what each of them used on it
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "position")
        ordering = ["position"]


class CollabParticipant(models.Model):
    """A real row per person on a deal.

    `CollabDeal.participants` is the JSON the client renders; this is the same
    fact as an indexed foreign key so it can be QUERIED. Exactly what
    `PostContributor` is for a post, and its docstring says why in four words:
    **JSON for display, a table for lookups.**

    Deals never got one, and the deal list paid for it in the worst possible
    way. `CollabDealsView.get` found the deals you are a participant in by
    fetching the 300 most recent deals PLATFORM-WIDE and filtering them in
    Python — so once 300 newer deals existed anywhere on the platform, a deal
    somebody else had put you in **silently disappeared from your screen**.
    The row stayed in the database. On an escrow surface that is somebody's
    funded deal vanishing, with their money still held by it.

    A JSON lookup would have been the obvious fix and is not available: this
    suite runs on SQLite, production is Postgres, and `participants__contains`
    is Postgres-only — `offerz_engine._json_contains_works` already documents
    that and answers it by skipping the query where the backend cannot do it.
    Right for an offer (a skipped offer shows nothing) and wrong here, because
    it would mean a deal list that works in production and is untestable. A
    table works identically on both.

    Kept in sync by `sync_participants`, which reconciles from the JSON rather
    than being appended to at each call site — the JSON is still the thing
    every writer edits, so a table that is *derived* on save cannot drift the
    way one that is *maintained* alongside would.
    """
    deal = models.ForeignKey("CollabDeal", on_delete=models.CASCADE,
                             related_name="participant_rows")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="collab_participations")

    class Meta:
        unique_together = ("deal", "user")
        indexes = [models.Index(fields=["user"])]

    def __str__(self):
        return f"{self.user_id} on deal {self.deal_id}"


def sync_participants(deal):
    """Make CollabParticipant match `deal.participants`. Idempotent.

    Derived rather than maintained: every writer already edits the JSON, so
    reconciling from it on save means there is no call site that can forget.
    A username that matches no account is skipped rather than raising — a
    lookup table must never be the reason a deal cannot be saved.
    """
    from django.contrib.auth import get_user_model

    names = {str(p.get("username") or "").strip()
             for p in (deal.participants or []) if isinstance(p, dict)}
    names.discard("")
    want = dict(get_user_model().objects.filter(username__in=names)
                .values_list("username", "id"))
    have = dict(CollabParticipant.objects.filter(deal=deal)
                .values_list("user__username", "id"))

    for name, uid in want.items():
        if name not in have:
            CollabParticipant.objects.get_or_create(deal=deal, user_id=uid)
    gone = [rid for name, rid in have.items() if name not in want]
    if gone:
        CollabParticipant.objects.filter(id__in=gone).delete()


@receiver(models.signals.post_save, sender=CollabDeal)
def _sync_collab_participants(sender, instance, created, update_fields=None, **kwargs):
    """Keep the lookup table derived, so no call site can forget it.

    Guarded on `update_fields`: the release paths save a deal with
    "participants" in their update list (the split is re-cut on release), and
    `maybe_auto_release` is called on every deal in the list view — so an
    unguarded signal would put two queries on every card of a read. A save
    that does not name `participants` cannot have changed who is on the deal.

    Swallowed for the same reason `try_award` and the Partnership tally are:
    an index must never be the reason money fails to move. It can drift, and
    `manage.py rebuild_collab_participants` is what un-drifts it.
    """
    if not created and update_fields is not None and "participants" not in update_fields:
        return
    try:
        sync_participants(instance)
    except Exception:                                    # noqa: BLE001
        logger.exception("collab: could not sync participants for deal %s", instance.pk)


@receiver(models.signals.post_save, sender=Profile)
def _sync_personality_badge(sender, instance, created, update_fields=None, **kwargs):
    """Keep the PersonalitieZ badge saying what the member's declaration says.

    Derived, so no call site can forget it: `Profile.personality` has four writers (the profile
    POST, `/api/auth/me/`, the questionnaire and the signup carry-over) and a fifth would have
    to remember too. Guarded on `update_fields` like the deal signal above — a save that does not
    name `personality` cannot have changed it — and a brand-new blank profile has nothing to
    sync. Swallowed: a medal must never be the reason a profile save fails, and
    `recheck_badges` heals any drift the next time the profile is read.
    """
    if update_fields is not None and "personality" not in update_fields:
        return
    if created and not instance.personality:
        return
    try:
        from .badgez_personalities import sync
        sync(instance.user, code=instance.personality if instance.personality else "")
    except Exception:                                    # noqa: BLE001
        logger.exception("badgez: could not sync the personality badge for profile %s", instance.pk)


class SkillRating(models.Model):
    """A post rating, landed on the skills that made the post.

    Corey's rule: every rating affects the skill used AND the post's overall
    rating. Before this a rating went to the post and stopped there, so a mix
    engineer with forty well-rated posts had no rated skill to show for it, and
    the skill price they charge was backed by nothing.

    Nothing is rated directly here — a row exists only because somebody rated a
    piece of work that used the skill. That is what stops a skill rating from
    being an opinion about a person: it is the median of what their work scored.

    On a collab post each contributor is credited for the skill their SLOT
    implies (cover art → Designer, video → Videographer), so a rating of the
    whole work does not credit the designer for the mixing.
    """
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="skill_ratings_given")
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="skill_ratings_received")
    skill = models.CharField(max_length=60)
    # Where it came from, so a skill rating can always be traced to the work
    # that earned it and recomputed if that work is edited or removed.
    item_id = models.CharField(max_length=160, db_index=True)
    score = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("rater", "subject", "skill", "item_id")
        indexes = [models.Index(fields=["subject", "skill"])]


def skill_rating_median(user, skill):
    """What this member's work scored when they used this skill."""
    scores = list(SkillRating.objects.filter(subject=user, skill=skill)
                  .values_list("score", flat=True))
    if not scores:
        return None
    scores.sort()
    n = len(scores)
    return scores[n // 2] if n % 2 else round((scores[n // 2 - 1] + scores[n // 2]) / 2, 1)


GHOST_WRITER = "Ghost Writer"


def ghost_writer_skill(post):
    """The skill a ghostwriter on this post is rated and paid under.

    Lyrics written for a sung or rapped track are credited as writing FOR that performance —
    "Ghost Writer · Rapping" — so the rating they earn is for the words, in the form they served,
    and never for a performance they did not give. A post with no performance skill (a poem, a
    script, a caption) keeps plain "Ghost Writer". Falls back, never invents: the performance skill
    is only read off what the post itself declares."""
    from .royaltyfactor import coach_skill_key
    for s in (post.skills_used or [])[:40]:
        if isinstance(s, str) and s.strip() and coach_skill_key(s):
            return f"{GHOST_WRITER} \u00b7 {s.strip()}"[:60]
    return GHOST_WRITER


def skills_for_post(post):
    """[(user, skill)] — who gets rated for what when this post is rated.

    A solo post credits its author with every skill it declares. A collab post
    credits each contributor with the skill their slot implies, because rating
    the whole work is not a rating of everyone for everything.
    """
    from django.contrib.auth import get_user_model
    User = get_user_model()
    pairs = []
    contributors = post.contributors or []
    if contributors:
        slot_skill = {"audio": "Independent Artist", "image": "Designer",
                      "video": "Videographer", "text": "Ghost Writer"}
        for c in contributors:
            u = User.objects.filter(username=c.get("username")).first()
            skill = slot_skill.get(c.get("slot") or "")
            if skill == GHOST_WRITER:
                skill = ghost_writer_skill(post)
            if u and skill:
                pairs.append((u, skill))
        return pairs
    for skill in (post.skills_used or [])[:40]:
        if isinstance(skill, str) and skill.strip():
            pairs.append((post.author, skill.strip()[:60]))
    return pairs


def apply_post_rating(rater, post, score):
    """Land a post rating on every skill that earned it. Returns what was set.

    Self-rating is excluded: a skill rating you gave yourself would make the
    number meaningless, and the post rating already refuses it elsewhere.
    """
    out = []
    # A part this rater scored already says what they think of that person's skill here, and says it better.
    said = set(SkillRating.objects.filter(rater=rater, item_id__in=[f"part:{i}" for i in post.parts.values_list("id", flat=True)])
               .values_list("subject_id", "skill"))
    for user, skill in skills_for_post(post):
        if user.id == rater.id or (user.id, skill) in said:
            continue
        SkillRating.objects.update_or_create(
            rater=rater, subject=user, skill=skill, item_id=f"post:{post.id}",
            defaults={"score": score},
        )
        out.append({"username": user.username, "skill": skill,
                    "rating": skill_rating_median(user, skill)})
    return out


def apply_part_rating(rater, part, score):
    """Land one part's rating on the skills its own people used on it. The track's overall is a separate number.

    One rater is one voice per skill per track, so their part score takes the place of the score the same skill got from
    their rating of the whole. Somebody who only rated the whole still counts for it."""
    from django.contrib.auth import get_user_model
    users = {u.username: u for u in get_user_model().objects.filter(username__in=list(part.skills or {}))}
    for name, skills in (part.skills or {}).items():
        user = users.get(name)
        if user is None or user.id == rater.id:
            continue
        for skill in skills:
            SkillRating.objects.update_or_create(rater=rater, subject=user, skill=skill, item_id=f"part:{part.id}",
                                                 defaults={"score": score})
            SkillRating.objects.filter(rater=rater, subject=user, skill=skill, item_id=f"post:{part.post_id}").delete()


class CollabFile(models.Model):
    """A version of the work passing between the people on a deal.

    A collab is a file going back and forth. The starter puts up v1; the
    collaborator downloads it, does their part, and puts up v2. Before this,
    a deal carried exactly one `media_url` and no way to hand anything back —
    so the actual work happened in DMs and the deal only held the money.

    Versions are never overwritten. The whole point of an escrowed collab is
    being able to show what was delivered and when, and a v2 that replaced v1
    in place would destroy the only record of that.
    """
    deal = models.ForeignKey("CollabDeal", on_delete=models.CASCADE, related_name="files")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="collab_files")
    version = models.PositiveIntegerField(default=1)
    url = models.CharField(max_length=500)
    name = models.CharField(max_length=255, blank=True, default="")
    media_type = models.CharField(max_length=24, blank=True, default="")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("version", "id")
        unique_together = ("deal", "version")


def shared_blob_path(instance, filename):
    import re
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(filename))[-80:] or "file"
    return f"collab/{instance.space_id}/{safe}"


class SharedSpace(models.Model):
    """The storage the people on one collab share (`collabspace.py` has the rules).

    `cover` is the member whose plan sets the size of a file here and whose storage it counts against. They said yes to it,
    with a limit of their own. `stopped_at` is when they stopped: it still counts against them until the files go."""
    deal = models.OneToOneField(CollabDeal, on_delete=models.CASCADE, related_name="space")
    cover = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="spaces_covered")
    limit_mb = models.PositiveIntegerField(default=0)
    stopped_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True, db_index=True)
    warned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class SharedBlob(models.Model):
    """One stored sound or file. `src` is a session's own id for the sound, so the same sound is kept once however many versions use it."""
    space = models.ForeignKey(SharedSpace, on_delete=models.CASCADE, related_name="blobs")
    src = models.CharField(max_length=60, blank=True, default="")
    file = models.FileField(upload_to=shared_blob_path, max_length=200)
    name = models.CharField(max_length=160, blank=True, default="")
    size_bytes = models.PositiveBigIntegerField(default=0)
    content_type = models.CharField(max_length=120, blank=True, default="")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["space", "src"], condition=~models.Q(src=""), name="sharedblob_space_src")]


class SharedFile(models.Model):
    """One thing two people work on: a DAW session or any file. `holder` has the turn; `rev` goes up with every save."""
    KIND_SESSION, KIND_FILE = "session", "file"
    space = models.ForeignKey(SharedSpace, on_delete=models.CASCADE, related_name="files")
    kind = models.CharField(max_length=8, choices=[(KIND_SESSION, "DAW session"), (KIND_FILE, "File")], default=KIND_FILE)
    app = models.CharField(max_length=30, blank=True, default="")
    name = models.CharField(max_length=120)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    rev = models.PositiveIntegerField(default=0)
    holder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    holder_seen = models.DateTimeField(null=True, blank=True)
    held_from = models.PositiveIntegerField(default=0)          # the rev when this turn began, so handing it over can say it changed
    wanted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    wanted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    saved_at = models.DateTimeField(null=True, blank=True)


class SharedVersion(models.Model):
    """A state of a shared file. A session keeps its arrangement here and names its sounds; a plain file names its blob."""
    file = models.ForeignKey(SharedFile, on_delete=models.CASCADE, related_name="versions")
    n = models.PositiveIntegerField()
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=200, blank=True, default="")
    data = models.JSONField(null=True, blank=True)
    sounds = models.JSONField(default=dict, blank=True)          # {src: SharedBlob id}
    blob = models.ForeignKey(SharedBlob, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    started_at = models.DateTimeField()                          # when this version was begun; saves soon after go into it
    saved_at = models.DateTimeField()

    class Meta:
        ordering = ["-n"]
        constraints = [models.UniqueConstraint(fields=["file", "n"], name="sharedversion_file_n")]


class Release(models.Model):
    """A post, ready to distribute.

    The four things a post carries — the song, the music video, the cover art
    and the lyrics — are exactly the four assets a distributor asks for. So a
    release is not a form to retype: it is populated FROM the post, and the only
    fields left are the ones a post genuinely doesn't know (the release date,
    the ISRC, whether it's explicit).

    `missing()` is the honest half. A release says what it still needs BEFORE
    anyone tries to send it, rather than being refused at the far end by a
    distributor's validator with a message nobody here wrote.
    """
    STATUS_DRAFT, STATUS_READY, STATUS_SUBMITTED = "draft", "ready", "submitted"
    STATUS_CHOICES = [(STATUS_DRAFT, "Draft"), (STATUS_READY, "Ready"),
                      (STATUS_SUBMITTED, "Submitted")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="releases")
    # One release per post. Pressing Distribute twice returns the release you
    # already started rather than quietly making a second one.
    source_post = models.OneToOneField("Post", on_delete=models.SET_NULL, null=True,
                                       blank=True, related_name="release")
    # A collab is the other thing that becomes a release — more often, in fact,
    # since a deal is where the finished master usually lands.
    source_deal = models.OneToOneField("CollabDeal", on_delete=models.SET_NULL, null=True,
                                       blank=True, related_name="release")

    title = models.CharField(max_length=160, blank=True, default="")
    artist_name = models.CharField(max_length=120, blank=True, default="")
    genre = models.CharField(max_length=40, blank=True, default="")

    # The four assets, in the post's own slot names so the copy is a copy.
    audio_url = models.CharField(max_length=500, blank=True, default="")     # the song
    video_url = models.CharField(max_length=500, blank=True, default="")     # music video
    artwork_url = models.CharField(max_length=500, blank=True, default="")   # cover image
    lyrics = models.TextField(blank=True, default="")                        # txt lyrics

    # What a post can't know.
    release_date = models.DateField(null=True, blank=True)
    isrc = models.CharField(max_length=15, blank=True, default="")
    explicit = models.BooleanField(default=False)

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    # What a distributor will not take a release without. Artwork is on this
    # list because every store rejects a release that has none, and finding
    # that out after submitting is the worst place to learn it.
    REQUIRED = (("title", "a title"), ("artist_name", "an artist name"),
                ("audio_url", "the song itself"), ("artwork_url", "cover art"))

    # Editable after it has gone out — which is most of it. Stores take an
    # updated cover, a new video, corrected lyrics and a fixed explicit flag
    # long after release, so refusing every edit would be stricter than the
    # shops we're sending to.
    #
    # The two that are NOT here identify the recording itself: swapping the
    # master or the ISRC under a live release makes it a different record
    # wearing the same name. Those need a new release, and the refusal says so.
    LOCKED_ONCE_SUBMITTED = {"audio_url": "the master audio", "isrc": "the ISRC"}

    def missing(self):
        return [label for field, label in self.REQUIRED if not getattr(self, field)]

    def refresh_status(self):
        """Draft until it's complete, ready once it is. Never downgrades a
        release that has already gone out."""
        if self.status == self.STATUS_SUBMITTED:
            return self.status
        self.status = self.STATUS_DRAFT if self.missing() else self.STATUS_READY
        return self.status


class OccOutput(models.Model):
    """A piece of work OCC took in and handed back — in the PostZ format.

    Two halves, deliberately kept apart:

    * **What went in** — `input_text` and `input_items`, the prompt and the
      attachments the member gave OCC. Kept because "what did I ask for" is the
      first question anyone has when they look at an output a week later.
    * **What came out** — the PostZ field names exactly: title, description,
      media_type/media_url, image_url, lyrics, items. Same names as `Post` and
      `CollabDeal` so a share is a copy, not a translation. Three composers
      accepting three shapes is how they drift.

    An output is the member's private working material until they share it.
    Sharing creates a real `Post`, and from then on the output's `item_key` IS
    that post's key — ratings, likes and comments land on the one surface other
    members can actually see. A second rateable item space that nothing renders
    would be exactly the kind of number-with-no-data-behind-it this app keeps
    having to fix.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="occ_outputs")
    # Which task produced it, when one did. SET_NULL because deleting the task
    # log shouldn't take the work with it.
    task = models.ForeignKey("OccTask", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="outputs")
    tab = models.CharField(max_length=32, blank=True, default="")   # the OCC tab it came from

    # ---- what went in
    input_text = models.TextField(blank=True, default="")
    input_items = models.JSONField(default=list, blank=True)   # [{url, type, title, lyrics}]

    # ---- what came out, in the PostZ format
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    media_type = models.CharField(max_length=24, blank=True, default="")
    media_url = models.CharField(max_length=500, blank=True, default="")
    image_url = models.CharField(max_length=500, blank=True, default="")
    lyrics = models.TextField(blank=True, default="")
    items = models.JSONField(default=list, blank=True)
    genre = models.CharField(max_length=40, blank=True, default="")
    skills_used = models.JSONField(default=list, blank=True)
    # The combined price of its skills, recorded on the output. Sharing it is free.
    skill_cost_cents = models.PositiveIntegerField(default=0)

    shared_post = models.ForeignKey("Post", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="occ_outputs")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    @property
    def item_key(self):
        """Where this work is rated, liked and commented — or None.

        Not `occ:<id>`: until it's shared there is no screen another member
        could open, and an item key nobody can reach collects nothing.
        """
        return f"post:{self.shared_post_id}" if self.shared_post_id else None


# ---------------------------------------------------------------------------
# FileZ — the filesystem OCC can hold between turns
# ---------------------------------------------------------------------------

def normalize_occ_path(raw):
    """A member- or model-supplied path, reduced to a safe relative one — or None.

    This is the single gate every file operation goes through, and it returns
    None rather than raising so a bad path from the MODEL is an error the model
    reads and retries, not a 500 the member sees.

    What it refuses, and why each one is here rather than assumed:

    * ``..`` anywhere — the whole point. These paths become real files inside a
      sandbox in Phase 1, so a stored ``../../etc/passwd`` is a traversal that
      was written to the database weeks earlier and fired later.
    * Absolute paths and Windows drive letters — they escape the project root
      the moment they are joined to it.
    * Backslashes — normalised to ``/`` rather than rejected, because a member
      pasting a Windows path means the same file, but a separator we don't
      understand is a segment check we didn't really do.
    * NUL bytes — they truncate paths in C-level filesystem calls, so a name
      that looks safe in Python can be a different name on disk.
    * ``.`` and empty segments — harmless individually, but they mean two rows
      can name one file, and a uniqueness constraint that can be sidestepped by
      writing ``src//main.py`` is not a constraint.
    """
    from .catalog import OCC_MAX_PATH_CHARS

    text = str(raw or "").strip().replace("\\", "/")
    if not text or "\x00" in text:
        return None
    # Drive letters escape before any segment logic gets a chance.
    if len(text) > 1 and text[1] == ":":
        return None
    segments = []
    for segment in text.split("/"):
        if segment in ("", "."):
            continue            # collapse, don't reject — "src//main.py" is one file
        if segment == "..":
            return None         # never resolvable to something inside the root
        segments.append(segment)
    if not segments:
        return None
    path = "/".join(segments)
    return path if len(path) <= OCC_MAX_PATH_CHARS else None


class OccFile(models.Model):
    """One file in one of a member's OCC projects.

    Rows rather than real files on purpose. The sandbox is created and destroyed
    per session, Render's disk is ephemeral, and the frontend deploys itself —
    so the only place a project can actually live between turns is the database
    the rest of the app already trusts.

    `path` is always relative and always normalised (see `normalize_occ_path`);
    it is the join key the sandbox materialises from, so an unchecked one here
    is a traversal there.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="occ_files")
    # A plain name, not a foreign key. A project is a namespace, not a thing
    # with its own settings — and a table whose only column is a name is a table
    # that has to be kept in step with this one for no gain.
    project = models.CharField(max_length=80, default="main")
    path = models.CharField(max_length=200)
    content = models.TextField(blank=True, default="")
    # Which task last wrote it, when one did. SET_NULL so pruning the task log
    # never deletes a member's source.
    task = models.ForeignKey("OccTask", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="files")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("project", "path")
        constraints = [
            # One row per file. Without this, two writes racing on the same path
            # leave two rows and `read` returns whichever the ordering happens
            # to pick — a file that changes when nobody wrote to it.
            models.UniqueConstraint(fields=["user", "project", "path"],
                                    name="occ_file_unique_path"),
        ]
        indexes = [models.Index(fields=["user", "project"])]

    def __str__(self):
        return f"{self.project}/{self.path}"


# ---------------------------------------------------------------------------
# GameZ — games built here, playable here
# ---------------------------------------------------------------------------

def game_bundle_path(instance, filename):
    """Built games are namespaced per member, like every other upload."""
    return f"games/{instance.user_id}/{instance.id or 'new'}/{filename}"


class Game(models.Model):
    """A game a member built in OCC, and the bundle you can actually play.

    GameZ has been a tab in `occ_spec.py` and a routing-table entry
    (`EXPORT_ROUTES["game"] -> gamez:mine`) with nothing behind either of them.
    This is the thing they were pointing at.

    Web games, deliberately — the code lives in an `OccFile` project, the build
    runs in the sandbox, and the output is static files served in a sandboxed
    frame. Unity and Unreal need licence seats and toolchains measured in tens of
    gigabytes, which is a different product; a game nobody can play without
    leaving the app is the dead end this codebase keeps closing.

    Assets are `Upload` rows via `GameAsset` rather than a second file system,
    so a member's sprites and audio count against the storage quota they already
    have and `storage_used_bytes` keeps telling the truth.
    """
    STATUS_DRAFT = "draft"          # code exists, never built
    STATUS_BUILDING = "building"
    STATUS_PLAYABLE = "playable"    # a bundle exists and can be served
    STATUS_FAILED = "failed"        # the build ran and didn't produce one
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"), (STATUS_BUILDING, "Building"),
        (STATUS_PLAYABLE, "Playable"), (STATUS_FAILED, "Failed"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="games")
    title = models.CharField(max_length=160)
    # Validated against occ_spec.GAME_GENRES rather than a choices= list, so the
    # taxonomy stays in the one file that already defines it. A second copy here
    # is how 17 advertised languages ended up with 12 runners.
    genre = models.CharField(max_length=40, blank=True, default="")
    subgenre = models.CharField(max_length=80, blank=True, default="")
    description = models.TextField(blank=True, default="")

    # Which OCC project holds the source. A name, matching OccFile.project —
    # the code is those rows, and the game is what a build turns them into.
    project = models.CharField(max_length=80, default="main")

    # Blank means "there is nothing to build" — the project's files ARE the
    # game, which is true of most small web games (an index.html, a main.js and
    # some sprites). That case is zipped directly and costs nothing. A command
    # here means a real build, which needs the sandbox and is charged for it.
    build_command = models.CharField(max_length=200, blank=True, default="")

    status = models.CharField(max_length=10, choices=STATUS_CHOICES,
                              default=STATUS_DRAFT)
    # The built bundle: a zip of static files. Stored rather than rebuilt on
    # demand because a build costs sandbox seconds and a play should not.
    bundle = models.FileField(upload_to=game_bundle_path, blank=True, null=True)
    bundle_bytes = models.PositiveBigIntegerField(default=0)
    entry = models.CharField(max_length=200, default="index.html")
    build_detail = models.TextField(blank=True, default="")
    built_at = models.DateTimeField(null=True, blank=True)

    plays = models.PositiveIntegerField(default=0)
    # Private until the member says otherwise — the same rule OccOutput follows.
    shared_post = models.ForeignKey("Post", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="games")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self):
        return f"{self.title} <{self.user}>"

    @property
    def playable(self):
        """Whether there is actually something to play.

        Computed from the bundle, never from `status` alone — a status that says
        playable with no file behind it is a Play button that lies, which is the
        failure this whole tab is being built to stop repeating.
        """
        return bool(self.status == self.STATUS_PLAYABLE and self.bundle)

    @property
    def item_key(self):
        """Where the game is rated and commented — or None until it's shared."""
        return f"post:{self.shared_post_id}" if self.shared_post_id else None


class GameAsset(models.Model):
    """One binary asset belonging to a game — a sprite, a sound, a font.

    A join rather than a second file model. `Upload` already has the FileField,
    the size accounting and the per-member namespacing, and `storage_used_bytes`
    already sums it; a parallel table would mean a member's game assets did not
    count against the quota their tier actually sells them.
    """
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="assets")
    upload = models.ForeignKey(Upload, on_delete=models.CASCADE,
                               related_name="game_assets")
    # Where it lands in the built game, relative to the bundle root. Normalised
    # through the same gate as OccFile — this becomes a real path at build time.
    path = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("path",)
        constraints = [
            models.UniqueConstraint(fields=["game", "path"],
                                    name="game_asset_unique_path"),
        ]

    def __str__(self):
        return f"{self.game_id}:{self.path}"


# ---- JournalZ 📔 — the diary, and the one app whose default is silence.
#
# Every other surface in Music ConnectZ publishes. PostZ, CollabZ, BattleZ,
# DirectZ — you make a thing and the room sees it. A diary is the opposite
# promise, and the promise is the product: an entry is PRIVATE unless the member
# does something deliberate to change that.
#
# Which is why the tagging on it is careful rather than clever. An entry can tag
# members and a place like a post can, but a tag on a private entry is a note to
# yourself: nobody is notified, nobody can read it, and the coordinates never
# leave the author. Sharing is what turns a tag into a mention — see
# `journalz.py`, where that transition is the only place a notification is sent.
#
# `mood` and `weather` carry the two things Diarium-style journals have always
# kept beside the words. They are FACTS about the day, recorded by the member —
# not scores. Nothing in this app rates a journal entry, and nothing should: a
# number on somebody's diary is the exact shape of the failure CLAUDE.md names,
# a score you could get a good one of without getting good at anything.
JOURNAL_MOODS = [
    ("great", "Great 😄"), ("good", "Good 🙂"), ("ok", "OK 😐"),
    ("low", "Low 🙁"), ("rough", "Rough 😣"),
]
JOURNAL_MOOD_KEYS = [k for k, _ in JOURNAL_MOODS]

# What one entry can carry, before the tier caps bite. Hard ceilings on the
# JSON columns so a client bug can't write a megabyte of tags.
JOURNAL_MAX_TAGS = 60
JOURNAL_MAX_PEOPLE = 30
JOURNAL_MAX_ITEMS = 24  # StatZ's attachments on an entry (24 since the Dec 2026 ladder raise)


class Journal(models.Model):
    """A named journal beside the member's main one (`journals`: Free 3, Premium 6, StatZ 12).

    The MAIN journal is not a row: an entry with no `journal` is in it, which is why existing entries needed
    no backfill and why deleting a journal can put its entries back there rather than destroy them. A journal
    is a way to FILE entries and says nothing about who may read them: visibility stays per entry, private by
    default, so making a journal can never widen anything.
    """
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="journals")
    name = models.CharField(max_length=40)
    color = models.CharField(max_length=10, default="cyan")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(Lower("name"), "owner", name="uniq_journal_name_per_owner")]

    def __str__(self):
        return f"{self.name} <{self.owner}>"


class JournalTemplate(models.Model):
    """A member's own entry skeleton: a title, some body and tags to start an entry from (`journal_templates`: Free 3,
    Premium 6, StatZ 12, beside the built-in starters, which are code and never counted).

    It is text the member wrote to write FROM, so it holds no people, place, attachments or visibility: an entry made
    from it is private like any other, and a template can never widen anything.
    """
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="journal_templates")
    name = models.CharField(max_length=40)
    title = models.CharField(max_length=160, blank=True, default="")
    body = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(Lower("name"), "owner", name="uniq_journal_template_name_per_owner")]

    def __str__(self):
        return f"{self.name} <{self.owner}>"


class VisibleEntryManager(models.Manager):
    """`JournalEntry.objects`: every entry EXCEPT the ones in the Trash.

    The Trash fails CLOSED, as Incognito does. About twenty places read entries (the diary, calendar, stats, export, the coach,
    streaks, Lilith's verified actions, tagged-in readers); auditing each to ask "would this show something the member deleted?" is
    a claim nobody keeps true as code is added. So a trashed entry is simply not in `objects`, and a path nobody thought about
    cannot show it. The few that must see it (the Trash itself, restore, the account's own export, the duplicate preview, the
    purge) opt in with `JournalEntry.everything`. Cascades use the plain base manager, so a trashed entry still goes with its account.
    """
    def get_queryset(self):
        return super().get_queryset().filter(trashed_at__isnull=True)


class JournalEntry(models.Model):
    """One day, written down. Private by default — see the module note above."""

    VIS_PRIVATE = "private"
    VIS_RESTRICTED = "restricted"
    VIS_PUBLIC = "public"
    # Same three words PostZ uses, in the same order, because a member who has
    # learned what "restricted" means on a post should not have to learn it
    # again here. The DEFAULT is the difference: a post is public, a diary
    # entry is not.
    VIS_CHOICES = [(VIS_PRIVATE, "Just me"), (VIS_RESTRICTED, "Members only"),
                   (VIS_PUBLIC, "Public")]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="journal_entries")
    # The day the entry is ABOUT, which is not always the day it was written —
    # writing up Saturday on Sunday morning is the normal case, not the edge
    # one. `created_at` keeps the writing time; this keeps the day it belongs to,
    # and every calendar, streak and On-This-Day read goes through it.
    day = models.DateField(db_index=True)
    title = models.CharField(max_length=160, blank=True, default="")
    # TextField for the same reason Profile.bio is one: the cap belongs to the
    # member's tier (unlimited at StatZ), so no column width can express it.
    body = models.TextField(blank=True, default="")
    mood = models.CharField(max_length=12, blank=True, default="", choices=JOURNAL_MOODS)
    weather = models.CharField(max_length=40, blank=True, default="")
    # Free-text tags, lowercased on the way in. The member's own vocabulary,
    # not a fixed taxonomy — a diary that only accepts the app's words is a form.
    tags = models.JSONField(default=list, blank=True)
    # Usernames tagged on the entry. Kept as names rather than a join table for
    # the same reason Post.contributors is: an entry is a document, and a
    # deleted account should leave the sentence it was written in intact. The
    # rows that MATTER — who was told — are JournalMention.
    people = models.JSONField(default=list, blank=True)
    # Where it happened. The name always travels with a shared entry; the
    # coordinates only do when `place_exact` is on. Off by default, because
    # "the pub on Dorset Road" and "51.4571, -2.5891" are not the same
    # disclosure and only one of them is a place a stranger can wait at.
    place_name = models.CharField(max_length=120, blank=True, default="")
    place_lat = models.FloatField(null=True, blank=True)
    place_lng = models.FloatField(null=True, blank=True)
    place_exact = models.BooleanField(default=False)
    # Attachments, in PostZ's `items` shape [{url, type, title, lyrics}] so a
    # shared entry hands its media straight to `create_post` and the coach can
    # read a take off a journal entry without it being posted first.
    items = models.JSONField(default=list, blank=True)
    visibility = models.CharField(max_length=12, choices=VIS_CHOICES, default=VIS_PRIVATE)
    # The post this entry was published as, when it was. SET_NULL so deleting
    # the post never takes the diary entry with it — the entry is the original
    # and the post is the copy, never the other way round.
    shared_post = models.ForeignKey("Post", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="journal_entries")
    # Which journal it is filed in; None is the main journal. SET_NULL, so deleting a journal files its entries
    # back in the main one instead of deleting a member's words.
    journal = models.ForeignKey("Journal", on_delete=models.SET_NULL, null=True, blank=True, related_name="entries")
    # The member's own mark that they want to find this one again. Not a rating: nothing reads it but the filter.
    starred = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    # When the member deleted it. Set means "in the Trash": restorable until the purge, and invisible to every reader but the Trash.
    trashed_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = VisibleEntryManager()
    everything = models.Manager()

    class Meta:
        ordering = ("-day", "-created_at")
        indexes = [models.Index(fields=["author", "day"])]

    def __str__(self):
        return f"{self.day} {self.title or '(untitled)'} <{self.author}>"

    @property
    def is_private(self):
        return self.visibility == self.VIS_PRIVATE


class JournalMention(models.Model):
    """A member who was actually TOLD they were tagged in an entry.

    Separate from `JournalEntry.people` on purpose, and the separation is the
    privacy rule made structural: `people` is what the author wrote down, this
    is what left the author's account. A private entry has names in `people` and
    no rows here, and that is what makes tagging safe to offer on a diary.

    One row per (entry, member), so re-sharing an entry can't notify the same
    person twice — the same discipline PostShare uses for its reward.
    """
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE,
                              related_name="mentions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="journal_mentions")
    notified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("entry", "user")
        ordering = ("-notified_at",)

    def __str__(self):
        return f"{self.entry_id} → {self.user}"


# Steps on the join funnel, in the order a visitor actually clears them.
# A closed set on purpose — see FunnelEventView.ALLOWED_KINDS — so a typo on
# the client can't quietly start a new, never-analysed event kind.
FUNNEL_KINDS = (
    ("landing_view", "Landing page viewed"),
    # Which landing button sent them to the trial: the headline, the "what you do
    # now vs here" comparison, or the doors further down. landing_view -> try_view
    # says how many went; this says what convinced them, which is the question the
    # comparison exists to answer.
    ("landing_cta", "Landing button to the trial pressed"),
    # A real tap, scroll or key on the front page, once a visit (try_engage's twin): a person who looked and left, or nobody at all.
    ("land_engage", "Landing page touched or scrolled"),
    ("try_view", "Trial take screen opened"),
    # A real tap, scroll or key press on the trial screen. 156 browsers opened
    # the trial and 1 pressed anything, and nothing could say whether the other
    # 155 were people who looked and left or page loads nobody was behind (a
    # link preview, a crawler). Those need opposite fixes: one is the page, the
    # other is the traffic. Fired once per visit, from a trusted input event.
    ("try_engage", "Trial screen touched or scrolled"),
    # /studio: record a few seconds with no account, hear it through a vocal chain, join to keep it. One kind a step, so the owner
    # can see which of the three calls to action people stop at.
    ("studio_view", "Studio try-it page opened"),
    ("studio_take", "Studio take recorded"),
    ("studio_chain", "Studio vocal chain tapped"),
    ("studio_join", "Studio: join to keep it pressed"),
    # Between opening the trial and getting a number there is a RECORDER, and
    # for the whole life of this funnel it was one unmeasured step. Thirteen
    # visitors opened the trial in a month and one got a score, and nothing
    # here could say whether the other twelve refused the mic, recorded and
    # never sent, or sent and were failed by the coach — three problems with
    # three different fixes, indistinguishable from the only two rows that
    # existed. Each of these is one thing that can go wrong, named.
    # The door was SHUT before they could touch anything. `available: false`
    # hides every control on the trial — upload, mic and camera all vanish —
    # so a visitor who was refused and a visitor who looked and left produce
    # exactly the same two rows: a try_view and nothing after it.
    #
    # That is the same gap the five kinds below were added to close, one step
    # earlier and worse, because it sits on the step the whole funnel hangs
    # on. 18 opened the trial and 1 started the recorder, and nothing here can
    # say whether the other 17 were uninterested or were told no — and those
    # need opposite fixes, one a product problem and one a cap that is set
    # wrong.
    ("try_blocked", "Trial door was shut"),
    ("try_record", "Trial recorder started"),
    ("try_mic_denied", "Trial mic refused"),
    ("try_attach", "Trial file attached"),
    ("try_send", "Trial take sent to the coach"),
    ("try_failed", "Trial take came back with no score"),
    ("try_scored", "Trial take scored"),
    # The other trial door, and the one with no permission prompt in front of
    # it. 87% of arrivals never opened the recorder at all, so the funnel
    # needs to be able to see a visitor who took the questionnaire instead —
    # otherwise the lower-floor door looks like no traffic.
    ("quiz_view", "PersonalitieZ test opened"),
    ("quiz_done", "PersonalitieZ test finished"),
    # Someone handed their score to somebody else. The only step here that
    # points OUTWARD — every other kind measures a visitor moving down the
    # funnel, this one measures them widening the top of it.
    ("try_shared", "Trial score shared"),
    # They typed an email under their score so we could send it and remind
    # them to come back. The only trial step that can produce a SECOND visit,
    # which is the thing the coach is actually for. The address itself never
    # comes here — see RetakeReminder.
    ("try_email", "Trial score emailed for a retake"),
    ("register_view", "Register screen opened"),
    # The submit was REFUSED. register_view -> register_success could not say
    # whether the people in between left or were told no: 7 opened the form,
    # 0 created an account, and the rule that refuses (a weak password, a
    # taken handle) is the very thing recently tightened. The form shows the
    # server's sentence, but a sentence on one person's screen is not a number.
    ("register_fail", "Account creation was refused"),
    ("register_success", "Account created"),
    ("login_success", "Logged in"),
    # WHAT HAPPENS NEXT, which this funnel has never been able to see. It ends
    # at "account created" — but an account that never finishes onboarding is
    # not a member, it is a row, and the difference is invisible from here.
    #
    # These three were already being fired by the client and REJECTED as
    # unknown kinds, so they have been costing a 400 per press and measuring
    # nothing. That is the same failure the recorder kinds were added to fix,
    # and it is worth noticing that a closed set catches the typo and cannot
    # catch the omission — the client looks identical either way.
    #
    # Short names on purpose. `kind` is varchar(20) and these arrived from the
    # client as onboarding_preferences_confirmed, which is 32 — Django's own
    # system check refuses the model, so it would have failed the build rather
    # than shipped, but the rest of this list is terse (try_send, quiz_done)
    # and matching it is better than widening a column to fit one name.
    ("onboard_habit", "Onboarding habit created"),
    ("onboard_skip", "Onboarding habit skipped"),
    ("onboard_prefs", "Onboarding preferences confirmed"),
    # The "I already have one" OAuth link, which shipped silently broken and
    # was fixed this session. The client swallows a link failure so the member
    # is not blocked by it, which is right — and means the only way anybody
    # would ever learn it had broken again is this number.
    ("oauth_linked", "OAuth linked after login"),
    ("oauth_link_fail", "OAuth link failed after login"),
)


class FunnelEvent(models.Model):
    """One step of the join funnel, from a visitor who may have no account yet.

    Before this there was no way to answer "where do people drop off before
    joining" except by guessing — no analytics of any kind ran on the
    logged-out path. `anon_id` is a UUID the client makes up and keeps in
    localStorage; it identifies a BROWSER for one session's worth of funnel
    steps, never a person, and nothing here is exported or joined against
    Users — see FunnelSummaryView, which only ever returns counts.
    """
    kind = models.CharField(max_length=20, choices=FUNNEL_KINDS, db_index=True)
    anon_id = models.CharField(max_length=64, db_index=True)
    # Free-form, small, server-validated shape per kind (e.g. {"app_key": "singz"}
    # on a trial event) — never free text a visitor typed, which is what keeps
    # this from becoming a place PII could land by accident.
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.kind} @ {self.created_at:%Y-%m-%d %H:%M}"


class FunnelExclusion(models.Model):
    """A browser the owner has said is theirs, so its steps are not counted.

    The owner tests the trial door as a stranger, and a funnel this small
    shows one person retrying a refused mic 21 times as a finding. Excluded at
    READ time, in the summary, so it is retroactive for everything that browser
    already logged and reversible by deleting the row. Nothing is deleted from
    FunnelEvent: the events happened.

    A browser id, never a person - same promise as FunnelEvent.anon_id.
    """
    anon_id = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"exclude {self.anon_id[:8]}"


class CoachProfile(models.Model):
    """Coaching studio: track student relationships, portfolio, and lesson marketplace.

    Path 3 of monetization — lesson marketplace. A coach sets a per-minute rate
    and students book lessons via Call. Ratings come from CoachReview rows after
    the lesson is complete. Verification counts actual completed lessons, so a
    coach with 0 lessons is featured nowhere until they have a real review.

    Three things make this affordable:

      * `average_rating` is computed on read from CoachReview rows (not cached),
        so a review that is later disputed never orphans a cached number.
      * `verified_lesson_count` is incremented ONCE per Call that reaches
        STATUS_ENDED, not re-counted from CallZ rows on every read.
      * `featured_until` is a nullable timestamp — a coach with no students
        never touches the featured list, and a featured window that has passed
        is instantly cleared on next read (no cron needed).

    The Call model holds the actual call and escrow, carrying the
    lesson_rate_cents_per_min snapshot from here at ring time.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coach_profile"
    )
    bio = models.TextField(max_length=500, blank=True, default="")
    specializations = models.JSONField(
        default=list, blank=True, help_text="List of instruments/styles coached"
    )
    students_count = models.IntegerField(default=0, db_index=True)
    takes_rated = models.IntegerField(default=0)
    avg_rating_quality = models.FloatField(null=True, blank=True)  # 1-5 from student feedback

    # Referral bonuses tracking
    referral_spinaz_earned = models.IntegerField(default=0)

    # Path 3: Lesson Marketplace
    lesson_rate_cents_per_min = models.PositiveIntegerField(default=100)  # $0.01/sec = $0.60/min
    verified_lesson_count = models.PositiveIntegerField(default=0, db_index=True)
    featured_until = models.DateTimeField(null=True, blank=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["-verified_lesson_count"]),
                   models.Index(fields=["featured_until"])]

    @property
    def average_rating(self):
        """Compute average rating from CoachReview rows. Returns None if no reviews."""
        reviews = self.user.coach_reviews.all()
        if not reviews.exists():
            return None
        return sum(r.rating for r in reviews) / reviews.count()

    def __str__(self):
        return f"Coach {self.user} ({self.students_count} students)"


class StudentRelationship(models.Model):
    """Track student-coach relationships."""
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coach_relationships"
    )
    coach = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="students"
    )
    referral_code = models.CharField(max_length=20, unique=True, blank=True, default="")

    takes_submitted = models.IntegerField(default=0)
    takes_rated = models.IntegerField(default=0)

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("student", "coach")
        ordering = ("-joined_at",)

    def __str__(self):
        return f"{self.student} → {self.coach}"


class TakeRating(models.Model):
    """Coach rating of a student's vocal take (pitch, timing, tone)."""
    coach = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="take_ratings"
    )
    take = models.ForeignKey("Post", on_delete=models.CASCADE, related_name="coach_ratings")

    # Substance-first: measure real dimensions, not feelings
    pitch_accuracy = models.IntegerField(null=True, blank=True, help_text="0-100%")
    timing_accuracy = models.IntegerField(null=True, blank=True, help_text="0-100%")
    tone_quality = models.IntegerField(null=True, blank=True, help_text="0-100%")

    # Coach commentary
    notes = models.TextField(max_length=1000, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("coach", "take")
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.coach} rated {self.take_id}"


class PracticeSession(models.Model):
    KIND_METZ = "metz"
    KIND_TUNERZ = "tunerz"
    KIND_CHORDZ = "chordz"
    KIND_DRUMZ = "drumz"

    KIND_CHOICES = [
        (KIND_METZ, "MetZ - Metronome"),
        (KIND_TUNERZ, "TunerZ - Pitch Detection"),
        (KIND_CHORDZ, "ChordZ - Chord Library"),
        (KIND_DRUMZ, "DrumZ - Beat Pad"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="practice_sessions")
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    duration_seconds = models.IntegerField(default=0)
    bpm = models.IntegerField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} practiced {self.kind} for {self.duration_seconds}s"


class DrumPattern(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="drum_patterns")
    name = models.CharField(max_length=100)
    kit_name = models.CharField(max_length=50, default="acoustic")
    bpm = models.IntegerField(default=120)
    pattern_length = models.IntegerField(default=16)
    pattern_data = models.JSONField(default=list)
    is_public = models.BooleanField(default=False)
    shares_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user}: {self.name} ({self.kit_name})"


class ToolPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tool_preferences")
    metz_settings = models.JSONField(default=dict, blank=True)
    tunerz_settings = models.JSONField(default=dict, blank=True)
    chordz_settings = models.JSONField(default=dict, blank=True)
    drumz_settings = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Preferences for {self.user}"


class PatternShare(models.Model):
    pattern = models.ForeignKey(DrumPattern, on_delete=models.CASCADE, related_name="shares")
    shared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pattern_shares_given")
    shared_with = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pattern_shares_received", null=True, blank=True)
    app_key = "drumz"
    target = models.CharField(max_length=200, default="drumz:patterns")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Pattern {self.pattern.id} shared by {self.shared_by}"


class DrillTake(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="drill_takes")
    weak_note = models.CharField(max_length=10)
    original_frequency = models.FloatField()
    original_cents_off = models.IntegerField()
    accuracy_percent = models.IntegerField(default=0, help_text="0-100 accuracy % when ending the drill")
    duration_seconds = models.IntegerField(default=0)
    final_frequency = models.FloatField(null=True, blank=True, help_text="Last detected frequency in Hz")
    final_cents_off = models.IntegerField(null=True, blank=True, help_text="Deviation from target at end of drill")
    improvement = models.IntegerField(null=True, blank=True, help_text="Cents closer to target: original - final")
    key_context = models.CharField(max_length=20, null=True, blank=True, help_text="Musical key (e.g., A major)")
    bpm_context = models.IntegerField(null=True, blank=True, help_text="Song BPM from coach context")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} drilled {self.weak_note} (acc {self.accuracy_percent}%)"


def default_reminder_times():
    """Existing habits were reminded once at 6pm; keep that until changed."""
    return [18]


class Habit(models.Model):
    """Daily/weekly habits for members. Converts trial users to active members."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="habits")
    title = models.CharField(max_length=100, help_text="e.g., 'Daily vocal warmup'")
    app_key = models.CharField(max_length=20, default="singz", help_text="singz, rapz, etc")
    FREQUENCY_CHOICES = [("daily", "Daily"), ("weekly", "Weekly")]
    frequency = models.CharField(max_length=10, choices=FREQUENCY_CHOICES, default="daily")
    # When to be reminded. weekdays: 0=Mon..6=Sun, empty = every day.
    # reminder_times: local hours 0-23, one reminder each per day it applies.
    weekdays = models.JSONField(default=list, blank=True, help_text="0=Mon..6=Sun; empty = every day")
    reminder_times = models.JSONField(default=default_reminder_times, blank=True,
                                      help_text="Local hours 0-23 to remind at")
    last_completed = models.DateTimeField(null=True, blank=True, help_text="Last time user marked it done")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} — {self.title} ({self.frequency})"


class UserPreferences(models.Model):
    """User onboarding preferences: notifications, language, sounds."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="onboarding_preferences")
    notifications_enabled = models.BooleanField(default=True, help_text="Receive daily habit reminders")
    LANGUAGE_CHOICES = [
        ("en", "English"),
        ("es", "Español"),
        ("fr", "Français"),
        ("de", "Deutsch"),
        ("pt", "Português"),
        ("ja", "日本語"),
    ]
    language = models.CharField(max_length=5, choices=LANGUAGE_CHOICES, default="en")
    sound_enabled = models.BooleanField(default=True, help_text="Play sound effects")
    # Parcel Primate email. OFF until the member turns it on: following
    # somebody is consent to see their posts, not to receive their mail.
    campaign_email = models.BooleanField(default=False, help_text="Email me campaigns from people I follow")
    welcome_email = models.BooleanField(default=True, help_text="Email me the getting-started reminders (one-click unsubscribe in each)")
    # Push notifications (push.py). Kinds the member switched OFF, their
    # timezone (sent by the browser at subscribe), and quiet hours in that
    # timezone — nothing buzzes between quiet_start and quiet_end.
    push_muted = models.JSONField(default=list, blank=True)
    push_tz = models.CharField(max_length=64, blank=True, default="")
    quiet_start = models.PositiveSmallIntegerField(default=22)
    quiet_end = models.PositiveSmallIntegerField(default=8)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} — {self.language}, notifications={'on' if self.notifications_enabled else 'off'}"


class PushSubscription(models.Model):
    """One browser/device a member allowed to receive push notifications.

    The endpoint is the push service's address for that browser. It can run
    past 500 characters, so it is a TextField and uniqueness rides on its
    SHA-256 instead — a unique index on a long text column is a Postgres
    error, not a constraint.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.TextField()
    endpoint_hash = models.CharField(max_length=64, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    last_ok = models.DateTimeField(null=True, blank=True)


class PushLog(models.Model):
    """One push that went out — what the daily cap counts."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_log")
    kind = models.CharField(max_length=16)
    sent_at = models.DateTimeField(auto_now_add=True, db_index=True)


class ParcelCampaign(models.Model):
    """One Parcel Primate send — what went, to whom, through which doors.

    Kept so the sender has a history to look back at, and so the per-tier
    weekly count is a row count rather than a guess.
    """
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parcel_campaigns")
    subject = models.CharField(max_length=160)
    body = models.TextField(blank=True, default="")
    audience = models.CharField(max_length=16)
    channels = models.JSONField(default=list, blank=True)
    recipients = models.PositiveIntegerField(default=0)
    messaged = models.PositiveIntegerField(default=0)
    emailed = models.PositiveIntegerField(default=0)
    post = models.ForeignKey("Post", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # Wave 1: a campaign can wait. A draft counts against nothing; a scheduled one holds its place in the week it was
    # scheduled; `sent_at` is when it actually went (the weekly count reads it). Rows from before this were all sent.
    STATUSES = ("draft", "scheduled", "sending", "sent")
    status = models.CharField(max_length=10, default="sent", db_index=True)
    send_at = models.DateTimeField(null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    fail_note = models.CharField(max_length=200, blank=True, default="")
    # Wave 2: an A/B subject line. Each recipient of the DMs and emails gets A or B by `parcel.variant_of` (a hash
    # of the campaign and the person, so it is the same answer at send and at results time and stores no per-person
    # row). `variant_counts` is how many people each one went to; the public post always carries subject A.
    subject_b = models.CharField(max_length=160, blank=True, default="")
    variant_counts = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("-created_at",)


class ParcelTemplate(models.Model):
    """A saved subject + body to start a campaign from. How many is the tier's (`parcel_templates`)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parcel_templates")
    name = models.CharField(max_length=60)
    subject = models.CharField(max_length=160, blank=True, default="")
    body = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        unique_together = (("user", "name"),)


class ParcelGroup(models.Model):
    """A sender's own hand-picked list of followers — a label only they see. It is an audience, never a way round
    consent: a member is reached through it only while they still follow the owner and no block stands. How many
    is the tier's (`parcel_groups`)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parcel_groups")
    name = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        unique_together = (("user", "name"),)


class ParcelGroupMember(models.Model):
    group = models.ForeignKey(ParcelGroup, on_delete=models.CASCADE, related_name="members")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("group", "member"),)


class ParcelLink(models.Model):
    """One link in a sent campaign's body. A click goes through it so the sender can see how many PEOPLE clicked."""
    campaign = models.ForeignKey(ParcelCampaign, on_delete=models.CASCADE, related_name="links")
    idx = models.PositiveSmallIntegerField()
    url = models.URLField(max_length=2000)

    class Meta:
        ordering = ("idx",)
        unique_together = (("campaign", "idx"),)


class ParcelClick(models.Model):
    """A recipient opened a campaign link. Once per person per link per door; the sender only ever sees counts."""
    link = models.ForeignKey(ParcelLink, on_delete=models.CASCADE, related_name="clicks")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    via = models.CharField(max_length=7)      # "message" | "email"
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("link", "recipient", "via"),)


class ParcelSequence(models.Model):
    """Parcel Primate wave 3: a short series of messages that goes to each NEW follower by itself — a welcome now,
    a follow-up a few days later. It acts for its owner, so it is StatZ's (it rests, kept, without StatZ)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parcel_sequences")
    name = models.CharField(max_length=60)
    trigger = models.CharField(max_length=16, default="new_follower")
    # [{"day": 0, "subject": "...", "body": "..."}] — `day` counts from the day the person followed.
    steps = models.JSONField(default=list, blank=True)
    channels = models.JSONField(default=list, blank=True)       # "message" | "email"
    enabled = models.BooleanField(default=False)
    # Only people who followed AFTER this are enrolled: turning a sequence on never reaches back to old followers.
    enabled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")


class ParcelSequenceRun(models.Model):
    """One person on one sequence. Once per person for life (unique), so unfollowing and following again does not
    start the welcome over."""
    sequence = models.ForeignKey(ParcelSequence, on_delete=models.CASCADE, related_name="runs")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    joined_at = models.DateTimeField()                         # when they followed: the clock every step counts from
    step = models.PositiveSmallIntegerField(default=0)         # the next step to go
    next_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=8, default="active")   # active | done | stopped
    stop_reason = models.CharField(max_length=10, blank=True, default="")   # unfollowed | blocked | age | lapsed | asked
    sent = models.JSONField(default=list, blank=True)          # step indexes that actually went
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("sequence", "recipient"),)
        indexes = [models.Index(fields=["state", "next_at"])]


class BodieZExerciseManager(models.Manager):
    def visible(self, user):
        """The library plus this member's own custom exercises — the only
        exercises they may see, log, plan or set a goal against."""
        return self.filter(models.Q(created_by__isnull=True) | models.Q(created_by=user))

    def library(self):
        return self.filter(created_by__isnull=True)


class BodieZExercise(models.Model):
    """The movement library. Seeded once by a data migration, not per-user —
    a member picks from this list rather than typing a free-text name, so a
    routine's exercises can be grouped and charted by muscle group later
    without parsing prose.

    EQUIPMENT_CHOICES grew from five to eight — ez_bar, kettlebell and cable
    split off what "machine" and "dumbbell" were quietly standing in for.
    Two mislabeled rows (`Tricep Pushdown` as "machine" when it's a cable
    stack, `Kettlebell Swing` as "dumbbell" because kettlebell didn't exist
    yet) are corrected in the migration that adds these — a wrong equipment
    tag is the same failure the filter this drives exists to prevent: a
    member who owns a cable machine and nothing else filtering to "machine"
    would miss the tricep exercise built for exactly their setup.

    Deliberately NOT expanded: no separate `incline_bench` / `decline_bench`
    equipment value. A bench angle changes which exercise you're doing, not
    which tool you own — "Incline Barbell Bench Press" and "Flat Barbell
    Bench Press" are both `equipment="barbell"`, and the angle lives in the
    NAME, the way ExRx.net's own exercise database and every commercial gym
    log (Strong, Jefit itself) already draw this line. Equipment answers "can
    I even attempt this" (do I own a barbell); modeling angle as equipment
    would answer a question nobody asks a filter — "which bench" — while
    making the real one ("do I have a barbell") one dropdown option out of
    eleven instead of one out of eight.
    """
    # NULL = the shared library everyone sees. Set = a custom exercise the
    # member made for themselves: visible to them alone, and never part of the
    # library, the trial door, or anyone else's picker.
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.CASCADE, related_name="bodiez_custom_exercises")
    name = models.CharField(max_length=80)
    # Jefit's own eleven groups (Abs, Back, Biceps, Cardio, Chest, Forearms,
    # Glutes, Shoulders, Triceps, Upper Legs, Lower Legs), plus one Jefit
    # doesn't have: this library's compound lifts (Burpee, Clean and Press,
    # kettlebell work) genuinely train more than one region, and forcing each
    # into a single dominant muscle would misdescribe what it trains — see
    # migration 0145's docstring for the decision. "Arms" and "Legs" are
    # GONE, not aliased: a member filtering to "Biceps" who got "Arms"
    # results back (Barbell Curl AND Barbell Tricep Extension) would have a
    # filter that doesn't filter, the same failure PersonalitieZ's undeclared
    # state exists to prevent on a different field.
    MUSCLE_CHOICES = [
        ("abs", "Abs"), ("back", "Back"), ("biceps", "Biceps"),
        ("cardio", "Cardio"), ("chest", "Chest"), ("forearms", "Forearms"),
        ("glutes", "Glutes"), ("shoulders", "Shoulders"), ("triceps", "Triceps"),
        ("upper_legs", "Upper Legs"), ("lower_legs", "Lower Legs"),
        ("full_body", "Full Body"),
    ]
    muscle_group = models.CharField(max_length=12, choices=MUSCLE_CHOICES)
    EQUIPMENT_CHOICES = [
        ("bodyweight", "Bodyweight"), ("dumbbell", "Dumbbell"),
        ("barbell", "Barbell"), ("ez_bar", "EZ Bar"),
        ("kettlebell", "Kettlebell"), ("machine", "Machine"),
        ("cable", "Cable / Pulley"), ("band", "Band"),
    ]
    equipment = models.CharField(max_length=12, choices=EQUIPMENT_CHOICES)
    # A link to a real demonstration — never hosted here, never fabricated.
    # Blank for every seeded exercise: this codebase has no media pipeline for
    # exercise photography and no rights to any third party's GIFs, and
    # inventing a URL to fill this field would be exactly the kind of
    # decoration the substance rule exists to keep out — a member clicking a
    # dead or wrong link is worse than a row with nothing to click. It reads
    # through the SAME "outside link, new tab, never framed" rule
    # `widgetz.py` already applies to a member's own posted links: nothing
    # here has been through `links.scanner()`, so it is never a candidate for
    # StatZ's framed-page treatment, whatever the tier.
    demo_url = models.CharField(max_length=300, blank=True, default="")
    # Accessibility, stated per exercise rather than guessed by a filter.
    #
    # `positions` is the set of body positions the movement CAN be done in,
    # comma-separated (a Bicep Curl is "standing,seated"; a Bench Press is
    # "lying"). A member who cannot walk is not asking for "easy" exercises,
    # they are asking for the ones that do not need them on their feet — and
    # only the exercise knows that.
    #
    # `needs_arms` / `needs_legs` say whether that limb must actively move
    # the load or hold the body up. A Leg Press needs legs and not arms; a
    # Bench Press needs arms and not legs (feet planted is a preference, not
    # the movement). Both default to TRUE and positions to "standing":
    # an untagged exercise is treated as needing everything, so a new row
    # nobody classified is hidden from an accessibility filter rather than
    # offered to somebody who cannot do it. A false "you can do this" is the
    # expensive mistake; a missing option is a gap somebody can see and fill.
    POSITION_CHOICES = [
        ("standing", "Standing"), ("seated", "Seated"), ("lying", "Lying"),
        ("kneeling", "Kneeling"), ("floor", "On the floor"),
    ]
    positions = models.CharField(max_length=40, default="standing")
    needs_arms = models.BooleanField(default=True)
    # Of the exercises that need arms: can it be done with ONE, as a normal way
    # to do it (a single-arm dumbbell row, a single-handle cable press)? False
    # when unsure — a mistaken False hides a lift, a mistaken True offers one
    # somebody cannot do.
    one_arm_ok = models.BooleanField(default=False)
    # Same for legs: a normal way to do it on ONE leg (single-leg press, curl).
    one_leg_ok = models.BooleanField(default=False)
    needs_legs = models.BooleanField(default=True)

    objects = BodieZExerciseManager()

    class Meta:
        ordering = ("muscle_group", "name")
        constraints = [
            # Library names stay unique, as when the column was unique=True;
            # a member's own names are unique among THEIR exercises, so two
            # members may each have a "Sled Push" and neither sees the other's.
            models.UniqueConstraint(fields=["name"], condition=models.Q(created_by__isnull=True),
                                    name="bodiez_exercise_library_name_uniq"),
            models.UniqueConstraint(fields=["created_by", "name"], condition=models.Q(created_by__isnull=False),
                                    name="bodiez_exercise_custom_name_uniq"),
        ]

    def __str__(self):
        return self.name

    @property
    def position_list(self):
        return [p for p in (self.positions or "").split(",") if p]


class BodieZAccess(models.Model):
    """What a member's body can and cannot do, so BodieZ only offers what is
    possible. One row per member, written only by them.

    Three independent answers, never a single "disability" flag — somebody
    who cannot walk can usually use both arms, and somebody with one arm
    out of action can usually still do a seated leg press. Collapsing those
    into one switch would hide exercises a member CAN do.

    - `seated_or_lying_only` — cannot stand or walk; only show exercises that
      can be done seated or lying.
    - `arms_ok` / `legs_ok` — when False, hide every exercise that needs
      that limb. Unusable legs implies seated/lying (see
      `bodiez.accessible`), because a standing exercise is a leg exercise
      whether or not it is filed under one.

    This stores what the member told us. Nothing is inferred from what they
    log, and it never moves a rating, a score or a goal.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="bodiez_access")
    seated_or_lying_only = models.BooleanField(default=False)
    arms_ok = models.BooleanField(default=True)
    # Can use ONE arm, not none: offers only exercises that work an arm at a
    # time. Ignored when `arms_ok` is False — no arms is the stricter answer.
    one_arm_only = models.BooleanField(default=False)
    # Same for legs: can use ONE leg. Ignored when `legs_ok` is False.
    one_leg_only = models.BooleanField(default=False)
    legs_ok = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


# The blueprint gives BodieZ the same five-bucket scheduler Lilith already
# has — Inbox/Today/Upcoming/Anytime/Someday — plus Trash, because a deleted
# routine landing straight in the database with no undo is a harsher edit
# than anything else in this bucket system allows. Kept as BodieZ's OWN tuple
# rather than reusing Lilith's `BUCKETS`: the labels and emoji the blueprint
# gives each app disagree (Lilith's Today is "‼️", BodieZ's is "💪"), and a
# shared tuple would mean one of the two apps rendering the wrong glyph.
BODIEZ_BUCKETS = (
    ("inbox", "Inbox 📥"),
    ("today", "Today 💪"),
    ("upcoming", "Upcoming 📅"),
    ("anytime", "Anytime 🏋️"),
    ("someday", "Someday 🧠"),
    ("trash", "Trash 🚮"),
)


BODIEZ_DAY_TAGS = (
    ("mon", "Mon"), ("tue", "Tue"), ("wed", "Wed"), ("thu", "Thu"),
    ("fri", "Fri"), ("sat", "Sat"), ("sun", "Sun"), ("any", "Any"),
)


class BodieZCustomDay(models.Model):
    """A day the member named themselves ("Leg day", "Gym with Sam").

    `BODIEZ_DAY_TAGS` is the weekday list and stays as it was; this is the
    member's own list beside it, for the split that is not a calendar day.
    A routine carries ONE of the two, never both. Per-member, so a name is
    only unique among that member's own days.
    """
    user = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="bodiez_custom_days")
    name = models.CharField(max_length=30)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.user} — {self.name}"


class BodieZStepLog(models.Model):
    """One entry of steps a member added — from a watch or typed in. A day's
    total is the SUM of its entries, so logging twice adds rather than
    overwrites. Nothing here is scored: a count is a count."""
    user = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="bodiez_step_logs")
    count = models.PositiveIntegerField()
    logged_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-logged_at", "-id")

    def __str__(self):
        return f"{self.user} +{self.count}"


class BodieZRoutine(models.Model):
    """A saved training plan. `exercises` is JSON for display — the same
    shape `PostContributor` and `CollabParticipant` warn against reading back
    with Python for anything at scale, but a routine has at most a few dozen
    rows and is only ever read by its owner, so there is nothing here a
    lookup table would earn its keep on.

    `bucket` + `scheduled_for` are the Jefit-style scheduler the blueprint
    asks BodieZ to have — a routine dreamed up gets typed into Inbox, moved to
    Today when it's the one you're doing now, or given a date and it shows up
    in Upcoming. `scheduled_for` is a DATE, not a datetime: a training day is
    a day, and a time-of-day field here would be a second place BodieZ's own
    calendar semantics live once one gets built.

    `day_tag` is a DIFFERENT axis from either of those, and was missing
    outright until a member's real Jefit export showed the gap: `bucket` is
    a WORKFLOW state (where a routine sits before/after it's run) and
    `scheduled_for` is one SPECIFIC calendar date, but neither can say "this
    is a Monday routine" as a recurring fact independent of any particular
    week. Worse, `bucket`+`scheduled_for` both assume ONE routine occupies a
    slot — the export had three different named Monday sessions ("chest 1",
    "Band arm1", "New chest") a member picks between week to week, which a
    single-slot model can't represent at all. `day_tag` is many-to-one on
    purpose: any number of routines can carry "mon", and the member decides
    which one to run on a given Monday, same as Jefit's own day-tag chips.
    `"any"` is the day-agnostic bucket the export also used for accessory
    work (ab/leg finishers) that isn't tied to a specific day — kept apart
    from a blank tag so "untagged, never assigned" and "deliberately every
    day" read differently on a routine list.

    It is deliberately just a label, not a schedule: it does not create
    calendar entries, does not conflict-check against `scheduled_for`, and
    does not drive any reminder. A member can day_tag a routine AND give it
    a scheduled_for date; the two answer different questions ("what kind of
    day is this for" vs "when, specifically, am I doing it").
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="bodiez_routines")
    title = models.CharField(max_length=80)
    # A short note on the WHOLE plan — "recovery in chair", "deload week" —
    # distinct from the title the same way Jefit's own routine name and
    # routine description are two separate fields. Optional: most routines
    # need no context beyond their name, and a blank field costs nothing.
    description = models.CharField(max_length=200, blank=True, default="")
    # [{exercise_id, sets, reps, order}, ...]
    exercises = models.JSONField(default=list)
    bucket = models.CharField(max_length=10, choices=BODIEZ_BUCKETS, default="inbox", db_index=True)
    day_tag = models.CharField(max_length=3, choices=BODIEZ_DAY_TAGS, blank=True, default="")
    # The member's own day instead of a weekday; deleting the day un-tags the
    # routine rather than deleting it.
    custom_day = models.ForeignKey(BodieZCustomDay, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="routines")
    # A key of bodiez.GOALS (validated there, which is where the protocol and
    # its citation live) — blank when the routine was built without one.
    goal = models.CharField(max_length=20, blank=True, default="")
    scheduled_for = models.DateField(null=True, blank=True)
    # Who built it — a LABEL for the routine list, never a permission. A
    # routine the Coach built is the member's the moment it is saved, and
    # every one of them goes through the same designer to be edited; this
    # only lets the list say where each one came from, so "the Coach made
    # this" and "I made this" are both visible and both editable.
    SOURCE_CHOICES = (
        ("member", "Yours"),
        ("coach", "Coach-built"),
        ("session", "From a workout"),
        ("trial", "From the trial"),
        ("shared", "Copied from a member"),
    )
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="member")
    # Shared routines (bodiez_shared.py): when set, other members in the same age group can see and copy it. Opt-in per
    # routine, cleared by un-sharing. `copied_from` is where a copy came from; the copy count is DERIVED from it (distinct
    # members), never stored, so it cannot drift. SET_NULL: un-sharing or deleting the original leaves every copy whole.
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    copied_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="copies")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return f"{self.user} — {self.title}"


class BodieZAutoTrim(models.Model):
    """One lift BodieZ trimmed FOR the member in one session (`bodiez_autotrim.py`): left part-done when they moved on,
    so its target became the sets done. A row per (session, lift), so a lift counts once however often it is re-trimmed;
    the tier's number is a count of these over a rolling 24 hours. Nothing about the sets themselves lives here."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bodiez_autotrims")
    session = models.ForeignKey("BodieZSession", on_delete=models.CASCADE, related_name="autotrims")
    exercise_id = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = (("session", "exercise_id"),)
        indexes = [models.Index(fields=["user", "created_at"])]


class BodieZSession(models.Model):
    """One workout, live or finished. `ended_at` null means in progress —
    the same null-means-open shape `TakeAnalysis.analyzed_at` uses, so a
    session list can tell "still training" from "finished at 6:03pm" without
    a separate status column that could disagree with the timestamps.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="bodiez_sessions")
    routine = models.ForeignKey(BodieZRoutine, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="sessions")
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    # Typed in afterwards rather than logged live. The sets still count, but
    # nothing the server MEASURES (rest between sets, how long it took) exists
    # for it, and it is never shown as if it did.
    backfilled = models.BooleanField(default=False)
    # Lifts the member did back to back, as [[exercise_id, exercise_id], ...] — ANY two lifts of the session, because
    # a logged workout has no "adjacent rows" the way a routine does (a lift's sets can be spread across the session).
    # Cleaned on every write (`bodiez.clean_pairs`): two distinct lifts, each in at most one pair. Saving the session as
    # a routine turns these into the routine's own adjacent `group` pairs, so a superset made while logging is not lost.
    superset_pairs = models.JSONField(default=list, blank=True)
    # Today's plan on this session: the drag order, the set targets put over the routine's, and which targets auto-trim
    # set (`bodiez.clean_plan_state`). On the account so a phone and a laptop open the session as it was left.
    plan_state = models.JSONField(default=dict, blank=True)
    # The last time the screen said this open workout was still being used (`ping`) or a change was saved to it.
    # Idle-end reads it beside the latest logged set (bodiez.close_idle_sessions).
    last_active_at = models.DateTimeField(null=True, blank=True)
    # When the member chose to keep THIS session running on screen over other apps (`bodiez_float`). Null = never
    # chosen. Set once, by a conditional update, and never cleared: it is the row the tier's daily number counts,
    # and a counter you can reset is not a count. See `bodiez_float.py`.
    floated_at = models.DateTimeField(null=True, blank=True)
    # The member's own skills this workout was practice of ("bodybuilding"). Declared skills only (`skillcredit.py`).
    skills_used = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ("-started_at",)

    def __str__(self):
        return f"{self.user} — {self.started_at:%Y-%m-%d}"


class BodieZSet(models.Model):
    """One logged set inside a session. `weight_kg` null means bodyweight —
    not zero, for the same reason a coach score is null rather than 0 when
    nothing was measurable: a 0kg squat and a bodyweight squat are different
    facts and collapsing them would make the volume total lie.
    """
    session = models.ForeignKey(BodieZSession, on_delete=models.CASCADE, related_name="sets")
    exercise = models.ForeignKey(BodieZExercise, on_delete=models.CASCADE, related_name="+")
    set_number = models.PositiveSmallIntegerField()
    reps = models.PositiveSmallIntegerField()
    weight_kg = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    # Seconds since the previous set in this session, measured by the server at
    # log time — never typed by the member. Null on a session's first set.
    rest_seconds = models.PositiveIntegerField(null=True, blank=True)
    # Set once a pre-pounds set is re-read as pounds (see bodiez.LB_SWITCH_AT),
    # so the conversion can never be applied twice.
    converted_from_lb = models.BooleanField(default=False)
    # "" = done as the exercise is normally done; "arm"/"leg" = done with ONE
    # arm / ONE leg. A one-arm set at 40 is not a 40 set, so records, ratings
    # and "last time" compare a set only with sets done the same way.
    one_sided = models.CharField(max_length=3, blank=True, default="")
    # Where the member PUT this set in a typed-in or edited workout (1-based). 0 on a set
    # logged live, which reads in the order it happened. Without it, dragging an
    # exercise or a set into a new order saved and came back in creation order.
    position = models.PositiveIntegerField(default=0)
    # "" = a working set; "warmup" / "drop" / "failure" (bodiez.SET_KINDS). A warm-up is left out of
    # everything that MEASURES (records, Brolic, plan completion, progress, last-time weights) and kept in
    # the session's totals; drop and failure are labels and count as working sets.
    kind = models.CharField(max_length=7, blank=True, default="")
    # How hard the member SAYS the set was, 1-10 in halves (bodiez.RPE_*). Declared, never inferred, and read by
    # nothing that measures: not records, Brolic, plan completion or any badge (test_bodiez_rpe walks the source).
    rpe = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("session_id", "set_number")

    def __str__(self):
        return f"{self.session_id} — {self.exercise.name} x{self.reps}"


# Four kinds — every one is a target `bodiez.goal_progress` can compute from
# rows this app already logs, deliberately never a fifth "custom" kind with a
# member-typed target and no way to check it: the substance rule's test
# ("could a member get a good number without doing the work?") has an easy
# yes for a goal nothing measures.
BODIEZ_GOAL_KINDS = (
    ("strength", "Strength"),      # an exercise + a target weight (+ optional reps)
    ("frequency", "Frequency"),    # sessions per week
    ("count", "Total workouts"),   # lifetime finished-session count
    ("bodyweight", "Body weight"), # a target on BodieZWeightLog
)


class BodieZGoal(models.Model):
    """A body, strength, habit or performance target — the blueprint's own
    examples ("benching 225", "training 4 days a week", "completing 100
    workouts", "losing 15 pounds") map onto the four kinds above one for one.

    `starting_value` is snapshotted at CREATION for `bodyweight` goals only —
    the direction (losing vs gaining) has to be read against where the member
    started, and a starting point that could drift after the fact would let
    the goal rewrite its own difficulty. Strength/frequency/count all read
    live off logged data instead, so they need no baseline of their own.

    Achievement is never persisted — `bodiez.goal_progress` computes it fresh
    on every read from the member's actual rows. A goal that could go stale
    between "achieved" and the data that made it true is worse than
    recomputing a cheap comparison every time.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="bodiez_goals")
    kind = models.CharField(max_length=12, choices=BODIEZ_GOAL_KINDS)
    title = models.CharField(max_length=80)
    exercise = models.ForeignKey(BodieZExercise, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+")
    target_value = models.DecimalField(max_digits=8, decimal_places=2)
    target_reps = models.PositiveSmallIntegerField(null=True, blank=True)
    starting_value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} — {self.title}"


class BodieZWeightLog(models.Model):
    """One body-weight check-in. Its only consumer is a `bodyweight` goal's
    progress read — this is not the start of a Nutrition or body-composition
    feature, which stays explicitly out of scope, the same line the module
    docstring already draws."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="bodiez_weight_logs")
    weight_kg = models.DecimalField(max_digits=6, decimal_places=2)
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-logged_at",)

    def __str__(self):
        return f"{self.user} — {self.weight_kg}kg"


class BodieZLiftNote(models.Model):
    """A note that stays with a lift for one member (bodiez_notes.py). One per member per lift; blank deletes it."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bodiez_lift_notes")
    exercise = models.ForeignKey(BodieZExercise, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=500)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("user", "exercise"),)


class BodieZLiftRest(models.Model):
    """How long this member rests after this lift (bodiez_rest.py). One per member per lift; none means the workout's rest."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bodiez_lift_rests")
    exercise = models.ForeignKey(BodieZExercise, on_delete=models.CASCADE, related_name="+")
    seconds = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("user", "exercise"),)


class CalendarEvent(models.Model):
    """A member's own calendar event (calendarz_mine.py): private, names nobody, invites nobody. Deleted with the account."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="calendar_events")
    title = models.CharField(max_length=120)
    day = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    # CalendarZ wave 2: a repeating event is ONE row plus a rule. Occurrences are worked out when the calendar is read,
    # never stored, so there is nothing to drift. `skips` are the ISO days the member took out of the series.
    repeat = models.CharField(max_length=7, blank=True, default="")          # "" | daily | weekly | monthly | yearly
    repeat_until = models.DateField(null=True, blank=True)
    skips = models.JSONField(default=list, blank=True)
    # CalendarZ wave 3 (calendarz_remind.py): ONE reminder per event. `reminded_for` is the occurrence day already told.
    remind = models.CharField(max_length=7, blank=True, default="")          # "" | morning | hour | hours3 | day
    reminded_for = models.DateField(null=True, blank=True)
    # CalendarZ wave 4 (calendarz_import.py): a fingerprint of the file's UID, so importing the same file again adds nothing.
    ext_id = models.CharField(max_length=40, blank=True, default="", db_index=True)
    # CalendarZ wave 5: where it is, in the member's own words. Text only: nothing is looked up or sent anywhere.
    location = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        ordering = ["day", "start_time", "id"]
        indexes = [models.Index(fields=["user", "day"])]


class BodieZMeasurement(models.Model):
    """One tape measurement (bodiez_lifts.py): which part, in centimetres, when. Private to the member, never rated, never
    compared with anybody, and never turned into a body-fat figure — it is a number a member checks against their own
    last one. Deleting the account deletes them (CASCADE)."""
    KINDS = (("waist", "Waist"), ("chest", "Chest"), ("hips", "Hips"), ("neck", "Neck"),
             ("arm", "Upper arm"), ("forearm", "Forearm"), ("thigh", "Thigh"), ("calf", "Calf"))
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bodiez_measurements")
    kind = models.CharField(max_length=8, choices=KINDS)
    cm = models.DecimalField(max_digits=5, decimal_places=1)
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-logged_at",)
        indexes = [models.Index(fields=["user", "kind", "-logged_at"])]

    def __str__(self):
        return f"{self.user} — {self.kind} {self.cm}cm"


# BodieZ's Recovery piece was the one line in the blueprint that had no code
# behind it yet: "soreness, sleep quality, fatigue, rest days... readiness
# before training." Every earlier BodieZ screen already answers "what did
# you do" — Recovery is the first one that has to answer "should you," and
# that question has a much older paper trail than this codebase does.
#
# Three traditions land on the identical structural claim — rest is not a
# lifestyle preference an athlete opts into, it is COMMANDED, on a schedule,
# to the same degree the work itself is:
#
#   Exodus 23:12 (New International Version): "Six days do your work, but on
#   the seventh day do not work... so that your ox and your donkey may rest."
#   The command names the LABORING BODY specifically, not just the task left
#   undone — rest is owed to the animal that did the work, which is closer to
#   "your legs get today off" than to a wellness suggestion.
#
#   Qur'an 78:9 (Saheeh International): "And made your sleep for rest." Rest
#   is listed as a designed FUNCTION of the body, not a gap between the
#   functions that matter — the same reframing `days_trained_last_7d` forces
#   on BodyMap's "overworked" status: training every day isn't discipline
#   past a point, it's the absence of the thing the body was built to do.
#
#   Mark 6:31 (English Standard Version): "Come away by yourselves to a
#   desolate place and rest a while." Said to people who had just done
#   real, good work and were about to keep doing it without stopping — the
#   text does not wait for them to break down first.
#
# None of that licenses a fabricated "readiness score" — the substance rule
# draws that line regardless of what inspired the feature, so `readiness()`
# below returns SELF-REPORTED numbers and a real training-day count, never a
# single number pretending to average them.
class BodieZRecoveryLog(models.Model):
    """One daily check-in: soreness, sleep quality, fatigue, each 1-5, a
    member's own words about their own body. Never inferred, never derived
    from training data — a soreness number this app computed FOR somebody
    would be a claim about their body they never made, which is a different
    failure than a fake rating but the same shape: a number invented in place
    of one that had to come from the person it's about.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="bodiez_recovery_logs")
    soreness = models.PositiveSmallIntegerField()
    sleep_quality = models.PositiveSmallIntegerField()
    fatigue = models.PositiveSmallIntegerField()
    notes = models.CharField(max_length=280, blank=True, default="")
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-logged_at",)

    def __str__(self):
        return f"{self.user} — soreness {self.soreness}, fatigue {self.fatigue}"


class BodieZAIRead(models.Model):
    """One paid AI read in BodieZ, kept so the member can reopen and export it.

    `read` is the AI reading a session, routine or muscle from the LOGS; `form`
    is the AI watching one video of one set. Only the result is kept — the video
    is sent for the read and never stored (bodiez_ai.py). A spend that was not
    charged (an unreadable video) writes no row.
    """
    KIND_CHOICES = (("read", "Log read"), ("form", "Form check"))
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="bodiez_ai_reads")
    kind = models.CharField(max_length=8, choices=KIND_CHOICES)
    scope = models.CharField(max_length=10, blank=True, default="")   # session|routine|muscle
    ref = models.CharField(max_length=40, blank=True, default="")     # its id, or the muscle key
    title = models.CharField(max_length=120)
    exercise = models.ForeignKey(BodieZExercise, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+")
    result = models.JSONField(default=dict)
    charged_cents = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} — {self.kind}: {self.title}"


class TakeAnalysis(models.Model):
    upload = models.OneToOneField(Upload, on_delete=models.CASCADE, related_name="analysis")
    detected_notes = models.JSONField(default=list, help_text="[{note, freq, cents_off, timestamp}]")
    weak_notes = models.JSONField(default=list, help_text="[{note, freq, cents_off}] notes consistently off")
    timing_issues = models.JSONField(default=dict, help_text="{rushing_count, dragging_count}")
    # Null means nothing was measurable — no voiced frame in the take. It is
    # NOT zero: telling somebody they sang 0% in tune when what happened is
    # that we never heard a note is a fake number, and a fake one ends the
    # question an empty one invites.
    overall_pitch_accuracy = models.IntegerField(
        null=True, blank=True, help_text="0-100% of sung frames in tune; null if nothing was measurable")
    analysis_status = models.CharField(
        max_length=20,
        choices=[("pending", "Pending"), ("done", "Done"), ("failed", "Failed")],
        default="pending"
    )
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    analyzed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Analysis for {self.upload.id} ({self.analysis_status})"


# ---- Getting the money OUT ---------------------------------------------------
#
# Everything above moves money AROUND: a booking pays a host, a collab releases
# escrow, a royalty cashout turns `royalties_cents` into `money_cents`. Every
# one of those is a column in our own table moving to another column in our own
# table. Until this, there was no way for a member to end up holding the money
# anywhere but here — "get paid for it" meant store credit.
#
# Two rows, because they answer two different questions and have different
# lifetimes: WHERE the money goes (once per member, and the provider owns the
# bank details, not us) and WHAT was sent (once per withdrawal, kept forever).


class PayoutAccount(models.Model):
    """Where a member's withdrawals land — held by the provider, not by us.

    We store an opaque account id and nothing else. No bank number, no sort
    code, no tax form: those live with the provider, who is regulated to hold
    them and who does the identity checks. The less of this we have, the less
    of it we can lose.

    `payouts_enabled` is the provider's answer, mirrored, never our guess.
    Onboarding is a conversation between the member and the provider that can
    pause for days on a document, so the flag is refreshed from them rather
    than inferred from having reached the end of a form.
    """
    PROVIDER_STRIPE = "stripe"
    PROVIDER_CHOICES = [(PROVIDER_STRIPE, "Stripe")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="payout_account")
    provider = models.CharField(max_length=12, choices=PROVIDER_CHOICES,
                                default=PROVIDER_STRIPE)
    account_id = models.CharField(max_length=120, blank=True, default="")
    # The provider's verdict, not ours. False until they say otherwise.
    payouts_enabled = models.BooleanField(default=False)
    # What they still want, in their words, so a stalled onboarding can say why.
    requirements = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} → {self.provider}:{self.account_id or 'unlinked'}"


class Payout(models.Model):
    """One withdrawal, and the record of what happened to it.

    Never deleted and never edited backwards. A member asking "where did my
    $40 go" needs a row that says what was asked for, what was sent, what it
    cost and what the provider said — a balance that changed with nothing
    behind it is what LogZ exists to stop.

    The money leaves the wallet when the row is written, in the same
    transaction, and comes BACK if the provider refuses. That order is
    deliberate and it is the whole safety design: paying first and debiting
    afterwards can pay out money we then fail to charge for, which is
    unrecoverable. Debiting first can at worst hold a member's money for the
    seconds it takes to fail, and then return it.
    """
    STATUS_REQUESTED = "requested"   # money is out of the wallet, provider not yet told
    STATUS_PAID = "paid"             # provider accepted it
    STATUS_FAILED = "failed"         # provider refused; money returned
    STATUS_CHOICES = [
        (STATUS_REQUESTED, "Requested"),
        (STATUS_PAID, "Paid"),
        (STATUS_FAILED, "Failed — returned to wallet"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="payouts")
    # Gross is what leaves the wallet; net is what they receive. Both stored,
    # because a fee that has to be re-derived from two numbers is a fee that
    # will eventually be re-derived wrongly.
    amount_cents = models.PositiveIntegerField()
    fee_cents = models.PositiveIntegerField(default=0)
    net_cents = models.PositiveIntegerField()
    provider = models.CharField(max_length=12, default=PayoutAccount.PROVIDER_STRIPE)
    # Null rather than "" until the provider names it: several blank strings
    # would collide under unique, several NULLs do not.
    provider_ref = models.CharField(max_length=120, null=True, blank=True,
                                    default=None, unique=True)
    # Ours, generated per attempt, handed to the provider so a retry of the
    # same withdrawal cannot become a second payment.
    idempotency_key = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_REQUESTED, db_index=True)
    # The provider's words, kept verbatim. "It didn't work" is not an answer a
    # member can act on; "your bank rejected the account number" is.
    failure_reason = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        return f"{self.user} −{self.amount_cents}c {self.status}"


class SignBonusAward(models.Model):
    """One ZodiacZ bonus, paid once.

    The row IS the dedup: `unique_together` on (user, sign, tier) is what makes
    "once each" a fact rather than a check somebody can race. `awarded_on` is a
    date rather than a timestamp because the cap it serves is a daily one, and
    a date compares without a timezone argument at every call site.

    `sign` is stored alongside the user rather than read back from the profile,
    because a birthday can be corrected. A member who fixes theirs should not
    be able to collect the same tier twice under a new sign, and the owner
    reading this table later needs to know which sign actually paid.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="sign_bonuses")
    sign = models.CharField(max_length=16)
    tier = models.CharField(max_length=8)        # base | stretch
    action = models.CharField(max_length=32)
    amount = models.PositiveIntegerField(default=0)
    awarded_on = models.DateField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "sign", "tier")
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user} · {self.sign} · {self.tier} · +{self.amount}"


class OfferDismissal(models.Model):
    """A member closed an offer, and it does not come back.

    Rule 5 of `offerz_engine`, and the one that decides whether this feature is
    a promotion or an obstruction. An offer that reappears after being shut is
    not marketing, it is a thing being done TO somebody, and the only answer
    they have left is to stop opening the app.

    Keyed by the offer's string key rather than a foreign key: offers live in
    code, not in the database, so a row here survives an offer being reworded
    and a dismissal of a deleted offer is harmless dead weight rather than a
    dangling reference.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="offer_dismissals")
    offer_key = models.CharField(max_length=48)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "offer_key")

    def __str__(self):
        return f"{self.user} dismissed {self.offer_key}"


# --------------------------------------------------------------- Lilith
# From the blueprint, unchanged. `auto` and `statz` exist so a task's ORIGIN
# is stored rather than guessed — it is what decides whether it may pay.
KINDS = (
    ("quick", "Quick Tap ⚡"),
    ("standard", "Standard Task ✅"),
    ("deep", "Deep Work 🧠"),
    ("boss", "Boss Task 👑"),
    ("auto", "Auto Task 🤖"),
    ("statz", "StatZ Task 🌟"),
)

BUCKETS = (
    ("inbox", "Inbox 📥"),
    ("today", "Today ‼️"),
    ("upcoming", "Upcoming ❗"),
    ("anytime", "Anytime 👐🏼"),
    ("someday", "Someday ❓"),
    ("logbook", "Logbook 🧾"),
    ("trash", "Trash 🚮"),
)

# WHERE a task came from, which is the whole basis of what it may pay.
#
#   self      — the member typed it. Nothing verified it happened.
#   platform  — it points at a real action with its own economy.
#   auto      — an automation rule made it. Pays no currency, ever: the
#               blueprint's own rule is that automation must not create
#               pay-to-win progression, and a rule that mints 🍥 while you
#               sleep is exactly that.
SOURCES = (("self", "Typed by the member"),
           ("platform", "Points at a real action"),
           ("auto", "Made by an automation rule"))

#
# The task manager's columns. The reward RULES — what pays what, and the
# caps that stop it being a faucet — are in apps/economy/lilith_taskz.py.
class LilithArea(models.Model):
    """A named area of life above projects (lilith_projects.py, wave 8). A label only: pays nothing, moves nothing."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lilith_areas")
    name = models.CharField(max_length=60)
    position = models.PositiveIntegerField(default=0)   # wave 12: the member's own order; ties fall back to the name
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "name", "id")


class LilithProject(models.Model):
    """A named group of tasks (lilith_projects.py). A container only: it pays nothing, ticks nothing and never moves a task."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lilith_projects")
    area = models.ForeignKey("LilithArea", null=True, blank=True, on_delete=models.SET_NULL, related_name="projects")
    name = models.CharField(max_length=60)
    note = models.CharField(max_length=500, blank=True, default="")
    done_at = models.DateTimeField(null=True, blank=True)
    position = models.PositiveIntegerField(default=0)   # wave 12: the member's own order among open projects
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("done_at", "position", "name")


class LilithHeading(models.Model):
    """A named section inside a project (lilith_projects.py, wave 7). A label only: it pays nothing and moves nothing."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lilith_headings")
    project = models.ForeignKey("LilithProject", on_delete=models.CASCADE, related_name="headings")
    name = models.CharField(max_length=60)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "id")


class LilithTask(models.Model):
    """One thing to do.

    `app_key`/`target` are the cross-pollination rule applied to a to-do list:
    a task that says "record a Boss Take" carries WHERE that happens, so the
    row is a door rather than a sentence. A task nobody can act on from the
    list itself is the read-only surface CLAUDE.md calls unfinished.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="lilith_tasks")
    title = models.CharField(max_length=140)
    note = models.TextField(blank=True, default="")
    kind = models.CharField(max_length=10, choices=KINDS, default="standard")
    bucket = models.CharField(max_length=10, choices=BUCKETS, default="inbox", db_index=True)
    source = models.CharField(max_length=10, choices=SOURCES, default="self")
    # Where doing it actually happens. goToSpot(app_key, target) on the client.
    app_key = models.CharField(max_length=32, blank=True, default="")
    target = models.CharField(max_length=64, blank=True, default="")
    # The starter it was made from (lilith_starters.py), "" when the member wrote it.
    template = models.CharField(max_length=40, blank=True, default="")
    # When it went to the Trash (bucket == "trash"); emptied for good after TRASH_DAYS. Null otherwise.
    trashed_at = models.DateTimeField(null=True, blank=True)
    # A VERIFIED action (lilith_actions.py): Lilith ticks it herself when the platform's own
    # records show the member did the thing `goal` times since this task was made.
    action = models.CharField(max_length=24, blank=True, default="")
    goal = models.PositiveSmallIntegerField(default=1)
    due = models.DateTimeField(null=True, blank=True)
    # Things' "When": the DAY a task starts to matter (lilith_when.py). Parked in Upcoming until then, and moved
    # to Today by the board read on the day. Null = no date, a state of its own, never a default.
    start = models.DateField(null=True, blank=True)
    # "" (never), daily, weekdays, weekly or monthly. Ticking a repeating task makes the next one (lilith_when.py).
    repeat = models.CharField(max_length=8, blank=True, default="")
    # A reminder: "" (none), "start" (on its When day), "due" (on its due day) or "before" (the day before it is due),
    # at `remind_hour` in the member's own local time (lilith_remind.py). `reminded_for` is the target day already
    # reminded, so a task is reminded once per day it names and never twice.
    remind = models.CharField(max_length=6, blank=True, default="")
    remind_hour = models.PositiveSmallIntegerField(default=9)
    reminded_for = models.DateField(null=True, blank=True)
    # Wave 14 (lilith_remind.py): "tell me again at ..." after a reminder has gone off. One outstanding snooze a task; cleared when it fires.
    snoozed_until = models.DateTimeField(null=True, blank=True)
    # True for a copy a repeat made. It pays no 🍥: a copy nobody typed is automation, and automation may not mint.
    from_repeat = models.BooleanField(default=False)
    # Wave 15 (lilith_logbook.py): ticked once and taken back. It was paid then, so ticking it again pays nothing.
    reopened = models.BooleanField(default=False)
    # Wave 13 (lilith_evening.py): a Today task marked for the evening. Cleared when it leaves Today.
    evening = models.BooleanField(default=False)
    # Wave 4 (lilith_when.py): count the next one from the day it was ticked, and the last day a copy may land on.
    repeat_after = models.BooleanField(default=False)
    repeat_until = models.DateField(null=True, blank=True)
    # Wave 6: how many times it comes up in all, this one included; each copy carries one less. None = no count.
    repeat_times = models.PositiveSmallIntegerField(null=True, blank=True)
    # Wave 5: the project it belongs to (lilith_projects.py). Deleting the project keeps the task.
    project = models.ForeignKey("LilithProject", null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    # Wave 7: the section of the project it sits under. Deleting the heading keeps the task; leaving the project clears it.
    heading = models.ForeignKey("LilithHeading", null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    # The member's own order among tasks that sit together (same list, project and heading). 0 is
    # "never moved"; a move renumbers the group, so ties settle on the first one (lilith_order).
    position = models.PositiveIntegerField(default=0)
    # A task sits in an area directly only when it has no project; a project's tasks sit in the
    # project's area (lilith_projects.apply_area).
    area = models.ForeignKey("LilithArea", null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    # An upgrade that costs real money (a mic, a plugin, studio time). BudgetZ says whether it is
    # affordable THIS month and Lilith may then bring it to Today; nothing is spent or reserved.
    cost_cents = models.PositiveIntegerField(default=0)
    budget_category = models.CharField(max_length=40, blank=True, default="")
    routine = models.ForeignKey("LilithRoutine", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="tasks")
    done_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("done_at", "due", "-created_at")
        indexes = [models.Index(fields=["user", "bucket", "done_at"])]

    def __str__(self):
        return f"{self.title[:40]} ({self.bucket})"


class LilithCheckItem(models.Model):
    """One line of a task's checklist (lilith_checklist.py).

    A step inside a task, not a task: it pays nothing, counts toward no cap
    on open tasks and verifies nothing, so splitting a chore into twelve lines
    buys nothing but being able to see how far along it is.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="lilith_check_items")
    task = models.ForeignKey("LilithTask", on_delete=models.CASCADE, related_name="checks")
    text = models.CharField(max_length=140)
    done = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "id")


class LilithTag(models.Model):
    """One more door on a task: a tab and the control on it, the same pair a
    task's own `app_key`/`target` names, for work that happens in more than one
    place (record it in SingZ, post it in PostZ, enter it in BattleZ).

    Owner-only, and there is deliberately no visibility column: a tag that could
    be set to "shared" or "public" would promise a reader that nothing in the app
    shows. It pays nothing and moves no rating, balance or XP. lilith_tags.clean_tag
    checks the shape; the list of real tabs lives in the frontend.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="lilith_tags")
    task = models.ForeignKey("LilithTask", on_delete=models.CASCADE, related_name="tags")
    to_app_key = models.CharField(max_length=32)
    to_target = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(fields=["task", "to_app_key", "to_target"],
                                    name="lilith_tag_once_per_task"),
        ]

    def __str__(self):
        return f"{self.to_app_key}:{self.to_target} (task {self.task_id})"


class LilithRoutine(models.Model):
    """A habit, and the streak that is the only unfakeable thing in this app.

    `last_done` and `streak` are kept rather than derived because deriving a
    streak means walking every completion every time it renders, and this
    renders on every open.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="lilith_routines")
    title = models.CharField(max_length=140)
    note = models.TextField(blank=True, default="")
    # How often it is kept. The streak counts PERIODS in a row (days, ISO weeks, calendar
    # months), and `last_done` is the date it was last kept within one.
    CADENCES = (("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"))
    cadence = models.CharField(max_length=8, choices=CADENCES, default="daily")
    template = models.CharField(max_length=40, blank=True, default="")
    # A routine in the Trash is out of the ceiling, the sweep and the board, and restorable.
    trashed_at = models.DateTimeField(null=True, blank=True)
    # A VERIFIED action: kept by Lilith when the records show `goal` of it in the period.
    action = models.CharField(max_length=24, blank=True, default="")
    goal = models.PositiveSmallIntegerField(default=1)
    # Which real action closes it, when there is one. A routine pointing at a
    # platform action is worth more than one pointing at nothing, for the
    # same reason a task is.
    app_key = models.CharField(max_length=32, blank=True, default="")
    target = models.CharField(max_length=64, blank=True, default="")
    streak = models.PositiveIntegerField(default=0)
    longest = models.PositiveIntegerField(default=0)
    last_done = models.DateField(null=True, blank=True)
    # Which milestones have already paid. Once each, for life — a member who
    # breaks a 30-day run and rebuilds it is not paid for 7 and 30 again.
    paid_milestones = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-streak", "title")

    def __str__(self):
        return f"{self.title[:40]} · {self.streak}d"


class LilithPayout(models.Model):
    """Every coin Lilith has paid, and what for.

    The daily caps are counted off this table rather than a counter column,
    because a counter is a number that can be wrong and a ledger is a number
    that can be audited. It is also what LogZ would need to answer "why did I
    get this".
    """
    KIND_SELF = "self_task"
    KIND_VERIFIED = "verified_task"
    KIND_MILESTONE = "routine_milestone"
    KIND_SPONSOR = "sponsor_graduation"
    KIND_HELP = "help_graduated"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="lilith_payouts")
    kind = models.CharField(max_length=24, db_index=True)
    spinaz = models.PositiveIntegerField(default=0)
    # ⚡ is recorded beside 🍥 rather than folded into it. They are different
    # resources with different costs to us — one converts to model spend at
    # 10:1 and the other cannot leave the platform — so a ledger that added
    # them together could not answer the only question it exists for.
    energy = models.PositiveIntegerField(default=0)
    xp = models.PositiveIntegerField(default=0)
    # What earned it, so a payout can be traced and a milestone cannot be
    # claimed twice.
    ref = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)


class LilithSponsorship(models.Model):
    """Somebody helping somebody who is still new.

    The rule Corey asked for: pay MORE for helping an account that is still
    new, where "new" ends when they complete a real collab or battle with
    another member. The obvious version of that is farmable — make an alt,
    "help" it, collab with it, collect — so the payout is arranged so that
    doing it to yourself pays nothing:

    * It pays on the NEWCOMER'S graduation, not on the helper's activity. No
      graduation, no payout, however much helping was done.
    * The graduating collab or battle must be with somebody OTHER than the
      helper. A pair cannot be its own loop.
    * DupeZ vetoes it. Any strong signal tying the two accounts together and
      nothing is paid — that machinery already exists and already decides
      what "one person" means.
    * Once per newcomer, for life.
    """
    helper = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="lilith_sponsored")
    newcomer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="lilith_sponsors")
    created_at = models.DateTimeField(auto_now_add=True)
    graduated_at = models.DateTimeField(null=True, blank=True)
    paid = models.BooleanField(default=False)
    # Written down when it is refused, because a payout that silently does not
    # happen is indistinguishable from a bug.
    refused = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        unique_together = ("helper", "newcomer")
        ordering = ("-created_at",)


# ------------------------------------------------- the coach's own memory
#
# Every score the coach has ever produced was returned to the browser and
# dropped. Nothing stored one — `TakeAnalysis` holds the librosa read of one
# upload, `TrainingProfile` holds XP and a streak, and `PracticeSession` holds
# a metronome's duration. So the blueprint's whole intelligence layer had no
# material: Auto-Goal Bridge, Auto-Adjust Difficulty, range mapping, the
# progress heatmap, style-match analytics and every weekly plan are one table
# short, and it is this one.
#
# It is also why `instruments._HISTORY_CAVEAT` had to say Consistency, Voice
# Health and Goal Match "come from your history, not a single clip" and then
# not serve them. That was the honest refusal. This is the fix.
class _MyTakes(models.Manager):
    """The takes a member says are THEIRS. This is the default manager on purpose: every reader of
    a member's measurements (history, best score, progress, the skill blend, badges, Lilith's
    verified actions, the month card) goes through `TakeScore.objects`, so leaving a take out of
    them is one filter in one place instead of a `not_mine=False` in twenty queries somebody will
    forget in the twenty-first. `TakeScore.everything` is the way back to a left-out take."""

    def get_queryset(self):
        return super().get_queryset().filter(not_mine=False)


class TakeScore(models.Model):
    """One coached take, kept.

    The scores are a JSON map rather than five columns because the dimensions
    differ per instrument — a drummer is scored on groove and fills, a singer
    on pitch and breath — and five columns would either be the vocal five
    wearing other names or five nullable ones nobody could trust. The two
    things every app shares, `overall` and `weakest`, ARE columns, so trends
    and "what to drill" are a query rather than a deserialization of the
    member's whole history.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="take_scores")
    app_key = models.CharField(max_length=32, db_index=True)

    # {dimension_key: 1-10}, the coach's own scale (`vocalcoach._clamp`).
    # Whitelisted by the instrument's own profile on the way in, so a field
    # the model invents never reaches a column.
    scores = models.JSONField(default=dict, blank=True)
    # The mean of the above, rounded. Null when the take produced no scored
    # dimension at all — NOT zero, for the same reason
    # `TakeAnalysis.overall_pitch_accuracy` is nullable: nobody scoring zero
    # and nothing being measurable need opposite responses.
    overall = models.PositiveIntegerField(null=True, blank=True)
    # The lowest-scoring dimension on this take, which is what a drill
    # recommendation is made of. Stored rather than derived so "what has been
    # weakest lately" is a group-by instead of a scan.
    weakest = models.CharField(max_length=24, blank=True, default="", db_index=True)
    # The gear and settings advice a member paid for on this take, kept so
    # re-opening it costs nothing: {markets, items[], references[], summary,
    # model, cost_cents, at}. Empty until they ask for it — it is opt-in and
    # priced, and a take that never asked has nothing here.
    upgrades = models.JSONField(default=dict, blank=True)
    # The coach's read of this take, kept so the history can SHOW it and carry it
    # into another app: {verdict, strengths, fixes, practice, exact, hook, feelz}.
    # Prose and numbers the coach produced — never the lyrics it transcribed, which
    # are the member's words and were only ever used to score.
    read = models.JSONField(default=dict, blank=True)
    # SongZ: every voice and instrument on the song, scored part by part. Its own column because `read` and
    # `upgrades` are served whole and half of this is Premium's: only songparts.view / public may show it.
    lineup = models.JSONField(default=list, blank=True)
    # The full report was opened on a paid plan, so it stays open after the plan ends. A refund takes it back.
    report_kept = models.BooleanField(default=False)
    # The public share link's token, once one exists. Kept ON the take so sharing
    # a past session returns the same link every time instead of minting a new
    # card per press, and so the history can show which takes are already out there.
    share_token = models.CharField(max_length=32, blank=True, default="")

    # What the take was scored AGAINST, so a score is comparable to another.
    # An Elite take at 6 and a Rookie take at 6 are not the same take.
    difficulty = models.CharField(max_length=16, blank=True, default="")
    genre = models.CharField(max_length=60, blank=True, default="")
    # The range or register the member asked to be judged against.
    target = models.CharField(max_length=60, blank=True, default="")
    style = models.CharField(max_length=60, blank=True, default="")

    # The range the coach HEARD, parsed out of its own prose. Blank whenever
    # the prose did not clearly say — a range invented from four bars is, in
    # the prompt's own words, a lie somebody will build a warm-up around, and
    # that applies twice over to one parsed out of a sentence afterwards.
    range_class = models.CharField(max_length=24, blank=True, default="")
    low_note = models.CharField(max_length=8, blank=True, default="")
    high_note = models.CharField(max_length=8, blank=True, default="")

    # Where the take came from, so a score leads back to it.
    upload = models.ForeignKey("Upload", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="take_scores")
    source = models.CharField(max_length=16, blank=True, default="")
    ref = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # "Not me": the member says this take is not their own performance (a friend's file, somebody's
    # video they scored for a feel). A DECLARATION, like every "whose is this", reversible, and it
    # leaves the take out of everything that measures the member. The row is kept so it can be put back.
    not_mine = models.BooleanField(default=False, db_index=True)
    not_mine_at = models.DateTimeField(null=True, blank=True)
    # The member answered "is this you?" for a take whose heard range was far from their usual: yes. Stops the question
    # being asked again for this take. It is their word, and changes nothing else about the take.
    range_ok = models.BooleanField(default=False)
    # The post this take was written up as (a take is posted by TakePostView). A number, not a foreign key: a deleted post
    # must leave the take alone, and the row only needs to find the post again to open or share it.
    posted_post = models.PositiveIntegerField(null=True, blank=True)
    # The member's own skills this take was a take OF. Declared skills only (`skillcredit.py`).
    skills_used = models.JSONField(default=list, blank=True)

    objects = _MyTakes()
    everything = models.Manager()

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "app_key", "-created_at"])]

    def __str__(self):
        return f"{self.user} · {self.app_key} · {self.overall}"


class InstrumentProfile(models.Model):
    """What the member has DECLARED about their own training, per instrument.

    Deliberately small, and deliberately only declarations. Everything that
    can be measured is measured — `takescorez` derives the detected range, the
    trend, the weakest dimension and the strain level from `TakeScore` rather
    than keeping a counter here, because a counter is a number that can be
    wrong and a history is one that can be audited. That is the same call
    `LilithPayout` made about daily caps.
    
    What cannot be derived is what somebody WANTS and how their own body
    reacts, and that is what these columns are. The blueprint asks for it
    explicitly: "Ask user to confirm or change the target range. Ask for
    fatigue sensitivity."
    """
    SENSITIVITY = (("low", "Takes a lot before I feel it"),
                   ("normal", "Normal"),
                   ("high", "I feel it quickly"))

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="instrument_profiles")
    app_key = models.CharField(max_length=32, db_index=True)

    # The member's own answer to "what are you now" — a declaration, and
    # therefore allowed to disagree with what the coach heard. The coach's
    # reading is `takescorez.detected()`, and the two are shown side by side
    # rather than one overwriting the other.
    confirmed_range = models.CharField(max_length=24, blank=True, default="")
    # Where they are going. Once this is set, a take with no range on the
    # request is scored against it, which is the Auto-Goal Bridge's whole
    # basis: drills between here and there.
    goal_range = models.CharField(max_length=24, blank=True, default="")
    # How hard to push before easing off. It tunes the strain threshold and
    # nothing else — it may never move a score, because how quickly somebody
    # tires is not how good they are.
    fatigue_sensitivity = models.CharField(max_length=8, choices=SENSITIVITY,
                                           blank=True, default="")
    # RapZ's onboarding: "Test BPM comfort range."
    bpm_low = models.PositiveIntegerField(null=True, blank=True)
    bpm_high = models.PositiveIntegerField(null=True, blank=True)
    # RapZ's onboarding again: "Select top 3 intended rap styles." A
    # declaration, like the ranges — what they are AIMING at, which is why it
    # is stored rather than inferred from what they happen to have recorded.
    top_styles = models.JSONField(default=list, blank=True)
    # The goal range as NOTES rather than a class. `goal_range` is "tenor";
    # this is the D3-A4 somebody is actually reaching for, which is the number
    # a drill can be built against. Kept separately because a member can want
    # a specific high note without claiming a whole voice class.
    goal_low = models.CharField(max_length=8, blank=True, default="")
    goal_high = models.CharField(max_length=8, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "app_key")

    def __str__(self):
        return f"{self.user} · {self.app_key}"


# ------------------------------------------- what engagement actually pays
class EngagementPayout(models.Model):
    """Every ⚡ paid for rating, voting, commenting or answering a stranger.

    One table for the four, rather than a counter per feature, for the reason
    `LilithPayout` gives: a counter is a number that can drift out of step with
    what happened and a ledger is one that can be argued with. It is also what
    LogZ would need to answer "why did I get this".

    **`unique_together` is the once-per-thing guard, at the database.** Every
    rule here is of the form "once per comment", "once per pair", "once per
    comment you voted on" — and each is expressed as a `ref`, so the constraint
    enforces it rather than a code path that can be reached another way. The
    vote case is the one that matters most: without it, flipping a vote up and
    down would pay every time.
    """
    KIND_VOTE = "vote_cast"            # you voted on somebody's comment
    KIND_COMMENT_KARMA = "comment_karma"   # your comment earned its keep
    KIND_COLD_REPLY = "cold_reply"     # you answered somebody new
    KIND_COLD_SENT = "cold_sent"       # somebody new answered you

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="engagement_payouts")
    kind = models.CharField(max_length=24, db_index=True)
    energy = models.PositiveIntegerField(default=0)
    spinaz = models.PositiveIntegerField(default=0)
    # What earned it: "comment:12", "pair:3:9". The once-per rule in one field.
    ref = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = ("user", "kind", "ref")
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "kind", "-created_at"])]

    def __str__(self):
        return f"{self.user} · {self.kind} · {self.energy}⚡"


# ------------------------------------------------------------------ GroupZ
class Group(models.Model):
    """One of a member's OWN groups.

    The blueprint is specific: "editable groups LOCAL TO THE USER making the
    groups". So a group is private to its owner — being in somebody's Partners
    list is not a fact about you, it is a note they made about you, and you
    can neither see it nor consent to it. That is also why there is no
    invitation, no acceptance and no notification here.

    Only the kinds a member genuinely CURATES get rows. FriendZ and FanZ are
    derived from `Follow` (its own docstring: "mutual follows are friends; a
    one-way follower is a fan") and Blocked delegates to `Block`, which six
    other surfaces already enforce. A GroupZ row for any of those three would
    be a second answer to a question the platform already answers — and the
    Blocked one would be the dangerous kind, where a member reads "blocked" on
    this tab and the blocked person can still DM them.
    """
    # Only Custom is curated now. PartnerZ was a stored list for one commit
    # and is derived from finished collabs instead — see `groupz.partners_of`.
    # The constant stays so the migration that converts old rows can name it.
    KIND_PARTNERS = "partners"
    KIND_CUSTOM = "custom"
    KINDS = [(KIND_CUSTOM, "Custom")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="groupz")
    kind = models.CharField(max_length=16, choices=KINDS, default=KIND_CUSTOM)
    title = models.CharField(max_length=120, blank=True, default="")
    # A group's own icon. One or two emoji, not a URL and not an upload: a
    # group is private to its owner, so this is never rendered to anybody else
    # and an upload path would be storage, moderation and a scan for a glyph
    # only one person ever sees. Premium and up — decoration, which is the
    # same line KeyConnectZ already draws for its wallpaper: nobody loses a
    # capability without it, and every tier's groups work identically.
    emoji = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("kind", "created_at")
        indexes = [models.Index(fields=["owner", "kind"])]

    def __str__(self):
        return f"{self.owner} · {self.title or self.kind}"


class GroupMember(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="memberships")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="group_memberships")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("group", "member")
        ordering = ("added_at",)


class Partnership(models.Model):
    """A tally of work two members have actually FINISHED together.

    PartnerZ used to be recomputed on every read by scanning released deals in
    Python — fine for one tab, impossible for anything that has to ask "are
    these two partners?" while rendering a list. A benefit hangs off this now
    (escrow between PartnerZ releases sooner), so the answer has to be one
    query, not a scan.

    This is a TALLY OF EVENTS, not a second opinion about the follow graph.
    Nothing here decides anything on its own: a row is incremented once, by the
    thing that just settled, at the moment it settles. `manage.py
    rebuild_partnerships` recomputes the whole table from the events, so a
    drift is fixable rather than permanent.

    The pair is ORDERED — `a_id < b_id`, always — so a partnership is one row
    and not two that can disagree.
    """
    a = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                          related_name="partnerships_a")
    b = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                          related_name="partnerships_b")
    # Two counters rather than one total, because the tab says what you did
    # together and "3 works" cannot.
    collabs = models.PositiveIntegerField(default=0)
    battles = models.PositiveIntegerField(default=0)
    first_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("a", "b")
        ordering = ("-updated_at",)

    @property
    def works(self):
        return self.collabs + self.battles

    def __str__(self):
        return f"Partnership<{self.a_id}+{self.b_id}> {self.collabs}c {self.battles}b"


# ------------------------------------------------------------------ Gap 3: Improvement Loop
class Goal(models.Model):
    """Member improvement goal: target for practice and accountability.

    Gap 3 of the monetization loop — improvement drives discovery signals and
    motivates investment in coaching. Goals are measurable (not feelings):
    "hit high C in tune 10 times", "hold 8/8 beat for 5 minutes", not
    "get better". A goal is complete when the member reaches the threshold or
    closes it deliberately. Completion is not graded — reaching it is completion.

    A goal carries an instrument and an app_key so discovery can surface
    "members improving at singz" and coaches can prescribe drills specific to
    an instrument.
    """

    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_ABANDONED = "abandoned"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_ABANDONED, "Abandoned"),
    ]

    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="goals")
    app_key = models.CharField(max_length=20, default="singz")  # singz, rapz, etc
    title = models.CharField(max_length=200)  # e.g., "Hit high C in tune"
    description = models.TextField(blank=True, default="")
    target_metric = models.CharField(max_length=100)  # e.g., "10 times", "5 minutes"
    progress_so_far = models.IntegerField(default=0)  # count of times hit target
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    abandoned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["member", "status"]),
                   models.Index(fields=["app_key"])]

    def __str__(self):
        return f"{self.member} · {self.title}"


class DrillPrescription(models.Model):
    """Coach prescribes a drill after a lesson.

    A prescription is a suggestion, not a mandate — the student can ignore it.
    But prescriptions appear in their practice dashboard to create visibility
    and accountability. A coach prescribes by drill type (weak notes, timing,
    breath) and the member can run it multiple times. Prescriptions don't
    expire; a stale one stays on the list until the member marks it complete.
    """

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="prescriptions_given")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="prescriptions_received")
    call = models.OneToOneField(Call, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="drill_prescription")
    drill_type = models.CharField(max_length=50)  # e.g., "pitch_accuracy", "timing", "breath"
    instructions = models.TextField(blank=True, default="")
    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["student", "is_completed"])]

    def __str__(self):
        return f"{self.coach} prescribed {self.drill_type} to {self.student}"


class GoalProgress(models.Model):
    """Track a member's progress toward a goal via practice sessions.

    Each drill take or practice session can count toward a goal if the member
    is working on that goal. This row records the link, so a dashboard can
    show "you've improved X toward your goal" without recomputing.

    Only explicit links count — a session doesn't auto-link to a goal.
    The member or coach must mark it as progress.
    """

    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="progress_entries")
    drill_take = models.ForeignKey(DrillTake, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="goal_progresses")
    practice_session = models.ForeignKey(PracticeSession, on_delete=models.SET_NULL, null=True, blank=True,
                                         related_name="goal_progresses")
    improvement_amount = models.IntegerField(default=1)  # how much progress toward goal
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_at",)
        indexes = [models.Index(fields=["goal"])]

    def __str__(self):
        if self.drill_take:
            return f"Progress on {self.goal} from drill take {self.drill_take.id}"
        return f"Progress on {self.goal} from practice session"


class AccountabilityGroup(models.Model):
    """Peer group working toward improvement goals together.

    Members join groups to share goals and hold each other accountable.
    Groups can be public (discoverable) or private (invitation-only).
    Weekly check-ins surface member progress and keep the group engaged.
    """

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="accountability_groups_owned")
    app_key = models.CharField(max_length=20, default="singz")  # singz, rapz, etc
    is_public = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["app_key", "is_public"])]

    def __str__(self):
        return f"{self.name} ({self.app_key})"


class AccountabilityGroupMember(models.Model):
    """Member of an accountability group."""

    group = models.ForeignKey(AccountabilityGroup, on_delete=models.CASCADE,
                              related_name="members")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="accountability_groups")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("group", "member")
        ordering = ("joined_at",)

    def __str__(self):
        return f"{self.member} in {self.group.name}"
class CoachReview(models.Model):
    """A student's review of a coach after a lesson is complete.

    Path 3 of monetization — lesson marketplace. One review per (coach, student)
    pair. A student can only rate a coach once; re-rating replaces the old one.
    The review is written AFTER the lesson ends. CoachProfile.average_rating
    computes from these rows on read, so no cached number can drift.
    """

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="coach_reviews")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="lesson_reviews")
    rating = models.PositiveIntegerField(default=5)  # 1-5 stars
    text = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("coach", "student")
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["coach", "-created_at"])]

    def __str__(self):
        return f"{self.student} → {self.coach} · {self.rating}★"


class BeatZ(models.Model):
    """Beat or stem offered for licensing.

    Path 4 of monetization — beat/stem licensing. Producers upload audio and
    set licensing terms. Artists purchase licenses to use the beat/stem in their
    own productions. Revenue is split per tier's developer tax.

    What is for sale is in `BeatOption` (one row per license, `beatz_terms.OPTIONS`).
    `price_cents` and `license_type` here are the cheapest paid option, kept in step
    for sorting and for the listings made before options existed, which have no rows.
    What a buyer agreed to is copied onto the purchase, so editing a listing never
    changes a license already sold.
    """

    LICENSE_EXCLUSIVE = "exclusive"
    LICENSE_NONEXCLUSIVE = "nonexclusive"
    LICENSE_CHOICES = [
        (LICENSE_EXCLUSIVE, "Exclusive"),
        (LICENSE_NONEXCLUSIVE, "Non-exclusive"),
    ]

    producer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="beats_produced")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    genre = models.CharField(max_length=50, blank=True, default="")
    tempo_bpm = models.PositiveIntegerField(null=True, blank=True)  # beats per minute
    audio_upload = models.ForeignKey(Upload, on_delete=models.SET_NULL, null=True,
                                     related_name="beat_audio")

    # Pricing and licensing
    price_cents = models.PositiveIntegerField(default=500)  # $5 default
    license_type = models.CharField(max_length=20, choices=LICENSE_CHOICES,
                                    default=LICENSE_NONEXCLUSIVE)
    quantity_available = models.PositiveIntegerField(default=1000)  # for exclusive: 1

    musical_key = models.CharField(max_length=4, blank=True, default="")     # "Am", "F#"
    tags = models.CharField(max_length=160, blank=True, default="")          # ",dark,piano,": commas both ends, so one tag matches whole
    listed = models.BooleanField(default=True, db_index=True)
    # Set at the sale, not worked out from purchases: the buyer deleting their account must not put it back on the market.
    exclusive_sold = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["producer", "-created_at"]),
                   models.Index(fields=["genre"])]

    def __str__(self):
        return f"{self.title} by {self.producer.username}"


class BeatPurchase(models.Model):
    """Purchase record for a beat license.

    One purchase = one license. Buyer owns the right to use the beat according
    to the license type. Exclusive purchases are time-unlimited; non-exclusive
    expire after one year (renewable).
    """

    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="beat_purchases")
    # SET_NULL: the producer leaving must not take away the proof of a license somebody paid for.
    beat = models.ForeignKey(BeatZ, on_delete=models.SET_NULL, null=True, related_name="purchases")
    option = models.CharField(max_length=10, blank=True, default="")         # beatz_terms.OPTIONS; blank = sold before options
    beat_title = models.CharField(max_length=200, blank=True, default="")
    producer_name = models.CharField(max_length=150, blank=True, default="")
    terms = models.JSONField(default=dict, blank=True)
    agreement = models.TextField(blank=True, default="")
    license_type = models.CharField(max_length=20, choices=BeatZ.LICENSE_CHOICES)

    # Financial
    price_cents = models.PositiveIntegerField()  # snapshot of beat price at purchase
    developer_cut_cents = models.PositiveIntegerField(default=0)  # platform fee
    producer_payout_cents = models.PositiveIntegerField(default=0)  # amount to producer

    purchased_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)  # null for exclusive

    class Meta:
        ordering = ("-purchased_at",)
        indexes = [models.Index(fields=["buyer", "-purchased_at"]),
                   models.Index(fields=["beat", "-purchased_at"])]

    def __str__(self):
        return f"{self.buyer.username} bought {self.beat.title if self.beat else self.beat_title}"


def beat_file_path(instance, filename):
    """A name nobody can guess: /media/ serves any path it is given, and these files are what people pay for."""
    import os
    import secrets
    ext = os.path.splitext(filename or "")[1].lower()[:5]
    return f"beatz/{instance.user_id}/{secrets.token_urlsafe(24)}{ext}"


class BeatFile(models.Model):
    """One file of a beat: the tagged preview anybody may hear, or a file only a buyer gets (`beatz_files.py`)."""

    KINDS = [("preview", "Preview"), ("mp3", "MP3"), ("wav", "WAV"), ("stems", "Stems")]
    beat = models.ForeignKey(BeatZ, on_delete=models.CASCADE, related_name="files")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="beat_files")
    kind = models.CharField(max_length=8, choices=KINDS)
    file = models.FileField(upload_to=beat_file_path)
    size_bytes = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("beat", "kind")


class BeatOption(models.Model):
    """One license a producer offers on a beat, at its own price and limits."""

    beat = models.ForeignKey(BeatZ, on_delete=models.CASCADE, related_name="options")
    kind = models.CharField(max_length=10)                                   # beatz_terms.OPTIONS
    price_cents = models.PositiveIntegerField(default=0)
    terms = models.JSONField(default=dict, blank=True)
    offers = models.BooleanField(default=False)                              # may an artist name their own price?

    class Meta:
        unique_together = ("beat", "kind")


class BeatOffer(models.Model):
    """An artist's price for one license. An amount and nothing else: no message, so it is not a way to write to somebody.
    Nothing is held or charged until an accepted offer is bought."""

    OPEN, COUNTERED, ACCEPTED, DECLINED, WITHDRAWN, PAID = "open", "countered", "accepted", "declined", "withdrawn", "paid"
    beat = models.ForeignKey(BeatZ, on_delete=models.CASCADE, related_name="offers")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="beat_offers")
    option = models.CharField(max_length=10)
    amount_cents = models.PositiveIntegerField()                             # what it stands at now
    asked_cents = models.PositiveIntegerField()                              # the listed price when it was made
    state = models.CharField(max_length=9, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    ends_at = models.DateTimeField()

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["buyer", "state"]), models.Index(fields=["beat", "state"])]


class BeatSave(models.Model):
    """A beat somebody kept for later."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_beats")
    beat = models.ForeignKey(BeatZ, on_delete=models.CASCADE, related_name="saves")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "beat")


class BeatUsage(models.Model):
    """Record of a purchased beat being used in a member's track.

    Artist reports where they used a beat (YouTube, streaming, commercial) so
    the producer can track where their beats end up. This feeds back into
    discovery: beats with proven track records get featured.
    """

    purchase = models.ForeignKey(BeatPurchase, on_delete=models.CASCADE,
                                 related_name="usages")
    post = models.ForeignKey(Post, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="beat_usages")
    upload = models.ForeignKey(Upload, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="beat_usages")

    # Usage context
    USAGE_PERSONAL = "personal"
    USAGE_YOUTUBE = "youtube"
    USAGE_STREAMING = "streaming"
    USAGE_COMMERCIAL = "commercial"
    USAGE_CHOICES = [
        (USAGE_PERSONAL, "Personal/Demo"),
        (USAGE_YOUTUBE, "YouTube"),
        (USAGE_STREAMING, "Streaming (Spotify, Apple Music, etc)"),
        (USAGE_COMMERCIAL, "Commercial/Sync"),
    ]
    usage_kind = models.CharField(max_length=20, choices=USAGE_CHOICES)
    details = models.TextField(blank=True, default="")  # URL, project name, etc

    reported_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-reported_at",)
        indexes = [models.Index(fields=["purchase", "-reported_at"])]

    def __str__(self):
        return f"Beat usage #{self.pk} on license #{self.purchase_id}"


# ============================================================================
# Path 5: Sonday — Monday.com-style board for organizing creative projects
# ============================================================================

class SondayBoard(models.Model):
    """Kanban board for organizing creative work.

    A board has columns (e.g., Draft, In Progress, Review, Done) and cards
    move between them. Premium-only feature. Supports sharing with collaborators.
    Cards can link to external resources (takes, posts, collabs) for
    cross-pollination.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="sonday_boards")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    is_public = models.BooleanField(default=False)  # anyone with link can view (read-only)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)  # soft delete

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        return f"Board: {self.name}"


class SondayColumn(models.Model):
    """Column in a Sonday board (e.g., Draft, In Progress, Review, Done)."""

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE,
                              related_name="columns")
    key = models.CharField(max_length=20)  # e.g., "draft", "inprogress", "done"
    label = models.CharField(max_length=100)  # e.g., "Drafts", "In Progress"
    position = models.IntegerField(default=0)  # order within board
    is_default = models.BooleanField(default=False)  # part of template
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("position",)
        indexes = [models.Index(fields=["board", "position"])]
        unique_together = [("board", "key")]

    def __str__(self):
        return f"{self.board.name} → {self.label}"


class SondayCard(models.Model):
    """Card in a Sonday column."""

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE,
                              related_name="cards")
    column = models.ForeignKey(SondayColumn, on_delete=models.SET_NULL,
                               null=True, blank=True, related_name="cards")
    title = models.CharField(max_length=500)
    description = models.TextField(blank=True, default="")
    position = models.IntegerField(default=9999)  # order within column
    color = models.CharField(max_length=20, null=True, blank=True)  # e.g., "red", "blue"
    start_date = models.DateField(null=True, blank=True)  # the timeline's left end; never after due_date
    due_date = models.DateField(null=True, blank=True)
    # The board's custom fields: {"<SondayField id>": value}. A person is stored as a user id.
    field_values = models.JSONField(default=dict, blank=True)

    # Cross-pollination: link to external resource
    linked_app_key = models.CharField(max_length=50, null=True, blank=True)
    # e.g., "singz", "rapz", "postz", "collabz", "uploadz"
    linked_target = models.CharField(max_length=500, null=True, blank=True)
    # e.g., "singz:coach:id=123"

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, related_name="sonday_cards_created")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)  # soft delete

    class Meta:
        ordering = ("position",)
        indexes = [models.Index(fields=["board", "-created_at"]),
                   models.Index(fields=["column", "position"])]

    def __str__(self):
        return f"Card: {self.title}"


class SondayPermission(models.Model):
    """Access control for a board (collaborators)."""

    ROLE_OWNER = "owner"
    ROLE_EDITOR = "editor"
    ROLE_VIEWER = "viewer"
    ROLE_CHOICES = [
        (ROLE_OWNER, "Owner"),
        (ROLE_EDITOR, "Editor"),
        (ROLE_VIEWER, "Viewer"),
    ]

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE,
                              related_name="permissions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("board", "user")]
        indexes = [models.Index(fields=["board", "user"])]

    def __str__(self):
        return f"{self.user.username} → {self.board.name} ({self.role})"


class SondayActivity(models.Model):
    """Audit log for card actions (for undo/redo and automation triggers)."""

    ACTION_CREATED = "created"
    ACTION_MOVED = "moved"
    ACTION_UPDATED = "updated"
    ACTION_DELETED = "deleted"
    ACTION_CHOICES = [
        (ACTION_CREATED, "Created"),
        (ACTION_MOVED, "Moved"),
        (ACTION_UPDATED, "Updated"),
        (ACTION_DELETED, "Deleted"),
    ]

    card = models.ForeignKey(SondayCard, on_delete=models.CASCADE,
                             related_name="activities")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                             null=True)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    from_column = models.CharField(max_length=20, null=True, blank=True)
    to_column = models.CharField(max_length=20, null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)  # arbitrary metadata
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["card", "-created_at"])]

    def __str__(self):
        return f"{self.card.title} → {self.action}"



class SondayField(models.Model):
    """A column of the board's own: text, number, pick-one, a person, yes/no or a date.

    The kind is fixed once made, because changing it would reinterpret every value already
    stored. The values live on the card (`SondayCard.field_values`), keyed by this id.
    """

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE, related_name="custom_fields")
    label = models.CharField(max_length=60)
    kind = models.CharField(max_length=10)       # text | number | select | person | checkbox | date
    options = models.JSONField(default=list, blank=True)     # the choices of a pick-one
    position = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("position", "id")
        indexes = [models.Index(fields=["board", "position"])]

    def __str__(self):
        return f"{self.board.name} · {self.label}"


class SondayComment(models.Model):
    """A note on a card, which may @mention people on the board. Goes with its author."""

    card = models.ForeignKey(SondayCard, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sonday_comments")
    text = models.TextField()
    mentions = models.JSONField(default=list, blank=True)    # ids of the people who were told
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [models.Index(fields=["card", "created_at"])]

    def __str__(self):
        return f"{self.card.title} · {self.user_id}"


class SondayForm(models.Model):
    """A form on a board: whoever has the link answers it and a card lands in a column (`sonday_forms.py`).

    The questions are a closed list of targets on the card (its title, description, due date or one
    of the board's own non-person fields), never free-form code. The token is the whole address,
    so rotating it is how a link that got around is switched off.
    """

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE, related_name="forms")
    title = models.CharField(max_length=120)
    intro = models.CharField(max_length=500, blank=True, default="")
    column = models.ForeignKey(SondayColumn, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    questions = models.JSONField(default=list)          # [{"target": "title"|"description"|"due_date"|"field:<id>", "label", "required"}]
    token = models.CharField(max_length=32, unique=True)
    enabled = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.board.name} · {self.title}"


class SondayFormEntry(models.Model):
    """One answer sent through a form: who, when, and the card it made. It is what the daily caps count."""

    form = models.ForeignKey(SondayForm, on_delete=models.CASCADE, related_name="entries")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sonday_form_entries")
    card = models.ForeignKey(SondayCard, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["form", "user", "created_at"]), models.Index(fields=["form", "created_at"])]


class SondayAutomation(models.Model):
    """A board rule: WHEN something happens to a card, DO one thing (`sonday_auto.py`).

    Trigger and action are closed lists, never text a member types. It runs only while
    the member who made it has StatZ (or the sample); otherwise it rests and says so.
    """

    board = models.ForeignKey(SondayBoard, on_delete=models.CASCADE, related_name="automations")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, related_name="sonday_automations")
    trigger = models.CharField(max_length=16)          # moved_to | created | due_today | overdue
    trigger_column = models.ForeignKey(SondayColumn, on_delete=models.CASCADE, null=True, blank=True,
                                       related_name="+")
    action = models.CharField(max_length=16)           # notify | move_to | set_color | due_in
    action_column = models.ForeignKey(SondayColumn, on_delete=models.CASCADE, null=True, blank=True,
                                      related_name="+")
    action_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True,
                                    blank=True, related_name="+")   # notify: null = everyone on the board
    action_value = models.CharField(max_length=20, blank=True, default="")  # a colour, or days
    enabled = models.BooleanField(default=True)
    runs = models.PositiveIntegerField(default=0)
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=["board", "trigger"])]


class SondayAutomationRun(models.Model):
    """One date rule fired for one card on one due date — so it fires once, not every hour."""

    automation = models.ForeignKey(SondayAutomation, on_delete=models.CASCADE, related_name="date_runs")
    card = models.ForeignKey(SondayCard, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=20)               # the due date it fired for
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("automation", "card", "key")]

# ---- Sentence ConnectZ ----
class SentenceWork(models.Model):
    """One piece Sentence ConnectZ wrote, kept exactly as written.

    The original is the baseline K-Oth's royalty is scaled against when the
    piece is used (sentencez.kept_share), so it is never edited in place.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sentence_works")
    kind = models.CharField(max_length=16)
    topic = models.TextField()
    inputs = models.JSONField(default=dict, blank=True)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PunchlineRating(models.Model):
    """One member's 1-5 rating of one punchline Sentence ConnectZ suggested to them.

    The technique rides on the row so "which KINDS of punchline do members rate
    highest" is one aggregate, not a join through JSON. The ranking the writer
    shows is built from these and from nothing else: with too few ratings it
    says there are none rather than inventing a preference.
    """

    work = models.ForeignKey(SentenceWork, on_delete=models.CASCADE, related_name="punchline_ratings")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="punchline_ratings")
    idx = models.PositiveSmallIntegerField()
    technique = models.CharField(max_length=24, db_index=True)
    stars = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("work", "idx", "user")


class CoachAgreement(models.Model):
    """Whether a member agrees with what a coach says about one area of theirs.

    One row per member, instrument and area (a dimension key, or "hook"): "yes,
    that is the thing to work on" or "no, that's not right". It is the member's
    own say, kept so the screen can show it back and so how often people agree
    with a coach's read is something that can be MEASURED rather than assumed —
    an unscored number is an opinion, and this is the cheapest check on one.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coach_agreements")
    app_key = models.CharField(max_length=32)
    area = models.CharField(max_length=24)
    agree = models.BooleanField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "app_key", "area")


class IntelligenceUse(models.Model):
    """An IntelligenceZ piece a member used in a deal, a battle or a release.

    `royalty_pct` is frozen when the piece is attached, from the text actually
    used, so the share stated before attaching is the share taken at payout.
    The cut comes out of the ATTACHING member's own earnings only; nobody else
    in the deal pays for a choice they did not make.
    """

    SOURCE_SENTENCE = "sentence"
    SOURCE_INSTRUMENTAL = "instrumental"
    SOURCE_VIDEO = "video"
    TARGET_COLLAB = "collab"
    TARGET_BATTLE = "battle"
    TARGET_RELEASE = "release"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="intelligence_uses")
    source_kind = models.CharField(max_length=16)
    source_id = models.PositiveIntegerField()
    target_kind = models.CharField(max_length=12)
    target_id = models.PositiveIntegerField()
    text = models.TextField(blank=True, default="")
    royalty_pct = models.DecimalField(max_digits=5, decimal_places=2)
    paid_cents = models.PositiveIntegerField(default=0)
    paid_spinaz = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("source_kind", "source_id", "target_kind", "target_id")
        indexes = [models.Index(fields=["target_kind", "target_id"])]
        ordering = ["-created_at"]


class InstrumentalWork(models.Model):
    """One loop Instrumental ConnectZ composed: validated notes per part.

    The notes are stored, not a file — the .mid is rendered on download, so
    a fix to the writer reaches every piece already made.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="instrumental_works")
    genre = models.CharField(max_length=60, blank=True, default="")
    instruments = models.JSONField(default=list)
    bpm = models.PositiveSmallIntegerField()
    key = models.CharField(max_length=12)
    bars = models.PositiveSmallIntegerField(default=4)
    brief = models.TextField(blank=True, default="")
    tracks = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class BudgetLine(models.Model):
    """One income or expense in BudgetZ — typed by the member, or imported from a bank they linked
    (StatZ). `ext_id` is the bank's own id so a re-import never doubles a line."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_lines")
    kind = models.CharField(max_length=8, default="expense")      # income | expense
    category = models.CharField(max_length=40, default="Other")
    amount_cents = models.PositiveIntegerField()
    on = models.DateField()
    note = models.CharField(max_length=120, blank=True, default="")
    source = models.CharField(max_length=8, default="manual")     # manual | bank
    ext_id = models.CharField(max_length=80, blank=True, default="")

    class Meta:
        ordering = ["-on", "-id"]
        indexes = [models.Index(fields=["user", "on"])]


class JournalReminder(models.Model):
    """JournalZ wave 5: one optional daily nudge to write, at an hour of the member's own day. It only tells."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="journal_reminder")
    on = models.BooleanField(default=False)
    hour = models.PositiveSmallIntegerField(default=20)
    told_for = models.DateField(null=True, blank=True)   # the local day already told, so a day is told once


class BudgetGoal(models.Model):
    """BudgetZ wave 4: something a member is putting money aside for. Both numbers are the member's own declaration."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_goals")
    name = models.CharField(max_length=40)
    target_cents = models.PositiveIntegerField()
    saved_cents = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class BudgetCatRule(models.Model):
    """BudgetZ wave 6: "when a line's note contains this, file it under that category". Declared by the member, first match
    wins in the member's own order, and it only ever moves a line that is still in "Other"."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_cat_rules")
    contains = models.CharField(max_length=40)                    # lower-cased, spaces collapsed
    category = models.CharField(max_length=40)
    kind = models.CharField(max_length=8, blank=True, default="")  # "" = either, else expense | income
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["user", "contains"], name="uniq_budget_catrule_text")]


class BudgetLimit(models.Model):
    """A member's monthly limit for one category."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_limits")
    category = models.CharField(max_length=40)
    monthly_cents = models.PositiveIntegerField()
    # Rollover (BudgetZ wave 3): what is not used of this limit is added to next month's. `rollover_since` is the first of the month
    # it was turned on in, so it starts from now and never reaches back into months the member did not ask about.
    rollover = models.BooleanField(default=False)
    rollover_since = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "category")


class BudgetBank(models.Model):
    """A bank account a StatZ member linked through Stripe Financial Connections. Only Stripe's
    account id and a display label are kept — no credentials ever reach this server."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_banks")
    stripe_account = models.CharField(max_length=80)
    label = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "stripe_account")


class BudgetRule(models.Model):
    """A bill or a pay that repeats (BudgetZ wave 2). It is a DECLARATION by the member — rent on the 1st, a retainer
    every Friday — and it makes nothing by itself: a line exists only once the member posts it (or, on StatZ, switches
    on auto-posting). `day` is the day of the month (1-31) for monthly and the weekday (0 Monday .. 6 Sunday) for weekly."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_rules")
    kind = models.CharField(max_length=8, default="expense")       # income | expense
    category = models.CharField(max_length=40, default="Bills")
    amount_cents = models.PositiveIntegerField()
    note = models.CharField(max_length=120, blank=True, default="")
    cadence = models.CharField(max_length=8, default="monthly")    # monthly | weekly
    day = models.PositiveSmallIntegerField(default=1)
    starts = models.DateField()
    ends = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class BudgetRulePost(models.Model):
    """One occurrence of a rule that has been HANDLED — posted as a line, or skipped. It is the ledger that lets a member
    delete a posted line and have it stay deleted (the line's own row is gone, this one is not), and keeps one occurrence
    from ever being posted twice."""

    rule = models.ForeignKey(BudgetRule, on_delete=models.CASCADE, related_name="handled")
    on = models.DateField()
    skipped = models.BooleanField(default=False)

    class Meta:
        unique_together = ("rule", "on")


class BudgetPrefs(models.Model):
    """BudgetZ settings: only `auto_post` so far — a StatZ member lets due rule lines post themselves."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_prefs")
    auto_post = models.BooleanField(default=False)


class AIPreset(models.Model):
    """A StatZ member's saved mix preset for a TYPE of music (a genre or a mood): nudges per part
    group, written by the AI coach from the type they named. Theirs to keep, rename and reuse."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_presets")
    kind = models.CharField(max_length=40)
    nudges = models.JSONField(default=dict)
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class GeneratedImage(models.Model):
    """One image Image ConnectZ made: the prompt that made it and the file it produced.

    A PromptZ spend must leave the member something tangible (Corey's rule) —
    before this, `GeminiImageView` billed the charge and handed back a base64
    string with nothing kept, so the image was gone the moment the tab closed
    unless the member happened to save the data URI themselves. The bytes go
    through an ordinary `Upload` (SET_NULL, same as MasterWork's file: deleting
    it from the uploads screen leaves the record saying what was made rather
    than cascading it away), so it counts toward storage like any other upload
    and is served, downloaded and shared the same way everything else is.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="generated_images")
    prompt = models.TextField()
    # imagez.KINDS key — what the picture is FOR (profile_pic, song_cover, header…);
    # blank for a free-form one and for everything made before kinds existed.
    kind = models.CharField(max_length=20, blank=True, default="")
    upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Translation(models.Model):
    """One batch TranslateZ translated, kept so a paid run isn't lost if the
    member never gets to sending or posting what it produced.

    `texts`/`translations` are JSON lists in the same order — a batch, not one
    string, because that's the shape the endpoint has always taken and billed.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="translations")
    target_lang = models.CharField(max_length=40)
    texts = models.JSONField(default=list)
    translations = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class MasterWork(models.Model):
    """One master Mix ConnectZ made and the member chose to keep.

    The mastering ran on the member's own device, so this is a RECORD, not a
    job: what was used (`settings`) and what was measured before and after
    (`before` / `after` — loudness, true peak, width, the band spectrum). The
    WAV itself is an ordinary `Upload`, sent through the uploads endpoint first
    so the tier's upload and storage limits apply to it like any other file.

    Both files are SET_NULL: a file deleted from the uploads screen leaves the
    record saying what the master was, and the screen says the file is gone
    rather than offering a player that 404s.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="master_works")
    title = models.CharField(max_length=120)
    upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, related_name="+")
    source_upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="+")
    settings = models.JSONField(default=dict)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class StatzTrial(models.Model):
    """One timed StatZ sample window per member, re-armed once every 24 hours. The row is
    the member's LAST window (`started_at`, `ends_at`); the end time is the server's, so the
    countdown on screen cannot be reset by a reload, and the next window opens a day after
    the last one started."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="statz_trial")
    started_at = models.DateTimeField(auto_now_add=True)
    ends_at = models.DateTimeField()


class ViewSession(models.Model):
    """One stretch of somebody looking at one thing: a post, a profile, a tab.

    A view is a SESSION, not a page load — repeat visits inside
    viewz.SESSION_GAP extend the same row, so a refresh is not a second view.
    `owner` is whose thing it is (None for an app tab) and is what the StatZ
    timeline and the public count are read by.
    """

    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
                               related_name="view_sessions")
    anon_id = models.CharField(max_length=64, blank=True, default="")
    target = models.CharField(max_length=80, db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
                              related_name="views_received")
    # The same two facts FunnelZ keeps about a visit: which share link brought
    # it (?src=) and the screen shape, measured on the client — never a user
    # agent, never an address.
    src = models.CharField(max_length=24, blank=True, default="")
    dev = models.CharField(max_length=8, blank=True, default="")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    ended_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["owner", "started_at"])]


class VideoWork(models.Model):
    """One Video ConnectZ render. Long-running: started, polled, then done
    or failed. The price is HELD at start (held_promptz / held_cash) and
    either kept on success or handed back in full on failure."""

    STATUS_PENDING, STATUS_DONE, STATUS_FAILED = "pending", "done", "failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="video_works")
    kind = models.CharField(max_length=12)
    prompt = models.TextField()
    aspect = models.CharField(max_length=8, default="16:9")
    face = models.ForeignKey("Face", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    operation = models.CharField(max_length=300, blank=True, default="")
    status = models.CharField(max_length=8, default=STATUS_PENDING)
    upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    held_promptz = models.PositiveIntegerField(default=0)
    held_cash = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class VideoStitch(models.Model):
    """A music video made of several Video ConnectZ shots joined, with the
    member's OWN track laid over them. Each shot is an ordinary `VideoWork`
    (priced, held and refunded as a single clip); this row is the project that
    joins whatever landed."""

    STATUS_PENDING, STATUS_DONE, STATUS_FAILED = "pending", "done", "failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="video_stitches")
    track = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    track_start = models.PositiveIntegerField(default=0)
    aspect = models.CharField(max_length=8, default="16:9")
    shots = models.ManyToManyField("VideoWork", related_name="stitches", blank=True)
    shot_order = models.JSONField(default=list, blank=True)   # VideoWork ids, in the order to join
    status = models.CharField(max_length=8, default=STATUS_PENDING)
    upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    error = models.CharField(max_length=200, blank=True, default="")
    claim = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Horoscope(models.Model):
    """One sign's reading for one day — written once, read by everybody with
    that sign. See metricz.py: a reading, never a measurement."""
    sign = models.CharField(max_length=12)
    day = models.DateField()
    # "basic" (free, everybody) or "advanced" (StatZ) — one row each per day.
    level = models.CharField(max_length=8, default="basic")
    reading = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("sign", "day", "level")


class ScoreShare(models.Model):
    """A scored take somebody can share: the score and verdict the coach
    actually gave, minted SERVER-SIDE at the moment it answered.

    Never created from anything the client sends — a share card that took a
    number from the request would let anybody post "10/10 from the AI coach"
    for a take that scored 4, which is the substance rule's failure case with
    our name on it. The link carries a random token, so takes cannot be walked.
    """
    token = models.CharField(max_length=32, unique=True, db_index=True)
    app_key = models.CharField(max_length=32)
    score = models.PositiveSmallIntegerField()
    verdict = models.CharField(max_length=400, blank=True, default="")
    genre = models.CharField(max_length=60, blank=True, default="")
    # A member's own take carries their handle, which is also the referral
    # code the card's "get yours" link uses. A trial take has nobody to name.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.CASCADE, related_name="score_shares")
    # The whole read — scores, verdict, strengths, fixes, drill, caveat — exactly
    # as the coach produced it, kept so that attaching it to a post can PROVE the
    # server wrote it. A post's coach read is taken from here by token and never
    # from what a client sends, for the reason this model's docstring gives.
    payload = models.JSONField(default=dict, blank=True)
    # How many times the public page was opened. Counted on the JSON read the page
    # makes (a crawler reading the preview image is not an open), so it is "opened",
    # and the screen says exactly that — it is the number that tells a member their
    # share is working, which is the reason to share the next one.
    views = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


def _share_payload(payload):
    """What of a coach result is kept on its share row: JSON-safe, and bounded so a
    runaway reply cannot make a row the size of a document. Per-field caps already
    apply where the coach whitelists its reply; this is the backstop."""
    import json
    try:
        data = json.loads(json.dumps(payload, default=str))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    for k in ("lineup", "marketing", "share_url", "cost_cents", "claim_token", "claim_hint", "remind", "trial"):
        data.pop(k, None)   # per-request plumbing, not part of the read
    return data if len(json.dumps(data)) <= 40_000 else {}


def mint_score_share(app_key, payload, user=None, genre=""):
    """The share token for a scored take, or "" when there is no score.
    Best-effort: a failure here must never cost anybody their result."""
    import secrets
    try:
        score = payload.get("score")
        if score is None:
            return ""
        row = ScoreShare.objects.create(
            token=secrets.token_urlsafe(12)[:16], app_key=str(app_key)[:32],
            score=int(score), verdict=str(payload.get("verdict") or "")[:400],
            genre=str(genre or "")[:60],
            user=user if getattr(user, "is_authenticated", False) else None,
            payload=_share_payload(payload))
        return row.token
    except Exception:
        return ""


class IdentityCheck(models.Model):
    """One Stripe Identity session and how it ENDED, in words.

    The age check used to leave no trace but a boolean: a pass set it, and every other ending
    (a blurry photo, an expired licence, a selfie that did not match, a real ID that proved
    under 18, a DOB that could not be read back) changed nothing and told nobody — so a member
    who had done it three times could not tell whether it was working. A row per session keeps
    the outcome and the reason, so the screen can state both and the server can refuse a fourth
    scan instead of starting (and paying Stripe for) another."""
    STARTED, PROCESSING, VERIFIED, FAILED, UNDER_18, UNREADABLE, CANCELED = (
        "started", "processing", "verified", "failed", "under_18", "unreadable", "canceled")
    OPEN = (STARTED, PROCESSING)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="identity_checks")
    session_id = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=12, default=STARTED)
    reason = models.CharField(max_length=60, blank=True, default="")      # Stripe's code, or ours
    url = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class LookmaxPrefs(models.Model):
    """Where a StatZ member shops for LookmaxZ — their own marketplaces, in their order.

    The ONLY thing LookmaxZ stores. No photo, no score and no history is kept, for
    the reason `attractivenessz.py` gives; this is a preference about links, held
    as JSON because it is read whole and never queried. `lookmaxz.clean_markets`
    is the one shape, applied on write AND on read, so a row can never serve a
    template the writer would have refused.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="lookmax_prefs")
    markets = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


# ---- Writing coach ----
class WriteScore(models.Model):
    """One written piece the writing coach scored. Keyed like a take: one number per
    dimension, so the history can show a dimension move. The text is kept (it is the
    member's own writing, typed into a field that says it is scored and saved) so the
    history can open it again and the fixer can take it."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="write_scores")
    kind = models.CharField(max_length=16, default="lyrics")
    title = models.CharField(max_length=120, blank=True, default="")
    text = models.TextField()
    overall = models.FloatField(null=True, blank=True)
    scores = models.JSONField(default=dict, blank=True)
    read = models.JSONField(default=dict, blank=True)
    skills_used = models.JSONField(default=list, blank=True)    # the declared skills this read is credited to (skillcredit.py)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


class DesignScore(models.Model):
    """One design the design coach scored (designcoach.py). The numbers and the coach's words are kept; the picture is not."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="design_scores")
    title = models.CharField(max_length=120, blank=True, default="")
    overall = models.FloatField()
    scores = models.JSONField(default=dict, blank=True)
    read = models.JSONField(default=dict, blank=True)
    skills_used = models.JSONField(default=list, blank=True)    # the declared skills this read is credited to (skillcredit.py)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")


# ---- CharacterZ ----
class Character(models.Model):
    """A character: a look (FaceZ) with a personality (PersonalitieZ) and a voice.

    The voice is stored on the character in VoiceZ's own shape (bio, personality,
    spec dials, sample) and cleaned by voicez.clean_payload, so a character's lines in
    MangaZ are written from the same description a VoiceZ voice is. It only ever shapes
    that character's dialogue.

    The look is a drawing, or the member's own face — never another real person's.
    `look_attested` is the member's say-so, required whenever a look is set.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="characters")
    name = models.CharField(max_length=60)
    face = models.ForeignKey(Face, on_delete=models.SET_NULL, null=True, blank=True, related_name="characters")
    upload = models.ForeignKey(Upload, on_delete=models.SET_NULL, null=True, blank=True, related_name="characters")
    look_attested = models.BooleanField(default=False)
    looks = models.CharField(max_length=300, blank=True, default="")
    bio = models.TextField(blank=True, default="")
    personality = models.CharField(max_length=4, blank=True, default="")
    spec = models.JSONField(default=dict, blank=True)
    sample = models.TextField(blank=True, default="")
    # What this character likes doing, as short tags the member typed or picked
    # (characterz.clean_hobbies). Declared flavour for dialogue, never scored.
    hobbies = models.JSONField(default=list, blank=True)
    # Owner-only: "" keeps the character private to its maker. "free" / "premium" / "statz" shares it with every
    # member at that tier or above (characterz.usable_q), so the owner can make a cast and gate it by membership.
    min_tier = models.CharField(max_length=8, blank=True, default="")
    # The rest of who they are, cleaned by characterz.clean_details (biography, appearance, characteristics, interests, dislikes,
    # secrets, relationship status, religion, politics, languages, substances ...). Declared flavour for dialogue, never scored.
    details = models.JSONField(default=dict, blank=True)
    # The maker's OWN GroupZ groups whose members may cast this character (characterz.usable_q). A group is the
    # maker's private note, so members are told "shared by @maker", never which group they are in.
    shared_groups = models.ManyToManyField("Group", blank=True, related_name="shared_characters")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]


# ---- MangaZ ----
class MangaPage(models.Model):
    """One page: the member's idea, their characters, and the panel script the AI wrote
    (editable before anything is drawn). `panels` is [{n, shot, setting, action,
    characters, dialogue: [{who, line}], image}] — image filled by the drawing step.
    Always AI-made, and labelled so wherever it is shown."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="manga_pages")
    title = models.CharField(max_length=120, blank=True, default="")
    idea = models.TextField()
    style = models.CharField(max_length=40, blank=True, default="")
    character_ids = models.JSONField(default=list, blank=True)
    panels = models.JSONField(default=list, blank=True)
    # The whole page drawn as ONE image (page mode), beside or instead of the panels.
    page_image = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class InventoryAIRating(models.Model):
    """The AI's read of one InVenTorieZ piece — or, with `item` "*", of the whole set.

    Kept because the member paid for it and it is theirs to show: unlike a looks
    reading (`attractivenessz.py`), a rating of a guitar is about a guitar. It is
    keyed by the piece's NAME slug, like member ratings (`inventoryz.item_key`), so
    renaming a piece starts it again, and `photo` remembers which photo was read
    so a reading of an older photo is said to be one. `shown` is the owner's
    choice: hidden until they put it on their inventory, so nobody runs a rating
    and has it on display before they have seen it.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="inventory_ai_ratings")
    item = models.CharField(max_length=60)
    score = models.PositiveSmallIntegerField()
    why = models.CharField(max_length=300, blank=True, default="")
    photo = models.CharField(max_length=500, blank=True, default="")
    shown = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "item")


class LookShare(models.Model):
    """A LookZMaxZ reading its OWN subject chose to show somebody (`lookshare.py`).

    A reading is never stored; this row exists only because the person in the photo pressed
    Share. It holds the numbers and the coach's words from a server-signed snapshot (never
    anything the client typed, never the photo), and deleting it is how a share is taken back.
    """
    token = models.CharField(max_length=32, unique=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="look_shares")
    # Who it was shown to. Null is "any verified adult with the link"; a named member is the only viewer
    # besides the owner. SET_NULL would widen it, so a deleted recipient deletes the share.
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
                                related_name="look_shares_received")
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class LookRequest(models.Model):
    """Somebody asked to have a photo of ANOTHER member read in LookZMaxZ (`lookask.py`).

    Nothing is scored until the person in the photo approves it. The photo is held only while
    the request is pending and is deleted the moment it is decided, cancelled or expires — this
    row then keeps only its status and, after an approval, the share it became.
    """
    STATUSES = ("pending", "approved", "declined", "cancelled", "expired", "failed")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="look_requests_sent")
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="look_requests_received")
    photo = models.FileField(upload_to="lookask/", blank=True)
    content_type = models.CharField(max_length=60, blank=True, default="")
    status = models.CharField(max_length=12, default="pending", db_index=True)
    note = models.CharField(max_length=300, blank=True, default="")
    share = models.ForeignKey("LookShare", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class UiString(models.Model):
    """One string of the app's own screens in one language (`uitext.py`).

    Shared by every member: translated once, read by everybody after. It is keyed by
    a hash of the English because the English is the lookup and can be 240
    characters. Nothing here belongs to a member, so nothing here is personal data.
    """

    lang = models.CharField(max_length=12)
    key = models.CharField(max_length=40)
    source = models.TextField()
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["lang", "key"], name="uistring_lang_key")]


class SharedItem(models.Model):
    """Something a member made in one of the makers (a picture, a video, a manga page, a
    written piece, a FileZ file), shared by its maker so other members can open it and use
    the social bar on it — karma, reactions, ratings, comments, share, open in.

    Nothing a maker makes is visible to anyone else until its maker presses Share: that is
    what this row records. The token is the item's address and is not guessable, so an id
    in a URL can never be walked to somebody's private work. Deleting the row unshares it.
    """

    KINDS = ("upload", "image", "video", "manga", "sentence")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shared_items")
    kind = models.CharField(max_length=10)
    ref = models.PositiveIntegerField()
    token = models.CharField(max_length=24, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("owner", "kind", "ref")
        ordering = ["-created_at"]


class TonePreset(models.Model):
    """A member's own saved preset, of one KIND (`tonez.KINDS`): a track TONE or a track FX chain from
    the DAW, or a MASTER (Mix ConnectZ's mastering settings). It is the member's, so it follows them to
    every app and every device. Each kind has its own ceiling — the tier's `tone_presets` count, per
    kind — so saving FX chains never uses up room for tones."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tone_presets")
    kind = models.CharField(max_length=10, default="tone")
    name = models.CharField(max_length=60)
    note = models.CharField(max_length=200, blank=True, default="")
    chain = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        # A plugin preset is named within its plugin (the app checks that), so two plugins may each have a "Warm".
        constraints = [models.UniqueConstraint(fields=["owner", "kind", "name"], condition=~models.Q(kind="vst"),
                                               name="tonepreset_owner_kind_name")]


class LilithAuto(models.Model):
    """Whether Lilith may add tasks to this member's board by herself (`lilith_auto`). StatZ's, like
    every automation; on by default for a StatZ member, and the member can switch it off. One row per
    member, made the first time they touch the switch — no row means the default."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lilith_auto")
    on = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


class AnimeWork(models.Model):
    """An Anime ConnectZ piece: the member's idea and characters planned into shots (editable before
    anything renders), then each shot rendered as an ordinary `VideoWork` (priced, held and refunded
    exactly as a Video ConnectZ clip) and joined in order with the dialogue the model voiced.
    `shots` is [{n, camera, setting, action, characters, dialogue: [{who, line}], work_id, failed}]."""

    STATUS_PLANNED, STATUS_RENDERING, STATUS_DONE, STATUS_FAILED = "planned", "rendering", "done", "failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="anime_works")
    title = models.CharField(max_length=120, blank=True, default="")
    fmt = models.CharField(max_length=10, default="reelz")
    aspect = models.CharField(max_length=8, default="16:9")
    style = models.CharField(max_length=40, blank=True, default="")
    idea = models.TextField(blank=True, default="")
    character_ids = models.JSONField(default=list, blank=True)
    shots = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, default=STATUS_PLANNED)
    upload = models.ForeignKey("Upload", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    error = models.CharField(max_length=200, blank=True, default="")
    claim = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class SleepLog(models.Model):
    """One night's sleep, typed in by the member. HealthZ.

    Entered, never inferred: nothing here is derived from activity, and nothing reads it
    but its owner. No score, no streak — a number nobody can check, about their body,
    is the substance rule's worst case."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sleep_logs")
    night = models.DateField()  # the date they went to bed
    hours = models.FloatField()
    quality = models.PositiveSmallIntegerField(null=True, blank=True)  # 1-5, their own word for it
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "night")]
        ordering = ["-night"]


class HealthCondition(models.Model):
    """Something a member says they have been diagnosed with. HealthZ.

    A declaration, in the member's own words, private to them: never inferred, never
    suggested, never shown to anyone else, never read by a rating, price, search or
    recommendation. Deleted with the account (CASCADE)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="health_conditions")
    name = models.CharField(max_length=120)
    since_year = models.PositiveSmallIntegerField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True, default="")
    # Off unless the member turns it on, one condition at a time. Shared means one thing only:
    # an ADULT searching Social ConnectZ for this condition can find the member. Never listed,
    # never shown on a profile, never read by anything but that search (healthz.shared_map).
    shared = models.BooleanField(default=False)
    # Off unless the member turns it on, one condition at a time: lets the AI that writes their coach advice
    # (every coach, and BodieZ's workout read) be TOLD this, as a note about the member. It shapes advice only,
    # never a score (healthz.coach_context says so to the model). Adults only.
    coach_aware = models.BooleanField(default=False)
    # The member's own label, so a list can say which is which. Never inferred from the name.
    KIND_PHYSICAL, KIND_MENTAL, KIND_OTHER = "physical", "mental", "other"
    KIND_CHOICES = [(KIND_PHYSICAL, "Physical"), (KIND_MENTAL, "Mental health"), (KIND_OTHER, "Other")]
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_PHYSICAL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]


class SupportTicket(models.Model):
    """A member asking the owner for help, in-app. Private to the member and the owner.

    The owner's queue is the only other reader. Not a public queue (BugZ is public on purpose) and
    never joined to anything else: it is a conversation, deleted with the account (CASCADE)."""
    STATUS_OPEN, STATUS_ANSWERED, STATUS_CLOSED = "open", "answered", "closed"
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_tickets")
    subject = models.CharField(max_length=120)
    status = models.CharField(max_length=10, default="open", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class SupportMessage(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    from_owner = models.BooleanField(default=False)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class PaneOpen(models.Model):
    """One split page (PaneZ) opened. Corey: a tier is how many times a day — Free 3, Premium 6, StatZ 12
    (`split_opens`), over a rolling 24 hours, counted here so a cleared browser does not reset it."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pane_opens")
    app_key = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class HealthLink(models.Model):
    """A member's phone, linked so Health Connect step counts can be sent here. One per member.

    The phone app holds a long random token and the server holds only its hash; the short pairing code is typed on
    the phone once and is single-use (cleared when exchanged), so nothing a member reads off a screen is a credential
    for longer than ten minutes."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="health_link")
    code_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    code_expires = models.DateTimeField(null=True, blank=True)
    token_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    linked_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class StepDay(models.Model):
    """One day's step count as Health Connect reported it. Private to the member; pays nothing and moves no rating."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="step_days")
    day = models.DateField()
    steps = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("user", "day"),)
        ordering = ["-day"]


class DawSession(models.Model):
    """A DAW session a member chose to keep on their account, so it opens on another device.

    DAW sessions live in the browser's IndexedDB (`src/daw/store.js`); this is the opt-in second copy.
    `data` is the session JSON the editor already writes; `audio` maps each source id in it to the
    `Upload` that holds its sound, so the audio is ordinary stored files under the member's own storage
    quota and visible in FileZ, never a second store with a second price. `sid` is the client's session id,
    so the same session on two devices is one row."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daw_sessions")
    sid = models.CharField(max_length=60)
    app = models.CharField(max_length=30, blank=True, default="")
    name = models.CharField(max_length=60, blank=True, default="")
    data = models.JSONField(default=dict)
    audio = models.JSONField(default=dict)
    updated_ms = models.BigIntegerField(default=0)
    opened_ms = models.BigIntegerField(default=0)         # when it was last opened, on any device
    opened_on = models.CharField(max_length=8, blank=True, default="")   # phone / tablet / desktop
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_ms"]
        constraints = [models.UniqueConstraint(fields=["owner", "sid"], name="dawsession_owner_sid")]


def print_design_path(instance, filename):
    return f"merch/designs/{instance.designer_id}/{filename}"


class PrintDesign(models.Model):
    """A member's design offered in their shop as a print-on-demand product (merchshop.py).
    Nothing is held in stock: a sale would be made and shipped by the printer."""
    designer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="print_designs")
    product = models.CharField(max_length=16)
    color = models.CharField(max_length=7, default="#111111")
    title = models.CharField(max_length=120)
    image = models.ImageField(upload_to=print_design_path)
    markup_cents = models.PositiveIntegerField(default=0)
    own_art = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class WorkSave(models.Model):
    """StatZ: one screen's unsaved work, kept on the member's account by itself (see worksaves.py).

    `data` is the JSON the screen needs to put the work back. Pictures and sound are not in here: a screen that has them
    keeps those as ordinary uploads and names them inside `data`, so a row stays small. One row per document: `wid` is the
    screen's own id for it, and `updated_ms` is the client's stamp, which an older copy cannot overwrite."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="work_saves")
    app = models.CharField(max_length=32)
    wid = models.CharField(max_length=64)
    name = models.CharField(max_length=120, blank=True, default="")
    data = models.JSONField(default=dict)
    updated_ms = models.BigIntegerField(default=0)
    trashed_ms = models.BigIntegerField(null=True, blank=True, default=None)   # in the Trash since (server clock); None = live
    pinned = models.BooleanField(default=False)                                 # kept at the top of the list (worksaves.py)
    folder = models.CharField(max_length=40, blank=True, default="")            # a label, not a table: "" = no folder
    tags = models.JSONField(default=list, blank=True)                           # short labels the member typed

    class Meta:
        unique_together = ("owner", "app", "wid")
        indexes = [models.Index(fields=["owner", "app"], name="work_save_owner_app")]


class WorkVersion(models.Model):
    """An earlier state of a kept work, so a note can go back (worksaves.py). Made by the server from the work's own saves
    (never from a request body) or on the member's press; `auto` says which."""
    work = models.ForeignKey(WorkSave, on_delete=models.CASCADE, related_name="versions")
    stamped_ms = models.BigIntegerField()              # server clock, when this version was made
    name = models.CharField(max_length=120, blank=True, default="")
    label = models.CharField(max_length=60, blank=True, default="")
    data = models.JSONField(default=dict)
    auto = models.BooleanField(default=True)

    class Meta:
        ordering = ["-stamped_ms", "-id"]


class NoteShare(models.Model):
    """A SentenceZ note shared as a public read-only page (notes_share.py). It holds a SNAPSHOT of the words as they were when the
    member pressed Share, so editing the note never changes what strangers read until they press Update. One link per note."""
    work = models.OneToOneField(WorkSave, on_delete=models.CASCADE, related_name="share")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="note_shares")
    token = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=160, blank=True, default="")
    text = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    views = models.PositiveIntegerField(default=0)


class PromoCampaign(models.Model):
    """A budget of 🍥 on a public post, paid out to members who listen or comment. See promoz.py.

    `left` is only ever moved by a conditional update (a payout down, a refund to zero), so the money
    in it cannot be spent twice. A post's deletion refunds through `pre_delete` below."""
    ACTIVE, STOPPED, SPENT, ENDED = "active", "stopped", "spent", "ended"
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="promos")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="promos")
    budget = models.PositiveIntegerField()
    left = models.PositiveIntegerField()
    genres = models.JSONField(default=list, blank=True)
    gates = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, default="active", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ends_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["post", "status"], name="promo_post_status")]

    def post_title(self):
        return self.post.title

    def __str__(self):
        return f"promo {self.pk} on post {self.post_id} ({self.status}, {self.left}/{self.budget})"


class PromoPayout(models.Model):
    """One paid action: a member's listen or comment on a promoted post, once each per campaign."""
    campaign = models.ForeignKey(PromoCampaign, on_delete=models.CASCADE, related_name="payouts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="promo_payouts")
    kind = models.CharField(max_length=8)           # listen | comment
    amount = models.PositiveSmallIntegerField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # A comment is HELD before it pays (promoz.HOLD_MINUTES): its budget is already out of the campaign's `left`,
    # and it is paid to the member only if the comment still stands when the hold ends. `void` = it never paid
    # (the promoter declined it, the comment was removed, or the campaign's post was deleted) and the 🍥 went back.
    state = models.CharField(max_length=6, default="paid")       # paid | held | void
    release_at = models.DateTimeField(null=True, blank=True, db_index=True)
    comment_id = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("campaign", "user", "kind")


@receiver(models.signals.pre_delete, sender=PromoCampaign)
def _refund_deleted_campaign(sender, instance, **kw):
    """A deleted post must not eat its promoter's budget — including what is held for comments not yet paid."""
    try:
        from .promoz import close, void_held
        close(instance, PromoCampaign.STOPPED)
        void_held(instance)
    except Exception:
        pass


class TabDay(models.Model):
    """How many times a tab was opened on one day. A count and nothing else:
    no user, no browser id, no device, so it cannot say who opened anything.
    That is the whole point (CLAUDE.md: a count, never a person).
    """
    day = models.DateField(db_index=True)
    app_key = models.CharField(max_length=24)
    opens = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = (("day", "app_key"),)
        ordering = ("-day", "app_key")


class NextTakeNudge(models.Model):
    """A member's opt-in to ONE gentle note when a while has passed since their last scored take.

    `sent_for` is the time of the take the last note was about, so a lapse earns one note and the next
    note needs a newer take first: nothing here can repeat, count days or build a streak to lose.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="next_take_nudge")
    on = models.BooleanField(default=False)
    sent_for = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)



class BoardPost(models.Model):
    """One post on a BoardZ board: a thread (no `parent`, has a title) or a reply to one.

    One table for both, so a report, an owner removal and a member's own delete are the same thing for either. `adult_group`
    is who the author was when they posted (True = not a known minor), and a board is only ever shown inside one group:
    boards are a place strangers meet, which is exactly what the age rule exists for. It is stamped at write time, so a
    member who turns 18 keeps their old posts in the old group. Pays nothing and costs nothing (`boardz.py` says why)."""
    board = models.CharField(max_length=16, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="board_posts")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    title = models.CharField(max_length=120, blank=True, default="")
    body = models.TextField()
    adult_group = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(default=timezone.now, db_index=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edit_history = models.JSONField(default=list, blank=True)
    # A reply always has its thread as `parent`; `reply_to` is the reply it answers. SET_NULL, so nobody's words go because
    # somebody else's did.
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="answers")
    items = models.JSONField(default=list, blank=True)          # [{"upload": id, "type", "url", "title"}], the author's own files
    poll = models.JSONField(default=dict, blank=True)           # {"options": [...], "closes_at": iso}, threads only
    about = models.CharField(max_length=80, blank=True, default="")      # "post:12", "battle:4"... (itemcards.py)
    answer = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="answered_threads")
    pinned = models.BooleanField(default=False)                 # the platform owner's
    locked = models.BooleanField(default=False)                 # the platform owner's: no new replies
    # A removed reply that others had answered: its words are wiped and its place is kept.
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=["board", "parent", "adult_group", "-last_activity_at"])]


class BoardMark(models.Model):
    """What one thread is to one member: saved, followed (None = the default, which tells its author only) and read up to."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="board_marks")
    thread = models.ForeignKey(BoardPost, on_delete=models.CASCADE, related_name="marks")
    saved = models.BooleanField(default=False)
    follow = models.BooleanField(null=True, default=None)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "thread")


class BoardPollVote(models.Model):
    """One member's choice in one thread's poll. Who chose what is never served."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="board_poll_votes")
    thread = models.ForeignKey(BoardPost, on_delete=models.CASCADE, related_name="poll_votes")
    choice = models.PositiveSmallIntegerField()

    class Meta:
        unique_together = ("user", "thread")



class InfernoProfile(models.Model):
    """A member's opt-in to InfernoZ and what they are open to there. Nobody is in the deck until they turn it on."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inferno")
    on = models.BooleanField(default=False)
    intents = models.JSONField(default=list, blank=True)       # a subset of inferno.INTENTS
    updated_at = models.DateTimeField(auto_now=True)


class InfernoSwipe(models.Model):
    """One member's answer to one other member's card. A pass is silent and never shown to the other person."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inferno_swipes")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inferno_seen_by")
    like = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "target")
        indexes = [models.Index(fields=["user", "like", "-created_at"])]


class InfernoMatch(models.Model):
    """Two members who both said yes. An ordered pair (a_id < b_id), so one row and never two that disagree."""
    a = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inferno_matches_a")
    b = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inferno_matches_b")
    intents = models.JSONField(default=list, blank=True)       # what they had in common when they matched
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("a", "b")
        ordering = ("-created_at",)


class PartCredit(models.Model):
    """A member named on a part of somebody's WORK, and whether they said so too. The work is any app's: a DAW session's track or clip, a video project, a picture,
    a manga page, a post, a collab, a battle entry ("Sam made this bass", "Kim wrote the hook").

    Naming is a declaration by the work's owner and proves nothing on its own; `status` is what the NAMED member answered. Anything that reads credits to decide who
    did what (CollabZ, BattleZ, the coach, Lilith) uses only the accepted ones. A work usually lives on the owner's device or in its own app, so the server keeps the
    app and the client's id for it, and the part's key, as plain strings and never reads the work itself."""
    STATUS = [("pending", "Waiting"), ("accepted", "Accepted"), ("declined", "Declined")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="part_credits_made")
    credited = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="part_credits")
    app = models.CharField(max_length=12, default="dawz")
    work = models.CharField(max_length=60, db_index=True)
    part = models.CharField(max_length=60)
    part_name = models.CharField(max_length=80, blank=True, default="")
    role = models.CharField(max_length=12, default="made")
    status = models.CharField(max_length=10, choices=STATUS, default="pending", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("owner", "app", "work", "part", "credited")
        ordering = ("-created_at",)


class OccCommit(models.Model):
    """A snapshot of one OCC project's files, kept so it can be put back.

    GitZ here is local: branches and commits over the member's own OccFile
    rows. There is no remote and no push, because a push needs somebody's
    credentials and nothing here stores one.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="occ_commits")
    project = models.CharField(max_length=80, default="main")
    branch = models.CharField(max_length=60, default="main")
    message = models.CharField(max_length=200)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="children")
    snapshot = models.JSONField(default=dict)          # {path: content}
    task = models.ForeignKey("OccTask", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="commits")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["user", "project", "branch"])]


class OccGitHead(models.Model):
    """Which branch a project is on."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="occ_git_heads")
    project = models.CharField(max_length=80, default="main")
    branch = models.CharField(max_length=60, default="main")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "project"],
                                               name="occ_git_head_unique")]


class MemberStep(models.Model):
    """One thing a SIGNED-IN member did that the owner wants to see as a path: where they joined from (`join`), a tab they opened
    (`tab`), what they pressed download on (`download`: an installer, or "<app>.<type>"). Owner-only to read by name; the member's own deletion cascades it.
    This is separate from the anonymous per-day tab counts (TabDay), which stay anonymous."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="steps")
    kind = models.CharField(max_length=10, db_index=True)
    key = models.CharField(max_length=40, blank=True, default="")
    # "phone" / "tablet" / "desktop", measured by the screen; "" for a step from before this or from an older client.
    device = models.CharField(max_length=8, blank=True, default="")
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-at",)
        indexes = [models.Index(fields=["user", "-at"])]


class FoundBook(models.Model):
    """A book BookZ matched on Open Library that isn't on its own shelves (bookz.py). Facts about the book, no member's data."""
    key = models.CharField(max_length=80, unique=True)
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=200, blank=True, default="")
    year = models.CharField(max_length=20, blank=True, default="")
    genre = models.CharField(max_length=40, default="Other")
    cover = models.BigIntegerField(null=True, blank=True)


class BookSummary(models.Model):
    """One finished BookZ summary. `owner` is null when it is in a platform voice (everyone's), or the member whose own
    VoiceZ voice it is worded in (theirs alone, and it goes with their account)."""
    book_key = models.CharField(max_length=80)
    minutes = models.PositiveSmallIntegerField()
    voice = models.CharField(max_length=40)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                              related_name="book_summaries")
    lines = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # The voice key names the custom voice's row, so it is already one member's: no owner in the constraint
        # (a null there would switch uniqueness off for every shared summary).
        constraints = [models.UniqueConstraint(fields=["book_key", "minutes", "voice"], name="book_summary_unique")]


class HouseVoice(models.Model):
    """A clip of a real person talking, which a platform voice is read out in (Corey's, for the Corey voice).

    The clip IS the voice: whoever holds it can make that person say anything. So it lives in the database and never in
    MEDIA_ROOT, no endpoint returns it, and it goes for good with the account that gave it."""
    key = models.CharField(max_length=20, unique=True)            # the VoiceZ preset, "corey"
    clip = models.BinaryField()                                   # mono WAV, the seconds the engine listens to
    seconds = models.FloatField(default=0)
    mark = models.CharField(max_length=16)                        # which clip a narration was read in
    on = models.BooleanField(default=True)
    given_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="house_voices")
    given_at = models.DateTimeField()                             # when they said it is their own voice and may be used


class BookNarration(models.Model):
    """One BookZ summary read out in a HouseVoice, made once and heard by everybody. No file yet means it was tried."""
    summary = models.OneToOneField(BookSummary, on_delete=models.CASCADE, related_name="narration")
    voice = models.ForeignKey(HouseVoice, on_delete=models.CASCADE, related_name="narrations")
    voice_mark = models.CharField(max_length=16, blank=True, default="")
    file = models.FileField(upload_to="narration/", blank=True, default="")
    starts = models.JSONField(default=list)                       # the second each line of the summary begins
    seconds = models.FloatField(default=0)
    report = models.JSONField(default=dict)                       # what the reader had to redo, and what it is unsure of
    tries = models.PositiveSmallIntegerField(default=0)
    tried_at = models.DateTimeField(null=True, blank=True)
    made_at = models.DateTimeField(null=True, blank=True)


class BookProgress(models.Model):
    """Where one member is in one book: the line they reached, whether they finished, whether they saved it."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="book_progress")
    book_key = models.CharField(max_length=80)
    minutes = models.PositiveSmallIntegerField(default=5)
    at = models.PositiveIntegerField(default=0)
    of = models.PositiveIntegerField(default=0)
    saved = models.BooleanField(default=False)
    # The very summary they saved or were in, so a library keeps its words when the member's voice changes later.
    summary = models.ForeignKey(BookSummary, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    done_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = [models.UniqueConstraint(fields=["user", "book_key"], name="book_progress_unique")]


class BreathPattern(models.Model):
    """BreathZ: a breathing pattern of the member's own, in whole seconds."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="breath_patterns")
    name = models.CharField(max_length=30)
    breathe_in = models.PositiveSmallIntegerField()
    hold = models.PositiveSmallIntegerField(default=0)
    breathe_out = models.PositiveSmallIntegerField()
    rest = models.PositiveSmallIntegerField(default=0)
    rounds = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("id",)


class BreathTest(models.Model):
    """BreathZ: how long one note or one hiss lasted, as this member's own device measured it. Private, and read by nothing but BreathZ."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="breath_tests")
    kind = models.CharField(max_length=4)
    seconds = models.DecimalField(max_digits=4, decimal_places=1)
    wobble = models.DecimalField(max_digits=3, decimal_places=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")


class BreathReminder(models.Model):
    """BreathZ: one optional daily nudge, at an hour of the member's own day. It only tells."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="breath_reminder")
    on = models.BooleanField(default=False)
    hour = models.PositiveSmallIntegerField(default=18)
    told_for = models.DateField(null=True, blank=True)


class Opportunity(models.Model):
    """OpportunitieZ: one job, gig or ask, with its pay said up front (opportunitiez.py)."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="opportunities")
    title = models.CharField(max_length=120)
    about = models.TextField(blank=True, default="")
    skill = models.CharField(max_length=20, db_index=True)
    way = models.CharField(max_length=6, default="online")           # online | person | either
    place = models.CharField(max_length=80, blank=True, default="")
    pay = models.CharField(max_length=5)                             # money | split | trade | free
    pay_cents = models.PositiveIntegerField(default=0)
    pay_unit = models.CharField(max_length=4, blank=True, default="")
    split_pct = models.PositiveSmallIntegerField(default=0)
    spots = models.PositiveSmallIntegerField(default=1)
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=6, default="open", db_index=True)   # open | filled | closed
    taken_down = models.BooleanField(default=False)                  # by the platform's owner; can't be put back
    up_since = models.DateTimeField()                                # when it was last put up
    savers = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="saved_opportunities")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-up_since", "-id")


class OpportunityAnswer(models.Model):
    """Somebody putting themselves forward for an Opportunity: a few words and, if they like, one of their own posts."""

    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="answers")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="opportunity_answers")
    note = models.CharField(max_length=1000)
    item = models.CharField(max_length=80, blank=True, default="")
    status = models.CharField(max_length=6, default="sent")          # sent | short | chosen | no | back
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(fields=["opportunity", "user"], name="opportunity_answer_once")]


class ChatPulse(models.Model):
    """One number a member that moves when anything in their chats does, and where they are typing (chatpulse.py)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="chat_pulse")
    n = models.PositiveBigIntegerField(default=0)
    typing_in = models.CharField(max_length=32, blank=True, default="", db_index=True)   # "dm:<user id>" or "chat:<id>"
    typing_at = models.DateTimeField(null=True, blank=True)


class AskWatch(models.Model):
    """Something a member put out that is waiting for its first answer (unanswered.py): who was asked, and when it came."""

    key = models.CharField(max_length=40, unique=True)               # "post:12", "board:4", "job:9"
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ask_watches")
    posted_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField()
    waves = models.PositiveSmallIntegerField(default=0)
    asked = models.PositiveSmallIntegerField(default=0)
    last_wave_at = models.DateTimeField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    owner_told_at = models.DateTimeField(null=True, blank=True)
    back_at = models.DateTimeField(null=True, blank=True)            # when the email about the first answer was settled
    closed = models.BooleanField(default=False)                      # taken down or made private before anybody answered
