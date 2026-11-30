"""Fast timer tests."""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from openlawoffice.extensions import db
from openlawoffice.matter_seed import normalize_matter_type_name
from openlawoffice.models import (
    ROLE_MEMBER,
    ActiveTimer,
    AuditEvent,
    Client,
    Matter,
    MatterType,
    TimeEntry,
    User,
)

from .conftest import ADMIN_PASSWORD, create_admin

MEMBER_PASSWORD = "Member-Password-42"


def add_matter(app, *, title="Timer Matter", client_number=1) -> int:
    with app.app_context():
        client = Client(
            client_number=client_number,
            name=f"Client {client_number}",
            client_type="Individual",
        )
        db.session.add(client)
        db.session.flush()
        matter_type = db.session.scalar(
            select(MatterType).where(
                MatterType.normalized_name == normalize_matter_type_name("Civil")
            )
        )
        matter = Matter(
            title=title,
            client_id=client.id,
            matter_number=1,
            matter_type_id=matter_type.id,
            jurisdiction="IL",
        )
        db.session.add(matter)
        db.session.commit()
        return matter.id


def set_admin_rate(app, rate="350.00") -> int:
    with app.app_context():
        admin = db.session.scalar(select(User).where(User.role == "admin"))
        admin.default_billing_rate = Decimal(rate)
        db.session.commit()
        return admin.id


def add_member(app, *, username="member", email="member@example.com") -> int:
    with app.app_context():
        member = User(
            username=username,
            full_name="Mia Member",
            email=email,
            professional_role="Associate",
            role=ROLE_MEMBER,
            active=True,
            default_billing_rate=Decimal("200.00"),
        )
        member.set_password(MEMBER_PASSWORD)
        db.session.add(member)
        db.session.commit()
        return member.id


def start_timer(client):
    return client.post(
        "/timer/start",
        data={"next": "/dashboard"},
        follow_redirects=True,
    )


def get_timer(app):
    with app.app_context():
        return db.session.scalar(select(ActiveTimer))


def set_timer_started_at(app, started_at):
    with app.app_context():
        timer = db.session.scalar(select(ActiveTimer))
        timer.started_at = started_at
        db.session.commit()


def stop_timer(client, matter_id):
    return client.post(
        "/timer/stop",
        data={"matter_id": str(matter_id), "next": "/dashboard"},
        follow_redirects=True,
    )


def login(client, identifier: str, password: str = MEMBER_PASSWORD):
    client.post("/logout")
    return client.post(
        "/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=True,
    )


def test_timer_start_requires_login(client):
    create_admin(client)
    client.post("/logout")
    response = client.post("/timer/start", data={"next": "/dashboard"})
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_start_timer_shows_running_controls(app, client):
    create_admin(client)
    matter_id = add_matter(app)

    idle = client.get("/dashboard")
    assert b"Start Timer" in idle.data
    assert b'id="timer-dialog"' not in idle.data

    response = start_timer(client)
    assert response.status_code == 200
    assert b"Timer started" in response.data
    assert b"data-timer-open" in response.data
    assert b'id="timer-dialog"' in response.data
    assert b"Stop &amp; Save" in response.data
    assert f'value="{matter_id}"'.encode() in response.data

    with app.app_context():
        assert db.session.scalar(select(func.count(ActiveTimer.id))) == 1
        timer = db.session.scalar(select(ActiveTimer))
        assert timer.user_id == db.session.scalar(
            select(User.id).where(User.role == "admin")
        )
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "timer.started")
        )
        assert event is not None

    start_timer(client)
    with app.app_context():
        assert db.session.scalar(select(func.count(ActiveTimer.id))) == 1


