"""Receipts and outgoing messages (SMS, push, email)."""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.fields import MsisdnField
from voltasend.apps.core.models import UUIDModel


class Receipt(UUIDModel):
    """Immutable snapshot of a completed transfer, safe to show or share."""

    transfer = auto_prefetch.OneToOneField("transfers.Transfer", on_delete=models.PROTECT, related_name="receipt")
    number = models.CharField(max_length=24, unique=True)
    # Amounts, fees, rate and recipient as they were at completion time.
    payload = models.JSONField()
    # Lightning preimage: cryptographic proof that the invoice was paid.
    payment_proof = models.CharField(max_length=64, blank=True)
    signature = models.CharField(max_length=256, blank=True)  # signature over the payload, to detect tampering
    issued_at = models.DateTimeField()


class Notification(UUIDModel):
    class Channel(models.TextChoices):
        # Without accounts there is no app, push token or email: the phone number is the only
        # contact point. Add channels (for example WhatsApp) here when they exist.
        SMS = "sms"

    class State(models.TextChoices):
        QUEUED = "queued"
        SENT = "sent"
        FAILED = "failed"

    msisdn = MsisdnField()
    transfer = auto_prefetch.ForeignKey("transfers.Transfer", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    channel = models.CharField(max_length=5, choices=Channel.choices, default=Channel.SMS)
    template = models.CharField(max_length=60)
    context = models.JSONField(default=dict, blank=True)
    locale = models.CharField(max_length=8, default="fr")
    state = models.CharField(max_length=8, choices=State.choices, default=State.QUEUED)
    provider_reference = models.CharField(max_length=120, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        indexes = [models.Index(fields=["next_attempt_at"], condition=Q(state="queued"), name="notif_queue_idx")]
