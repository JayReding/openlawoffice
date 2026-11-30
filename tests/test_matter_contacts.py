"""Matter attorney assignments and contact link tests."""

from __future__ import annotations

import sqlite3

from sqlalchemy import func, inspect, select

from openlawoffice.extensions import db
from openlawoffice.matter_seed import normalize_matter_type_name
from openlawoffice.models import (
    MATTER_CONTACT_CLASSIFICATIONS,
    ROLE_MEMBER,
    AuditEvent,
    Client,
    Contact,
    Matter,
    MatterContact,
    MatterType,
    User,
)

from .conftest import create_admin, make_app

MEMBER_PASSWORD = "Member-Password-42"


def _matter_type_id(app, name: str = "Civil") -> int:
    with app.app_context():
        matter_type = db.session.scalar(
            select(MatterType).where(
                MatterType.normalized_name == normalize_matter_type_name(name)
            )
        )
        assert matter_type is not None
        return matter_type.id


def _add_user(
    app,
    *,
    username: str = "grace",
    email: str = "grace@example.com",
    full_name: str = "Grace Partner",
    professional_role: str = "Partner",
    role: str = ROLE_MEMBER,
    password: str = MEMBER_PASSWORD,
) -> int:
    with app.app_context():
        user = User(
            username=username,
            email=email,
            full_name=full_name,
            professional_role=professional_role,
            role=role,
            active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user.id


def _add_contact(
    app, *, first_name="Jane", last_name="Contact", email="jane@example.com"
) -> int:
    with app.app_context():
        contact = Contact(
            first_name=first_name,
            last_name=last_name,
            email=email,
            organization="Acme Law",
            source="manual",
        )
        db.session.add(contact)
        db.session.commit()
        return contact.id


def _add_matter(app, client, *, title="Smith v. Jones", **extra) -> int:
    with app.app_context():
        test_client = db.session.scalar(select(Client).order_by(Client.client_number))
        if test_client is None:
            test_client = Client(
                client_number=1,
                name="Test Client",
                client_type="Individual",
            )
            db.session.add(test_client)
            db.session.commit()
        client_id = test_client.id

    data = {
        "title": title,
        "client_id": str(client_id),
        "matter_type_id": str(_matter_type_id(app)),
        "jurisdiction": "IL",
        "description": "Contract dispute.",
    }
    data.update(extra)
    response = client.post("/matters/new", data=data, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        matter = db.session.scalar(select(Matter).where(Matter.title == title))
        assert matter is not None
        return matter.id


def _link_contact(client, matter_id: int, contact_id: int, classification: str):
    return client.post(
        f"/matters/{matter_id}/contacts",
        data={"contact_id": contact_id, "classification": classification},
        follow_redirects=True,
    )


def _link_matter(client, contact_id: int, matter_id: int, classification: str):
    return client.post(
        f"/contacts/{contact_id}/matters",
        data={"matter_id": matter_id, "classification": classification},
        follow_redirects=True,
    )


def test_classification_values():
    assert MATTER_CONTACT_CLASSIFICATIONS == (
        "Client Contact",
        "Co-Counsel",
        "Opposing Counsel",
        "Opposing Local Counsel",
        "Other Contact",
    )


def test_matter_creation_assigns_attorneys(app, client):
    create_admin(client)
    with app.app_context():
        admin = db.session.scalar(select(User))
        admin_id = admin.id
    grace_id = _add_user(app)

    matter_id = _add_matter(
        app,
        client,
        originating_attorney_id=str(admin_id),
        responsible_attorney_id=str(grace_id),
    )

    with app.app_context():
        matter = db.session.get(Matter, matter_id)
        assert matter.originating_attorney_id == admin_id
        assert matter.responsible_attorney_id == grace_id
        assert matter.originating_attorney.full_name == "Ada Attorney"
        assert matter.responsible_attorney.full_name == "Grace Partner"

    detail = client.get(f"/matters/{matter_id}")
    assert b"Originating attorney" in detail.data
    assert b"Ada Attorney" in detail.data
    assert b"Responsible attorney" in detail.data
    assert b"Grace Partner" in detail.data


def test_edit_matter_updates_attorneys(app, client):
    create_admin(client)
    grace_id = _add_user(app)
    matter_id = _add_matter(app, client)

    edit_page = client.get(f"/matters/{matter_id}/edit")
    assert edit_page.status_code == 200
    assert b"Edit Matter" in edit_page.data
    assert b"Save changes" in edit_page.data

    response = client.post(
        f"/matters/{matter_id}/edit",
        data={
            "title": "Smith v. Jones - Updated",
            "matter_type_id": str(_matter_type_id(app)),
            "jurisdiction": "IL",
            "description": "Updated description.",
            "originating_attorney_id": "0",
            "responsible_attorney_id": str(grace_id),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Smith v. Jones - Updated" in response.data
    assert b"Grace Partner" in response.data

    with app.app_context():
        matter = db.session.get(Matter, matter_id)
        assert matter.title == "Smith v. Jones - Updated"
        assert matter.originating_attorney_id is None
        assert matter.responsible_attorney_id == grace_id

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "matter.updated")
        )
        assert event is not None
        assert "responsible_attorney_id" in event.detail["fields"]


def test_non_admin_cannot_edit_or_link(app, client):
    create_admin(client)
    matter_id = _add_matter(app, client)
    contact_id = _add_contact(app)
    _add_user(app)

    client.post("/logout")
    client.post(
        "/login",
        data={"identifier": "grace", "password": MEMBER_PASSWORD},
        follow_redirects=True,
    )

    assert client.get(f"/matters/{matter_id}/edit").status_code == 403
    assert (
        _link_contact(client, matter_id, contact_id, "Client Contact").status_code
        == 403
    )
    assert (
        _link_matter(client, contact_id, matter_id, "Client Contact").status_code == 403
    )

    with app.app_context():
        assert db.session.scalar(select(MatterContact.id)) is None


def test_link_and_unlink_contact_from_matter(app, client):
    create_admin(client)
    matter_id = _add_matter(app, client)
    contact_id = _add_contact(app)

    response = _link_contact(client, matter_id, contact_id, "Client Contact")
    assert response.status_code == 200
    assert b"Jane Contact" in response.data
    assert b"Client Contact" in response.data

    with app.app_context():
        link = db.session.scalar(select(MatterContact))
        assert link is not None
        link_id = link.id
        assert link.matter_id == matter_id
        assert link.contact_id == contact_id
        assert link.classification == "Client Contact"
        assert link.created_by is not None

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "matter.contact_linked")
        )
        assert event is not None

    duplicate = _link_contact(client, matter_id, contact_id, "Client Contact")
    assert b"already linked" in duplicate.data

    with app.app_context():
        assert db.session.scalar(select(func.count(MatterContact.id))) == 1

    remove = client.post(
        f"/matters/{matter_id}/contacts/{link_id}/delete",
        follow_redirects=True,
    )
    assert remove.status_code == 200
    assert b"removed from the matter" in remove.data

    with app.app_context():
        assert db.session.scalar(select(MatterContact.id)) is None
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "matter.contact_unlinked")
        )
        assert event is not None


