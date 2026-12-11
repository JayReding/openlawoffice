"""Invoice and invoice line models.

Invoices are generated as snapshots of the time entries recorded for one
matter within a date range. Each line keeps its own copy of the billable
data so that later changes or deletions of the original time entries never
alter an invoice, and so invoice-only customizations (such as marking a
line non-billable) never leak back into the firm's time records.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .client import Client
from .matter import Matter
from .types import UTCDateTime, utcnow
from .user import User

INVOICE_STATUS_DRAFT = "draft"
INVOICE_STATUS_FINAL = "final"
INVOICE_STATUSES = (INVOICE_STATUS_DRAFT, INVOICE_STATUS_FINAL)


class Invoice(db.Model):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_number: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    matter_id: Mapped[int] = mapped_column(
        ForeignKey("matters.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=INVOICE_STATUS_DRAFT, nullable=False, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    client: Mapped[Client] = relationship(lazy="joined")
    matter: Mapped[Matter] = relationship(lazy="joined")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    lines: Mapped[list[InvoiceLine]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
    )

    @property
    def is_draft(self) -> bool:
        return self.status == INVOICE_STATUS_DRAFT

    @property
    def total_hours(self) -> Decimal:
        """Billable hours across the invoice's lines."""
        return sum((line.billed_hours for line in self.lines), Decimal("0.0"))

    @property
    def total_amount(self) -> Decimal:
        """Charged amount across the invoice's lines."""
        return sum((line.amount for line in self.lines), Decimal("0.00"))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Invoice {self.invoice_number} ({self.status})>"


class InvoiceLine(db.Model):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    time_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("time_entries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    timekeeper_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    working_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    billing_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    billing_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_billable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")

    @property
    def billed_hours(self) -> Decimal:
        """Hours actually charged; zero when the line is marked non-billable."""
        return self.billing_hours if self.is_billable else Decimal("0.0")

    @property
    def amount(self) -> Decimal:
        """Charged amount for the line, or zero when non-billable or unrated."""
        if not self.is_billable or self.billing_rate is None:
            return Decimal("0.00")
        return (self.billed_hours * self.billing_rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<InvoiceLine {self.invoice_id} {self.entry_date}>"
