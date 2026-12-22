"""Mobile money legs: our accounts at each operator, the transactions on them, and webhooks."""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.fields import MsisdnField
from voltasend.apps.core.models import TimestampedModel, UUIDModel, unique_alive


class RailAccount(UUIDModel):
    """Our own merchant or float account at an operator, in one currency."""

    operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, related_name="rail_accounts")
    currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, related_name="+")
    label = models.CharField(max_length=60)
    # Key in the secret manager holding API credentials. Never the credentials themselves.
    credentials_ref = models.CharField(max_length=120)
    # Last balance the operator reported. The ledger stays the source of truth.
    reported_balance_minor = models.BigIntegerField(null=True, blank=True)
    reported_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(UUIDModel.Meta):
        constraints = [unique_alive("operator", "currency", "label", name="uniq_rail_account")]

    def __str__(self):
        return f"{self.operator_id}/{self.currency_id}/{self.label}"


class RailTransaction(UUIDModel):
    class Direction(models.TextChoices):
        COLLECT = "collect"  # take money from a customer
        PAYOUT = "payout"    # send money to a customer
        REFUND = "refund"    # give back a previous collection

    class State(models.TextChoices):
        CREATED = "created"
        PENDING = "pending"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        UNKNOWN = "unknown"  # operator timeout or ambiguous answer: poll, never retry blindly

    transfer = auto_prefetch.ForeignKey("transfers.Transfer", on_delete=models.PROTECT, related_name="rail_transactions")
    rail_account = auto_prefetch.ForeignKey(RailAccount, on_delete=models.PROTECT, related_name="transactions")
    direction = models.CharField(max_length=8, choices=Direction.choices)
    state = models.CharField(max_length=10, choices=State.choices, default=State.CREATED)

    msisdn = MsisdnField()
    currency = auto_prefetch.ForeignKey("catalog.Currency", on_delete=models.PROTECT, related_name="+")
    amount_minor = models.PositiveBigIntegerField()
    fee_minor = models.PositiveBigIntegerField(default=0)

    # The reference we send to the operator. Re-sending the same reference must not pay twice.
    idempotency_key = models.CharField(max_length=80, unique=True)
    external_id = models.CharField(max_length=120, blank=True)  # the operator's own transaction id
    failure_code = models.CharField(max_length=60, blank=True)

    attempts = models.PositiveSmallIntegerField(default=0)
    next_poll_at = models.DateTimeField(null=True, blank=True)
    last_polled_at = models.DateTimeField(null=True, blank=True)
    finalized_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        constraints = [
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="rail_tx_amount_positive"),
            models.UniqueConstraint(
                fields=["rail_account", "external_id"], condition=~Q(external_id=""), name="uniq_rail_external_id"
            ),
            # One payout per transfer at most: protects against paying a recipient twice.
            models.UniqueConstraint(fields=["transfer"], condition=Q(direction="payout"), name="uniq_payout_per_transfer"),
        ]
        indexes = [
            # The poller reads only legs whose outcome is not final.
            models.Index(fields=["next_poll_at"], condition=Q(state__in=["pending", "unknown"]), name="rail_tx_poll_idx"),
            models.Index(fields=["transfer", "direction"], name="rail_tx_transfer_dir_idx"),
        ]


class RailWebhookEvent(TimestampedModel):
    """Every callback from an operator, stored raw before any processing.

    Storing first and processing after means a bug or a crash never loses a notification,
    and a replay is a no-op thanks to the dedupe key.
    """

    id = models.BigAutoField(primary_key=True)
    operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, related_name="+")
    dedupe_key = models.CharField(max_length=160)  # operator event id, or a hash of the body
    headers = models.JSONField(default=dict, blank=True)
    body = models.TextField()
    signature_valid = models.BooleanField(default=False)
    rail_transaction = auto_prefetch.ForeignKey(RailTransaction, on_delete=models.SET_NULL, null=True, blank=True, related_name="webhook_events")
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta(TimestampedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["operator", "dedupe_key"], name="uniq_webhook_event")]
        indexes = [models.Index(fields=["created_at"], condition=Q(processed_at__isnull=True), name="webhook_unprocessed_idx")]
    # Scale note: partition by month and drop old partitions after the retention period.
