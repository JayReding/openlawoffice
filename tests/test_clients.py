"""Client numbering and management tests."""

from __future__ import annotations

import re

from sqlalchemy import func, select

from openlawoffice.extensions import db
from openlawoffice.models import ROLE_MEMBER, AuditEvent, Client, User

from .conftest import create_admin

MEMBER_PASSWORD = "Member-Password-42"


def create_client(client, *, name="Acme Client", number=None, **extra):
    data = {
        "name": name,
        "client_type": "Individual",
        **extra,
    }
    if number is not None:
        data["client_number"] = number
    return client.post("/clients/new", data=data, follow_redirects=True)


def add_member(app, *, username="member", email="member@example.com"):
    with app.app_context():
        member = User(
            username=username,
            full_name="Mia Member",
            email=email,
            professional_role="Associate",
            role=ROLE_MEMBER,
            active=True,
        )
        member.set_password(MEMBER_PASSWORD)
        db.session.add(member)
        db.session.commit()


def test_client_list_requires_login(client):
    create_admin(client)
    client.post("/logout")
    response = client.get("/clients")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_default_client_number_sequence(app, client):
    create_admin(client)

    new_page = client.get("/clients/new")
    assert new_page.status_code == 200
    assert b'value="000001"' in new_page.data

    first = create_client(client, name="First Client")
    assert first.status_code == 200
    assert b"000001" in first.data

    second = create_client(client, name="Second Client")
    assert second.status_code == 200
    assert b"000002" in second.data

    with app.app_context():
        clients = db.session.scalars(
            select(Client).order_by(Client.client_number)
        ).all()
        assert [client.number_display for client in clients] == [
            "000001",
            "000002",
        ]
        assert [client.name for client in clients] == [
            "First Client",
            "Second Client",
        ]
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "client.created")
        )
        assert event is not None
        assert event.detail["client_number"] == "000001"


def test_custom_client_number_sets_next_sequence(app, client):
    create_admin(client)
    create_client(client, name="Custom Client", number="000100")
    create_client(client, name="Next Client")

    with app.app_context():
        clients = db.session.scalars(
            select(Client).order_by(Client.client_number)
        ).all()
        assert [client.client_number for client in clients] == [100, 101]


def test_duplicate_client_number_is_rejected(app, client):
    create_admin(client)
    create_client(client, name="First Client", number="000010")

    response = create_client(client, name="Duplicate", number="000010")
    assert response.status_code == 200
    assert b"already in use" in response.data

    with app.app_context():
        assert db.session.scalar(select(func.count(Client.id))) == 1


def test_invalid_client_number_is_rejected(app, client):
    create_admin(client)

    short = create_client(client, name="Short Number", number="12345")
    assert short.status_code == 200
    assert b"exactly six digits" in short.data

    letters = create_client(client, name="Letters", number="00000A")
    assert letters.status_code == 200
    assert b"exactly six digits" in letters.data

    with app.app_context():
        assert db.session.scalar(select(Client.id)) is None


def test_client_number_cannot_change_after_creation(app, client):
    create_admin(client)
    create_client(client, name="Original Name", number="000042")

    with app.app_context():
        db_client = db.session.scalar(select(Client))
        client_id = db_client.id

    response = client.post(
        f"/clients/{client_id}/edit",
        data={
            "client_number": "999999",
            "name": "Updated Name",
            "client_type": "Organization",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Updated Name" in response.data

    with app.app_context():
        db_client = db.session.get(Client, client_id)
        assert db_client.client_number == 42
        assert db_client.name == "Updated Name"
        assert db_client.client_type == "Organization"

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "client.updated")
        )
        assert event is not None
        assert "name" in event.detail["fields"]


def test_member_can_view_but_not_manage_clients(app, client):
    create_admin(client)
    create_client(client, name="Acme Client")
    with app.app_context():
        client_id = db.session.scalar(select(Client.id))

    add_member(app)
    client.post("/logout")
    client.post(
        "/login",
        data={"identifier": "member", "password": MEMBER_PASSWORD},
        follow_redirects=True,
    )

    assert client.get("/clients").status_code == 200
    assert client.get(f"/clients/{client_id}").status_code == 200
    assert client.get("/clients/new").status_code == 403
    assert client.get(f"/clients/{client_id}/edit").status_code == 403
    assert create_client(client, name="Member Client").status_code == 403

    with app.app_context():
        assert db.session.scalar(select(func.count(Client.id))) == 1


def test_client_detail_and_search(app, client):
    create_admin(client)
    create_client(
        client,
        name="Distinct Client",
        number="000123",
        email="firm@example.com",
    )

    detail = client.get("/clients/1")
    assert detail.status_code == 200
    assert b"000123" in detail.data
    assert b"Distinct Client" in detail.data

    by_number = client.get("/clients?q=000123")
    assert b"Distinct Client" in by_number.data

    by_name = client.get("/clients?q=Distinct")
    assert b"Distinct Client" in by_name.data

    no_match = client.get("/clients?q=missing")
    assert b"No Matching Clients" in no_match.data


def test_dashboard_adds_client_step_before_matter(app, client):
    create_admin(client)

    dashboard = client.get("/dashboard")
    assert re.search(
        rb'data-checklist-item="first-client"[^>]*data-complete="false"',
        dashboard.data,
        re.S,
    )
    assert re.search(
        rb'data-checklist-item="first-matter"[^>]*data-complete="false"',
        dashboard.data,
        re.S,
    )
    assert b"Create Your First Client" in dashboard.data
    assert b"Create your first client." in dashboard.data
    assert b"Create a client before opening a matter." in dashboard.data

    create_client(client, name="First Client")
    dashboard = client.get("/dashboard")
    assert re.search(
        rb'data-checklist-item="first-client"[^>]*data-complete="true"',
        dashboard.data,
        re.S,
    )
    assert re.search(
        rb'data-checklist-item="first-matter"[^>]*data-complete="false"',
        dashboard.data,
        re.S,
    )
    assert b"Your first client has been created." in dashboard.data
    assert b"Create your first matter." in dashboard.data
