import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.modules.audit.models import AuditEvent
from app.modules.events.models import CheckIn, Registration
from app.modules.events.tickets import normalise_code
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

E = "/api/v1/events"
T = "/api/v1/public/tickets"


@dataclass
class Crew:
    events: TestClient  # events officer: manages, scans, can override
    desk: TestClient  # check-in staff: scans only
    finance: TestClient
    finance2: TestClient
    public: TestClient


@pytest.fixture
def crew(sign_in: SignIn, make_staff: MakeStaff, client_factory: ClientFactory) -> Crew:
    return Crew(
        events=sign_in(make_staff(SystemRole.EVENTS_OFFICER)),
        desk=sign_in(make_staff(SystemRole.CHECKIN_STAFF)),
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        public=client_factory(),
    )


def _iso(hours: float) -> str:
    return (utcnow() + timedelta(hours=hours)).isoformat()


def _event_today(client: TestClient, **extra: Any) -> dict[str, Any]:
    """An in-person event running from an hour ago until tomorrow."""
    body = {
        "title": "Audit Summit",
        "starts_at": _iso(-1),
        "ends_at": _iso(30),
        "venue_name": "Kampala Serena",
        **extra,
    }
    event: dict[str, Any] = client.post(E, json=body).json()
    tickets = {}
    for name, audience, price in (
        ("Guest", "complimentary", "0"),
        ("Non-member", "non_member", "200000"),
    ):
        t = client.post(
            f"{E}/{event['id']}/ticket-types",
            json={"name": name, "audience": audience, "price": price},
        )
        assert t.status_code == 201, t.text
        tickets[audience] = t.json()["id"]
    assert client.post(f"{E}/{event['id']}/publish").status_code == 200, "publish"
    event["tickets"] = tickets
    return event


def _register(
    client: TestClient, event: dict[str, Any], audience: str, *people: tuple[str, str | None]
) -> dict[str, Any]:
    r = client.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Booker Person",
            "booker_email": "booker@example.com",
            "attendees": [
                {"ticket_type_id": event["tickets"][audience], "full_name": name, "email": email}
                for name, email in people
            ],
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _scan(code: str | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "code": code,
        "scanned_at": utcnow().isoformat(),
        "desk": "Desk 1",
        **extra,
    }


def _sync(client: TestClient, event: dict[str, Any], *scans: dict[str, Any], **extra: Any) -> Any:
    r = client.post(f"{E}/{event['id']}/checkin/sync", json={"scans": list(scans), **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _pay(crew: Crew, invoice_number: str) -> None:
    invoice = crew.finance.get("/api/v1/billing/invoices", params={"q": invoice_number}).json()[
        "items"
    ][0]
    payment = crew.finance.post(
        "/api/v1/billing/payments",
        json={
            "method": "mtn_mobile_money",
            "amount": invoice["total"],
            "received_on": date.today().isoformat(),
            "external_reference": f"MP-{invoice_number}",
            "allocations": [{"invoice_id": invoice["id"], "amount": invoice["total"]}],
        },
    ).json()
    r = crew.finance2.post(f"/api/v1/billing/payments/{payment['id']}/confirm")
    assert r.status_code == 200, r.text


# --- Ticket codes ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ABCDEFGHJK", "ABCDEFGHJK"),
        ("abcde-fghjk", "ABCDEFGHJK"),
        (" ABCDE FGHJK ", "ABCDEFGHJK"),
        ("https://iia.example.org/t/ABCDEFGHJK", "ABCDEFGHJK"),
        ("https://iia.example.org/t/ABCDEFGHJK/", "ABCDEFGHJK"),
        ("ABCDEFGHJ", None),  # too short
        ("ABCDEFGHJ0", None),  # 0 is not in the alphabet
        ("", None),
    ],
)
def test_normalise_code(raw: str, expected: str | None) -> None:
    assert normalise_code(raw) == expected


# --- Tickets -------------------------------------------------------------------------


