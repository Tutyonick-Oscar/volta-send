"""Transaction limits and abuse control, without accounts or KYC.

There are no user accounts. A limit applies to a *subject*: a mobile money number, or a
hashed client fingerprint (device or IP). ``LimitRule.tier`` is a plain string that is
always "anonymous" for now; adding KYC later means adding tiers and a way to assign one,
not reshaping these tables.

Usage is tracked in ``UsageCounter`` rows updated atomically, so checking a limit is one
indexed read instead of an aggregate over the transfers table.
"""
import auto_prefetch
from django.db import models
from django.db.models import F, Q

from voltasend.apps.core.enums import TransferKind
from voltasend.apps.core.models import TimestampedModel, unique_alive

ANONYMOUS_TIER = "anonymous"


class LimitWindow(models.TextChoices):
    PER_TRANSFER = "per_transfer"
    DAILY = "daily"
    MONTHLY = "monthly"


class SubjectType(models.TextChoices):
    MSISDN = "msisdn"      # a mobile money number (sender or recipient)
    CLIENT = "client"      # hash of device id or IP address of the caller


class LimitRule(TimestampedModel):
    """Maximum (and optional minimum) amount for a tier, transfer kind and window."""

    tier = models.CharField(max_length=16, default=ANONYMOUS_TIER)
    transfer_kind = models.CharField(max_length=20, choices=TransferKind.choices)
    subject_type = models.CharField(max_length=8, choices=SubjectType.choices, default=SubjectType.MSISDN)
    window = models.CharField(max_length=12, choices=LimitWindow.choices)
    currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, related_name="+")
    min_amount_minor = models.PositiveBigIntegerField(default=0)
    max_amount_minor = models.PositiveBigIntegerField()
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        constraints = [
            unique_alive("tier", "transfer_kind", "subject_type", "window", "currency", name="uniq_limit_rule"),
            models.CheckConstraint(condition=Q(max_amount_minor__gte=F("min_amount_minor")), name="limit_max_gte_min"),
        ]


class UsageCounter(TimestampedModel):
    """Running total of what a subject has moved in a window (daily or monthly).

    Updated with ``F()`` expressions inside the transfer transaction, so concurrent
    transfers cannot both slip under a limit.
    """

    subject_type = models.CharField(max_length=8, choices=SubjectType.choices)
    subject_key = models.CharField(max_length=64)  # msisdn, or hash of device/IP
    window = models.CharField(max_length=12, choices=[(LimitWindow.DAILY, "daily"), (LimitWindow.MONTHLY, "monthly")])
    period_start = models.DateField()
    currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, related_name="+")
    used_minor = models.PositiveBigIntegerField(default=0)

    class Meta(TimestampedModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=["subject_type", "subject_key", "window", "period_start", "currency"], name="uniq_usage_counter"
            )
        ]
        indexes = [models.Index(fields=["period_start"], name="usage_period_idx")]  # cleanup of old periods


class BlockedSubject(TimestampedModel):
    """Deny list. Without accounts or KYC this is the main tool against abuse."""

    subject_type = models.CharField(max_length=8, choices=SubjectType.choices)
    subject_key = models.CharField(max_length=64)
    reason = models.CharField(max_length=200)
    blocked_until = models.DateTimeField(null=True, blank=True)  # null = until lifted by hand

    class Meta(TimestampedModel.Meta):
        constraints = [unique_alive("subject_type", "subject_key", name="uniq_blocked_subject")]
