import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.modules.cpd.models import AttendanceCertificate, CpdRecord
from app.modules.events.models import Attendee, CheckIn, Event
from app.modules.identity.models import User, UserType
from app.modules.identity.service import create_session
from app.modules.membership.models import Member
from app.modules.messaging.jobs import send_cpd_reminders
from app.modules.messaging.models import OutboundMessage
from app.modules.notifications.models import MemberNotification
from app.modules.settings.service import get_org, local_today
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

E = "/api/v1/events"
M = "/api/v1/members"
P = "/api/v1/portal"
PDF = b"%PDF-1.4\n% test evidence\n"


@pytest.fixture
def officer(sign_in: SignIn, make_staff: MakeStaff) -> TestClient:
    return sign_in(make_staff(SystemRole.EVENTS_OFFICER, SystemRole.MEMBERSHIP_OFFICER))


@pytest.fixture
def manager(sign_in: SignIn, make_staff: MakeStaff) -> TestClient:
    return sign_in(make_staff(SystemRole.MANAGEMENT))


def _member(client: TestClient, db: Session, email: str, *, good: bool = True) -> Member:
    first = email.split("@", maxsplit=1)[0].title()
    r = client.post(M, json={"first_name": first, "last_name": "Nakato", "email": email})
    assert r.status_code == 201, r.text
    member = db.get_one(Member, r.json()["id"])
    if good:
        member.paid_through = local_today() + timedelta(days=200)
    db.flush()
    return member


def _login(db: Session, settings: Settings, factory: ClientFactory, member: Member) -> TestClient:
    assert member.email
    user = User(email=member.email, full_name=member.full_name, user_type=UserType.MEMBER)
    db.add(user)
    db.flush()
    member.user_id = user.id
    raw, _ = create_session(db, user=user, settings=settings, meta=RequestMeta())
    db.flush()
    client = factory()
    client.cookies.set(settings.session_cookie_name, raw)
    return client


def _event(client: TestClient) -> dict[str, Any]:
    start = utcnow() + timedelta(days=2)
    event: dict[str, Any] = client.post(
        E,
        json={
            "title": "Risk Summit",
            "theme": "Assurance in an uncertain world",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=8)).isoformat(),
            "venue_name": "Speke Resort",
            "cpd_hours": "8",
        },
    ).json()
    free = client.post(
        f"{E}/{event['id']}/ticket-types",
        json={"name": "Guest", "audience": "anyone", "price": "0"},
    )
    paid = client.post(
        f"{E}/{event['id']}/ticket-types",
        json={"name": "Delegate", "audience": "anyone", "price": "250000"},
    )
    assert free.status_code == 201 and paid.status_code == 201, paid.text
    assert client.post(f"{E}/{event['id']}/publish").status_code == 200
    event["free"], event["paid"] = free.json()["id"], paid.json()["id"]
    return event


def _register(
    client: TestClient, event: dict[str, Any], ticket: str, name: str, email: str
) -> None:
    r = client.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": name,
            "booker_email": email,
            "attendees": [{"ticket_type_id": event[ticket], "full_name": name, "email": email}],
        },
    )
    assert r.status_code == 201, r.text


def _check_in(db: Session, name: str, staff_id: uuid.UUID) -> Attendee:
    attendee = db.scalar(select(Attendee).where(Attendee.full_name == name))
    assert attendee is not None
    now = utcnow()
    db.add(
        CheckIn(
            id=uuid.uuid4(),
            event_id=attendee.event_id,
            attendee_id=attendee.id,
            code=attendee.ticket_code,
            day=local_today(),
            scanned_at=now,
            received_at=now,
            desk="Main",
            method="search",
            result="accepted",
            override=attendee.status == "pending_payment",
            scanned_by_id=staff_id,
        )
    )
    db.flush()
    return attendee


def _end(db: Session, event_id: str) -> None:
    event = db.get_one(Event, event_id)
    event.starts_at = utcnow() - timedelta(days=1, hours=8)
    event.ends_at = utcnow() - timedelta(days=1)
    db.flush()


