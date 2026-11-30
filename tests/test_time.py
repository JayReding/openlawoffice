"""Time entry tracking tests."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import inspect, select

from openlawoffice.extensions import db
from openlawoffice.matter_seed import normalize_matter_type_name
from openlawoffice.models import (
    ROLE_MEMBER,
    AuditEvent,
    Client,
    Matter,
    MatterType,
    TimeEntry,
    User,
)

from .conftest import create_admin, make_app

MEMBER_PASSWORD = "Member-Password-42"


def today():
    return datetime.now(ZoneInfo("America/New_York")).date()


def add_matter(app, *, title="Time Matter", client_number=1) -> int:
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


def add_member(
    app, *, username="member", email="member@example.com", rate="200.00"
) -> int:
    with app.app_context():
        member = User(
            username=username,
            full_name="Mia Member",
            email=email,
            professional_role="Associate",
            role=ROLE_MEMBER,
            active=True,
            default_billing_rate=Decimal(rate) if rate is not None else None,
        )
        member.set_password(MEMBER_PASSWORD)
        db.session.add(member)
        db.session.commit()
        return member.id


def post_time(
    client,
    matter_id: int,
    *,
    entry_date=None,
    working="1.5",
    billing="1.2",
    billing_rate=None,
    narrative="Reviewed documents and prepared analysis.",
    follow_redirects=True,
):
    data = {
        "entry_date": (entry_date or today()).isoformat(),
        "matter_id": str(matter_id),
        "working_hours": working,
        "billing_hours": billing,
        "narrative": narrative,
    }
    if billing_rate is not None:
        data["billing_rate"] = billing_rate
    return client.post(
        "/time/new",
        data=data,
        follow_redirects=follow_redirects,
    )


def login(client, identifier: str, password: str = MEMBER_PASSWORD):
    client.post("/logout")
    return client.post(
        "/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=True,
    )


def test_time_list_requires_login(client):
    create_admin(client)
    client.post("/logout")
    response = client.get("/time")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_create_time_entry_with_rate_snapshot_and_totals(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    matter_id = add_matter(app)

    new_page = client.get("/time/new")
    assert new_page.status_code == 200
    assert b'value="350.00"' in new_page.data

    response = post_time(
        client,
        matter_id,
        working="1.5",
        billing="1.2",
        billing_rate="350.00",
    )
    assert response.status_code == 200
    assert b"Time Entries" in response.data
    assert b"$350.00/hr" in response.data
    assert b"Ada Attorney" in response.data
    assert b"1.5" in response.data
    assert b"1.2" in response.data
    assert b"Reviewed documents and prepared analysis." in response.data

    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry is not None
        assert entry.entry_date == today()
        assert entry.matter_id == matter_id
        assert entry.user_id == admin_id
        assert entry.timekeeper_name == "Ada Attorney"
        assert entry.working_hours == Decimal("1.5")
        assert entry.billing_hours == Decimal("1.2")
        assert entry.billing_rate == Decimal("350.00")
        assert entry.narrative == "Reviewed documents and prepared analysis."

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "time_entry.created")
        )
        assert event is not None

    dashboard = client.get("/dashboard")
    match = re.search(
        rb"Time This Week</p>\s*<p class=\"stat-value\">([^<]+)</p>",
        dashboard.data,
        re.S,
    )
    assert match is not None
    assert match.group(1).strip() == b"1.5"
    assert re.search(
        rb'data-checklist-item="track-billable-time"[^>]*data-complete="true"',
        dashboard.data,
        re.S,
    )


def test_time_entry_hour_validation(app, client):
    create_admin(client)
    matter_id = add_matter(app)

    working_precision = post_time(client, matter_id, working="1.25")
    assert b"0.1 increments" in working_precision.data

    billing_precision = post_time(client, matter_id, billing="0.05")
    assert b"0.1 increments" in billing_precision.data

    zero_working = post_time(client, matter_id, working="0")
    assert b"greater than zero" in zero_working.data

    too_many = post_time(client, matter_id, working="24.1")
    assert b"no more than 24.0" in too_many.data

    future = post_time(client, matter_id, entry_date=today() + timedelta(days=1))
    assert b"cannot be in the future" in future.data

    with app.app_context():
        assert db.session.scalar(select(TimeEntry.id)) is None


def test_billing_hours_may_be_zero(app, client):
    create_admin(client)
    matter_id = add_matter(app)

    response = post_time(
        client,
        matter_id,
        working="2.0",
        billing="0",
    )
    assert response.status_code == 200

    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry.working_hours == Decimal("2.0")
        assert entry.billing_hours == Decimal("0.0")


def test_matter_is_required(app, client):
    create_admin(client)
    add_matter(app)

    response = client.post(
        "/time/new",
        data={
            "entry_date": today().isoformat(),
            "matter_id": "0",
            "working_hours": "1.0",
            "billing_hours": "1.0",
            "narrative": "This should not save.",
        },
    )
    assert response.status_code == 200
    assert b"Choose a matter" in response.data

    with app.app_context():
        assert db.session.scalar(select(TimeEntry.id)) is None


def test_narrative_is_required(app, client):
    create_admin(client)
    matter_id = add_matter(app)

    for narrative in ("", "   "):
        response = post_time(
            client,
            matter_id,
            narrative=narrative,
            follow_redirects=False,
        )
        assert response.status_code == 200
        assert b"This field is required" in response.data

    with app.app_context():
        assert db.session.scalar(select(TimeEntry.id)) is None


def test_no_matters_warning(client):
    create_admin(client)
    response = client.get("/time/new")
    assert response.status_code == 200
    assert b"No matters are available" in response.data


def test_member_sees_only_own_entries_and_cannot_manage_others(app, client):
    create_admin(client)
    set_admin_rate(app)
    matter_id = add_matter(app)
    post_time(client, matter_id, working="1.5", billing="1.2")

    with app.app_context():
        admin_entry_id = db.session.scalar(select(TimeEntry.id))

    add_member(app)
    login(client, "member")

    listing = client.get("/time")
    assert b"No Time Entries Yet" in listing.data
    assert b"1.5" not in listing.data

    post_time(client, matter_id, working="2.0", billing="2.0")
    listing = client.get("/time")
    assert b"Mia Member" in listing.data
    assert b"2.0" in listing.data
    assert b"1.5" not in listing.data

    assert client.get(f"/time/{admin_entry_id}/edit").status_code == 403
    assert client.get(f"/time/{admin_entry_id}/delete").status_code == 403


def test_member_can_edit_and_delete_own_entry(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    add_member(app)
    login(client, "member")
    post_time(client, matter_id, working="1.0", billing="1.0")

    with app.app_context():
        entry_id = db.session.scalar(select(TimeEntry.id))

    edit_page = client.get(f"/time/{entry_id}/edit")
    assert edit_page.status_code == 200
    assert b"Edit Time Entry" in edit_page.data

    response = client.post(
        f"/time/{entry_id}/edit",
        data={
            "entry_date": today().isoformat(),
            "matter_id": str(matter_id),
            "working_hours": "2.1",
            "billing_hours": "2.0",
            "billing_rate": "225.00",
            "narrative": "Updated the narrative.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"2.1" in response.data
    assert b"Updated the narrative." in response.data

    with app.app_context():
        entry = db.session.get(TimeEntry, entry_id)
        assert entry.working_hours == Decimal("2.1")
        assert entry.billing_hours == Decimal("2.0")
        assert entry.billing_rate == Decimal("225.00")
        assert entry.narrative == "Updated the narrative."
        assert entry.timekeeper_name == "Mia Member"

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "time_entry.updated")
        )
        assert event is not None

    edit_page = client.get(f"/time/{entry_id}/edit")
    assert b'value="225.00"' in edit_page.data
    assert b"Updated the narrative." in edit_page.data

    warning = client.get(f"/time/{entry_id}/delete")
    assert warning.status_code == 200
    assert b"Delete This Time Entry?" in warning.data

    response = client.post(
        f"/time/{entry_id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"No Time Entries Yet" in response.data

    with app.app_context():
        assert db.session.get(TimeEntry, entry_id) is None
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "time_entry.deleted")
        )
        assert event is not None


def test_admin_can_edit_any_entry(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    add_member(app)
    login(client, "member")
    post_time(client, matter_id, working="1.0", billing="1.0")
    with app.app_context():
        entry_id = db.session.scalar(select(TimeEntry.id))

    login(client, "ada", "Willow-Meadow-Cobalt-42")
    response = client.post(
        f"/time/{entry_id}/edit",
        data={
            "entry_date": today().isoformat(),
            "matter_id": str(matter_id),
            "working_hours": "3.0",
            "billing_hours": "2.5",
            "billing_rate": "425.00",
            "narrative": "Administrator corrected the entry.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"3.0" in response.data

    with app.app_context():
        entry = db.session.get(TimeEntry, entry_id)
        assert entry.working_hours == Decimal("3.0")
        assert entry.billing_rate == Decimal("425.00")
        assert entry.narrative == "Administrator corrected the entry."
        assert entry.timekeeper_name == "Mia Member"


def test_rate_snapshot_survives_rate_change(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app, "350.00")
    matter_id = add_matter(app)
    post_time(client, matter_id, billing_rate="350.00")

    with app.app_context():
        admin = db.session.get(User, admin_id)
        admin.default_billing_rate = Decimal("500.00")
        db.session.commit()

    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry.billing_rate == Decimal("350.00")

    listing = client.get("/time")
    assert b"$350.00/hr" in listing.data


def test_time_entry_rate_can_be_overridden(app, client):
    create_admin(client)
    set_admin_rate(app, "350.00")
    matter_id = add_matter(app)

    response = post_time(
        client,
        matter_id,
        billing_rate="$425.50",
        narrative="Rate override entry.",
    )
    assert response.status_code == 200
    assert b"$425.50/hr" in response.data

    with app.app_context():
        entry = db.session.scalar(select(TimeEntry))
        assert entry.billing_rate == Decimal("425.50")
        assert entry.narrative == "Rate override entry."


def test_timekeeper_snapshot_survives_user_deletion(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    member_id = add_member(app)
    login(client, "member")
    post_time(client, matter_id)

    with app.app_context():
        entry_id = db.session.scalar(select(TimeEntry.id))

    login(client, "ada", "Willow-Meadow-Cobalt-42")
    response = client.post(
        f"/settings/users/{member_id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        entry = db.session.get(TimeEntry, entry_id)
        db.session.refresh(entry)
        assert entry.user_id is None
        assert entry.timekeeper_name == "Mia Member"

    listing = client.get("/time")
    assert b"Mia Member" in listing.data


def test_dashboard_week_total_uses_current_week(app, client):
    create_admin(client)
    matter_id = add_matter(app)
    post_time(
        client,
        matter_id,
        entry_date=today() - timedelta(days=8),
        working="2.0",
        billing="2.0",
    )
    post_time(client, matter_id, working="1.5", billing="1.5")

    dashboard = client.get("/dashboard")
    match = re.search(
        rb"Time This Week</p>\s*<p class=\"stat-value\">([^<]+)</p>",
        dashboard.data,
        re.S,
    )
    assert match is not None
    assert match.group(1).strip() == b"1.5"


def test_time_entries_table_is_created(app):
    with app.app_context():
        assert inspect(db.engine).has_table("time_entries")
        columns = {
            column["name"] for column in inspect(db.engine).get_columns("time_entries")
        }
        assert "narrative" in columns


def test_legacy_time_entries_get_narrative_column(tmp_path):
    database_path = tmp_path / "test.db"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE time_entries (id INTEGER NOT NULL PRIMARY KEY)")
    connection.commit()
    connection.close()

    app = make_app(tmp_path)
    with app.app_context():
        columns = {
            column["name"] for column in inspect(db.engine).get_columns("time_entries")
        }
        assert "narrative" in columns
