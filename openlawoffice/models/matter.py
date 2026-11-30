"""Matter and matter type models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .client import Client
from .contact import Contact
from .types import UTCDateTime, utcnow
from .user import User

MATTER_CONTACT_CLASSIFICATIONS = (
    "Client Contact",
    "Co-Counsel",
    "Opposing Counsel",
    "Opposing Local Counsel",
    "Other Contact",
)


class MatterType(db.Model):
    __tablename__ = "matter_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(
        String(100), unique=True, index=True, nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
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

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<MatterType {self.name}>"


class Matter(db.Model):
    __tablename__ = "matters"
    __table_args__ = (
        UniqueConstraint(
            "client_id",
            "matter_number",
            name="uq_matters_client_number",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    matter_number: Mapped[int | None] = mapped_column(nullable=True)
    matter_type_id: Mapped[int] = mapped_column(
        ForeignKey("matter_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    jurisdiction: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    originating_attorney_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    responsible_attorney_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    matter_type: Mapped[MatterType] = relationship(lazy="joined")
    client: Mapped[Client | None] = relationship(lazy="joined")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    originating_attorney: Mapped[User | None] = relationship(
        foreign_keys=[originating_attorney_id]
    )
    responsible_attorney: Mapped[User | None] = relationship(
        foreign_keys=[responsible_attorney_id]
    )
    contact_links: Mapped[list[MatterContact]] = relationship(
        back_populates="matter",
        cascade="all, delete-orphan",
    )

    @property
    def number_display(self) -> str:
        if self.client is None or self.matter_number is None:
            return "—"
        return f"{self.client.number_display}.{self.matter_number:06d}"

    @property
    def short_description(self) -> str:
        if not self.description:
            return ""
        compact = " ".join(self.description.split())
        return compact if len(compact) <= 140 else compact[:137] + "..."

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Matter {self.title}>"


class MatterContact(db.Model):
    __tablename__ = "matter_contacts"
    __table_args__ = (
        UniqueConstraint(
            "matter_id",
            "contact_id",
            "classification",
            name="uq_matter_contact_classification",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    matter_id: Mapped[int] = mapped_column(
        ForeignKey("matters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_id: Mapped[int] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, nullable=False
    )

    matter: Mapped[Matter] = relationship(back_populates="contact_links")
    contact: Mapped[Contact] = relationship(lazy="joined")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<MatterContact {self.classification}>"