def test_timer_can_be_associated_with_a_matter(app, client):
    create_admin(client)
    first_matter_id = add_matter(app, title="First Matter", client_number=1)
    second_matter_id = add_matter(app, title="Second Matter", client_number=2)
    start_timer(client)

    response = client.post(
        "/timer/matter",
        data={"matter_id": str(second_matter_id), "next": "/dashboard"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Timer matter updated" in response.data

    with app.app_context():
        timer = db.session.scalar(select(ActiveTimer))
        assert timer.matter_id == second_matter_id

    response = client.post(
        "/timer/matter",
        data={"matter_id": str(first_matter_id), "next": "/dashboard"},
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.scalar(select(ActiveTimer)).matter_id == first_matter_id


def test_timer_cannot_stop_without_matter(app, client):
    create_admin(client)
    add_matter(app)
    start_timer(client)

    response = client.post(
        "/timer/stop",
        data={"matter_id": "0", "next": "/dashboard"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Select a matter before stopping the timer" in response.data

    with app.app_context():
        assert db.session.scalar(select(ActiveTimer.id)) is not None
        assert db.session.scalar(select(TimeEntry.id)) is None


def test_stop_creates_time_entry_with_placeholder_narrative(app, client):
    create_admin(client)
    set_admin_rate(app)
    matter_id = add_matter(app)
    start_timer(client)

    started_at = datetime.now(UTC) - timedelta(hours=1, minutes=17)
    set_timer_started_at(app, started_at)

    response = stop_timer(client, matter_id)
    assert response.status_code == 200
    assert b"Timer stopped" in response.data
    assert b"Edit Time Entry" in response.data
    assert b"replace this narrative" in response.data
    assert b'value="350.00"' in response.data

    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry is not None
        assert entry.matter_id == matter_id
        assert entry.timekeeper_name == "Ada Attorney"
        assert entry.working_hours == Decimal("1.3")
        assert entry.billing_hours == Decimal("1.3")
        assert entry.billing_rate == Decimal("350.00")
        assert entry.narrative == "Timer entry — replace this narrative."
        assert (
            entry.entry_date
            == started_at.astimezone(ZoneInfo("America/New_York")).date()
        )

        assert db.session.scalar(select(ActiveTimer.id)) is None

        stopped = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "timer.stopped")
        )
        created = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "time_entry.created")
        )
        assert stopped is not None
        assert created is not None
        assert created.detail["source"] == "timer"


def test_timer_duration_rounding_minimum_and_cap(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    start_timer(client)
    set_timer_started_at(app, datetime.now(UTC))

    stop_timer(client, matter_id)
    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry.working_hours == Decimal("0.1")
        assert entry.billing_hours == Decimal("0.1")

    start_timer(client)
    set_timer_started_at(app, datetime.now(UTC) - timedelta(hours=30))
    stop_timer(client, matter_id)
    with app.app_context():
        entries = db.session.scalars(select(TimeEntry).order_by(TimeEntry.id)).all()
        assert entries[-1].working_hours == Decimal("24.0")
        assert entries[-1].billing_hours == Decimal("24.0")


def test_timer_entry_date_uses_start_date_across_midnight(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    start_timer(client)

    timezone = ZoneInfo("America/New_York")
    today = datetime.now(timezone).date()
    previous_day = today - timedelta(days=1)
    started_local = datetime.combine(previous_day, time(23, 30), tzinfo=timezone)
    set_timer_started_at(app, started_local.astimezone(UTC))

    stop_timer(client, matter_id)
    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry.entry_date == previous_day


def test_timer_is_per_user(app, client):
    create_admin(client)
    with app.app_context():
        admin_id = db.session.scalar(select(User.id).where(User.role == "admin"))
    add_matter(app)
    start_timer(client)

    member_id = add_member(app)
    login(client, "member")
    dashboard = client.get("/dashboard")
    assert b"Start Timer" in dashboard.data
    assert b"data-timer-open" not in dashboard.data

    start_timer(client)
    with app.app_context():
        assert db.session.scalar(select(func.count(ActiveTimer.id))) == 2

    dashboard = client.get("/dashboard")
    assert b"data-timer-open" in dashboard.data
    assert b"Timer" in dashboard.data

    login(client, "ada", ADMIN_PASSWORD)
    with app.app_context():
        timers = db.session.scalars(select(ActiveTimer)).all()
        assert {timer.user_id for timer in timers} == {admin_id, member_id}


def test_first_timer_entry_completes_billable_time_checklist(app, client):
    create_admin(client)
    matter_id = add_matter(app)

    dashboard = client.get("/dashboard")
    assert re.search(
        rb'data-checklist-item="track-billable-time"[^>]*data-complete="false"',
        dashboard.data,
        re.S,
    )
    assert b"Timer and manual entries are planned" not in dashboard.data

    start_timer(client)
    dashboard = client.get("/dashboard")
    assert re.search(
        rb'data-checklist-item="track-billable-time"[^>]*data-complete="false"',
        dashboard.data,
        re.S,
    )

    stop_timer(client, matter_id)
    dashboard = client.get("/dashboard")
    assert re.search(
        rb'data-checklist-item="track-billable-time"[^>]*data-complete="true"',
        dashboard.data,
        re.S,
    )
    assert b"You have recorded billable time." in dashboard.data


def test_timer_with_no_matters_shows_blocking_message(app, client):
    create_admin(client)
    start_timer(client)

    response = client.get("/dashboard?timer=open")
    assert response.status_code == 200
    assert b"No matters are available" in response.data
    assert b"Stop &amp; Save" in response.data
    assert b"disabled" in response.data


def test_timer_js_is_served(client):
    response = client.get("/static/js/timer.js")
    assert response.status_code == 200
    assert b"data-timer-start" in response.data
