"""Client list, detail, creation, and editing."""

from __future__ import annotations

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..auth.decorators import admin_required
from ..extensions import db
from ..models import Client, Matter, record_event
from .forms import ClientCreateForm, ClientEditForm

bp = Blueprint("clients", __name__, url_prefix="/clients")
PER_PAGE = 40


def next_client_number() -> int:
    current = db.session.scalar(select(func.max(Client.client_number))) or 0
    return current + 1


def _values(form) -> dict[str, str | None]:
    values = {}
    for field_name in (
        "name",
        "client_type",
        "email",
        "phone",
        "address_line_1",
        "address_line_2",
        "city",
        "state",
        "postal_code",
        "country",
        "notes",
    ):
        value = getattr(form, field_name).data or ""
        values[field_name] = value.strip() if isinstance(value, str) else None
        if not values[field_name]:
            values[field_name] = None
    return values


def _apply(client: Client, form) -> list[str]:
    changed = []
    for field_name, value in _values(form).items():
        if getattr(client, field_name) != value:
            changed.append(field_name)
        setattr(client, field_name, value)
    return changed


@bp.get("/", strict_slashes=False)
@login_required
def index():
    query_text = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    query = select(Client)
    if query_text:
        pattern = f"%{query_text.lower()}%"
        conditions = [
            func.lower(Client.name).like(pattern),
            func.lower(Client.email).like(pattern),
            func.lower(Client.phone).like(pattern),
        ]
        if query_text.isdigit():
            conditions.append(Client.client_number == int(query_text))
        query = query.where(or_(*conditions))

    query = query.order_by(Client.client_number)
    pagination = db.paginate(query, page=page, per_page=PER_PAGE, error_out=False)
    client_ids = [client.id for client in pagination.items]
    matter_counts = {}
    if client_ids:
        matter_counts = dict(
            db.session.execute(
                select(Matter.client_id, func.count(Matter.id))
                .where(Matter.client_id.in_(client_ids))
                .group_by(Matter.client_id)
            ).all()
        )
    return render_template(
        "clients/index.html",
        clients=pagination.items,
        pagination=pagination,
        query=query_text,
        matter_counts=matter_counts,
    )


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    form = ClientCreateForm()
    default_number = next_client_number()
    if request.method == "GET":
        form.client_number.data = f"{default_number:06d}"

    if form.validate_on_submit():
        if form.client_number.data:
            number = int(form.client_number.data)
        else:
            number = default_number
        if number > 999_999:
            form.client_number.errors.append("No six-digit Client IDs remain.")
        else:
            client = Client(
                client_number=number,
                created_by_id=current_user.id,
                **_values(form),
            )
            db.session.add(client)
            try:
                db.session.flush()
                record_event(
                    "client.created",
                    actor=current_user,
                    detail={
                        "client_id": client.id,
                        "client_number": client.number_display,
                        "name": client.name,
                    },
                )
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.client_number.errors.append("That Client ID is already in use.")
            else:
                flash(f'Client "{client.name}" created.', "success")
                return redirect(url_for("clients.detail", client_id=client.id))

    return render_template(
        "clients/form.html",
        form=form,
        client=None,
        next_number=f"{default_number:06d}",
    )


@bp.get("/<int:client_id>")
@login_required
def detail(client_id: int):
    client = db.get_or_404(Client, client_id)
    matters = db.session.scalars(
        select(Matter)
        .where(Matter.client_id == client.id)
        .order_by(Matter.matter_number)
    ).all()
    return render_template("clients/detail.html", client=client, matters=matters)


@bp.route("/<int:client_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(client_id: int):
    client = db.get_or_404(Client, client_id)
    form = ClientEditForm(obj=client) if request.method == "GET" else ClientEditForm()

    if form.validate_on_submit():
        changed = _apply(client, form)
        if changed:
            record_event(
                "client.updated",
                actor=current_user,
                detail={"client_id": client.id, "fields": changed},
            )
        db.session.commit()
        if changed:
            flash(f'Client "{client.name}" updated.', "success")
        else:
            flash("No changes to save.", "info")
        return redirect(url_for("clients.detail", client_id=client.id))

    return render_template("clients/form.html", form=form, client=client)
