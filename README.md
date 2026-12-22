# voltasend data model

Django data model for the RDC ↔ Burundi Lightning corridor, the `number@voltasend.com`
addresses and buy/sell of sats on the Congolese side. One app per feature.

## Apps and dependencies

Lower layers never import from higher ones.

| Layer | App | Owns |
| --- | --- | --- |
| 0 | `core` | Abstract bases (UUID, timestamps, append-only), `MsisdnField`, `TransferKind` |
| 1 | `catalog` | Country, Currency, Operator, Corridor (reference data, adapter paths) |
| 2 | `compliance` | LimitRule, UsageCounter, BlockedSubject (no KYC, no accounts) |
| 2 | `pricing` | RateSource, RateSnapshot (time series), FeeSchedule (versioned) |
| 2 | `ledger` | Account, AccountBalance, JournalEntry, LedgerLine, `post_entry()` |
| 2 | `addresses` | LightningAddress, AddressClaim (proof of number by SMS code) |
| 3 | `quotes` | Quote (frozen price, consumed once) |
| 4 | `transfers` | Transfer, TransferEvent, state machine, `transition_transfer()` |
| 5 | `lightning` | LightningNode, LightningInvoice (hold), LightningPayment, InvoiceEvent, ChannelSnapshot |
| 5 | `rails` | RailAccount, RailTransaction, RailWebhookEvent |
| 5 | `notifications` | Receipt, Notification |
| 6 | `treasury` | FloatPolicy, ReconciliationRun, ReconciliationFinding, FindingResolution |
| any | `audit` | AuditLog (no foreign keys) |

## Design rules

* **No authentication, no KYC, no end-user accounts (for now).** The mobile money number
  is the identity, already verified by the operator when it collects. A transfer is read
  with a random `public_token`. Limits apply per number and per hashed device/IP
  (`compliance`), with a deny list for abuse. `LimitRule.tier` is "anonymous" today, so KYC
  tiers can be added later without reshaping tables. Django's built-in User exists only
  for back-office staff.

* **Money**: integers only. Fiat in minor units, Lightning in millisatoshis. A `*_unit`
  column carries the currency code or `"MSAT"` where a column can hold either.
* **One transfer model** for all four kinds. A transfer has an inbound leg and an outbound
  leg; the legs live in `rails` and `lightning` and point back to the transfer.
* **State changes** go through `transition_transfer()`: a conditional `UPDATE ... WHERE state=...`
  plus an event row in one transaction. Two workers cannot both move the same transfer.
* **Idempotency at every boundary**: `Transfer.idempotency_key`, `RailTransaction.idempotency_key`
  (the reference sent to the operator), `JournalEntry.idempotency_key`, `LightningInvoice.payment_hash`,
  `RailWebhookEvent(operator, dedupe_key)`. A unique constraint on a payout per transfer
  prevents paying a recipient twice.
* **Ledger is decoupled**: it refers to business events by `(reference_type, reference_id)`,
  not by foreign key, and every posting goes through `post_entry()`.
* **Append-only logs** (`LedgerLine`, `TransferEvent`, `InvoiceEvent`, `AuditLog`,
  `ReconciliationFinding`) refuse updates and deletes in the ORM. Also revoke UPDATE and DELETE
  for the application role in PostgreSQL.
* **Secrets**: only references (`credentials_ref`) and encrypted blobs (`preimage_encrypted`).

## Scalability notes

* Partial indexes restrict the hot scans (due transfers, pending rail legs, live invoices,
  queued notifications, unprocessed webhooks) to the small unfinished slice of each table.
* Counters (`UsageCounter`, `AccountBalance`) make limit checks and balance reads O(1)
  instead of aggregates over history.
* Partition by month in PostgreSQL once volume justifies it: `LedgerLine`, `TransferEvent`,
  `RailWebhookEvent`, `RateSnapshot`, `AuditLog`.
* A single treasury account touched by every transfer can become a lock hotspot. Split it into
  sub-accounts and choose one per posting.
* Each app can later move to its own database or service: cross-app links are either layered
  foreign keys or plain references.

## Not included

Adapters (`FiatRailAdapter`, `SettlementProvider`), the LNURL views, Celery tasks and the LND
client are separate work. Number normalization with `phonenumbers` belongs in the address views.

## Run

```
pip install -r requirements.txt
python manage.py migrate
python manage.py test apps
```

