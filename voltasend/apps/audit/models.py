"""Security and operations audit log: who did what to which object, and from where."""
import auto_prefetch
from django.db import models

from voltasend.apps.core.models import AppendOnlyModel


class AuditLog(AppendOnlyModel):
    class ActorType(models.TextChoices):
        CLIENT = "client"  # an anonymous caller, identified by fingerprint or number
        STAFF = "staff"
        SYSTEM = "system"
        WEBHOOK = "webhook"

    actor_type = models.CharField(max_length=8, choices=ActorType.choices)
    actor_id = models.CharField(max_length=64, blank=True)
    action = models.CharField(max_length=60)  # e.g. "address.claimed", "subject.blocked", "transfer.manual_resolved"
    # The target is a plain pair, not a generic foreign key: the log must survive any schema change.
    target_type = models.CharField(max_length=40)
    target_id = models.CharField(max_length=64)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    data = models.JSONField(default=dict, blank=True)

    class Meta(AppendOnlyModel.Meta):
        indexes = [
            models.Index(fields=["target_type", "target_id", "id"], name="audit_target_idx"),
            models.Index(fields=["actor_type", "actor_id", "id"], name="audit_actor_idx"),
            models.Index(fields=["action", "id"], name="audit_action_idx"),
        ]
    # Scale note: partition by month; ship to cold storage after the retention window.
