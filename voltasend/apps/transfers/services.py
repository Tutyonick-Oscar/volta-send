"""State transitions. The only code allowed to change ``Transfer.state``."""
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Transfer, TransferEvent
from .state import ALLOWED_TRANSITIONS, TERMINAL_STATES, TransferState


class InvalidTransition(Exception):
    """The requested move is not in the transitions table."""


class StaleTransition(Exception):
    """Another worker already moved the transfer. Reload and decide again."""


def transition_transfer(
    transfer_id: UUID,
    *,
    expected_state: str,
    to_state: str,
    actor: str,
    reason: str = "",
    data: dict[str, Any] | None = None,
    **fields: Any,
) -> Transfer:
    """Move a transfer from ``expected_state`` to ``to_state`` exactly once.

    The conditional UPDATE is the lock: if two workers race, one matches zero rows and
    gets StaleTransition. No explicit row lock and no long transaction are needed.
    Extra ``fields`` (failure_code, next_action_at...) are written in the same statement.
    """
    if to_state not in ALLOWED_TRANSITIONS[TransferState(expected_state)]:
        raise InvalidTransition(f"{expected_state} -> {to_state}")

    now = timezone.now()
    if to_state in TERMINAL_STATES:
        fields.setdefault("completed_at", now)
        fields.setdefault("next_action_at", None)

    with transaction.atomic():
        updated = Transfer.objects.filter(pk=transfer_id, state=expected_state).update(
            state=to_state, version=F("version") + 1, updated_at=now, **fields
        )
        if updated != 1:
            raise StaleTransition(f"transfer {transfer_id} is no longer in state {expected_state}")
        TransferEvent.objects.create(
            transfer_id=transfer_id,
            from_state=expected_state,
            to_state=to_state,
            actor=actor,
            reason=reason,
            data=data or {},
        )
    return Transfer.objects.get(pk=transfer_id)