def test_certificates_go_to_paid_attendees_and_credit_cpd(
    officer: TestClient,
    manager: TestClient,
    client: TestClient,
    db_session: Session,
    mailbox: MemoryEmailSender,
) -> None:
    jane = _member(officer, db_session, "jane@example.com")
    event = _event(officer)
    _register(officer, event, "free", "Jane Nakato", "jane@example.com")
    _register(officer, event, "free", "Bob Okello", "bob@example.com")  # never checked in
    _register(officer, event, "paid", "Carl Mugisha", "carl@example.com")  # did not pay
    staff_id = db_session.scalars(select(User.id).where(User.user_type == UserType.STAFF)).first()
    assert staff_id is not None
    _check_in(db_session, "Jane Nakato", staff_id)
    carl = _check_in(db_session, "Carl Mugisha", staff_id)

    # Not before the event has ended.
    assert officer.post(f"{E}/{event['id']}/certificates/issue").status_code == 422

    _end(db_session, event["id"])
    issued = officer.post(f"{E}/{event['id']}/certificates/issue")
    assert issued.status_code == 200, issued.text
    assert issued.json() == {"issued": 1}
    assert officer.post(f"{E}/{event['id']}/certificates/issue").json() == {"issued": 0}

    email = next(m for m in mailbox.outbox if m.category == "event.certificate")
    assert email.to == "jane@example.com"
    assert "8 CPD hours" in email.text
    assert email.attachments[0].content.startswith(b"%PDF")

    listing = officer.get(f"{E}/{event['id']}/certificates").json()
    states = {r["full_name"]: r["state"] for r in listing["rows"]}
    assert states == {"Jane Nakato": "issued", "Carl Mugisha": "awaiting_payment"}

    bell = db_session.scalars(
        select(MemberNotification).where(MemberNotification.member_id == jane.id)
    ).all()
    assert [n.title for n in bell] == ["Your certificate for Risk Summit is ready"]
    assert bell[0].body == "8 CPD hours added to your CPD record."

    cpd = officer.get(f"{M}/{jane.id}/cpd").json()
    assert Decimal(cpd["approved"]) == 8
    assert cpd["records"][0]["source"] == "event"
    # Event hours follow attendance; they cannot be deleted by hand.
    record_id = cpd["records"][0]["id"]
    assert officer.delete(f"/api/v1/cpd/records/{record_id}").status_code == 422

    cert = db_session.scalar(
        select(AttendanceCertificate).where(AttendanceCertificate.member_id == jane.id)
    )
    assert cert is not None and cert.name == "Jane Nakato"
    pdf = officer.get(f"/api/v1/certificates/{cert.id}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    check = client.get(f"/api/v1/public/verify/certificates/{cert.verify_code.lower()}")
    assert check.status_code == 200, check.text
    assert check.json()["name"] == "Jane Nakato" and check.json()["event_title"] == "Risk Summit"
    assert client.get("/api/v1/public/verify/certificates/NOPE123456").status_code == 404

    # Carl was let in without paying: management must clear him.
    url = f"{E}/{event['id']}/attendees/{carl.id}/clear-certificate"
    request = officer.post(url, json={"reason": "Speaker's assistant, fee waived"})
    assert request.status_code == 202, request.text
    assert officer.post(url, json={"reason": "again"}).status_code == 409
    states = {
        r["full_name"]: r["state"]
        for r in officer.get(f"{E}/{event['id']}/certificates").json()["rows"]
    }
    assert states["Carl Mugisha"] == "clearance_requested"
    approved = manager.post(f"/api/v1/approvals/{request.json()['approval_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    carl_cert = db_session.scalar(
        select(AttendanceCertificate).where(AttendanceCertificate.attendee_id == carl.id)
    )
    assert carl_cert is not None and carl_cert.cleared
    queued = db_session.scalars(
        select(OutboundMessage).where(OutboundMessage.category == "event.certificate")
    ).all()
    assert len(queued) == 1


def test_member_submits_cpd_and_staff_review(
    officer: TestClient,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
) -> None:
    get_org(db_session).cpd_annual_target_hours = 20
    member = _member(officer, db_session, "amos@example.com")
    portal = _login(db_session, settings, client_factory, member)

    def submit(title: str, hours: str, content: bytes = PDF) -> Any:
        return portal.post(
            f"{P}/cpd",
            data={
                "title": title,
                "provider": "IIA Global",
                "activity_type": "webinar",
                "activity_date": (local_today() - timedelta(days=3)).isoformat(),
                "hours": hours,
            },
            files={"evidence": ("cert.pdf", content, "application/pdf")},
        )

    assert submit("Data analytics", "4", b"not a pdf").status_code == 422
    first = submit("Data analytics", "4")
    assert first.status_code == 201, first.text
    second = submit("Fraud webinar", "2")
    third = submit("Duplicate entry", "1")

    mine = portal.get(f"{P}/cpd").json()
    assert Decimal(mine["pending"]) == 7 and Decimal(mine["approved"]) == 0
    assert mine["target"] == 20 and Decimal(mine["remaining"]) == 20
    evidence = portal.get(f"{P}/cpd/{first.json()['id']}/evidence")
    assert evidence.status_code == 200 and evidence.content == PDF

    waiting = officer.get("/api/v1/cpd/submissions", params={"status": "pending"}).json()
    assert {s["title"] for s in waiting} == {"Data analytics", "Fraud webinar", "Duplicate entry"}
    ok = officer.post(
        f"/api/v1/cpd/records/{first.json()['id']}/approve",
        json={"hours": "3", "note": "Only 3 hours were CPD-eligible"},
    )
    assert ok.status_code == 200, ok.text
    assert Decimal(ok.json()["hours"]) == 3 and Decimal(ok.json()["hours_claimed"]) == 4
    no = officer.post(
        f"/api/v1/cpd/records/{second.json()['id']}/reject", json={"note": "No evidence of hours"}
    )
    assert no.status_code == 200 and no.json()["status"] == "rejected"
    again = officer.post(f"/api/v1/cpd/records/{second.json()['id']}/approve", json={})
    assert again.status_code == 422

    # Members may withdraw only what is still waiting.
    assert portal.delete(f"{P}/cpd/{first.json()['id']}").status_code == 422
    assert portal.delete(f"{P}/cpd/{third.json()['id']}").status_code == 204

    added = officer.post(
        f"{M}/{member.id}/cpd",
        json={
            "title": "Taught CIA review class",
            "activity_type": "teaching",
            "activity_date": local_today().isoformat(),
            "hours": "5",
        },
    )
    assert added.status_code == 201, added.text
    mine = portal.get(f"{P}/cpd").json()
    assert Decimal(mine["approved"]) == 8 and Decimal(mine["remaining"]) == 12
    assert len(mine["records"]) == 3

    future = officer.post(
        f"{M}/{member.id}/cpd",
        json={
            "title": "Future course",
            "activity_date": (local_today() + timedelta(days=5)).isoformat(),
            "hours": "1",
        },
    )
    assert future.status_code == 422


def test_member_cannot_reach_another_members_cpd(
    officer: TestClient, db_session: Session, settings: Settings, client_factory: ClientFactory
) -> None:
    a = _member(officer, db_session, "a@example.com")
    b = _member(officer, db_session, "b@example.com")
    portal_a = _login(db_session, settings, client_factory, a)
    portal_b = _login(db_session, settings, client_factory, b)
    r = portal_a.post(
        f"{P}/cpd",
        data={"title": "Course", "activity_date": local_today().isoformat(), "hours": "2"},
        files={"evidence": ("e.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 201, r.text
    assert portal_b.get(f"{P}/cpd/{r.json()['id']}/evidence").status_code == 404
    assert portal_b.delete(f"{P}/cpd/{r.json()['id']}").status_code == 404
    assert portal_b.get(f"{P}/cpd").json()["records"] == []


def test_cpd_reminders_and_report(officer: TestClient, db_session: Session) -> None:
    today = local_today()
    behind = _member(officer, db_session, "behind@example.com")
    done = _member(officer, db_session, "done@example.com")
    _member(officer, db_session, "lapsed@example.com", good=False)
    db_session.add(
        CpdRecord(
            member_id=done.id,
            source="manual",
            status="approved",
            title="Annual conference",
            activity_date=today,
            hours=Decimal(40),
        )
    )
    db_session.flush()

    org = get_org(db_session)
    org.cpd_annual_target_hours = 0
    assert send_cpd_reminders(db_session, today=today) == 0  # no target yet
    org.cpd_annual_target_hours = 40
    org.cpd_reminder_month = 1
    assert send_cpd_reminders(db_session, today=today) == 1
    assert send_cpd_reminders(db_session, today=today) == 0  # once a year
    sent = db_session.scalars(
        select(OutboundMessage).where(OutboundMessage.category == "cpd.behind")
    ).all()
    assert [m.to for m in sent] == [behind.email]

    # Before the reminder month nothing goes out.
    org.cpd_reminder_month = 12
    assert send_cpd_reminders(db_session, today=date(today.year + 1, 1, 15)) == 0

    report = officer.get("/api/v1/reports/cpd", params={"year": today.year}).json()
    assert report["title"] == "CPD compliance"
    rows = {r["name"]: r for r in report["sections"][0]["rows"]}
    assert rows["Behind Nakato"]["state"] == "40 to go"
    assert rows["Done Nakato"]["state"] == "Met"
    figures = {f["label"]: f["value"] for f in report["figures"]}
    assert figures["Members in good standing"] == 2
    assert figures["Met the target"] == 1
    xlsx = officer.get("/api/v1/reports/cpd", params={"format": "xlsx"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
