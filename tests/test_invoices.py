"""Invoice generation, customization, and deletion tests."""

from __future__ import annotations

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
    Invoice,
    InvoiceLine,
    Matter,
    MatterType,
    TimeEntry,
    User,
)

from .conftest import create_admin

MEMBER_PASSWORD = "Member-Password-42"
NARRATIVE = "Prepared the motion for filing."


def today():
    return datetime.now(ZoneInfo("America/New_York")).date()


def add_client(app, *, client_number=1, name=None) -> int:
    with app.app_context():
        client = Client(
            client_number=client_number,
            name=name or f"Client {client_number}",
            client_type="Individual",
        )
        db.session.add(client)
        db.session.commit()
        return client.id


def add_matter(app, client_id, *, title="Invoice Matter", matter_number=1) -> int:
    with app.app_context():
        matter_type = db.session.scalar(
            select(MatterType).where(
                MatterType.normalized_name == normalize_matter_type_name("Civil")
            )
        )
        matter = Matter(
            title=title,
            client_id=client_id,
            matter_number=matter_number,
            matter_type_id=matter_type.id,
            jurisdiction="IL",
        )
        db.session.add(matter)
        db.session.commit()
        return matter.id


def add_entry(
    app,
    matter_id,
    *,
    day_offset=0,
    working="1.5",
    billing="1.2",
    rate=None,
    narrative=NARRATIVE,
    user_id=None,
    timekeeper_name="Ada Attorney",
) -> int:
    with app.app_context():
        entry = TimeEntry(
            entry_date=today() - timedelta(days=day_offset),
            matter_id=matter_id,
            user_id=user_id,
            timekeeper_name=timekeeper_name,
            working_hours=Decimal(working),
            billing_hours=Decimal(billing),
            billing_rate=Decimal(rate) if rate is not None else None,
            narrative=narrative,
        )
        db.session.add(entry)
        db.session.commit()
        return entry.id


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


def login(client, identifier: str, password: str = MEMBER_PASSWORD):
    client.post("/logout")
    return client.post(
        "/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=True,
    )


def post_new_invoice(
    client,
    client_id,
    matter_id,
    *,
    start=None,
    end=None,
    follow_redirects=True,
):
    return client.post(
        "/invoices/new",
        data={
            "client_id": str(client_id),
            "matter_id": str(matter_id),
            "period_start": (start or today() - timedelta(days=5)).isoformat(),
            "period_end": (end or today()).isoformat(),
        },
        follow_redirects=follow_redirects,
    )


def get_invoice_lines(app, invoice_id) -> list[dict]:
    with app.app_context():
        invoice = db.session.get(Invoice, invoice_id)
        lines = sorted(invoice.lines, key=lambda line: (line.entry_date, line.id))
        return [
            {
                "id": line.id,
                "time_entry_id": line.time_entry_id,
                "entry_date": line.entry_date,
                "timekeeper_name": line.timekeeper_name,
                "description": line.description,
                "working_hours": line.working_hours,
                "billing_hours": line.billing_hours,
                "billing_rate": line.billing_rate,
                "is_billable": line.is_billable,
                "billed_hours": line.billed_hours,
                "amount": line.amount,
            }
            for line in lines
        ]


def post_save(client, invoice_id, lines: dict, *, notes=None, follow_redirects=True):
    data = {}
    for line_id, values in lines.items():
        data[f"billing_hours_{line_id}"] = values.get("billing_hours", "")
        data[f"billing_rate_{line_id}"] = values.get("billing_rate", "")
        data[f"description_{line_id}"] = values.get("description", "")
        if values.get("is_billable", True):
            data[f"is_billable_{line_id}"] = "on"
    if notes is not None:
        data["notes"] = notes
    return client.post(
        f"/invoices/{invoice_id}/save", data=data, follow_redirects=follow_redirects
    )


