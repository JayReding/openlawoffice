"""Fast timer start, matter association, and stop-to-timesheet routes."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import Blueprint, flash, redirect, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import ActiveTimer, Matter, TimeEntry, record_event, utcnow
from ..security import is_safe_redirect
from ..timer_service import elapsed_hours, get_active_timer, timer_start_date

bp = Blueprint("timer", __name__, url_prefix="/timer")

TIMER_NARRATIVE = "Timer entry — replace this narrative."


def _timer_redirect(next_url: str | None):
    target = next_url if is_safe_redirect(next_url) else url_for("main.dashboard")
    parsed = urlsplit(target)
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key != "timer"
    ]
    query.append(("timer", "open"))
    return redirect(
        urlunsplit(("", "", parsed.path, urlencode(query), parsed.fragment))
    )


@bp.post("/start")
@login_required
def start():
    timer = get_active_timer()
    if timer is None:
        timer = ActiveTimer(user_id=current_user.id, started_at=utcnow())
        db.session.add(timer)
        try:
            record_event("timer.started", actor=current_user)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
        else:
            flash("Timer started.", "success")
    return _timer_redirect(request.form.get("next"))


@bp.post("/matter")
@login_required
def update_matter():
    timer = get_active_timer()
    if timer is None:
        flash("No timer is running.", "error")
        return _timer_redirect(request.form.get("next"))

    matter_id = request.form.get("matter_id", type=int)
    if matter_id:
        matter = db.session.get(Matter, matter_id)
        if matter is None:
            flash("Choose a valid matter.", "error")
            return _timer_redirect(request.form.get("next"))
        timer.matter_id = matter.id
        flash("Timer matter updated.", "success")
    else:
        timer.matter_id = None
        flash("Timer matter cleared.", "info")

    db.session.commit()
    return _timer_redirect(request.form.get("next"))


@bp.post("/stop")
@login_required
def stop():
    timer = get_active_timer()
    if timer is None:
        flash("No timer is running.", "error")
        return redirect(url_for("time.index"))

    matter_id = request.form.get("matter_id", type=int) or timer.matter_id
    matter = db.session.get(Matter, matter_id) if matter_id else None
    if matter is None:
        flash("Select a matter before stopping the timer.", "error")
        return _timer_redirect(request.form.get("next"))

    hours = elapsed_hours(timer.started_at)
    entry = TimeEntry(
        entry_date=timer_start_date(timer),
        matter_id=matter.id,
        user_id=current_user.id,
        timekeeper_name=current_user.full_name,
        working_hours=hours,
        billing_hours=hours,
        billing_rate=current_user.default_billing_rate,
        narrative=TIMER_NARRATIVE,
    )
    db.session.add(entry)
    db.session.flush()

    record_event(
        "timer.stopped",
        actor=current_user,
        detail={
            "matter_id": matter.id,
            "time_entry_id": entry.id,
            "working_hours": str(hours),
        },
    )
    record_event(
        "time_entry.created",
        actor=current_user,
        detail={
            "time_entry_id": entry.id,
            "matter_id": matter.id,
            "entry_date": entry.entry_date.isoformat(),
            "working_hours": str(entry.working_hours),
            "billing_hours": str(entry.billing_hours),
            "source": "timer",
        },
    )
    db.session.delete(timer)
    db.session.commit()

    flash(
        "Timer stopped. Replace the placeholder narrative before billing.",
        "success",
    )
    return redirect(url_for("time.edit", entry_id=entry.id))
