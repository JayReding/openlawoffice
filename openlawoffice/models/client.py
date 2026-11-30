"""Client records."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .types import UTCDateTime, utcnow
from .user import User

CLIENT_TYPES = ("Individual", "Organization")


class Client(db.Model):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_number: Mapped[int] = mapped_column(unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    client_type: Mapped[str] = mapped_column(
        String(30), default="Individual", nullable=False
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address_line_1: Mapped[str | None] = mapped_column(String(150), nullable=True)
    address_line_2: Mapped[str | None] = mapped_column(String(150), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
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

    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])

    @property
    def number_display(self) -> str:
        return f"{self.client_number:06d}"

    @property
    def full_number(self) -> str:
        return f"{self.client_number:06d}"

    @property
    def address_lines(self) -> list[str]:
        lines = [line for line in (self.address_line_1, self.address_line_2) if line]
        locality = ", ".join(part for part in (self.city, self.state) if part)
        if self.postal_code:
            locality = f"{locality} {self.postal_code}".strip()
        if locality:
            lines.append(locality)
        if self.country:
            lines.append(self.country)
        return lines

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Client {self.number_display} {self.name}>"
