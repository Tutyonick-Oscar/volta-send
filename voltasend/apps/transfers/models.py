"""The transfer aggregate: one row per money movement, whatever its kind.

A transfer owns its legs through foreign keys from other apps: rails.RailTransaction
(mobile money collection, payout, refund), lightning.LightningInvoice and
lightning.LightningPayment. Those apps depend on this one, never the reverse, which keeps
the dependency graph acyclic.
"""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.enums import TransferKind
from voltasend.apps.core.fields import MsisdnField
from voltasend.apps.core.models import AppendOnlyModel, UUIDModel, new_public_token

from .state import ACTIVE_STATES, TransferState


class Transfer(UUIDModel):
    kind = models.CharField(max_length=20, choices=TransferKind.choices)
    state = models.CharField(max_length=16, choices=TransferState.choices, default=TransferState.CREATED)
    # Optimistic concurrency token, bumped on every transition.
    version = models.PositiveIntegerField(default=0)

    # Client-supplied or system-generated key; a replayed request returns the same transfer.
    idempotency_key = models.CharField(max_length=80, unique=True)
    # One quote, consumed once: the price a transfer was created at can never be reused.
    quote = auto_prefetch.OneToOneField("quotes.Quote", on_delete=models.PROTECT, related_name="transfer")

    corridor = auto_prefetch.ForeignKey("catalog.Corridor", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # No accounts: the caller proves nothing but the possession of this random token, which
    # is the only credential for reading the transfer status. The primary key is not used
    # for that, because a time-ordered UUID leaks the creation time.
    public_token = models.CharField(max_length=40, unique=True, default=new_public_token)
    # Hash of device id or IP address, used for rate limits and abuse control. Never the raw value.
    client_fingerprint = models.CharField(max_length=64, blank=True)

    sender_msisdn = MsisdnField(blank=True)
    sender_operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    recipient_msisdn = MsisdnField(blank=True)
    recipient_operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    recipient_address = auto_prefetch.ForeignKey("addresses.LightningAddress", on_delete=models.PROTECT, null=True, blank=True, related_name="transfers")

    # Frozen copy of the quote's amounts. Units are a currency code or "MSAT".
    source_unit = models.CharField(max_length=4)
    source_amount = models.PositiveBigIntegerField()
    dest_unit = models.CharField(max_length=4)
    dest_amount = models.PositiveBigIntegerField()
    amount_msat = models.PositiveBigIntegerField()
    fee_unit = models.CharField(max_length=4)
    fee_amount = models.PositiveBigIntegerField(default=0)

    failure_code = models.CharField(max_length=40, blank=True)
    failure_detail = models.TextField(blank=True)

    # Deadline for the current state (for example the hold invoice expiry).
    expires_at = models.DateTimeField(null=True, blank=True)
    # When the scheduler should look at this transfer again (polling, retries).
    next_action_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        indexes = [
            # The scheduler scans only unfinished transfers, a small slice of a large table.
            models.Index(
                fields=["next_action_at"],
                condition=Q(state__in=sorted(ACTIVE_STATES)) & Q(next_action_at__isnull=False),
                name="transfer_due_idx",
            ),
            models.Index(fields=["state", "created_at"], name="transfer_state_time_idx"),
            models.Index(fields=["sender_msisdn", "-created_at"], name="transfer_sender_idx"),
            models.Index(fields=["client_fingerprint", "-created_at"], name="transfer_client_idx"),
            models.Index(fields=["recipient_msisdn", "-created_at"], name="transfer_recipient_idx"),
            models.Index(fields=["kind", "-created_at"], name="transfer_kind_time_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(source_amount__gt=0, dest_amount__gt=0, amount_msat__gt=0), name="transfer_amounts_positive"
            ),
            models.CheckConstraint(
                condition=~Q(kind="corridor") | Q(corridor__isnull=False), name="corridor_transfer_has_corridor"
            ),
        ]


class TransferEvent(AppendOnlyModel):
    """Audit trail of every state change, written in the same transaction as the change."""

    transfer = auto_prefetch.ForeignKey(Transfer, on_delete=models.PROTECT, related_name="events")
    from_state = models.CharField(max_length=16, choices=TransferState.choices)
    to_state = models.CharField(max_length=16, choices=TransferState.choices)
    actor = models.CharField(max_length=60)  # "system:worker", "webhook:mpesa_cd", "staff:<uuid>"
    reason = models.CharField(max_length=200, blank=True)
    data = models.JSONField(default=dict, blank=True)

    class Meta(AppendOnlyModel.Meta):
        indexes = [models.Index(fields=["transfer", "id"], name="tevent_transfer_seq_idx")]
    # Scale note: partition by month once volume justifies it.
