"""Invoice listing, draft generation, customization, and deletion.

Invoices are generated as snapshots of the time entries recorded for one
matter within a date range. Draft lines can be customized without touching
the underlying time records; finalized invoices and PDF export are future
work.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..auth.decorators import admin_required
from ..extensions import db
from ..models import Client, Invoice, InvoiceLine, Matter, TimeEntry, record_event
from ..validation import parse_billing_rate, parse_hours
from .forms import InvoiceCreateForm

bp = Blueprint("invoices", __name__, url_prefix="/invoices")
PER_PAGE = 40
INVOICE_NUMBER_RE = re.compile(r"INV-(\d+)")
MAX_TEXT_LENGTH = 2_000


def _next_invoice_number() -> str:
    """Assign the next firm-wide sequential invoice number."""
    highest = 0
    for number in db.session.scalars(select(Invoice.invoice_number)):
        match = INVOICE_NUMBER_RE.fullmatch(number or "")
        if match:
            highest = max(highest, int(match.group(1)))
    return f"INV-{highest + 1:04d}"


def _line_from_entry(entry: TimeEntry) -> InvoiceLine:
    """Snapshot one time entry into an invoice line."""
    rate = entry.billing_rate
    if rate is None and entry.user is not None:
        rate = entry.user.default_billing_rate
    return InvoiceLine(
        time_entry_id=entry.id,
        entry_date=entry.entry_date,
        timekeeper_name=entry.timekeeper_name,
        description=entry.narrative,
        working_hours=entry.working_hours,
        billing_hours=entry.billing_hours,
        billing_rate=rate,
        is_billable=True,
    )


def _entries_for_period(matter_id: int, period_start: date, period_end: date):
    return db.session.scalars(
        select(TimeEntry)
        .options(joinedload(TimeEntry.user))
        .where(
            TimeEntry.matter_id == matter_id,
            TimeEntry.entry_date >= period_start,
            TimeEntry.entry_date <= period_end,
        )
        .order_by(TimeEntry.entry_date, TimeEntry.id)
    ).all()


def _sorted_lines(invoice: Invoice) -> list[InvoiceLine]:
    return sorted(invoice.lines, key=lambda line: (line.entry_date, line.id))


def _timekeeper_totals(lines: list[InvoiceLine]) -> list[dict]:
    totals: dict[str, dict] = {}
    for line in lines:
        bucket = totals.setdefault(
            line.timekeeper_name,
            {
                "name": line.timekeeper_name,
                "hours": Decimal("0.0"),
                "amount": Decimal("0.00"),
            },
        )
        bucket["hours"] += line.billed_hours
        bucket["amount"] += line.amount
    return sorted(totals.values(), key=lambda row: row["name"])


def _duplicate_map(invoice: Invoice, lines: list[InvoiceLine]) -> dict[int, list[str]]:
    """Map time entry ids to the other invoices that already include them."""
    entry_ids = [line.time_entry_id for line in lines if line.time_entry_id is not None]
    if not entry_ids:
        return {}
    rows = db.session.execute(
        select(InvoiceLine.time_entry_id, Invoice.invoice_number)
        .join(Invoice, InvoiceLine.invoice_id == Invoice.id)
        .where(
            InvoiceLine.time_entry_id.in_(entry_ids),
            InvoiceLine.invoice_id != invoice.id,
        )
    ).all()
    duplicates: dict[int, list[str]] = {}
    for entry_id, invoice_number in rows:
        duplicates.setdefault(entry_id, []).append(invoice_number)
    return duplicates


def _missing_entry_count(invoice: Invoice, lines: list[InvoiceLine]) -> int:
    existing_entry_ids = {
        line.time_entry_id for line in lines if line.time_entry_id is not None
    }
    return sum(
        1
        for entry in _entries_for_period(
            invoice.matter_id, invoice.period_start, invoice.period_end
        )
        if entry.id not in existing_entry_ids
    )


def _render_invoice_detail(
    invoice: Invoice,
    *,
    line_values: dict | None = None,
    line_errors: dict | None = None,
    notes_value: str | None = None,
    notes_error: str | None = None,
):
    lines = _sorted_lines(invoice)
    duplicate_map = _duplicate_map(invoice, lines)
    if line_values is None:
        line_values = {
            line.id: {
                "billing_hours": str(line.billing_hours),
                "billing_rate": (
                    "" if line.billing_rate is None else f"{line.billing_rate:.2f}"
                ),
                "description": line.description or "",
                "is_billable": line.is_billable,
            }
            for line in lines
        }
    if notes_value is None:
        notes_value = invoice.notes or ""
    return render_template(
        "invoices/detail.html",
        invoice=invoice,
        lines=lines,
        line_values=line_values,
        line_errors=line_errors or {},
        notes_value=notes_value,
        notes_error=notes_error,
        duplicated_lines=[
            line for line in lines if line.time_entry_id in duplicate_map
        ],
        duplicate_map=duplicate_map,
        timekeeper_totals=_timekeeper_totals(lines),
        missing_entry_count=_missing_entry_count(invoice, lines),
    )


@bp.get("/", strict_slashes=False)
@admin_required
def index():
    page = request.args.get("page", 1, type=int)
    pagination = db.paginate(
        select(Invoice).order_by(Invoice.created_at.desc(), Invoice.id.desc()),
        page=page,
        per_page=PER_PAGE,
        error_out=False,
    )
    invoice_ids = [invoice.id for invoice in pagination.items]
    lines_by_invoice: dict[int, list[InvoiceLine]] = {}
    if invoice_ids:
        for line in db.session.scalars(
            select(InvoiceLine).where(InvoiceLine.invoice_id.in_(invoice_ids))
        ):
            lines_by_invoice.setdefault(line.invoice_id, []).append(line)
    rows = []
    for invoice in pagination.items:
        lines = lines_by_invoice.get(invoice.id, [])
        rows.append(
            {
                "invoice": invoice,
                "line_count": len(lines),
                "hours": sum((line.billed_hours for line in lines), Decimal("0.0")),
                "amount": sum((line.amount for line in lines), Decimal("0.00")),
            }
        )
    return render_template("invoices/index.html", rows=rows, pagination=pagination)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    form = InvoiceCreateForm()
    if form.validate_on_submit():
        client = db.session.get(Client, form.client_id.data)
        matter = db.session.get(Matter, form.matter_id.data)
        if client is None:
            form.client_id.errors.append("Choose a valid client.")
        elif matter is None:
            form.matter_id.errors.append("Choose a valid matter.")
        elif matter.client_id != client.id:
            form.matter_id.errors.append(
                "That matter does not belong to the selected client."
            )
        else:
            entries = _entries_for_period(
                matter.id, form.period_start.data, form.period_end.data
            )
            if not entries:
                form.period_end.errors.append(
                    "No time entries fall in that date range for this matter."
                )
            else:
                invoice = Invoice(
                    invoice_number=_next_invoice_number(),
                    client_id=client.id,
                    matter_id=matter.id,
                    period_start=form.period_start.data,
                    period_end=form.period_end.data,
                    created_by_id=current_user.id,
                )
                invoice.lines = [_line_from_entry(entry) for entry in entries]
                db.session.add(invoice)
                try:
                    db.session.flush()
                except IntegrityError:
                    db.session.rollback()
                    flash(
                        "Could not assign an invoice number. Please try again.",
                        "error",
                    )
                else:
                    record_event(
                        "invoice.created",
                        actor=current_user,
                        detail={
                            "invoice_id": invoice.id,
                            "invoice_number": invoice.invoice_number,
                            "client_id": client.id,
                            "matter_id": matter.id,
                            "period_start": invoice.period_start.isoformat(),
                            "period_end": invoice.period_end.isoformat(),
                            "line_count": len(invoice.lines),
                        },
                    )
                    db.session.commit()
                    flash(
                        f"Draft invoice {invoice.invoice_number} created with "
                        f"{len(invoice.lines)} time "
                        f"{'entry' if len(invoice.lines) == 1 else 'entries'}.",
                        "success",
                    )
                    return redirect(url_for("invoices.detail", invoice_id=invoice.id))

    return render_template("invoices/new.html", form=form)


@bp.get("/<int:invoice_id>")
@admin_required
def detail(invoice_id: int):
    invoice = db.get_or_404(Invoice, invoice_id)
    return _render_invoice_detail(invoice)


@bp.route("/<int:invoice_id>/save", methods=["POST"])
@admin_required
def save(invoice_id: int):
    invoice = db.get_or_404(Invoice, invoice_id)
    if not invoice.is_draft:
        abort(403)
    lines = _sorted_lines(invoice)

    line_values: dict[int, dict] = {}
    line_errors: dict[int, dict[str, str]] = {}
    parsed: dict[int, dict] = {}
    for line in lines:
        raw = {
            "billing_hours": request.form.get(f"billing_hours_{line.id}", "").strip(),
            "billing_rate": request.form.get(f"billing_rate_{line.id}", "").strip(),
            "description": request.form.get(f"description_{line.id}", "").strip(),
            "is_billable": request.form.get(f"is_billable_{line.id}") is not None,
        }
        line_values[line.id] = dict(raw)
        errors: dict[str, str] = {}
        try:
            hours = parse_hours(raw["billing_hours"], allow_zero=True)
        except ValueError as exc:
            errors["billing_hours"] = str(exc)
            hours = None
        try:
            rate = parse_billing_rate(raw["billing_rate"])
        except ValueError as exc:
            errors["billing_rate"] = str(exc)
            rate = None
        description = raw["description"] or None
        if description is not None and len(description) > MAX_TEXT_LENGTH:
            errors["description"] = (
                f"Description cannot exceed {MAX_TEXT_LENGTH:,} characters."
            )
        if errors:
            line_errors[line.id] = errors
        else:
            parsed[line.id] = {
                "billing_hours": hours,
                "billing_rate": rate,
                "description": description,
                "is_billable": raw["is_billable"],
            }

    notes_value = request.form.get("notes", "").strip()
    notes_error = None
    if len(notes_value) > MAX_TEXT_LENGTH:
        notes_error = f"Notes cannot exceed {MAX_TEXT_LENGTH:,} characters."

    if line_errors or notes_error:
        return _render_invoice_detail(
            invoice,
            line_values=line_values,
            line_errors=line_errors,
            notes_value=notes_value,
            notes_error=notes_error,
        )

    changed_lines = []
    for line in lines:
        updates = parsed.get(line.id)
        if updates is None:
            continue
        changed_fields = []
        for field_name, value in updates.items():
            if getattr(line, field_name) != value:
                changed_fields.append(field_name)
            setattr(line, field_name, value)
        if changed_fields:
            changed_lines.append({"line_id": line.id, "fields": changed_fields})

    new_notes = notes_value or None
    notes_changed = invoice.notes != new_notes
    invoice.notes = new_notes

    if changed_lines or notes_changed:
        record_event(
            "invoice.updated",
            actor=current_user,
            detail={
                "invoice_id": invoice.id,
                "lines": changed_lines,
                "notes_changed": notes_changed,
            },
        )
    db.session.commit()
    if changed_lines or notes_changed:
        flash("Invoice updated.", "success")
    else:
        flash("No changes to save.", "info")
    return redirect(url_for("invoices.detail", invoice_id=invoice.id))


@bp.route("/<int:invoice_id>/pull-entries", methods=["POST"])
@admin_required
def pull_entries(invoice_id: int):
    invoice = db.get_or_404(Invoice, invoice_id)
    if not invoice.is_draft:
        abort(403)
    existing_entry_ids = {
        line.time_entry_id for line in invoice.lines if line.time_entry_id is not None
    }
    added_lines: list[InvoiceLine] = []
    added_entry_ids: list[int] = []
    for entry in _entries_for_period(
        invoice.matter_id, invoice.period_start, invoice.period_end
    ):
        if entry.id in existing_entry_ids:
            continue
        line = _line_from_entry(entry)
        invoice.lines.append(line)
        added_lines.append(line)
        added_entry_ids.append(entry.id)

    if added_lines:
        db.session.flush()
        record_event(
            "invoice.entries_pulled",
            actor=current_user,
            detail={
                "invoice_id": invoice.id,
                "added_line_ids": [line.id for line in added_lines],
                "added_entry_ids": added_entry_ids,
            },
        )
        db.session.commit()
        flash(
            f"Added {len(added_lines)} time "
            f"{'entry' if len(added_lines) == 1 else 'entries'} to invoice "
            f"{invoice.invoice_number}.",
            "success",
        )
    else:
        flash("No new time entries to add.", "info")
    return redirect(url_for("invoices.detail", invoice_id=invoice.id))


@bp.route("/<int:invoice_id>/delete", methods=["GET", "POST"])
@admin_required
def delete(invoice_id: int):
    invoice = db.get_or_404(Invoice, invoice_id)
    if not invoice.is_draft:
        abort(403)

    if request.method == "POST":
        invoice_number = invoice.invoice_number
        record_event(
            "invoice.deleted",
            actor=current_user,
            detail={"invoice_id": invoice.id, "invoice_number": invoice_number},
        )
        db.session.delete(invoice)
        db.session.commit()
        flash(f"Draft invoice {invoice_number} deleted.", "success")
        return redirect(url_for("invoices.index"))

    return render_template("invoices/delete.html", invoice=invoice)
