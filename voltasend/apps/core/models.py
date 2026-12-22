"""Shared abstract bases and conventions used by every app.

Conventions
-----------
* Money is never a float. Fiat amounts are integers in the currency's minor unit
  (fields named ``*_minor``), Lightning amounts are integer millisatoshis (``*_msat``).
  Where a column can hold either, a sibling ``*_unit`` column holds the currency code
  or ``"MSAT"``.
* Entities exposed to clients use UUID primary keys (time-ordered when available).
* High-volume append-only logs use BigAutoField primary keys: smaller indexes and
  natural ordering, and they can be partitioned by time without rewriting keys.
"""
import secrets
import uuid

import auto_prefetch
from django.db import models
from django.utils import timezone

from voltasend.apps.core.managers import ImmutableError, SoftDeleteManager  # noqa: F401 (re-exported)


def new_uuid() -> uuid.UUID:
    """Return a time-ordered UUID (v7) when available, else a random UUID (v4).

    Time-ordered keys keep B-tree inserts append-mostly, which matters for the
    large tables (transfers, rail transactions, invoices).
    """
    return uuid.uuid7() if hasattr(uuid, "uuid7") else uuid.uuid4()


def new_public_token() -> str:
    """Unguessable token (192 bits) used instead of an account to read one's own transfer."""
    return secrets.token_urlsafe(24)


def unique_alive(*fields, name, condition=None):
    """Unique constraint among live rows only (``deleted_at IS NULL``).

    Lets a value held by a soft-deleted row be used again. Keep a plain
    ``UniqueConstraint`` for anything that protects money (idempotency keys, payment
    hashes, counters): there, a deleted row must keep blocking its value.
    """
    alive = models.Q(deleted_at__isnull=True)
    return models.UniqueConstraint(
        fields=list(fields), condition=alive & condition if condition is not None else alive, name=name
    )


class SoftDeleteModel(auto_prefetch.Model):
    """Rows are never removed: ``delete()`` only sets ``deleted_at``.

    Managers:
    * ``objects`` (default): live rows only. Used by views, the admin and reverse
      relations (``country.operators.all()``).
    * ``all_objects``: every row, deleted included. Use it for idempotency and uniqueness
      lookups, since a deleted row still holds its unique values.
    * ``prefetch_manager`` (base manager): every row, so a foreign key to a deleted
      object still resolves (``transfer.corridor``) instead of raising DoesNotExist.

    Set ``deletable = False`` on a model whose rows must never be deleted, not even
    softly: ``delete()`` on an instance or a queryset then raises ImmutableError.
    """

    deletable = True

    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = SoftDeleteManager()
    all_objects = SoftDeleteManager(alive_only=False)
    prefetch_manager = SoftDeleteManager(alive_only=False)

    class Meta(auto_prefetch.Model.Meta):
        abstract = True
        default_manager_name = "objects"

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def _soft_delete_save(self, using):
        fields = ["deleted_at"]
        if any(f.name == "updated_at" for f in self._meta.concrete_fields):
            fields.append("updated_at")
        self.save(update_fields=fields, using=using)

    def delete(self, using=None, keep_parents=False):
        """Mark as deleted. Deleting twice keeps the first ``deleted_at``."""
        if not self.deletable:
            raise ImmutableError(f"{type(self).__name__} rows cannot be deleted")
        if self.is_deleted:
            return 0, {self._meta.label: 0}
        self.deleted_at = timezone.now()
        self._soft_delete_save(using)
        return 1, {self._meta.label: 1}

    delete.alters_data = True

    def restore(self, using=None):
        if self.is_deleted:
            self.deleted_at = None
            self._soft_delete_save(using)

    restore.alters_data = True


class TimestampedModel(SoftDeleteModel):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(SoftDeleteModel.Meta):
        abstract = True


class UUIDModel(TimestampedModel):
    """Base for client-facing entities."""

    id = models.UUIDField(primary_key=True, default=new_uuid, editable=False)

    class Meta(TimestampedModel.Meta):
        abstract = True


class AppendOnlyModel(auto_prefetch.Model):
    """Base for audit-grade logs: rows can be inserted, never changed or deleted.

    This guards the ORM path only. ``QuerySet.update()`` and raw SQL bypass it, so in
    production also revoke UPDATE and DELETE on these tables for the application role.
    """

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(auto_prefetch.Model.Meta):
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError(f"{type(self).__name__} rows are append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError(f"{type(self).__name__} rows are append-only")
