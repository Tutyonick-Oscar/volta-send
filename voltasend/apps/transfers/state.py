"""Transfer state machine, shared by every transfer kind.

Flows differ in what "funds" and "payout" mean, but the shape is the same:

  corridor / buy sats      : mobile money collected   -> Lightning payment sent
  sell sats / address recv : HTLC accepted (hold)      -> mobile money payout sent

The transitions table is the single source of truth. Code never assigns ``state``
directly; it goes through ``services.transition_transfer``.
"""
from django.db import models


class TransferState(models.TextChoices):
    CREATED = "created"
    AWAITING_FUNDS = "awaiting_funds"    # waiting for the inbound leg (collection or HTLC)
    FUNDS_SECURED = "funds_secured"      # fiat collected, or HTLC accepted on the hold invoice
    PAYING_OUT = "paying_out"            # outbound leg started, final status not yet known
    COMPLETED = "completed"
    REFUNDING = "refunding"
    REFUNDED = "refunded"
    FAILED = "failed"                    # nothing was secured, nothing to give back
    EXPIRED = "expired"
    MANUAL_REVIEW = "manual_review"      # unknown outcome: staff decides, no automatic money movement


S = TransferState

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    S.CREATED: frozenset({S.AWAITING_FUNDS, S.FAILED, S.EXPIRED}),
    S.AWAITING_FUNDS: frozenset({S.FUNDS_SECURED, S.FAILED, S.EXPIRED}),
    S.FUNDS_SECURED: frozenset({S.PAYING_OUT, S.REFUNDING, S.MANUAL_REVIEW}),
    S.PAYING_OUT: frozenset({S.COMPLETED, S.REFUNDING, S.MANUAL_REVIEW}),
    S.REFUNDING: frozenset({S.REFUNDED, S.MANUAL_REVIEW}),
    S.MANUAL_REVIEW: frozenset({S.COMPLETED, S.REFUNDING, S.FAILED}),
    S.COMPLETED: frozenset(),
    S.REFUNDED: frozenset(),
    S.FAILED: frozenset(),
    S.EXPIRED: frozenset(),
}

TERMINAL_STATES = frozenset({S.COMPLETED, S.REFUNDED, S.FAILED, S.EXPIRED})
ACTIVE_STATES = frozenset(set(TransferState.values) - {s.value for s in TERMINAL_STATES})