def test_free_booking_emails_tickets(crew: Crew, mailbox: MemoryEmailSender) -> None:
    event = _event_today(crew.events)
    reg = _register(
        crew.events,
        event,
        "complimentary",
        ("Guest One", "booker@example.com"),
        ("Guest Two", "two@example.com"),
        ("Guest Three", None),
    )
    assert reg["status"] == "confirmed"
    assert reg["tickets_sent_at"] is not None
    to_booker = next(m for m in mailbox.outbox if m.to == "booker@example.com")
    assert to_booker.subject.startswith("Your tickets")
    assert to_booker.attachments[0].content.startswith(b"%PDF")
    for a in reg["attendees"]:
        assert f"/t/{a['ticket_code']}" in to_booker.text
    to_two = next(m for m in mailbox.outbox if m.to == "two@example.com")
    assert to_two.subject.startswith("Your ticket:")
    assert len(mailbox.outbox) == 2  # the booker's copy covers the guest without an email


def test_payment_sends_tickets(crew: Crew, mailbox: MemoryEmailSender) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "non_member", ("Paying Guest", "payer@example.com"))
    assert reg["status"] == "pending_payment"
    assert not any(m.subject.startswith("Your ticket") for m in mailbox.outbox)
    code = reg["attendees"][0]["ticket_code"]
    assert crew.public.get(f"{T}/{code}/qr.svg").status_code == 404  # not valid until paid

    _pay(crew, reg["invoice_number"])
    assert any(
        m.to == "payer@example.com" and m.subject.startswith("Your ticket") for m in mailbox.outbox
    )
    reg = crew.events.get(f"/api/v1/registrations/{reg['id']}").json()
    assert reg["status"] == "confirmed"
    assert reg["tickets_sent_at"] is not None


def test_public_ticket_page(crew: Crew) -> None:
    event = _event_today(crew.events, online_url="https://meet.example.com/x")
    reg = _register(crew.events, event, "complimentary", ("Ticket Holder", None))
    code = reg["attendees"][0]["ticket_code"]

    page = crew.public.get(f"{T}/{code[:5]}-{code[5:]}")
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["attendee_name"] == "Ticket Holder"
    assert body["status"] == "confirmed"
    assert body["display_code"] == f"{code[:5]}-{code[5:]}"
    assert "email" not in body

    qr = crew.public.get(f"{T}/{code}/qr.svg")
    assert qr.status_code == 200
    assert qr.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in qr.content
    assert crew.public.get(f"{T}/{code}/ticket.pdf").content.startswith(b"%PDF")
    assert crew.public.get(f"{T}/ZZZZZZZZZZ").status_code == 404
    assert crew.public.get(f"{T}/not-a-code").status_code == 404


def test_resend_and_bulk_send(crew: Crew, mailbox: MemoryEmailSender, db_session: Session) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Guest", None))
    mailbox.outbox.clear()

    resend = crew.events.post(f"/api/v1/registrations/{reg['id']}/send-tickets")
    assert resend.json() == {"registrations": 1, "emails": 1}
    assert crew.desk.post(f"/api/v1/registrations/{reg['id']}/send-tickets").status_code == 403

    assert crew.events.post(f"{E}/{event['id']}/send-tickets").json()["registrations"] == 0
    registration = db_session.get_one(Registration, uuid.UUID(reg["id"]))
    registration.tickets_sent_at = None
    db_session.flush()
    assert crew.events.post(f"{E}/{event['id']}/send-tickets").json() == {
        "registrations": 1,
        "emails": 1,
    }

    pending = _register(crew.events, event, "non_member", ("Unpaid", None))
    r = crew.events.post(f"/api/v1/registrations/{pending['id']}/send-tickets")
    assert r.status_code == 422


def test_badges_and_ticket_pdfs(crew: Crew) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", *[(f"Guest {n}", None) for n in range(10)])
    badges = crew.desk.get(f"{E}/{event['id']}/badges.pdf")
    assert badges.status_code == 200
    assert badges.content.startswith(b"%PDF")
    one = crew.desk.get(
        f"{E}/{event['id']}/badges.pdf", params={"attendee_id": reg["attendees"][0]["id"]}
    )
    assert one.content.startswith(b"%PDF")
    pdf = crew.events.get(f"/api/v1/registrations/{reg['id']}/tickets.pdf")
    assert pdf.content.startswith(b"%PDF")


# --- Check-in --------------------------------------------------------------------


