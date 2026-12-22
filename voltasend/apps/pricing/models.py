"""Exchange rates and fee schedules.

Rates are an append-only time series: nothing is ever updated, and quotes point at the
exact snapshot they used. That makes every price on a receipt reproducible.
"""
import auto_prefetch
from django.db import models
from django.db.models import F, Q

from voltasend.apps.core.enums import TransferKind
from voltasend.apps.core.models import SoftDeleteModel, TimestampedModel, unique_alive


class RateSource(TimestampedModel):
    class Kind(models.TextChoices):
        EXCHANGE = "exchange"
        OTC = "otc"
        MANUAL = "manual"

    code = models.CharField(max_length=32)
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    priority = models.PositiveSmallIntegerField(default=100)  # lower value is tried first
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        constraints = [unique_alive("code", name="uniq_rate_source_code")]

    def __str__(self):
        return self.code


class RateSnapshot(SoftDeleteModel):
    """Price of 1 BTC in a fiat currency at one instant, from one source."""

    id = models.BigAutoField(primary_key=True)
    source = auto_prefetch.ForeignKey(RateSource, on_delete=models.PROTECT, related_name="snapshots")
    currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, related_name="+")
    # Major units of the currency per 1 BTC (for example USD per BTC).
    mid = models.DecimalField(max_digits=24, decimal_places=8)
    bid = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    ask = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    captured_at = models.DateTimeField()

    class Meta(SoftDeleteModel.Meta):
        indexes = [models.Index(fields=["currency", "-captured_at"], name="rate_ccy_time_idx")]
        constraints = [
            models.UniqueConstraint(fields=["source", "currency", "captured_at"], name="uniq_rate_point"),
            models.CheckConstraint(condition=Q(mid__gt=0), name="rate_mid_positive"),
        ]
    # Scale note: partition by month and keep only recent partitions hot; quotes keep a
    # protected FK, so keep the snapshots that quotes still reference.


class FeeSchedule(TimestampedModel):
    """Versioned fee rule. Never edit a live row: add a new one with a later ``valid_from``."""

    transfer_kind = models.CharField(max_length=20, choices=TransferKind.choices)
    corridor = auto_prefetch.ForeignKey("catalog.Corridor", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fee_bps = models.PositiveIntegerField(default=0)  # basis points of the amount
    fixed_fee_minor = models.PositiveBigIntegerField(default=0)
    fixed_fee_currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    min_fee_minor = models.PositiveBigIntegerField(default=0)
    max_fee_minor = models.PositiveBigIntegerField(null=True, blank=True)
    spread_bps = models.PositiveIntegerField(default=0)  # margin applied to the exchange rate
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        indexes = [models.Index(fields=["transfer_kind", "is_active", "-valid_from"], name="fee_lookup_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gt=F("valid_from")), name="fee_valid_range"
            ),
            models.CheckConstraint(
                condition=Q(max_fee_minor__isnull=True) | Q(max_fee_minor__gte=F("min_fee_minor")),
                name="fee_max_gte_min",
            ),
        ]
