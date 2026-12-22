"""Double-entry ledger.

Every movement of value is a JournalEntry whose LedgerLines sum to zero per unit.
Sign convention: positive = debit, negative = credit, ``balance = sum(lines)``.
So an asset (treasury float) is normally positive and a liability (customer funds
we owe) is normally negative. ``balance_floor`` and ``balance_ceiling`` express those
rules per account, for example floor=0 for a float account that must never overdraw.

The ledger knows nothing about transfers or invoices. It links to them by a
(reference_type, reference_id) pair, so it can be moved to its own database later.
"""
import auto_prefetch
from django.db import models
from django.db.models import Q

from voltasend.apps.core.models import AppendOnlyModel, SoftDeleteModel, TimestampedModel, UUIDModel


class Account(UUIDModel):
    class Kind(models.TextChoices):
        ASSET = "asset"
        LIABILITY = "liability"
        REVENUE = "revenue"
        EXPENSE = "expense"
        EQUITY = "equity"

    deletable = False

    # Stable human-readable key, for example "treasury:mpesa_cd:CDF" or "in_transit:CDF".
    code = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    unit = models.CharField(max_length=4)  # currency code or "MSAT"
    balance_floor = models.BigIntegerField(null=True, blank=True)    # balance may not go below this
    balance_ceiling = models.BigIntegerField(null=True, blank=True)  # balance may not go above this
    is_active = models.BooleanField(default=True)

    # No per-customer accounts: there are no wallets or balances held for users. Funds in
    # flight sit on shared accounts such as "in_transit:CDF"; the per-transfer detail lives
    # in the journal entries, through (reference_type, reference_id).

    def __str__(self):
        return self.code


class AccountBalance(SoftDeleteModel):
    """Denormalized running balance. One row per account, locked while posting.

    Hot accounts (a treasury float touched by every transfer) can become a contention
    point. If that happens, split them into N sub-accounts and pick one per posting.
    """

    deletable = False  # the balance is the sum of the account's ledger lines

    account = auto_prefetch.OneToOneField(Account, primary_key=True, on_delete=models.PROTECT, related_name="balance_row")
    balance = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class JournalEntry(UUIDModel):
    deletable = False  # an entry is cancelled with reverse_entry(), never deleted

    entry_type = models.CharField(max_length=40)  # e.g. "collection_received", "payout_confirmed"
    # What caused the entry, without a foreign key (decoupled from other apps).
    reference_type = models.CharField(max_length=32)
    reference_id = models.UUIDField()
    idempotency_key = models.CharField(max_length=120, unique=True)
    memo = models.CharField(max_length=240, blank=True)
    posted_at = models.DateTimeField(auto_now_add=True)
    reverses = auto_prefetch.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by")

    class Meta(UUIDModel.Meta):
        constraints = [
            # The same business event can only be posted once per entry type.
            models.UniqueConstraint(fields=["reference_type", "reference_id", "entry_type"], name="uniq_entry_per_event"),
        ]
        indexes = [models.Index(fields=["reference_type", "reference_id"], name="journal_ref_idx")]


class LedgerLine(AppendOnlyModel):
    entry = auto_prefetch.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = auto_prefetch.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    amount = models.BigIntegerField()  # signed: debit positive, credit negative
    unit = models.CharField(max_length=4)  # copy of account.unit, to check balance per unit

    class Meta(AppendOnlyModel.Meta):
        indexes = [models.Index(fields=["account", "id"], name="line_account_seq_idx")]
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="line_amount_nonzero")]
    # Scale note: the largest table in the system. Partition by month on created_at in
    # PostgreSQL; account balances stay correct because they live in AccountBalance.