def test_invoices_require_login(client):
    create_admin(client)
    client.post("/logout")
    response = client.get("/invoices")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_invoices_require_admin(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    entry_id = add_entry(app, matter_id, rate="300.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)

    invoice_id = 1
    add_member(app)
    login(client, "member")

    assert client.get("/invoices").status_code == 403
    assert client.get("/invoices/new").status_code == 403
    assert client.get(f"/invoices/{invoice_id}").status_code == 403
    line = get_invoice_lines(app, invoice_id)[0]
    response = post_save(
        client,
        invoice_id,
        {
            line["id"]: {
                "billing_hours": "9.9",
                "billing_rate": "300.00",
                "description": "x",
            }
        },
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert client.post(f"/invoices/{invoice_id}/pull-entries").status_code == 403
    assert client.get(f"/invoices/{invoice_id}/delete").status_code == 403
    assert client.post(f"/invoices/{invoice_id}/delete").status_code == 403

    with app.app_context():
        assert db.session.scalar(select(Invoice).where(Invoice.id == invoice_id))
        line_row = db.session.get(InvoiceLine, line["id"])
        assert line_row.billing_hours == Decimal("1.2")
        assert entry_id > 0


def test_create_invoice_snapshots_entries(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app, "999.00")
    client_id = add_client(app, name="Harbor Legal Client")
    matter_id = add_matter(app, client_id, title="Harbor Dispute")
    entry_one = add_entry(
        app, matter_id, day_offset=0, billing="1.2", rate="300.00", user_id=admin_id
    )
    entry_two = add_entry(
        app, matter_id, day_offset=2, billing="0.5", rate="250.00", user_id=admin_id
    )
    add_entry(
        app, matter_id, day_offset=10, billing="3.0", rate="300.00", user_id=admin_id
    )

    new_page = client.get("/invoices/new")
    assert new_page.status_code == 200
    assert b"New Invoice" in new_page.data

    response = post_new_invoice(
        client,
        client_id,
        matter_id,
        start=today() - timedelta(days=5),
        end=today(),
    )
    assert response.status_code == 200
    assert b"INV-0001" in response.data
    assert b"Harbor Legal Client" in response.data
    assert b"$485.00" in response.data  # 1.2 * 300 + 0.5 * 250

    with app.app_context():
        invoice = db.session.scalar(select(Invoice))
        assert invoice is not None
        assert invoice.invoice_number == "INV-0001"
        assert invoice.status == "draft"
        assert invoice.client_id == client_id
        assert invoice.matter_id == matter_id
        assert invoice.period_start == today() - timedelta(days=5)
        assert invoice.period_end == today()
        assert invoice.created_by_id == admin_id
        assert invoice.total_hours == Decimal("1.7")
        assert invoice.total_amount == Decimal("485.00")

        lines = get_invoice_lines(app, invoice.id)
        assert len(lines) == 2
        # Lines are ordered chronologically, oldest first.
        older, newer = lines
        assert older["time_entry_id"] == entry_two
        assert older["entry_date"] == today() - timedelta(days=2)
        assert newer["time_entry_id"] == entry_one
        assert newer["entry_date"] == today()
        assert newer["timekeeper_name"] == "Ada Attorney"
        assert newer["working_hours"] == Decimal("1.5")
        assert newer["billing_hours"] == Decimal("1.2")
        assert newer["billing_rate"] == Decimal("300.00")
        assert newer["description"] == NARRATIVE
        assert newer["is_billable"] is True

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "invoice.created")
        )
        assert event is not None
        assert event.detail["invoice_number"] == "INV-0001"
        assert event.detail["line_count"] == 2


def test_invoice_numbers_are_sequential(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_one = add_matter(app, client_id, title="First Matter")
    matter_two = add_matter(app, client_id, title="Second Matter", matter_number=2)
    add_entry(app, matter_one, rate="100.00", user_id=admin_id)
    add_entry(app, matter_two, rate="100.00", user_id=admin_id)

    post_new_invoice(client, client_id, matter_one)
    post_new_invoice(client, client_id, matter_two)

    with app.app_context():
        numbers = db.session.scalars(
            select(Invoice.invoice_number).order_by(Invoice.id)
        ).all()
        assert numbers == ["INV-0001", "INV-0002"]


def test_invoice_validation_errors(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_one = add_client(app, client_number=1)
    client_two = add_client(app, client_number=2)
    matter_one = add_matter(app, client_one, title="First Matter")
    matter_two = add_matter(app, client_two, title="Second Matter")
    add_entry(app, matter_one, rate="100.00", user_id=admin_id)

    missing_client = post_new_invoice(client, 0, matter_one, follow_redirects=False)
    assert b"Choose a client." in missing_client.data

    missing_matter = post_new_invoice(client, client_one, 0, follow_redirects=False)
    assert b"Choose a matter." in missing_matter.data

    mismatched = post_new_invoice(
        client, client_one, matter_two, follow_redirects=False
    )
    assert b"does not belong to the selected client" in mismatched.data

    reversed_period = post_new_invoice(
        client,
        client_one,
        matter_one,
        start=today(),
        end=today() - timedelta(days=5),
        follow_redirects=False,
    )
    assert b"cannot be before the period start" in reversed_period.data

    empty_range = post_new_invoice(
        client,
        client_one,
        matter_one,
        start=today() - timedelta(days=40),
        end=today() - timedelta(days=30),
        follow_redirects=False,
    )
    assert b"No time entries fall in that date range" in empty_range.data

    with app.app_context():
        assert db.session.scalar(select(Invoice.id)) is None


def test_rate_fallback_uses_timekeeper_default(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app, "350.00")
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    with_default = add_entry(app, matter_id, rate=None, user_id=admin_id)
    with_rate = add_entry(app, matter_id, rate="200.00", user_id=admin_id)
    without_user = add_entry(
        app,
        matter_id,
        rate=None,
        timekeeper_name="Former Attorney",
    )

    post_new_invoice(client, client_id, matter_id)

    with app.app_context():
        lines = {line["time_entry_id"]: line for line in get_invoice_lines(app, 1)}
        assert lines[with_default]["billing_rate"] == Decimal("350.00")
        assert lines[with_rate]["billing_rate"] == Decimal("200.00")
        assert lines[without_user]["billing_rate"] is None
        assert lines[without_user]["amount"] == Decimal("0.00")


def test_line_customization_and_zero_charge(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(app, matter_id, billing="1.2", rate="300.00", user_id=admin_id)
    add_entry(
        app, matter_id, day_offset=1, billing="0.5", rate="250.00", user_id=admin_id
    )
    post_new_invoice(client, client_id, matter_id)

    lines = get_invoice_lines(app, 1)
    by_rate = {str(line["billing_rate"]): line for line in lines}
    rate_300 = by_rate["300.00"]
    rate_250 = by_rate["250.00"]

    response = post_save(
        client,
        1,
        {
            rate_300["id"]: {
                "billing_hours": "2.0",
                "billing_rate": "300.00",
                "description": "Revised description.",
            },
            # Uncheck "Billable" to zero the charge while keeping the hours.
            rate_250["id"]: {
                "billing_hours": "0.5",
                "billing_rate": "250.00",
                "description": NARRATIVE,
                "is_billable": False,
            },
        },
    )
    assert response.status_code == 200
    assert b"Invoice updated." in response.data

    with app.app_context():
        invoice = db.session.get(Invoice, 1)
        assert invoice.total_hours == Decimal("2.0")
        assert invoice.total_amount == Decimal("600.00")

        updated = {
            str(line["billing_rate"]): line for line in get_invoice_lines(app, 1)
        }
        assert updated["300.00"]["billing_hours"] == Decimal("2.0")
        assert updated["300.00"]["description"] == "Revised description."
        assert updated["300.00"]["amount"] == Decimal("600.00")
        # The non-billable line keeps its hours but charges nothing.
        assert updated["250.00"]["is_billable"] is False
        assert updated["250.00"]["billing_hours"] == Decimal("0.5")
        assert updated["250.00"]["billed_hours"] == Decimal("0.0")
        assert updated["250.00"]["amount"] == Decimal("0.00")

        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "invoice.updated")
        )
        assert event is not None
        changed = {row["line_id"]: row["fields"] for row in event.detail["lines"]}
        assert changed[rate_300["id"]] == ["billing_hours", "description"]
        assert changed[rate_250["id"]] == ["is_billable"]


def test_line_can_be_zeroed_with_zero_hours(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(app, matter_id, billing="1.2", rate="300.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)
    line = get_invoice_lines(app, 1)[0]

    post_save(
        client,
        1,
        {
            line["id"]: {
                "billing_hours": "0",
                "billing_rate": "300.00",
                "description": NARRATIVE,
            }
        },
    )

    with app.app_context():
        updated = get_invoice_lines(app, 1)[0]
        assert updated["billing_hours"] == Decimal("0.0")
        assert updated["amount"] == Decimal("0.00")
        invoice = db.session.get(Invoice, 1)
        assert invoice.total_hours == Decimal("0.0")
        assert invoice.total_amount == Decimal("0.00")


def test_save_line_validation_errors_preserve_input(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(app, matter_id, billing="1.2", rate="300.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)
    line = get_invoice_lines(app, 1)[0]

    bad_hours = post_save(
        client,
        1,
        {
            line["id"]: {
                "billing_hours": "1.25",
                "billing_rate": "300.00",
                "description": "kept",
            }
        },
        follow_redirects=False,
    )
    assert bad_hours.status_code == 200
    assert b"0.1 increments" in bad_hours.data
    assert b">kept</textarea>" in bad_hours.data

    bad_rate = post_save(
        client,
        1,
        {
            line["id"]: {
                "billing_hours": "1.2",
                "billing_rate": "abc",
                "description": "kept",
            }
        },
        follow_redirects=False,
    )
    assert bad_rate.status_code == 200
    assert b"valid dollar amount" in bad_rate.data

    with app.app_context():
        unchanged = get_invoice_lines(app, 1)[0]
        assert unchanged["billing_hours"] == Decimal("1.2")
        assert unchanged["description"] == NARRATIVE
        assert (
            db.session.scalar(
                select(AuditEvent).where(AuditEvent.action == "invoice.updated")
            )
            is None
        )


def test_invoice_notes(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(app, matter_id, billing="1.0", rate="100.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)
    line = get_invoice_lines(app, 1)[0]

    post_save(
        client,
        1,
        {
            line["id"]: {
                "billing_hours": "1.0",
                "billing_rate": "100.00",
                "description": NARRATIVE,
            }
        },
        notes="Please remit within 30 days.",
    )

    with app.app_context():
        invoice = db.session.get(Invoice, 1)
        assert invoice.notes == "Please remit within 30 days."
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "invoice.updated")
        )
        assert event.detail["notes_changed"] is True

    detail = client.get("/invoices/1")
    assert b"Please remit within 30 days." in detail.data


def test_duplicate_entry_warning(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(
        app, matter_id, day_offset=1, billing="1.0", rate="100.00", user_id=admin_id
    )

    # First invoice covers the entry.
    post_new_invoice(client, client_id, matter_id)
    # Second invoice overlaps the same entry; it must still be included.
    post_new_invoice(client, client_id, matter_id)

    with app.app_context():
        assert db.session.scalar(select(Invoice).where(Invoice.id == 1)).id == 1
        assert db.session.scalar(select(Invoice).where(Invoice.id == 2)).id == 2
        assert len(get_invoice_lines(app, 2)) == 1

    second_detail = client.get("/invoices/2")
    assert b"Already invoiced" in second_detail.data
    assert b"INV-0001" in second_detail.data
    # The warning also surfaces from the first invoice's side.
    first_detail = client.get("/invoices/1")
    assert b"Already invoiced" in first_detail.data
    assert b"INV-0002" in first_detail.data


def test_pull_new_entries(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    add_entry(
        app, matter_id, day_offset=0, billing="1.0", rate="100.00", user_id=admin_id
    )
    post_new_invoice(client, client_id, matter_id)

    # Time recorded after the draft was generated.
    late_entry = add_entry(
        app,
        matter_id,
        day_offset=1,
        billing="2.0",
        rate="100.00",
        user_id=admin_id,
    )

    detail = client.get("/invoices/1")
    assert b"Pull in New Entries" in detail.data
    assert b"1 more time entry" in detail.data

    response = client.post("/invoices/1/pull-entries", follow_redirects=True)
    assert response.status_code == 200
    assert b"Added 1 time entry" in response.data

    with app.app_context():
        lines = get_invoice_lines(app, 1)
        assert len(lines) == 2
        pulled = [line for line in lines if line["time_entry_id"] == late_entry]
        assert len(pulled) == 1
        assert pulled[0]["billing_hours"] == Decimal("2.0")
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "invoice.entries_pulled")
        )
        assert event is not None
        assert event.detail["added_entry_ids"] == [late_entry]

    # Pulling again adds nothing.
    response = client.post("/invoices/1/pull-entries", follow_redirects=True)
    assert b"No new time entries to add." in response.data
    with app.app_context():
        assert len(get_invoice_lines(app, 1)) == 2


def test_delete_invoice_keeps_time_entries(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    entry_id = add_entry(app, matter_id, billing="1.0", rate="100.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)

    confirmation = client.get("/invoices/1/delete")
    assert confirmation.status_code == 200
    assert b"INV-0001" in confirmation.data

    response = client.post("/invoices/1/delete", follow_redirects=True)
    assert response.status_code == 200
    assert b"No Invoices Yet" in response.data

    with app.app_context():
        assert db.session.scalar(select(Invoice.id)) is None
        assert db.session.scalar(select(InvoiceLine.id)) is None
        assert db.session.scalar(select(TimeEntry.id)) == entry_id
        event = db.session.scalar(
            select(AuditEvent).where(AuditEvent.action == "invoice.deleted")
        )
        assert event is not None
        assert event.detail["invoice_number"] == "INV-0001"


def test_snapshot_isolation_from_time_entry_changes(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app)
    matter_id = add_matter(app, client_id)
    entry_id = add_entry(app, matter_id, billing="1.2", rate="300.00", user_id=admin_id)
    post_new_invoice(client, client_id, matter_id)

    # Correcting the original time entry must not touch the invoice.
    with app.app_context():
        entry = db.session.get(TimeEntry, entry_id)
        entry.billing_hours = Decimal("5.0")
        entry.billing_rate = Decimal("999.00")
        entry.narrative = "Rewritten after the fact."
        db.session.commit()

    lines = get_invoice_lines(app, 1)
    assert lines[0]["billing_hours"] == Decimal("1.2")
    assert lines[0]["billing_rate"] == Decimal("300.00")
    assert lines[0]["description"] == NARRATIVE

    # Deleting the original entry keeps the invoice line as a snapshot.
    with app.app_context():
        db.session.delete(db.session.get(TimeEntry, entry_id))
        db.session.commit()

    detail = client.get("/invoices/1")
    assert detail.status_code == 200
    lines = get_invoice_lines(app, 1)
    assert len(lines) == 1
    assert lines[0]["time_entry_id"] is None
    assert lines[0]["billing_hours"] == Decimal("1.2")
    assert lines[0]["amount"] == Decimal("360.00")


def test_index_lists_invoices_with_totals(app, client):
    create_admin(client)
    admin_id = set_admin_rate(app)
    client_id = add_client(app, name="Index Client")
    matter_id = add_matter(app, client_id)
    add_entry(app, matter_id, billing="1.2", rate="300.00", user_id=admin_id)
    add_entry(
        app, matter_id, day_offset=1, billing="0.5", rate="250.00", user_id=admin_id
    )
    post_new_invoice(client, client_id, matter_id)

    index = client.get("/invoices")
    assert index.status_code == 200
    assert b"INV-0001" in index.data
    assert b"Index Client" in index.data
    assert b"$485.00" in index.data
    assert b"Draft" in index.data


def test_invoice_tables_are_created(app):
    with app.app_context():
        inspector = inspect(db.engine)
        assert inspector.has_table("invoices")
        assert inspector.has_table("invoice_lines")
        invoice_columns = {
            column["name"] for column in inspector.get_columns("invoices")
        }
        line_columns = {
            column["name"] for column in inspector.get_columns("invoice_lines")
        }
        assert {
            "invoice_number",
            "client_id",
            "matter_id",
            "period_start",
            "period_end",
            "status",
            "notes",
        } <= invoice_columns
        assert {
            "invoice_id",
            "time_entry_id",
            "entry_date",
            "timekeeper_name",
            "description",
            "working_hours",
            "billing_hours",
            "billing_rate",
            "is_billable",
        } <= line_columns
