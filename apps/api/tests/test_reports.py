import io
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.permissions import SystemRole
from app.modules.audit.models import AuditEvent
from app.modules.billing.models import CatalogItem, Payment
from app.modules.events.models import Attendee, CheckIn
from app.modules.membership.models import Member
from app.modules.reports.builders import income_by_type
from app.modules.reports.model import Period, add_months, month_period
from app.modules.settings.service import local_today
from tests.factories import MakeStaff, SignIn

R = "/api/v1/reports"
B = "/api/v1/billing"
E = "/api/v1/events"


@pytest.fixture
def finance(sign_in: SignIn, make_staff: MakeStaff) -> TestClient:
    client = sign_in(make_staff(SystemRole.FINANCE_OFFICER, SystemRole.SYSTEM_ADMIN))
    # One person may record and confirm in these tests.
    client.patch("/api/v1/settings/organisation", json={"payments_require_second_person": False})
    return client


def _section(report: dict[str, Any], title: str) -> dict[str, Any]:
    found: dict[str, Any] = next(s for s in report["sections"] if s["title"] == title)
    return found


def _figure(report: dict[str, Any], label: str) -> Any:
    return next(f["value"] for f in report["figures"] if f["label"] == label)


def _invoice(client: TestClient, db: Session, name: str, email: str) -> dict[str, Any]:
    item = db.scalar(select(CatalogItem).where(CatalogItem.code == "MEMBERSHIP-ANNUAL-FULL"))
    assert item is not None
    draft = client.post(
        f"{B}/invoices",
        json={
            "customer_name": name,
            "customer_email": email,
            "lines": [{"catalog_item_id": str(item.id)}],
        },
    )
    assert draft.status_code == 201, draft.text
    issued = client.post(f"{B}/invoices/{draft.json()['id']}/issue", json={"send_email": False})
    assert issued.status_code == 200, issued.text
    result: dict[str, Any] = issued.json()
    return result


def _pay(client: TestClient, invoice: dict[str, Any], amount: str, ref: str) -> dict[str, Any]:
    payment = client.post(
        f"{B}/payments",
        json={
            "method": "mtn_mobile_money",
            "amount": amount,
            "received_on": local_today().isoformat(),
            "external_reference": ref,
            "allocations": [{"invoice_id": invoice["id"], "amount": amount}],
        },
    )
    assert payment.status_code == 201, payment.text
    data: dict[str, Any] = payment.json()
    return data


# --- Periods ---------------------------------------------------------------------------


def test_periods() -> None:
    november = month_period(2026, 11)
    assert (str(november.start), str(november.end), november.label) == (
        "2026-11-01",
        "2026-11-30",
        "November 2026",
    )
    assert add_months(november.start, 2).isoformat() == "2027-01-01"
    assert add_months(november.start, -11).isoformat() == "2025-12-01"
    custom = Period(november.start, november.start + timedelta(days=9))
    assert custom.label == "1 Nov 2026 \u2013 10 Nov 2026"
    assert custom.ends_before - custom.starts_at == timedelta(days=10)


def test_bad_periods_are_refused(finance: TestClient) -> None:
    assert finance.get(f"{R}/membership", params={"month": "Nov"}).status_code == 422
    backwards = finance.get(f"{R}/membership", params={"from": "2026-11-10", "to": "2026-11-01"})
    assert backwards.status_code == 422
    too_long = finance.get(f"{R}/membership", params={"from": "2020-01-01", "to": "2026-01-01"})
    assert too_long.status_code == 422


# --- Finance ---------------------------------------------------------------------------


def test_finance_report_splits_income_and_ages_debts(
    finance: TestClient, db_session: Session
) -> None:
    paid = _invoice(finance, db_session, "Paid Member", "paid@example.com")
    half = _invoice(finance, db_session, "Half Member", "half@example.com")
    total = Decimal(paid["total"])
    full = _pay(finance, paid, paid["total"], "MTN-1")
    part = _pay(finance, half, str(total / 2), "MTN-2")
    for p in (full, part):
        assert finance.post(f"{B}/payments/{p['id']}/confirm").status_code == 200
    _pay(finance, half, "1000", "MTN-3")  # left pending

    report = finance.get(f"{R}/finance").json()
    assert Decimal(_figure(report, "Money received")) == total * Decimal("1.5")
    assert Decimal(_figure(report, "Owed to us now")) == total / 2
    income = _section(report, "Income by type")
    assert [r["type"] for r in income["rows"]] == ["Annual subscriptions"]
    assert Decimal(income["total"]["amount"]) == total * Decimal("1.5")
    methods = _section(report, "Payments by method")["rows"]
    assert [(m["method"], m["count"], Decimal(m["amount"])) for m in methods] == [
        ("MTN Mobile Money", 2, total * Decimal("1.5"))
    ]
    unpaid = _section(report, "Unpaid invoices")["rows"]
    assert [r["customer"] for r in unpaid] == ["Half Member"]
    assert Decimal(_figure(report, "Payments waiting for Finance to confirm")) == 1000


