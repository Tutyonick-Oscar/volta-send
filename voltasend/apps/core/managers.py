"""QuerySet and managers for soft-deletable models (see ``core.models.SoftDeleteModel``).

Built on auto_prefetch's QuerySet so foreign keys stay batch-loaded.
"""
import auto_prefetch
from django.db import models
from django.utils import timezone


class ImmutableError(RuntimeError):
    """Raised when code tries to modify or delete a row that must stay as it is."""


class SoftDeleteQuerySet(auto_prefetch.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)

    def deleted(self):
        return self.filter(deleted_at__isnull=False)

    def _stamp(self, deleted_at):
        values = {"deleted_at": deleted_at}
        if any(f.name == "updated_at" for f in self.model._meta.concrete_fields):
            values["updated_at"] = timezone.now()
        return values

    def delete(self):
        """Mark the rows as deleted (one UPDATE). Nothing is removed from the database.

        Like ``update()``, this does not call ``Model.delete()`` nor send signals.
        Rows already deleted keep their original ``deleted_at``.
        """
        if not self.model.deletable:
            raise ImmutableError(f"{self.model.__name__} rows cannot be deleted")
        if self.query.is_sliced:
            raise TypeError("Cannot use 'limit' or 'offset' with delete().")
        count = self.alive().update(**self._stamp(timezone.now()))
        return count, {self.model._meta.label: count}

    delete.alters_data = True
    delete.queryset_only = True

    def restore(self):
        return self.deleted().update(**self._stamp(None))

    restore.alters_data = True


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    """``alive_only=True`` hides deleted rows; ``alive_only=False`` returns every row."""

    def __init__(self, *, alive_only=True):
        super().__init__()
        self.alive_only = alive_only

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.alive() if self.alive_only else qs