def test_checkin_events_list(crew: Crew) -> None:
    event = _event_today(crew.events)
    _event_today(crew.events, title="Online Webinar", mode="online")
    listed = crew.desk.get("/api/v1/checkin/events").json()
    assert [e["title"] for e in listed] == ["Audit Summit"]
    assert listed[0]["id"] == event["id"]
    assert listed[0]["is_today"] is True


def test_manifest_for_offline_desks(crew: Crew) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Manifest Person", "m@example.com"))
    manifest = crew.desk.get(f"{E}/{event['id']}/checkin/manifest")
    assert manifest.status_code == 200, manifest.text
    data = manifest.json()
    assert data["can_override"] is False
    assert data["attendees"][0]["code"] == reg["attendees"][0]["ticket_code"]
    assert data["attendees"][0]["reference"] == reg["reference"]
    assert len(data["days"]) >= 2
    assert crew.events.get(f"{E}/{event['id']}/checkin/manifest").json()["can_override"] is True


def test_scan_accept_duplicate_and_resend(crew: Crew, db_session: Session) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Scan Me", None))
    code = reg["attendees"][0]["ticket_code"]

    first = _scan(f"https://iia.example.org/t/{code}")
    out = _sync(crew.desk, event, first)["results"][0]
    assert out["result"] == "accepted"
    assert out["attendee_name"] == "Scan Me"
    assert out["message"] == "Welcome, Scan Me."

    # The desk lost the reply and sends the same scan again: stored once, same verdict.
    again = _sync(crew.desk, event, first)["results"][0]
    assert again["result"] == "accepted"
    count = db_session.scalars(select(CheckIn).where(CheckIn.id == uuid.UUID(first["id"]))).all()
    assert len(count) == 1

    dup = _sync(crew.desk, event, _scan(code, desk="Desk 2"))["results"][0]
    assert dup["result"] == "duplicate"
    assert dup["message"].startswith("Already checked in at")
    assert "Desk 1" in dup["message"]

    stats = crew.desk.get(f"{E}/{event['id']}/checkin/stats").json()
    assert stats["checked_in"] == 1
    assert stats["expected"] == 1
    assert stats["duplicates"] == 1
    assert stats["by_desk"] == [{"desk": "Desk 1", "checked_in": 1}]
    assert stats["recent"][0]["result"] == "duplicate"


def test_rejections_and_override(crew: Crew, db_session: Session) -> None:
    event = _event_today(crew.events)
    other = _event_today(crew.events, title="Another Event")
    unpaid = _register(crew.events, event, "non_member", ("Not Paid", None))
    elsewhere = _register(crew.events, other, "complimentary", ("Wrong Event", None))
    unpaid_code = unpaid["attendees"][0]["ticket_code"]

    results = _sync(
        crew.desk,
        event,
        _scan("ZZZZZZZZZZ"),
        _scan("hello world"),
        _scan(elsewhere["attendees"][0]["ticket_code"]),
        _scan(unpaid_code),
        _scan(unpaid_code, override=True),  # desk staff can't override
        _scan(unpaid_code, scanned_at=(utcnow() - timedelta(days=10)).isoformat()),
    )["results"]
    assert [(r["result"], r["reason"]) for r in results] == [
        ("rejected", "unknown_ticket"),
        ("rejected", "unknown_ticket"),
        ("rejected", "other_event"),
        ("rejected", "payment_pending"),
        ("rejected", "payment_pending"),
        ("rejected", "not_event_day"),
    ]
    assert "help desk" in results[3]["message"]

    admitted = _sync(crew.events, event, _scan(unpaid_code, override=True))["results"][0]
    assert admitted["result"] == "accepted"
    assert admitted["override"] is True
    stats = crew.events.get(f"{E}/{event['id']}/checkin/stats").json()
    assert (stats["checked_in"], stats["expected"]) == (1, 1)  # the override counts as expected
    logged = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "events.checkin_override")
    ).all()
    assert len(logged) == 1


def test_cancelled_ticket_is_turned_away(crew: Crew) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Cancelled Person", None))
    crew.events.post(f"/api/v1/registrations/{reg['id']}/cancel", json={"reason": "Not coming"})
    out = _sync(crew.desk, event, _scan(reg["attendees"][0]["ticket_code"]))["results"][0]
    assert (out["result"], out["reason"]) == ("rejected", "cancelled")