def test_income_split_shares_a_payment_across_lines(
    finance: TestClient, db_session: Session
) -> None:
    joining = db_session.scalar(select(CatalogItem).where(CatalogItem.code == "MEMBERSHIP-JOINING"))
    annual = db_session.scalar(
        select(CatalogItem).where(CatalogItem.code == "MEMBERSHIP-ANNUAL-FULL")
    )
    assert joining and annual
    draft = finance.post(
        f"{B}/invoices",
        json={
            "customer_name": "New Member",
            "lines": [{"catalog_item_id": str(joining.id)}, {"catalog_item_id": str(annual.id)}],
        },
    ).json()
    invoice = finance.post(f"{B}/invoices/{draft['id']}/issue", json={"send_email": False}).json()
    payment = _pay(finance, invoice, invoice["total"], "MTN-9")
    finance.post(f"{B}/payments/{payment['id']}/confirm")
    row = db_session.get(Payment, uuid.UUID(payment["id"]))
    assert row is not None
    split = income_by_type(db_session, [row])
    assert split == {
        "Annual subscriptions": annual.unit_price,
        "Joining fees": joining.unit_price,
    }
    assert sum(split.values()) == Decimal(invoice["total"])


def test_downloads_are_real_files_and_logged(finance: TestClient, db_session: Session) -> None:
    _invoice(finance, db_session, "Someone", "someone@example.com")
    xlsx = finance.get(f"{R}/finance", params={"format": "xlsx"})
    assert xlsx.status_code == 200
    assert xlsx.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in xlsx.headers["content-disposition"]
    book = load_workbook(io.BytesIO(xlsx.content))
    assert book.sheetnames[:3] == ["Summary", "Income by type", "Payments by method"]
    assert book["Unpaid invoices"]["B4"].value == "Someone"

    pdf = finance.get(f"{R}/monthly", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    logged = db_session.scalars(
        select(AuditEvent.summary).where(AuditEvent.action == "reports.downloaded")
    ).all()
    assert len(logged) == 2 and any("XLSX" in s for s in logged)


# --- Membership --------------------------------------------------------------------------


def test_membership_report_and_register(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    office = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    today = local_today()
    for last, paid, joined in (
        ("Current", today + timedelta(days=100), today),
        ("Lapsing", today - timedelta(days=400), None),
        ("Never", None, None),
    ):
        r = office.post("/api/v1/members", json={"first_name": "Test", "last_name": last})
        assert r.status_code == 201, r.text
        member = db_session.get(Member, uuid.UUID(r.json()["id"]))
        assert member is not None
        member.paid_through, member.first_joined_on = paid, joined
    db_session.flush()

    report = office.get(f"{R}/membership").json()
    assert _figure(report, "Members on the register") == 3
    assert _figure(report, "In good standing") == 1
    assert _figure(report, "Not in good standing") == 2
    assert [r["name"] for r in _section(report, "Joined in this period")["rows"]] == [
        "Test Current"
    ]
    statuses = {r["status"]: r["count"] for r in _section(report, "Members by status")["rows"]}
    assert statuses["Active"] == 1 and statuses["Not yet paid"] == 1

    register = office.get(f"{R}/register").json()
    assert len(register["sections"][0]["rows"]) == 3
    assert office.get(f"{R}/finance").status_code == 403


def test_who_can_see_what(sign_in: SignIn, make_staff: MakeStaff) -> None:
    checkin = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    assert checkin.get(f"{R}/events").status_code == 403
    assert checkin.get(f"{R}/overview").status_code == 403
    website = sign_in(make_staff(SystemRole.WEBSITE_EDITOR))
    assert website.get(f"{R}/membership").status_code == 403

    events = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    overview = events.get(f"{R}/overview").json()
    assert overview["finance"] is None
    management = sign_in(make_staff(SystemRole.MANAGEMENT))
    assert len(management.get(f"{R}/overview").json()["finance"]["income_by_month"]) == 6


# --- Events -------------------------------------------------------------------------------


def _event(client: TestClient, days: float, price: str) -> dict[str, Any]:
    start = utcnow() + timedelta(days=days)
    event: dict[str, Any] = client.post(
        E,
        json={
            "title": "Audit Forum",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=6)).isoformat(),
            "venue_name": "Speke Resort",
            "capacity": 100,
        },
    ).json()
    ticket = client.post(
        f"{E}/{event['id']}/ticket-types",
        json={"name": "Delegate", "audience": "non_member", "price": price},
    )
    assert ticket.status_code == 201, ticket.text
    assert client.post(f"{E}/{event['id']}/publish").status_code == 200
    event["ticket"] = ticket.json()["id"]
    return event


