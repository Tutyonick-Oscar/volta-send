from django.test import TestCase

from voltasend.apps.core.models import ImmutableError, new_uuid

from .models import AccountBalance, JournalEntry, LedgerLine
from .services import BalanceLimitExceeded, UnbalancedEntry, balance_of, create_account, post_entry, reverse_entry


class LedgerTests(TestCase):
    def setUp(self):
        # Float account must never overdraw; funds in transit are a liability (credit-normal, never positive).
        self.float = create_account(code="treasury:mpesa_cd:CDF", kind="asset", unit="CDF", balance_floor=0)
        self.customer = create_account(code="in_transit:CDF", kind="liability", unit="CDF", balance_ceiling=0)
        self.ref = new_uuid()

    def post(self, key, amount=1000, entry_type="collection_received"):
        return post_entry(
            entry_type=entry_type,
            reference_type="transfer",
            reference_id=self.ref,
            idempotency_key=key,
            lines=[(self.float.id, amount), (self.customer.id, -amount)],
        )

    def test_balanced_entry_updates_balances(self):
        self.post("k1")
        self.assertEqual(balance_of(self.float.id), 1000)
        self.assertEqual(balance_of(self.customer.id), -1000)

    def test_same_idempotency_key_posts_once(self):
        first = self.post("k1")
        second = self.post("k1")
        self.assertEqual(first.id, second.id)
        self.assertEqual(balance_of(self.float.id), 1000)
        self.assertEqual(LedgerLine.objects.count(), 2)

    def test_unbalanced_entry_is_rejected(self):
        with self.assertRaises(UnbalancedEntry):
            post_entry(
                entry_type="bad", reference_type="transfer", reference_id=self.ref, idempotency_key="bad",
                lines=[(self.float.id, 500), (self.customer.id, -400)],
            )

    def test_floor_prevents_overdraw(self):
        self.post("k1", 1000)
        with self.assertRaises(BalanceLimitExceeded):
            post_entry(
                entry_type="payout_confirmed", reference_type="transfer", reference_id=self.ref, idempotency_key="k2",
                lines=[(self.float.id, -2000), (self.customer.id, 2000)],
            )
        # The failed posting left no trace.
        self.assertEqual(balance_of(self.float.id), 1000)

    def test_reversal_restores_balances(self):
        entry = self.post("k1")
        reverse_entry(entry, idempotency_key="rev1")
        self.assertEqual(balance_of(self.float.id), 0)
        self.assertEqual(balance_of(self.customer.id), 0)

    def test_lines_are_append_only(self):
        self.post("k1")
        line = LedgerLine.objects.first()
        line.amount = 5
        with self.assertRaises(ImmutableError):
            line.save()
        with self.assertRaises(ImmutableError):
            line.delete()


class LedgerRowsCannotBeDeletedTests(LedgerTests):
    def test_journal_entry_refuses_delete(self):
        entry = self.post("k-del")
        with self.assertRaises(ImmutableError):
            entry.delete()
        with self.assertRaises(ImmutableError):
            JournalEntry.objects.filter(pk=entry.pk).delete()
        self.assertIsNone(JournalEntry.objects.get(pk=entry.pk).deleted_at)

    def test_account_balance_refuses_delete(self):
        balance = AccountBalance.objects.get(account=self.float)
        with self.assertRaises(ImmutableError):
            balance.delete()
        with self.assertRaises(ImmutableError):
            AccountBalance.objects.all().delete()
        self.assertEqual(AccountBalance.objects.count(), 2)