def test_link_and_unlink_matter_from_contact(app, client):
    create_admin(client)
    matter_id = _add_matter(app, client)
    contact_id = _add_contact(app)

    response = _link_matter(client, contact_id, matter_id, "Opposing Counsel")
    assert response.status_code == 200
    assert b"Smith v. Jones" in response.data
    assert b"Opposing Counsel" in response.data

    with app.app_context():
        link = db.session.scalar(select(MatterContact))
        assert link is not None
        link_id = link.id
        assert link.classification == "Opposing Counsel"

    duplicate = _link_matter(client, contact_id, matter_id, "Opposing Counsel")
    assert b"already linked" in duplicate.data

    remove = client.post(
        f"/contacts/{contact_id}/matters/{link_id}/delete",
        follow_redirects=True,
    )
    assert remove.status_code == 200
    assert b"Contact removed" in remove.data

    with app.app_context():
        assert db.session.scalar(select(MatterContact.id)) is None


def test_same_contact_can_have_multiple_classifications(app, client):
    create_admin(client)
    matter_id = _add_matter(app, client)
    contact_id = _add_contact(app)

    _link_contact(client, matter_id, contact_id, "Client Contact")
    _link_contact(client, matter_id, contact_id, "Other Contact")

    with app.app_context():
        links = db.session.scalars(select(MatterContact)).all()
        assert len(links) == 2
        assert {link.classification for link in links} == {
            "Client Contact",
            "Other Contact",
        }


def test_contact_deletion_cascades_links(app, client):
    create_admin(client)
    matter_id = _add_matter(app, client)
    contact_id = _add_contact(app)
    _link_contact(client, matter_id, contact_id, "Client Contact")

    response = client.post(
        f"/contacts/{contact_id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(Contact, contact_id) is None
        assert db.session.scalar(select(MatterContact.id)) is None


def test_user_deletion_clears_attorney_assignments(app, client):
    create_admin(client)
    grace_id = _add_user(app)
    matter_id = _add_matter(
        app,
        client,
        responsible_attorney_id=str(grace_id),
    )

    response = client.post(
        f"/settings/users/{grace_id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        matter = db.session.get(Matter, matter_id)
        db.session.refresh(matter)
        assert matter.responsible_attorney_id is None


def test_legacy_matters_get_attorney_columns(tmp_path):
    database_path = tmp_path / "test.db"
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        CREATE TABLE users (
            id INTEGER NOT NULL PRIMARY KEY,
            email VARCHAR(255) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            full_name VARCHAR(120) NOT NULL,
            role VARCHAR(20) NOT NULL,
            active BOOLEAN NOT NULL,
            failed_login_count INTEGER NOT NULL,
            locked_until DATETIME,
            last_login_at DATETIME,
            password_changed_at DATETIME,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE matters (
            id INTEGER NOT NULL PRIMARY KEY,
            title VARCHAR(200) NOT NULL,
            matter_type_id INTEGER NOT NULL,
            jurisdiction VARCHAR(2) NOT NULL,
            description TEXT,
            created_by_id INTEGER,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        """
    )
    connection.commit()
    connection.close()

    app = make_app(tmp_path)
    with app.app_context():
        columns = {
            column["name"] for column in inspect(db.engine).get_columns("matters")
        }
        assert "originating_attorney_id" in columns
        assert "responsible_attorney_id" in columns
        assert "client_id" in columns
        assert "matter_number" in columns
        assert inspect(db.engine).has_table("clients")

        inspector = inspect(db.engine)
        unique_indexes = [
            index
            for index in inspector.get_indexes("matters")
            if index.get("unique")
            and index.get("column_names") == ["client_id", "matter_number"]
        ]
        unique_constraints = [
            constraint
            for constraint in inspector.get_unique_constraints("matters") or []
            if constraint.get("column_names") == ["client_id", "matter_number"]
        ]
        assert unique_indexes or unique_constraints
