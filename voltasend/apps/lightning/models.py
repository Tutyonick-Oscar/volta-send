"""Lightning node, invoices, outgoing payments and liquidity snapshots.

Hold invoices are the safety mechanism of every flow that receives sats before paying
fiat: the invoice is settled only after the mobile money payout is confirmed, and
canceled otherwise, so the sender's sats return.
"""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.models import AppendOnlyModel, SoftDeleteModel, UUIDModel, unique_alive


class LightningNode(UUIDModel):
    class Implementation(models.TextChoices):
        LND = "lnd"
        CLN = "cln"
        LDK = "ldk"

    class Network(models.TextChoices):
        MAINNET = "mainnet"
        TESTNET = "testnet"
        SIGNET = "signet"
        REGTEST = "regtest"

    name = models.CharField(max_length=60)
    implementation = models.CharField(max_length=4, choices=Implementation.choices, default=Implementation.LND)
    network = models.CharField(max_length=8, choices=Network.choices)
    pubkey = models.CharField(max_length=66, blank=True)
    grpc_endpoint = models.CharField(max_length=200)
    # Key in the secret manager holding the macaroon and TLS cert. Never the secret itself.
    credentials_ref = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    # New invoices go to the primary node; older invoices stay tied to the node that issued them.
    is_primary = models.BooleanField(default=False)

    class Meta(UUIDModel.Meta):
        constraints = [
            unique_alive("name", name="uniq_node_name"),
            unique_alive("network", condition=Q(is_primary=True), name="uniq_primary_node_per_network"),
        ]

    def __str__(self):
        return self.name


class LightningInvoice(UUIDModel):
    class Kind(models.TextChoices):
        STANDARD = "standard"
        HOLD = "hold"

    class State(models.TextChoices):
        OPEN = "open"
        ACCEPTED = "accepted"  # HTLC received and held, not yet settled (hold invoices)
        SETTLED = "settled"
        CANCELED = "canceled"
        EXPIRED = "expired"

    node = auto_prefetch.ForeignKey(LightningNode, on_delete=models.PROTECT, related_name="invoices")
    transfer = auto_prefetch.ForeignKey("transfers.Transfer", on_delete=models.PROTECT, related_name="invoices")
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.HOLD)
    state = models.CharField(max_length=9, choices=State.choices, default=State.OPEN)

    payment_hash = models.CharField(max_length=64, unique=True)
    payment_request = models.TextField()  # BOLT11
    # SHA-256 of the LNURL-pay metadata string. The wallet rejects the invoice if it differs.
    description_hash = models.CharField(max_length=64, blank=True)
    amount_msat = models.PositiveBigIntegerField()
    amount_received_msat = models.PositiveBigIntegerField(null=True, blank=True)

    # For hold invoices we generate the preimage, so we must keep it until settlement.
    # Store it encrypted (envelope encryption with a key from the KMS), never in clear text.
    preimage_encrypted = models.BinaryField(null=True, blank=True)

    expires_at = models.DateTimeField()
    # Block height after which the held HTLC can be force-resolved by the sender's side.
    # Settle or cancel well before it to avoid channel force-closes.
    htlc_expiry_height = models.PositiveIntegerField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        indexes = [
            # Watchdog: invoices that are still live and may need attention.
            models.Index(fields=["expires_at"], condition=Q(state__in=["open", "accepted"]), name="invoice_live_expiry_idx"),
            models.Index(fields=["transfer"], name="invoice_transfer_idx"),
        ]
        constraints = [models.CheckConstraint(condition=Q(amount_msat__gt=0), name="invoice_amount_positive")]


class InvoiceEvent(AppendOnlyModel):
    """Raw state changes reported by the node, for debugging and reconciliation."""

    invoice = auto_prefetch.ForeignKey(LightningInvoice, on_delete=models.PROTECT, related_name="events")
    from_state = models.CharField(max_length=9)
    to_state = models.CharField(max_length=9)
    raw = models.JSONField(default=dict, blank=True)

    class Meta(AppendOnlyModel.Meta):
        indexes = [models.Index(fields=["invoice", "id"], name="ievent_invoice_seq_idx")]


class LightningPayment(UUIDModel):
    """An outgoing payment we send (corridor and buy-sats flows)."""

    class State(models.TextChoices):
        IN_FLIGHT = "in_flight"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    node = auto_prefetch.ForeignKey(LightningNode, on_delete=models.PROTECT, related_name="payments")
    transfer = auto_prefetch.ForeignKey("transfers.Transfer", on_delete=models.PROTECT, related_name="payments")
    state = models.CharField(max_length=9, choices=State.choices, default=State.IN_FLIGHT)
    payment_hash = models.CharField(max_length=64)
    payment_request = models.TextField()
    amount_msat = models.PositiveBigIntegerField()
    fee_limit_msat = models.PositiveBigIntegerField()
    fee_paid_msat = models.PositiveBigIntegerField(null=True, blank=True)
    timeout_seconds = models.PositiveIntegerField(default=60)
    preimage = models.CharField(max_length=64, blank=True)  # proof of payment, known once it succeeds
    failure_reason = models.CharField(max_length=60, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        constraints = [
            # A payment hash is paid at most once per node. Retries reuse the same row.
            models.UniqueConstraint(fields=["node", "payment_hash"], name="uniq_payment_per_node_hash"),
        ]
        indexes = [models.Index(fields=["state", "created_at"], condition=Q(state="in_flight"), name="payment_inflight_idx")]


class ChannelSnapshot(SoftDeleteModel):
    """Periodic liquidity reading, used for alerts and to refuse transfers that cannot be routed."""

    id = models.BigAutoField(primary_key=True)
    node = auto_prefetch.ForeignKey(LightningNode, on_delete=models.CASCADE, related_name="snapshots")
    captured_at = models.DateTimeField()
    active_channels = models.PositiveIntegerField()
    local_balance_msat = models.PositiveBigIntegerField()   # what we can send
    remote_balance_msat = models.PositiveBigIntegerField()  # what we can receive (inbound liquidity)
    pending_htlcs = models.PositiveIntegerField(default=0)

    class Meta(SoftDeleteModel.Meta):
        indexes = [models.Index(fields=["node", "-captured_at"], name="chansnap_node_time_idx")]
