"""Lightning addresses of the form <msisdn>@voltasend.com.

Every mobile money number is implicitly a valid address. A row exists only once the
number receives its first payment or someone starts claiming it, so the table grows with
real usage, not with the size of the phone number space.
"""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.fields import MsisdnField
from voltasend.apps.core.models import UUIDModel, unique_alive


class LightningAddress(UUIDModel):
    class Status(models.TextChoices):
        UNCLAIMED = "unclaimed"  # voltasend converts and pays out to mobile money
        CLAIMED = "claimed"      # payments are forwarded to the owner's own address
        SUSPENDED = "suspended"

    msisdn = MsisdnField()
    operator = auto_prefetch.ForeignKey("catalog.Operator", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNCLAIMED)
    # Where claimed payments go: the owner's own Lightning address or LNURL. There is no
    # account: the owner is whoever last proved control of the number by SMS code, so every
    # change of this target goes through a new AddressClaim.
    forward_to = models.CharField(max_length=320, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    # Numbers get reassigned by operators, so a claim must be re-verified periodically.
    reverify_due_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        constraints = [
            # Operators reassign numbers: a deleted address must not block the new owner.
            unique_alive("msisdn", name="uniq_address_msisdn"),
            models.CheckConstraint(
                condition=~Q(status="claimed") | ~Q(forward_to=""),
                name="claimed_address_has_target",
            )
        ]
        indexes = [models.Index(fields=["reverify_due_at"], condition=Q(status="claimed"), name="addr_reverify_idx")]

    def __str__(self):
        return f"{self.msisdn}@voltasend.com"


class AddressClaim(UUIDModel):
    """One attempt to prove ownership of a number. Kept as history after the claim ends."""

    class Method(models.TextChoices):
        SMS_OTP = "sms_otp"
        MOBILE_MONEY_PAYMENT = "mobile_money_payment"

    class State(models.TextChoices):
        PENDING = "pending"
        VERIFIED = "verified"
        FAILED = "failed"
        EXPIRED = "expired"

    address = auto_prefetch.ForeignKey(LightningAddress, on_delete=models.PROTECT, related_name="claims")
    method = models.CharField(max_length=24, choices=Method.choices)
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    proposed_forward_to = models.CharField(max_length=320)
    otp_hash = models.CharField(max_length=128, blank=True)  # never store the code itself
    attempts = models.PositiveSmallIntegerField(default=0)  # lock the claim after a few wrong codes
    client_fingerprint = models.CharField(max_length=64, blank=True)  # rate limit SMS sending per caller
    # Idempotency key of the mobile money payment used as proof, when that method is chosen.
    # A plain reference, not a foreign key: it keeps this app independent from the rails app.
    proof_reference = models.CharField(max_length=120, blank=True)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta(UUIDModel.Meta):
        constraints = [
            # At most one open claim per address at a time.
            unique_alive("address", condition=Q(state="pending"), name="uniq_pending_claim"),
        ]
