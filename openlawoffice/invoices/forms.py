"""Invoice generation form."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import current_app
from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import DateField, SelectField, SubmitField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, ValidationError

from ..extensions import db
from ..models import Client, Matter


def _today():
    timezone = ZoneInfo(current_app.config.get("TIMEZONE", "UTC"))
    return datetime.now(timezone).date()


class InvoiceCreateForm(FlaskForm):
    client_id = SelectField(
        "Client",
        coerce=int,
        validators=[DataRequired(message="Choose a client.")],
        render_kw={"data-client-select": ""},
    )
    matter_id = SelectField(
        "Matter",
        coerce=int,
        validators=[DataRequired(message="Choose a matter.")],
    )
    period_start = DateField(
        "Period Start",
        validators=[DataRequired()],
        format="%Y-%m-%d",
        render_kw={"type": "date"},
    )
    period_end = DateField(
        "Period End",
        validators=[DataRequired()],
        format="%Y-%m-%d",
        render_kw={"type": "date"},
    )
    submit = SubmitField("Generate Draft Invoice")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.clients = db.session.scalars(
            select(Client).order_by(Client.client_number, Client.id)
        ).all()
        # Only matters with a client can be invoiced.
        self.matters = db.session.scalars(
            select(Matter)
            .join(Client, Matter.client_id == Client.id)
            .order_by(Client.client_number, Matter.matter_number, Matter.id)
        ).all()
        self.client_id.choices = [SelectChoice("0", "Select a client")] + [
            SelectChoice(str(client.id), f"{client.number_display} — {client.name}")
            for client in self.clients
        ]
        self.matter_id.choices = [SelectChoice("0", "Select a matter")] + [
            SelectChoice(
                str(matter.id),
                f"{matter.number_display} — {matter.title} ({matter.client.name})",
            )
            for matter in self.matters
        ]
        if self.client_id.data is None:
            self.client_id.data = 0
        if self.matter_id.data is None:
            self.matter_id.data = 0
        current_date = _today()
        if self.period_end.data is None:
            self.period_end.data = current_date
        if self.period_start.data is None:
            self.period_start.data = current_date - timedelta(days=29)

    @property
    def has_clients(self) -> bool:
        return bool(self.clients)

    @property
    def has_matters(self) -> bool:
        return bool(self.matters)

    def validate_period_end(self, field):
        if (
            field.data is not None
            and self.period_start.data is not None
            and field.data < self.period_start.data
        ):
            raise ValidationError("The period end cannot be before the period start.")
