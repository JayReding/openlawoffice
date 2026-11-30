"""Time entry list, creation, correction, and deletion."""

from __future__ import annotations

from decimal import Decimal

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
from sqlalchemy import select

from ..extensions import db
from ..models import Matter, TimeEntry, record_event
from .forms import TimeEntryForm

bp = Blueprint("time", __name__, url_prefix="/time")
PER_PAGE = 50


def _can_manage(entry: TimeEntry) -> bool:
    return current_user.is_admin or (
        entry.user_id is not None and entry.user_id == current_user.id
    )


def _optional_rate(value):
    return None if value in (None, "") else value


def _visible_query():
    query = select(TimeEntry)
    if not current_user.is_admin:
        query = query.where(TimeEntry.user_id == current_user.id)
    return query


@bp.get("/", strict_slashes=False)
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    pagination = db.paginate(
        _visible_query().order_by(TimeEntry.entry_date.desc(), TimeEntry.id.desc()),
        page=page,
        per_page=PER_PAGE,
        error_out=False,
    )
    working_total = sum(
        (entry.working_hours for entry in pagination.items),
        Decimal("0.0"),
    )
    billing_total = sum(
        (entry.billing_hours for entry in pagination.items),
        Decimal("0.0"),
    )
    return render_template(
        "time_entries/index.html",
        entries=pagination.items,
        pagination=pagination,
        working_total=working_total,
        billing_total=billing_total,
        has_matters=db.session.scalar(select(Matter.id).limit(1)) is not None,
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = TimeEntryForm()
    if request.method == "GET" and not form.billing_rate.data:
        default_rate = current_user.default_billing_rate
        if default_rate is not None:
            form.billing_rate.data = f"{default_rate:.2f}"

    if form.validate_on_submit():
        matter = db.session.get(Matter, form.matter_id.data)
        if matter is None:
            form.matter_id.errors.append("Choose a valid matter.")
        else:
            entry = TimeEntry(
                entry_date=form.entry_date.data,
                matter_id=matter.id,
                user_id=current_user.id,
                timekeeper_name=current_user.full_name,
                working_hours=form.working_hours.data,
                billing_hours=form.billing_hours.data,
                billing_rate=_optional_rate(form.billing_rate.data),
                narrative=form.narrative.data,
            )
            db.session.add(entry)
            db.session.flush()
            record_event(
                "time_entry.created",
                actor=current_user,
                detail={
                    "time_entry_id": entry.id,
                    "matter_id": matter.id,
                    "entry_date": entry.entry_date.isoformat(),
                    "working_hours": str(entry.working_hours),
                    "billing_hours": str(entry.billing_hours),
                },
            )
            db.session.commit()
            flash("Time entry saved.", "success")
            return redirect(url_for("time.index"))

    return render_template(
        "time_entries/form.html",
        form=form,
        entry=None,
        timekeeper_name=current_user.full_name,
    )


@bp.route("/<int:entry_id>/edit", methods=["GET", "POST"])
@login_required
def edit(entry_id: int):
    entry = db.get_or_404(TimeEntry, entry_id)
    if not _can_manage(entry):
        abort(403)

    form = TimeEntryForm(obj=entry) if request.method == "GET" else TimeEntryForm()
    form.submit.label.text = "Save Changes"

    if form.validate_on_submit():
        matter = db.session.get(Matter, form.matter_id.data)
        if matter is None:
            form.matter_id.errors.append("Choose a valid matter.")
        else:
            values = {
                "entry_date": form.entry_date.data,
                "matter_id": matter.id,
                "working_hours": form.working_hours.data,
                "billing_hours": form.billing_hours.data,
                "billing_rate": _optional_rate(form.billing_rate.data),
                "narrative": form.narrative.data,
            }
            changed = []
            for field_name, value in values.items():
                if getattr(entry, field_name) != value:
                    changed.append(field_name)
                setattr(entry, field_name, value)

            if changed:
                record_event(
                    "time_entry.updated",
                    actor=current_user,
                    detail={"time_entry_id": entry.id, "fields": changed},
                )
            db.session.commit()
            if changed:
                flash("Time entry updated.", "success")
            else:
                flash("No changes to save.", "info")
            return redirect(url_for("time.index"))

    return render_template(
        "time_entries/form.html",
        form=form,
        entry=entry,
        timekeeper_name=entry.timekeeper_name,
    )


@bp.route("/<int:entry_id>/delete", methods=["GET", "POST"])
@login_required
def delete(entry_id: int):
    entry = db.get_or_404(TimeEntry, entry_id)
    if not _can_manage(entry):
        abort(403)

    if request.method == "POST":
        record_event(
            "time_entry.deleted",
            actor=current_user,
            detail={
                "time_entry_id": entry.id,
                "matter_id": entry.matter_id,
                "entry_date": entry.entry_date.isoformat(),
            },
        )
        db.session.delete(entry)
        db.session.commit()
        flash("Time entry deleted.", "success")
        return redirect(url_for("time.index"))

    return render_template("time_entries/delete.html", entry=entry)
