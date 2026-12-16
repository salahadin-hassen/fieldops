# ADR-0008: Invoices are drafted from the approved estimate and frozen when issued

Status: accepted (Milestone 2)

## Context
The customer has already agreed to a price, which is the approved estimate. Technicians also
record actual labor and materials. If an invoice is built from those entries automatically,
the customer is billed a number they never approved, and the bill changes whenever an entry is
edited. Customer records also change over time (renames, moves), and an invoice that was sent
must keep showing what was sent.

## Decision
- An invoice can be created only for a **completed** work order. There is at most one invoice
  that is not void per work order (partial unique index `uniq_live_invoice_per_work_order`).
- Its lines are **copied** from the approved estimate. While the invoice is a draft, the
  manager can edit lines, the discount and the tax rate, using the recorded labor and
  materials as reference.
- **Issue** freezes the invoice. It snapshots the bill-to name, address and email, sets
  `issued_at`, and rejects zero totals or a discount larger than the subtotal. After issue,
  lines, discount and tax return 409.
- Totals are computed, never stored. They are calculated in `Invoice.totals()` with Decimal,
  rounding half up per line and per tax amount. Tax applies to (subtotal − discount).
- Payments are recorded against an issued invoice and may not exceed the balance. When the
  balance reaches zero the invoice becomes `paid`. A mistaken payment is **voided** with a
  reason, never deleted. Voiding moves the invoice back from `paid` to `issued`.
- A work order **closes** only when its invoice is paid. After closing, its payments cannot be
  voided: money on a closed job is final, and a correction would be a new financial record
  (credit notes are out of scope, see known-limitations).
- To correct an issued invoice, void it (allowed only if it has no live payments) and create a
  new one.

## Consequences
- Every invoice can be traced back to an approved price, and the trail is audited
  (`invoice.created/issued/voided`, `invoice.payment_recorded/payment_voided`).
- Payments are **records of money received outside the system**. Nothing here charges a card
  or talks to a payment provider (see security.md). The UI labels them that way.
- Billing labor actuals automatically would be a later, explicit option, not the default.
