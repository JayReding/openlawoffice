"""Time entry records."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .matter import Matter
from .types import UTCDateTime, utcnow
from .user import User


class TimeEntry(db.Model):
    __tablename__ = "time_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    matter_id: Mapped[int] = mapped_column(
        ForeignKey("matters.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    timekeeper_name: Mapped[str] = mapped_column(String(120), nullable=False)
    working_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    billing_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    billing_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    narrative: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    matter: Mapped[Matter] = relationship(lazy="joined")
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])

    @property
    def matter_label(self) -> str:
        return f"{self.matter.number_display} — {self.matter.title}"

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<TimeEntry {self.entry_date} {self.matter_id}>"