def test_search_checkin_and_session_attendance(crew: Crew) -> None:
    event = _event_today(crew.events)
    session = crew.events.post(
        f"{E}/{event['id']}/sessions",
        json={"title": "Keynote", "starts_at": _iso(0), "ends_at": _iso(1)},
    ).json()
    reg = _register(crew.events, event, "complimentary", ("Session Goer", None), ("Absent", None))
    goer = reg["attendees"][0]

    day = _sync(crew.desk, event, _scan(attendee_id=goer["id"], method="search"))["results"][0]
    assert day["result"] == "accepted"
    keynote = _sync(crew.desk, event, _scan(goer["ticket_code"], session_id=session["id"]))
    assert keynote["results"][0]["result"] == "accepted"  # sessions count separately from the day
    again = _sync(crew.desk, event, _scan(goer["ticket_code"], session_id=session["id"]))
    assert again["results"][0]["result"] == "duplicate"
    bogus = _sync(crew.desk, event, _scan(goer["ticket_code"], session_id=str(uuid.uuid4())))
    assert bogus["results"][0]["reason"] == "unknown_session"

    stats = crew.desk.get(
        f"{E}/{event['id']}/checkin/stats", params={"session_id": session["id"]}
    ).json()
    assert stats["checked_in"] == 1
    assert stats["by_session"][0]["checked_in"] == 1

    rows = {r["name"]: r for r in crew.events.get(f"{E}/{event['id']}/attendance").json()}
    assert len(rows["Session Goer"]["days"]) == 1
    assert rows["Session Goer"]["sessions"] == ["Keynote"]
    assert rows["Absent"]["days"] == []
    csv_text = crew.events.get(f"{E}/{event['id']}/attendance.csv").text
    assert "Session Goer" in csv_text
    assert "Keynote" in csv_text

    removed = crew.events.delete(f"{E}/{event['id']}/sessions/{session['id']}")
    assert removed.status_code == 422


def test_other_desks_checkins_come_back_on_sync(
    crew: Crew, sign_in: SignIn, make_staff: MakeStaff
) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Seen Elsewhere", None))
    cursor = crew.desk.get(f"{E}/{event['id']}/checkin/manifest").json()["cursor"]

    desk2 = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    _sync(desk2, event, _scan(reg["attendees"][0]["ticket_code"], desk="Desk 2"))

    news = _sync(crew.desk, event, since=cursor)
    assert [c["attendee_id"] for c in news["checkins"]] == [reg["attendees"][0]["id"]]
    assert news["checkins"][0]["desk"] == "Desk 2"
    assert news["checkins"][0]["active"] is True


def test_undo_checkin(crew: Crew) -> None:
    event = _event_today(crew.events)
    reg = _register(crew.events, event, "complimentary", ("Wrong Person", None))
    code = reg["attendees"][0]["ticket_code"]
    checkin = _sync(crew.desk, event, _scan(code))["results"][0]

    url = f"{E}/{event['id']}/checkins/{checkin['id']}/undo"
    assert crew.desk.post(url, json={"reason": "Scanned the wrong ticket"}).status_code == 403
    undone = crew.events.post(url, json={"reason": "Scanned the wrong ticket"})
    assert undone.status_code == 200, undone.text
    assert undone.json()["active"] is False
    assert crew.events.post(url, json={"reason": "again"}).status_code == 409
    assert crew.desk.get(f"{E}/{event['id']}/checkin/stats").json()["checked_in"] == 0

    redo = _sync(crew.desk, event, _scan(code))["results"][0]
    assert redo["result"] == "accepted"


def test_scanning_needs_permission(crew: Crew) -> None:
    event = _event_today(crew.events)
    finance = crew.finance
    assert finance.get(f"{E}/{event['id']}/checkin/manifest").status_code == 403
    r = finance.post(f"{E}/{event['id']}/checkin/sync", json={"scans": []})
    assert r.status_code == 403
    assert crew.desk.get(f"{E}/{event['id']}/attendance").status_code == 403
