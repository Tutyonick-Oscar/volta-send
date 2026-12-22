"""Short-lived price commitments.

A quote freezes amounts, fees and the rate snapshots used. A transfer consumes exactly one
quote (OneToOne on the transfer side), so a price can never be honoured twice.
"""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.enums import TransferKind
from voltasend.apps.core.models import UUIDModel


class Quote(UUIDModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        CONSUMED = "consumed"
        EXPIRED = "expired"

    kind = models.CharField(max_length=20, choices=TransferKind.choices)
    corridor = auto_prefetch.ForeignKey("catalog.Corridor", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    # Each side holds either fiat (unit = currency code, minor units) or Lightning (unit = "MSAT").
    source_unit = models.CharField(max_length=4)
    source_amount = models.PositiveBigIntegerField()
    dest_unit = models.CharField(max_length=4)
    dest_amount = models.PositiveBigIntegerField()
    # Amount carried by the Lightning leg, always set.
    amount_msat = models.PositiveBigIntegerField()

    fee_unit = models.CharField(max_length=4)
    fee_amount = models.PositiveBigIntegerField(default=0)
    margin_bps = models.PositiveIntegerField(default=0)

    # Snapshots behind the fiat sides. A corridor uses both; sats flows use one.
    source_rate = auto_prefetch.ForeignKey("pricing.RateSnapshot", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    dest_rate = auto_prefetch.ForeignKey("pricing.RateSnapshot", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fee_schedule = auto_prefetch.ForeignKey("pricing.FeeSchedule", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        indexes = [
            # Expiry sweep touches only live quotes.
            models.Index(fields=["expires_at"], condition=Q(status="active"), name="quote_active_expiry_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(source_amount__gt=0, dest_amount__gt=0, amount_msat__gt=0), name="quote_amounts_positive"),
        ]
