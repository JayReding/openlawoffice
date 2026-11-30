"""Time entry forms."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app
from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import DateField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from ..extensions import db
from ..models import Client, Matter
from ..validation import parse_billing_rate, parse_hours


def _today():
    timezone = ZoneInfo(current_app.config.get("TIMEZONE", "UTC"))
    return datetime.now(timezone).date()


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class TimeEntryForm(FlaskForm):
    entry_date = DateField(
        "Date",
        validators=[DataRequired()],
        format="%Y-%m-%d",
        render_kw={"type": "date", "autofocus": True},
    )
    matter_id = SelectField(
        "Matter",
        coerce=int,
        validators=[DataRequired(message="Choose a matter.")],
    )
    working_hours = StringField(
        "Working Hours",
        validators=[DataRequired()],
        render_kw={
            "inputmode": "decimal",
            "step": "0.1",
            "min": "0.1",
            "max": "24.0",
            "placeholder": "1.0",
            "autocomplete": "off",
        },
    )
    billing_hours = StringField(
        "Billing Hours",
        validators=[DataRequired()],
        render_kw={
            "inputmode": "decimal",
            "step": "0.1",
            "min": "0.0",
            "max": "24.0",
            "placeholder": "1.0",
            "autocomplete": "off",
        },
    )
    billing_rate = StringField(
        "Billing Rate",
        filters=[_strip],
        validators=[Optional(), Length(max=20)],
        render_kw={
            "inputmode": "decimal",
            "placeholder": "250.00",
            "autocomplete": "off",
        },
    )
    narrative = TextAreaField(
        "Narrative",
        filters=[_strip],
        validators=[DataRequired(), Length(max=2_000)],
        render_kw={
            "rows": 4,
            "placeholder": "Describe the work performed.",
        },
    )
    submit = SubmitField("Save Time Entry")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        matters = db.session.scalars(
            select(Matter)
            .outerjoin(Client)
            .order_by(
                Matter.client_id.is_(None),
                Client.client_number,
                Matter.matter_number,
                Matter.id,
            )
        ).all()
        self.matter_id.choices = [SelectChoice("0", "Select a matter")] + [
            SelectChoice(str(matter.id), self._matter_label(matter))
            for matter in matters
        ]
        if self.matter_id.data is None:
            self.matter_id.data = 0
        current_date = _today()
        if self.entry_date.data is None:
            self.entry_date.data = current_date
        self.entry_date.render_kw["max"] = current_date.isoformat()

    @staticmethod
    def _matter_label(matter: Matter) -> str:
        if matter.client is not None and matter.matter_number is not None:
            return f"{matter.number_display} — {matter.title} ({matter.client.name})"
        return f"— — {matter.title} (Unassigned client)"

    @property
    def has_matters(self) -> bool:
        return len(self.matter_id.choices) > 1

    def validate_entry_date(self, field):
        if field.data is not None and field.data > _today():
            raise ValidationError("Time entry dates cannot be in the future.")

    def validate_working_hours(self, field):
        try:
            field.data = parse_hours(field.data, allow_zero=False)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def validate_billing_hours(self, field):
        try:
            field.data = parse_hours(field.data, allow_zero=True)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def validate_billing_rate(self, field):
        try:
            field.data = parse_billing_rate(field.data)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
