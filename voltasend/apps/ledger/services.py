"""The only supported way to write to the ledger."""
from collections import defaultdict
from typing import Iterable, Sequence
from uuid import UUID

from django.db import IntegrityError, transaction

from .models import Account, AccountBalance, JournalEntry, LedgerLine


class LedgerError(Exception):
    pass


class UnbalancedEntry(LedgerError):
    """Lines do not sum to zero for every unit."""


class BalanceLimitExceeded(LedgerError):
    """A posting would push an account past its floor or ceiling."""


def create_account(*, code: str, kind: str, unit: str, **fields) -> Account:
    """Create an account together with its balance row."""
    with transaction.atomic():
        account = Account.objects.create(code=code, kind=kind, unit=unit, **fields)
        AccountBalance.objects.create(account=account)
    return account


@transaction.atomic
def post_entry(
    *,
    entry_type: str,
    reference_type: str,
    reference_id: UUID,
    idempotency_key: str,
    lines: Sequence[tuple[UUID, int]],
    memo: str = "",
    reverses: JournalEntry | None = None,
) -> JournalEntry:
    """Post a balanced entry atomically. Safe to call twice with the same idempotency key.

    ``lines`` is a sequence of (account_id, signed_amount). Debits are positive.
    """
    existing = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing

    if len(lines) < 2:
        raise UnbalancedEntry("an entry needs at least two lines")
    if any(amount == 0 for _, amount in lines):
        raise UnbalancedEntry("zero-amount lines are not allowed")

    # Merge lines per account and lock balance rows in a stable order (avoids deadlocks).
    deltas: dict[UUID, int] = defaultdict(int)
    for account_id, amount in lines:
        deltas[account_id] += amount
    account_ids = sorted(deltas)

    accounts = {a.id: a for a in Account.objects.filter(id__in=account_ids)}
    if len(accounts) != len(account_ids):
        raise LedgerError("unknown account in entry")
    if not all(a.is_active for a in accounts.values()):
        raise LedgerError("entry touches an inactive account")

    per_unit: dict[str, int] = defaultdict(int)
    for account_id, amount in lines:
        per_unit[accounts[account_id].unit] += amount
    if any(total != 0 for total in per_unit.values()):
        raise UnbalancedEntry(f"entry does not balance: {dict(per_unit)}")

    AccountBalance.objects.bulk_create([AccountBalance(account_id=i) for i in account_ids], ignore_conflicts=True)
    balances = {
        b.account_id: b
        for b in AccountBalance.objects.select_for_update().filter(account_id__in=account_ids).order_by("account_id")
    }

    try:
        with transaction.atomic():  # savepoint: a concurrent duplicate must not poison the outer transaction
            entry = JournalEntry.objects.create(
                entry_type=entry_type,
                reference_type=reference_type,
                reference_id=reference_id,
                idempotency_key=idempotency_key,
                memo=memo,
                reverses=reverses,
            )
    except IntegrityError:
        # A concurrent call won the race, either with the same idempotency key or for the
        # same business event. Return that entry; anything else is a real integrity error.
        duplicate = JournalEntry.objects.filter(idempotency_key=idempotency_key).first() or JournalEntry.objects.filter(
            reference_type=reference_type, reference_id=reference_id, entry_type=entry_type
        ).first()
        if duplicate is None:
            raise
        return duplicate

    for account_id in account_ids:
        account, balance = accounts[account_id], balances[account_id]
        new_balance = balance.balance + deltas[account_id]
        if account.balance_floor is not None and new_balance < account.balance_floor:
            raise BalanceLimitExceeded(f"{account.code} would fall below {account.balance_floor}")
        if account.balance_ceiling is not None and new_balance > account.balance_ceiling:
            raise BalanceLimitExceeded(f"{account.code} would exceed {account.balance_ceiling}")
        balance.balance = new_balance
        balance.save(update_fields=["balance", "updated_at"])

    LedgerLine.objects.bulk_create(
        [LedgerLine(entry=entry, account_id=a, amount=amt, unit=accounts[a].unit) for a, amt in lines]
    )
    return entry


def reverse_entry(entry: JournalEntry, *, idempotency_key: str, memo: str = "") -> JournalEntry:
    """Post the mirror image of an entry. Entries are never edited or deleted."""
    mirrored = [(line.account_id, -line.amount) for line in entry.lines.all()]
    return post_entry(
        entry_type=f"reversal:{entry.entry_type}",
        reference_type=entry.reference_type,
        reference_id=entry.reference_id,
        idempotency_key=idempotency_key,
        lines=mirrored,
        memo=memo or f"reversal of {entry.id}",
        reverses=entry,
    )


def balance_of(account_id: UUID) -> int:
    return AccountBalance.objects.values_list("balance", flat=True).get(account_id=account_id)


def account_ids_for(codes: Iterable[str]) -> dict[str, UUID]:
    return dict(Account.objects.filter(code__in=list(codes)).values_list("code", "id"))
