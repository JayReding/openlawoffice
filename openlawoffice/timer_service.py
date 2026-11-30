"""Active timer lookup and elapsed-time helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app, g
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .extensions import db
from .models import ActiveTimer, Client, Matter
from .models.types import utcnow

TIMER_CACHE_KEY = "olo_active_timer"


def get_active_timer() -> ActiveTimer | None:
    if not current_user.is_authenticated:
        return None
    if TIMER_CACHE_KEY in g:
        return g.get(TIMER_CACHE_KEY)

    timer = None
    try:
        timer = db.session.scalar(
            select(ActiveTimer).where(ActiveTimer.user_id == current_user.id)
        )
    except SQLAlchemyError:
        db.session.rollback()

    setattr(g, TIMER_CACHE_KEY, timer)
    return timer


def get_timer_matters() -> list[Matter]:
    if get_active_timer() is None:
        return []
    return db.session.scalars(
        select(Matter)
        .outerjoin(Client)
        .order_by(
            Matter.client_id.is_(None),
            Client.client_number,
            Matter.matter_number,
            Matter.id,
        )
    ).all()


def display_timezone() -> ZoneInfo:
    """Resolve the configured display timezone, falling back to UTC."""
    try:
        return ZoneInfo(current_app.config.get("TIMEZONE", "UTC"))
    except ZoneInfoNotFoundError:  # pragma: no cover - host tzdata dependent
        return ZoneInfo("UTC")


def timer_start_date(timer: ActiveTimer):
    started_at = timer.started_at
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    return started_at.astimezone(display_timezone()).date()


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def elapsed_hours(started_at: datetime, now: datetime | None = None) -> Decimal:
    now = _as_utc(now or utcnow())
    seconds = max(0, int((now - _as_utc(started_at)).total_seconds()))
    hours = (Decimal(seconds) / Decimal(3600)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return min(max(hours, Decimal("0.1")), Decimal("24.0"))


def elapsed_display(started_at: datetime, now: datetime | None = None) -> str:
    now = _as_utc(now or utcnow())
    seconds = max(0, int((now - _as_utc(started_at)).total_seconds()))
    hours, remainder = divmod(seconds, 3600)
    minutes, remaining_seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{remaining_seconds:02d}"
