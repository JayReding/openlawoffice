"""Matter forms."""

from __future__ import annotations

from flask_wtf import FlaskForm
from sqlalchemy import func, select
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from ..extensions import db
from ..matter_seed import normalize_matter_type_name
from ..models import (
    MATTER_CONTACT_CLASSIFICATIONS,
    Client,
    Contact,
    MatterType,
    User,
)
from ..us_states import US_STATES

JURISDICTION_CHOICES = [SelectChoice("", "Select a jurisdiction")] + [
    SelectChoice(code, label) for code, label in US_STATES
]
CLASSIFICATION_CHOICES = [SelectChoice("", "Select a classification")] + [
    SelectChoice(value, value) for value in MATTER_CONTACT_CLASSIFICATIONS
]


def _strip(value: str | None) -> str:
    return value.strip() if isinstance(value, str) else ""


class MatterForm(FlaskForm):
    title = StringField(
        "Matter title",
        filters=[_strip],
        validators=[DataRequired(), Length(max=200)],
        render_kw={"autofocus": True, "autocomplete": "off"},
    )
    client_id = SelectField(
        "Client",
        coerce=int,
        validators=[DataRequired(message="Choose a client.")],
    )
    matter_type_id = SelectField(
        "Matter type",
        coerce=int,
        validators=[DataRequired(message="Choose a matter type.")],
    )
    jurisdiction = SelectField(
        "Jurisdiction",
        choices=JURISDICTION_CHOICES,
        validators=[DataRequired(message="Choose a jurisdiction.")],
    )
    originating_attorney_id = SelectField(
        "Originating attorney",
        coerce=int,
        validators=[Optional()],
    )
    responsible_attorney_id = SelectField(
        "Responsible attorney",
        coerce=int,
        validators=[Optional()],
    )
    description = TextAreaField(
        "Matter description",
        filters=[_strip],
        validators=[Optional(), Length(max=10_000)],
        render_kw={
            "rows": 8,
            "placeholder": "Facts, scope, goals, or other context for this matter.",
        },
    )
    submit = SubmitField("Create matter")

    def __init__(self, *args, matter=None, **kwargs):
        super().__init__(*args, **kwargs)
        clients = db.session.scalars(
            select(Client).order_by(Client.client_number)
        ).all()
        self.client_id.choices = [SelectChoice("0", "Select a client")] + [
            SelectChoice(
                str(client.id),
                f"{client.number_display} — {client.name}",
            )
            for client in clients
        ]
        if self.client_id.data is None:
            if matter is not None and matter.client_id:
                self.client_id.data = matter.client_id
            else:
                self.client_id.data = 0

        types = db.session.scalars(
            select(MatterType)
            .where(MatterType.active.is_(True))
            .order_by(func.lower(MatterType.name))
        ).all()
        self.matter_type_id.choices = [SelectChoice("0", "Select a matter type")] + [
            SelectChoice(str(matter_type.id), matter_type.name) for matter_type in types
        ]

        attorneys = db.session.scalars(
            select(User)
            .where(User.active.is_(True))
            .order_by(func.lower(User.full_name))
        ).all()
        attorney_choices = [SelectChoice("0", "Not assigned")] + [
            SelectChoice(
                str(attorney.id),
                f"{attorney.full_name} ({attorney.professional_role})",
            )
            for attorney in attorneys
        ]
        self.originating_attorney_id.choices = attorney_choices
        self.responsible_attorney_id.choices = attorney_choices
        if self.originating_attorney_id.data is None:
            self.originating_attorney_id.data = 0
        if self.responsible_attorney_id.data is None:
            self.responsible_attorney_id.data = 0

    @property
    def has_active_types(self) -> bool:
        return len(self.matter_type_id.choices) > 1

    @property
    def has_clients(self) -> bool:
        return len(self.client_id.choices) > 1


class MatterContactLinkForm(FlaskForm):
    contact_id = SelectField(
        "Contact",
        coerce=int,
        validators=[DataRequired(message="Choose a contact.")],
    )
    classification = SelectField(
        "Classification",
        choices=CLASSIFICATION_CHOICES,
        validators=[DataRequired(message="Choose a classification.")],
    )
    submit = SubmitField("Link contact")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        contacts = db.session.scalars(
            select(Contact).order_by(
                func.coalesce(func.lower(Contact.last_name), ""),
                func.coalesce(func.lower(Contact.first_name), ""),
                func.coalesce(func.lower(Contact.organization), ""),
            )
        ).all()
        self.contact_id.choices = [SelectChoice("0", "Select a contact")] + [
            SelectChoice(str(contact.id), self._contact_label(contact))
            for contact in contacts
        ]

    @staticmethod
    def _contact_label(contact: Contact) -> str:
        if contact.organization and contact.full_name:
            return f"{contact.display_name} — {contact.organization}"
        return contact.display_name


class MatterTypeForm(FlaskForm):
    name = StringField(
        "Matter type name",
        filters=[_strip],
        validators=[DataRequired(), Length(max=100)],
        render_kw={"autocomplete": "off"},
    )
    submit = SubmitField("Add matter type")

    def validate_name(self, field):
        normalized = normalize_matter_type_name(field.data)
        existing = db.session.scalar(
            select(MatterType).where(MatterType.normalized_name == normalized)
        )
        if existing is not None:
            if existing.active:
                raise ValidationError("That matter type already exists.")
            raise ValidationError(
                "That matter type already exists but is inactive. "
                "Reactivate it below instead."
            )
