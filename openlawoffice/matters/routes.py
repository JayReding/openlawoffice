"""Matter list, creation, detail, editing, and contact links."""

from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..auth.decorators import admin_required
from ..extensions import db
from ..models import (
    MATTER_CONTACT_CLASSIFICATIONS,
    Client,
    Contact,
    Matter,
    MatterContact,
    MatterType,
    record_event,
)
from .forms import MatterContactLinkForm, MatterForm

bp = Blueprint("matters", __name__, url_prefix="/matters")


def _next_matter_number(client_id: int) -> int:
    current = (
        db.session.scalar(
            select(func.max(Matter.matter_number)).where(Matter.client_id == client_id)
        )
        or 0
    )
    return current + 1


def _sort_contact_links(links: list[MatterContact]) -> list[MatterContact]:
    order = {
        classification: index
        for index, classification in enumerate(MATTER_CONTACT_CLASSIFICATIONS)
    }
    return sorted(
        links,
        key=lambda link: (
            order.get(link.classification, len(order)),
            link.contact.display_name.casefold(),
        ),
    )


def _render_matter_form(form: MatterForm, matter: Matter | None, status: int = 200):
    return (
        render_template("matters/new.html", form=form, matter=matter),
        status,
    )


@bp.get("/", strict_slashes=False)
@login_required
def index():
    matters = db.session.scalars(
        select(Matter).order_by(Matter.created_at.desc(), Matter.id.desc())
    ).all()
    return render_template("matters/index.html", matters=matters)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    form = MatterForm()
    if request.method == "GET":
        requested_client = request.args.get("client_id", type=int)
        if requested_client:
            valid_clients = {
                int(choice.value)
                for choice in form.client_id.choices
                if str(choice.value).isdigit() and int(choice.value) > 0
            }
            if requested_client in valid_clients:
                form.client_id.data = requested_client

    if form.validate_on_submit():
        matter_type = db.session.get(MatterType, form.matter_type_id.data)
        client = db.session.get(Client, form.client_id.data)
        if matter_type is None or not matter_type.active:
            form.matter_type_id.errors.append("Choose an active matter type.")
        elif client is None:
            form.client_id.errors.append("Choose a valid client.")
        else:
            matter_number = _next_matter_number(client.id)
            if matter_number > 999_999:
                form.client_id.errors.append(
                    "This client has no six-digit matter numbers remaining."
                )
            else:
                matter = Matter(
                    title=form.title.data,
                    client_id=client.id,
                    matter_number=matter_number,
                    matter_type_id=matter_type.id,
                    jurisdiction=form.jurisdiction.data,
                    description=form.description.data or None,
                    originating_attorney_id=(form.originating_attorney_id.data or None),
                    responsible_attorney_id=(form.responsible_attorney_id.data or None),
                    created_by_id=current_user.id,
                )
                db.session.add(matter)
                try:
                    db.session.flush()
                    record_event(
                        "matter.created",
                        actor=current_user,
                        detail={
                            "matter_id": matter.id,
                            "client_id": client.id,
                            "client_number": client.number_display,
                            "matter_number": matter.matter_number,
                            "matter_type": matter_type.name,
                            "jurisdiction": matter.jurisdiction,
                        },
                    )
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    form.client_id.errors.append(
                        "Another matter was created for this client. Try again."
                    )
                else:
                    flash(f'Matter "{matter.title}" created.', "success")
                    return redirect(url_for("matters.detail", matter_id=matter.id))

    return _render_matter_form(form, None)


@bp.get("/<int:matter_id>")
@login_required
def detail(matter_id: int):
    matter = db.get_or_404(Matter, matter_id)
    links = db.session.scalars(
        select(MatterContact).where(MatterContact.matter_id == matter.id)
    ).all()
    return render_template(
        "matters/detail.html",
        matter=matter,
        contact_links=_sort_contact_links(links),
        contact_form=MatterContactLinkForm(),
    )