def _register(client: TestClient, event: dict[str, Any], *people: str) -> dict[str, Any]:
    r = client.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Grace Booker",
            "booker_email": "booker@example.com",
            "attendees": [
                {"ticket_type_id": event["ticket"], "full_name": p, "email": f"{p}@example.com"}
                for p in people
            ],
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def test_event_reports(
    sign_in: SignIn, make_staff: MakeStaff, finance: TestClient, db_session: Session
) -> None:
    officer_account = make_staff(SystemRole.EVENTS_OFFICER)
    officer = sign_in(officer_account)
    free = _event(officer, days=0.01, price="0")
    _register(officer, free, "ann", "bob")
    paid = _event(officer, days=0.02, price="100000")
    _register(officer, paid, "carl")

    ann = db_session.scalar(select(Attendee).where(Attendee.full_name == "ann"))
    assert ann is not None
    now = utcnow()
    db_session.add(
        CheckIn(
            id=uuid.uuid4(),
            event_id=ann.event_id,
            attendee_id=ann.id,
            code=ann.ticket_code,
            day=local_today(),
            scanned_at=now,
            received_at=now,
            desk="Main",
            method="scan",
            result="accepted",
            scanned_by_id=officer_account.user.id,
        )
    )
    db_session.flush()

    summary = officer.get(f"{R}/events").json()
    rows = {r["event"]: r for r in _section(summary, "Events")["rows"]}
    assert len(_section(summary, "Events")["rows"]) == 2
    assert _figure(summary, "Confirmed attendees") == 2
    assert _figure(summary, "Checked in") == 1
    assert "paid" not in rows["Audit Forum"]  # no money columns without finance access
    with_money = finance.get(f"{R}/events").json()
    assert Decimal(_section(with_money, "Events")["total"]["expected"]) == 100000

    pack = officer.get(f"{R}/event", params={"event_id": free["id"]}).json()
    assert pack["title"] == "Event report: Audit Forum"
    assert _figure(pack, "Confirmed attendees") == 2
    assert _figure(pack, "Checked in") == 1
    attendees = {r["name"]: r for r in _section(pack, "Attendees")["rows"]}
    assert attendees["ann"]["checked_in"] and not attendees["bob"]["checked_in"]
    assert _section(pack, "Attendance by day")["rows"][0]["count"] == 1

    unpaid = officer.get(f"{R}/event", params={"event_id": paid["id"]}).json()
    owing = _section(unpaid, "Bookings awaiting payment")["rows"]
    assert len(owing) == 1 and Decimal(owing[0]["balance"]) == 100000
    assert officer.get(f"{R}/event").status_code == 422
    assert officer.get(f"{R}/event", params={"event_id": str(uuid.uuid4())}).status_code == 404


def test_every_report_renders_in_every_format(
    sign_in: SignIn, make_staff: MakeStaff, finance: TestClient
) -> None:
    officer = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    event = _event(officer, days=0.01, price="50000")
    _register(officer, event, "dora")
    management = sign_in(make_staff(SystemRole.MANAGEMENT))
    for key in ("membership", "register", "finance", "events", "event", "monthly"):
        for fmt in ("json", "xlsx", "pdf"):
            params = {"format": fmt, "event_id": event["id"]}
            r = management.get(f"{R}/{key}", params=params)
            assert r.status_code == 200, (key, fmt, r.text)
    # Without finance access the monthly pack leaves the money out.
    monthly = officer.get(f"{R}/monthly").json()
    assert not any(s["title"] == "Income by type" for s in monthly["sections"])
