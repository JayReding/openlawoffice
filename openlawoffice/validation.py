"""Shared field normalization and validation helpers."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,49}$")
USERNAME_HELP = (
    "Use 3-50 lowercase letters, numbers, dots, underscores, or hyphens, "
    "starting with a letter or number."
)


def normalize_username(value: str | None) -> str:
    return (value or "").strip().lower()


def username_error(value: str) -> str | None:
    if not value:
        return "Enter a username."
    if not USERNAME_RE.fullmatch(value):
        return USERNAME_HELP
    return None


def normalize_us_phone(value: str) -> str:
    """Return a formatted 10-digit U.S. phone number or raise ValueError."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError("Enter a 10-digit U.S. telephone number.")
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def normalize_postal_code(value: str) -> str:
    """Return ZIP or ZIP+4 normalization or raise ValueError."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 5:
        return digits
    if len(digits) == 9:
        return f"{digits[:5]}-{digits[5:]}"
    raise ValueError("Enter a 5-digit ZIP code or ZIP+4.")


def parse_billing_rate(value: str | None) -> Decimal | None:
    """Parse an optional USD/hour rate into an exact two-decimal value."""
    cleaned = (value or "").strip().replace("$", "").replace(",", "")
    if not cleaned:
        return None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Enter a valid dollar amount.") from exc
    if not amount.is_finite():
        raise ValueError("Enter a valid dollar amount.")
    if amount < 0:
        raise ValueError("Billing rates cannot be negative.")
    if amount > Decimal("999999.99"):
        raise ValueError("Billing rate is too large.")
    rounded = amount.quantize(Decimal("0.01"))
    if rounded != amount:
        raise ValueError("Use no more than two decimal places.")
    return rounded


def parse_hours(
    value: str | None,
    *,
    allow_zero: bool,
    maximum: Decimal = Decimal("24.0"),
) -> Decimal:
    """Parse hours in 0.1 increments or raise ValueError."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError("Enter the hours.")
    try:
        hours = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Enter hours in 0.1 increments.") from exc
    if not hours.is_finite():
        raise ValueError("Enter hours in 0.1 increments.")
    if hours < 0:
        raise ValueError("Hours cannot be negative.")
    if not allow_zero and hours == 0:
        raise ValueError("Enter hours greater than zero.")
    if hours > maximum:
        raise ValueError(f"Enter no more than {maximum:.1f} hours.")
    if hours.quantize(Decimal("0.1")) != hours:
        raise ValueError("Enter hours in 0.1 increments.")
    return hours.quantize(Decimal("0.1"))