@bp.route("/<int:matter_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(matter_id: int):
    matter = db.get_or_404(Matter, matter_id)
    form = (
        MatterForm(obj=matter, matter=matter)
        if request.method == "GET"
        else MatterForm(matter=matter)
    )
    form.submit.label.text = "Save changes"

    if form.validate_on_submit():
        matter_type = db.session.get(MatterType, form.matter_type_id.data)
        if matter_type is None or not matter_type.active:
            form.matter_type_id.errors.append("Choose an active matter type.")
        else:
            if matter.client_id:
                client = db.session.get(Client, matter.client_id)
            else:
                client = db.session.get(Client, form.client_id.data)
                if client is None:
                    form.client_id.errors.append("Choose a valid client.")

            matter_number = matter.matter_number
            if client is not None and matter_number is None:
                matter_number = _next_matter_number(client.id)
                if matter_number > 999_999:
                    form.client_id.errors.append(
                        "This client has no six-digit matter numbers remaining."
                    )
                    matter_number = None

            if client is None or matter_number is None:
                return _render_matter_form(form, matter)

            values = {
                "title": form.title.data,
                "client_id": client.id,
                "matter_number": matter_number,
                "matter_type_id": matter_type.id,
                "jurisdiction": form.jurisdiction.data,
                "description": form.description.data or None,
                "originating_attorney_id": (form.originating_attorney_id.data or None),
                "responsible_attorney_id": (form.responsible_attorney_id.data or None),
            }
            changed = []
            for field_name, value in values.items():
                if getattr(matter, field_name) != value:
                    changed.append(field_name)
                setattr(matter, field_name, value)

            if changed:
                record_event(
                    "matter.updated",
                    actor=current_user,
                    detail={"matter_id": matter.id, "fields": changed},
                )
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.client_id.errors.append(
                    "Another matter was created for this client. Try again."
                )
            else:
                if changed:
                    flash(f'Matter "{matter.title}" updated.', "success")
                else:
                    flash("No changes to save.", "info")
                return redirect(url_for("matters.detail", matter_id=matter.id))

    return _render_matter_form(form, matter)


@bp.post("/<int:matter_id>/contacts")
@admin_required
def link_contact(matter_id: int):
    matter = db.get_or_404(Matter, matter_id)
    form = MatterContactLinkForm()

    if form.validate_on_submit():
        contact = db.session.get(Contact, form.contact_id.data)
        if contact is None:
            flash("Choose a valid contact.", "error")
        else:
            existing = db.session.scalar(
                select(MatterContact.id).where(
                    MatterContact.matter_id == matter.id,
                    MatterContact.contact_id == contact.id,
                    MatterContact.classification == form.classification.data,
                )
            )
            if existing is not None:
                flash(
                    "That contact is already linked with this classification.",
                    "error",
                )
            else:
                link = MatterContact(
                    matter_id=matter.id,
                    contact_id=contact.id,
                    classification=form.classification.data,
                    created_by_id=current_user.id,
                )
                db.session.add(link)
                try:
                    record_event(
                        "matter.contact_linked",
                        actor=current_user,
                        detail={
                            "matter_id": matter.id,
                            "contact_id": contact.id,
                            "classification": link.classification,
                        },
                    )
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    flash(
                        "That contact is already linked with this classification.",
                        "error",
                    )
                else:
                    flash(
                        f'"{contact.display_name}" linked as {link.classification}.',
                        "success",
                    )
    else:
        flash("Choose a contact and classification.", "error")

    return redirect(url_for("matters.detail", matter_id=matter.id))


@bp.post("/<int:matter_id>/contacts/<int:link_id>/delete")
@admin_required
def unlink_contact(matter_id: int, link_id: int):
    matter = db.get_or_404(Matter, matter_id)
    link = db.get_or_404(MatterContact, link_id)
    if link.matter_id != matter.id:
        abort(404)

    contact_name = link.contact.display_name
    classification = link.classification
    record_event(
        "matter.contact_unlinked",
        actor=current_user,
        detail={
            "matter_id": matter.id,
            "contact_id": link.contact_id,
            "classification": classification,
        },
    )
    db.session.delete(link)
    db.session.commit()
    flash(f'"{contact_name}" removed from the matter.', "success")
    return redirect(url_for("matters.detail", matter_id=matter.id))
