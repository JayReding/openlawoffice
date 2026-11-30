"""Client forms."""

from __future__ import annotations

import re

from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import (
    DataRequired,
    Email,
    Length,
    Optional,
    ValidationError,
)

from ..extensions import db
from ..models import CLIENT_TYPES, Client
from ..security import normalize_email

CLIENT_TYPE_CHOICES = [SelectChoice(value, value) for value in CLIENT_TYPES]


def _strip(value: str | None) -> str:
    return value.strip() if isinstance(value, str) else ""


class ClientDetailsForm(FlaskForm):
    name = StringField(
        "Client name",
        filters=[_strip],
        validators=[DataRequired(), Length(max=200)],
        render_kw={"autofocus": True, "autocomplete": "organization"},
    )
    client_type = SelectField(
        "Client type",
        choices=CLIENT_TYPE_CHOICES,
        validators=[DataRequired()],
        default="Individual",
    )
    email = StringField(
        "Email address",
        filters=[_strip],
        validators=[Optional(), Email(), Length(max=255)],
        render_kw={"autocomplete": "email", "inputmode": "email"},
    )
    phone = StringField(
        "Phone",
        filters=[_strip],
        validators=[Optional(), Length(max=50)],
        render_kw={"autocomplete": "tel", "inputmode": "tel"},
    )
    address_line_1 = StringField(
        "Address line 1",
        filters=[_strip],
        validators=[Optional(), Length(max=150)],
        render_kw={"autocomplete": "address-line1"},
    )
    address_line_2 = StringField(
        "Address line 2",
        filters=[_strip],
        validators=[Optional(), Length(max=150)],
        render_kw={"autocomplete": "address-line2"},
    )
    city = StringField(
        "City",
        filters=[_strip],
        validators=[Optional(), Length(max=100)],
        render_kw={"autocomplete": "address-level2"},
    )
    state = StringField(
        "State / region",
        filters=[_strip],
        validators=[Optional(), Length(max=100)],
        render_kw={"autocomplete": "address-level1"},
    )
    postal_code = StringField(
        "Postal code",
        filters=[_strip],
        validators=[Optional(), Length(max=20)],
        render_kw={"autocomplete": "postal-code"},
    )
    country = StringField(
        "Country",
        filters=[_strip],
        validators=[Optional(), Length(max=100)],
        render_kw={"autocomplete": "country-name"},
    )
    notes = TextAreaField(
        "Notes",
        filters=[_strip],
        validators=[Optional(), Length(max=10_000)],
        render_kw={"rows": 5},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.client_type.data is None:
            self.client_type.data = "Individual"

    def validate_email(self, field):
        field.data = normalize_email(field.data) or ""


class ClientCreateForm(ClientDetailsForm):
    client_number = StringField(
        "Client ID",
        filters=[_strip],
        validators=[Optional(), Length(max=6)],
        render_kw={
            "inputmode": "numeric",
            "autocomplete": "off",
            "pattern": r"\d{6}",
        },
    )
    submit = SubmitField("Create client")

    def validate_client_number(self, field):
        if not field.data:
            return
        if not re.fullmatch(r"\d{6}", field.data):
            raise ValidationError("Enter exactly six digits.")
        number = int(field.data)
        if number < 1:
            raise ValidationError("Client ID must be greater than zero.")
        if (
            db.session.scalar(select(Client.id).where(Client.client_number == number))
            is not None
        ):
            raise ValidationError("That Client ID is already in use.")


class ClientEditForm(ClientDetailsForm):
    submit = SubmitField("Save changes")
