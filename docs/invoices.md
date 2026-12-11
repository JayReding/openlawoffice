# Invoices

This document covers draft invoice generation from recorded time, per-line
customization, and the snapshot rules that keep invoices stable as time
entries change. Finalizing invoices and exporting bills as PDFs are future
work; see `README.md` for the project roadmap.

## Generating a draft invoice

Administrators generate an invoice from the **Invoices** page in the main
navigation:

1. Choose a **client**.
2. Choose a **matter**. The matter list narrows to the selected client.
   Matters without a client cannot be invoiced.
3. Choose a **period** (start and end dates are inclusive). The form
   defaults to the last 30 days.

Generating a draft requires at least one time entry recorded for that matter
within the range. Every matching entry becomes one invoice line, snapshotted
at generation time.

| Field | Value at generation | Editable on the draft |
| --- | --- | --- |
| Date | The entry's date | No |
| Timekeeper | The entry's timekeeper name | No |
| Description | The entry's narrative | Yes |
| Working hours | The entry's working hours | No (reference only) |
| Billing hours | The entry's billing hours | Yes |
| Rate | The entry's rate, or the timekeeper's default rate when the entry has none | Yes |
| Billable | Always on | Yes |
| Charge | Computed: billed hours × rate | Never stored |

Invoice numbers are assigned automatically as a firm-wide sequence
(`INV-0001`, `INV-0002`, …).

## Customizing lines

The draft page is a single form. Each line's description, billing hours,
rate, and billable checkbox can be edited, then saved together.

- **Zeroing a charge**: unchecking **Billable** marks the line non-billable.
  The hours stay visible on the invoice but the charge computes to `$0.00`.
  Re-checking the box restores the charge. Setting billing hours to `0` also
  produces a `$0.00` charge while keeping the line billable.
- A line with no rate charges `$0.00` until a rate is entered.
- Invoice notes are optional free text kept with the invoice.

Customizations affect the invoice only. They never modify the underlying
time entries, and corrections to the original entries never change an
already-generated invoice.

## Snapshot semantics

- Invoice lines copy the billable data from each time entry at generation
  time and keep a back-reference (`time_entry_id`) for traceability.
- Editing an original time entry after generation has no effect on the
  invoice.
- Deleting an original time entry sets the line's back-reference to null;
  the line itself remains on the invoice with its snapshotted values.
- **Pull in new entries** adds time entries recorded for the matter within
  the period since the draft was generated. It never duplicates a line.

## Duplicate-invoice warning

When a time entry already appears on another invoice, the draft page shows a
warning listing the affected lines and the other invoice numbers, and marks
each affected line. Entries are still included; administrators are expected
to mark duplicates non-billable or adjust hours before finalizing.

## Permissions

Invoicing is administrator-only. Regular members keep the time-entry
experience they have today and receive `403` on every invoice route.

## Routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/invoices` | Admin | List invoices with periods, entry counts, hours, and totals |
| `/invoices/new` | Admin | Choose client, matter, and period; generate the draft |
| `/invoices/<id>` | Admin | Draft editor: lines, notes, per-timekeeper summary, pull-in action |
| `/invoices/<id>/save` | Admin | Apply line and notes changes |
| `/invoices/<id>/pull-entries` | Admin | Add entries recorded after generation |
| `/invoices/<id>/delete` | Admin | Confirmation screen and deletion of a draft |

Only drafts can be modified or deleted. The `status` column reserves a
`final` state for the finalize/export release.

## Audit events

- `invoice.created`
- `invoice.updated`
- `invoice.entries_pulled`
- `invoice.deleted`

## Schema

`invoices` and `invoice_lines` are new tables created by the startup
`create_all()` pass; no additive column upgrades are required. Lines cascade
on invoice deletion; time-entry back-references use `SET NULL` so deleting
an entry never removes invoice history.

## Tests

`tests/test_invoices.py` covers generation and snapshotting, inclusive date
ranges, rate fallback, sequential numbering, validation errors, line
customization and zero charges, notes, the duplicate-invoice warning,
pull-in-new-entries, snapshot isolation when entries change or are deleted,
admin-only access, index totals, deletion, and table creation.