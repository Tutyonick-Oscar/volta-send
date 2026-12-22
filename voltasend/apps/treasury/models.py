"""Float policy and reconciliation.

Treasury answers two questions: "do we have enough float to serve the next transfers?"
(policies and alerts) and "does what we recorded match what operators and the node report?"
(reconciliation runs and findings).
"""
from django.conf import settings
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.models import AppendOnlyModel, TimestampedModel, UUIDModel


class FloatPolicy(TimestampedModel):
    """Thresholds for one ledger account that holds float (an operator account or the Lightning node)."""

    ledger_account = auto_prefetch.OneToOneField("ledger.Account", on_delete=models.PROTECT, related_name="float_policy")
    min_level = models.BigIntegerField()      # alert and stop accepting transfers below this
    target_level = models.BigIntegerField()   # what a top-up or rebalance should aim for
    max_level = models.BigIntegerField(null=True, blank=True)  # alert above this (too much idle capital)
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        constraints = [
            models.CheckConstraint(condition=Q(target_level__gte=models.F("min_level")), name="float_target_gte_min"),
        ]


class ReconciliationRun(UUIDModel):
    class Kind(models.TextChoices):
        RAIL = "rail"            # ledger vs operator statements
        LIGHTNING = "lightning"  # ledger vs node invoices, payments and balances
        LEDGER = "ledger"        # internal: lines vs account balances

    class State(models.TextChoices):
        RUNNING = "running"
        CLEAN = "clean"
        DISCREPANCY = "discrepancy"
        ERROR = "error"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    rail_account = auto_prefetch.ForeignKey("rails.RailAccount", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    node = auto_prefetch.ForeignKey("lightning.LightningNode", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.RUNNING)
    finished_at = models.DateTimeField(null=True, blank=True)
    summary = models.JSONField(default=dict, blank=True)

    class Meta(UUIDModel.Meta):
        constraints = [
            models.CheckConstraint(condition=Q(period_end__gt=models.F("period_start")), name="recon_period_valid"),
            # A run targets either an operator account or a node, depending on its kind.
            models.CheckConstraint(
                condition=Q(kind="ledger") | Q(rail_account__isnull=False) | Q(node__isnull=False),
                name="recon_has_subject",
            ),
        ]
        indexes = [models.Index(fields=["kind", "-period_end"], name="recon_kind_period_idx")]


class ReconciliationFinding(AppendOnlyModel):
    class Kind(models.TextChoices):
        MISSING_LOCAL = "missing_local"    # the operator or node has it, we do not
        MISSING_REMOTE = "missing_remote"  # we have it, the operator or node does not
        AMOUNT_MISMATCH = "amount_mismatch"
        STATE_MISMATCH = "state_mismatch"

    run = auto_prefetch.ForeignKey(ReconciliationRun, on_delete=models.PROTECT, related_name="findings")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    local_reference = models.CharField(max_length=120, blank=True)
    remote_reference = models.CharField(max_length=120, blank=True)
    expected_amount = models.BigIntegerField(null=True, blank=True)
    actual_amount = models.BigIntegerField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta(AppendOnlyModel.Meta):
        indexes = [models.Index(fields=["run", "id"], name="finding_run_seq_idx")]


class FindingResolution(UUIDModel):
    """Append-only findings cannot change, so their handling lives in a separate row."""

    class Outcome(models.TextChoices):
        CORRECTED = "corrected"
        EXPECTED = "expected"  # explained and accepted
        IGNORED = "ignored"

    finding = auto_prefetch.OneToOneField(ReconciliationFinding, on_delete=models.PROTECT, related_name="resolution")
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    # Back-office staff only (Django's built-in user). End users have no accounts.
    resolved_by = auto_prefetch.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
