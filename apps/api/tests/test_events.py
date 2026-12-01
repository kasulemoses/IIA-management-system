from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.modules.membership.member_service import add_paid_period
from app.modules.membership.models import Member, PeriodSource
from app.modules.settings.service import local_today, membership_year_for
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

E = "/api/v1/events"
P = "/api/v1/public/events"


@dataclass
class Team:
    events: TestClient
    finance: TestClient
    finance2: TestClient
    manager: TestClient
    public: TestClient


@pytest.fixture
def team(sign_in: SignIn, make_staff: MakeStaff, client_factory: ClientFactory) -> Team:
    return Team(
        events=sign_in(make_staff(SystemRole.EVENTS_OFFICER)),
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        manager=sign_in(make_staff(SystemRole.MANAGEMENT)),
        public=client_factory(),
    )


def _iso(days: float) -> str:
    return (utcnow() + timedelta(days=days)).isoformat()


def _make_event(client: TestClient, publish: bool = True, **extra: Any) -> dict[str, Any]:
    body = {
        "title": "Annual Internal Audit Conference",
        "starts_at": _iso(60),
        "ends_at": _iso(62),
        "venue_name": "Speke Resort Munyonyo",
        "online_url": "https://meet.example.com/secret-room",
        "cpd_hours": "16",
        **extra,
    }
    event = client.post(E, json=body)
    assert event.status_code == 201, event.text
    eid = event.json()["id"]
    tickets = {}
    for name, audience, price in (
        ("Member", "member", "1500000"),
        ("Non-member", "non_member", "1600000"),
        ("Speaker / guest", "complimentary", "0"),
    ):
        t = client.post(
            f"{E}/{eid}/ticket-types", json={"name": name, "audience": audience, "price": price}
        )
        assert t.status_code == 201, t.text
        tickets[audience] = t.json()["id"]
    if publish:
        assert client.post(f"{E}/{eid}/publish").status_code == 200
    result: dict[str, Any] = client.get(f"{E}/{eid}").json()
    result["tickets"] = tickets
    return result


def _attendee(ticket: str, name: str = "Jane Nakato", **extra: Any) -> dict[str, Any]:
    return {"ticket_type_id": ticket, "full_name": name, **extra}


def _book(
    client: TestClient, event: dict[str, Any], attendees: list[dict[str, Any]], **extra: Any
) -> Any:
    return client.post(
        f"{P}/{event['slug']}/registrations",
        json={
            "booker_name": "Jane Nakato",
            "booker_email": "jane@example.com",
            "attendees": attendees,
            **extra,
        },
    )


@pytest.fixture
def good_member(db_session: Session) -> Member:
    member = Member(
        first_name="Paid",
        last_name="Member",
        full_name="Paid Member",
        email="paid@example.com",
        iia_global_id="IIA-777",
    )
    db_session.add(member)
    db_session.flush()
    add_paid_period(
        db_session,
        member=member,
        year=membership_year_for(local_today(), 6),
        source=PeriodSource.IMPORT,
        actor=None,
    )
    db_session.flush()
    return member


@pytest.fixture
def lapsed_member(db_session: Session) -> Member:
    member = Member(
        first_name="Old", last_name="Member", full_name="Old Member", email="old@example.com"
    )
    db_session.add(member)
    db_session.flush()
    add_paid_period(
        db_session,
        member=member,
        year=membership_year_for(date(2020, 7, 1), 6),
        source=PeriodSource.IMPORT,
        actor=None,
    )
    db_session.flush()
    return member


# --- Setting up events -------------------------------------------------------------


def test_publish_needs_a_sellable_ticket(team: Team) -> None:
    event = team.events.post(
        E, json={"title": "Board Workshop", "starts_at": _iso(10), "ends_at": _iso(11)}
    ).json()
    assert event["status"] == "draft"
    assert event["slug"].startswith("board-workshop")
    assert team.events.post(f"{E}/{event['id']}/publish").status_code == 422
    team.events.post(
        f"{E}/{event['id']}/ticket-types",
        json={"name": "Guest", "audience": "complimentary", "price": "0"},
    )
    assert (
        team.events.post(f"{E}/{event['id']}/publish").status_code == 422
    )  # complimentary doesn't count


def test_drafts_are_not_public(team: Team) -> None:
    event = _make_event(team.events, publish=False)
    assert team.public.get(f"{P}/{event['slug']}").status_code == 404
    assert team.public.get(P).json() == []


def test_public_page_hides_private_details(team: Team) -> None:
    event = _make_event(team.events)
    listed = team.public.get(P).json()
    assert listed[0]["slug"] == event["slug"]
    assert listed[0]["from_price"] == "1500000.00"
    detail = team.public.get(f"{P}/{event['slug']}").json()
    assert "online_url" not in detail
    assert {t["audience"] for t in detail["tickets"]} == {
        "member",
        "non_member",
    }  # no complimentary
    assert detail["registration_open"] is True


def test_unlisted_event_is_reachable_by_link_only(team: Team) -> None:
    event = _make_event(team.events, visibility="unlisted")
    assert team.public.get(P).json() == []
    assert team.public.get(f"{P}/{event['slug']}").status_code == 200


def test_end_must_follow_start(team: Team) -> None:
    response = team.events.post(
        E, json={"title": "Backwards", "starts_at": _iso(5), "ends_at": _iso(4)}
    )
    assert response.status_code == 422


def test_only_event_managers_can_create(sign_in: SignIn, make_staff: MakeStaff) -> None:
    membership = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    assert membership.get(E).status_code == 200  # can view
    assert (
        membership.post(
            E, json={"title": "X event", "starts_at": _iso(5), "ends_at": _iso(6)}
        ).status_code
        == 403
    )


# --- Registering -----------------------------------------------------------------


def test_non_member_registration_creates_invoice(team: Team, mailbox: MemoryEmailSender) -> None:
    event = _make_event(team.events)
    response = _book(
        team.public, event, [_attendee(event["tickets"]["non_member"], email="jane@example.com")]
    )
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["status"] == "pending_payment"
    assert booking["reference"].startswith("REG-")
    assert booking["total"] == "1600000.00"
    assert booking["invoice_number"].startswith("INV-")
    assert len(booking["attendees"][0]["ticket_code"]) == 10

    subjects = [m.subject for m in mailbox.outbox]
    assert any(s.startswith("Invoice ") for s in subjects)
    assert any(s.startswith(f"Registration {booking['reference']}") for s in subjects)

    status = team.public.get(
        f"/api/v1/public/registrations/{booking['reference']}", params={"email": "jane@example.com"}
    )
    assert status.json()["status"] == "pending_payment"
    wrong = team.public.get(
        f"/api/v1/public/registrations/{booking['reference']}", params={"email": "x@example.com"}
    )
    assert wrong.status_code == 404


def test_member_price_needs_good_standing(
    team: Team, good_member: Member, lapsed_member: Member
) -> None:
    event = _make_event(team.events)
    member_ticket = event["tickets"]["member"]

    unknown = _book(team.public, event, [_attendee(member_ticket, email="stranger@example.com")])
    assert unknown.status_code == 422
    assert "couldn't find" in unknown.json()["error"]["message"]

    lapsed = _book(team.public, event, [_attendee(member_ticket, email="old@example.com")])
    assert lapsed.status_code == 422
    assert "good standing" in lapsed.json()["error"]["message"]

    ok = _book(team.public, event, [_attendee(member_ticket, membership_ref="IIA-777")])
    assert ok.status_code == 201
    assert ok.json()["total"] == "1500000.00"
    assert ok.json()["attendees"][0]["is_member"] is True

    check = team.public.post(
        f"{P}/{event['slug']}/member-check", json={"email": "paid@example.com"}
    ).json()
    assert check["eligible"] is True


def test_group_booking_billed_to_organisation(team: Team, good_member: Member) -> None:
    event = _make_event(team.events)
    t = event["tickets"]
    response = _book(
        team.public,
        event,
        [
            _attendee(t["member"], "Paid Member", email="paid@example.com"),
            _attendee(t["non_member"], "Guest One", email="g1@example.com"),
            _attendee(t["non_member"], "Guest Two", email="g2@example.com"),
        ],
        bill_to_name="Bank of Uganda",
        bill_to_email="accounts@bou.example",
        bill_to_tin="1000999",
        purchase_order="LPO-55",
    )
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["total"] == "4700000.00"
    invoices = team.finance.get(
        "/api/v1/billing/invoices", params={"q": booking["invoice_number"]}
    ).json()
    invoice = team.finance.get(f"/api/v1/billing/invoices/{invoices['items'][0]['id']}").json()
    assert invoice["customer_name"] == "Bank of Uganda"
    assert invoice["customer_reference"] == "LPO-55"
    quantities = sorted(line["quantity"] for line in invoice["lines"])
    assert quantities == ["1.00", "2.00"]


def test_payment_confirms_and_void_cancels(team: Team) -> None:
    event = _make_event(team.events)
    booking = _book(
        team.public, event, [_attendee(event["tickets"]["non_member"], email="pay@example.com")]
    ).json()
    invoice = team.finance.get(
        "/api/v1/billing/invoices", params={"q": booking["invoice_number"]}
    ).json()["items"][0]

    payment = team.finance.post(
        "/api/v1/billing/payments",
        json={
            "method": "mtn_mobile_money",
            "amount": invoice["total"],
            "received_on": date.today().isoformat(),
            "external_reference": "MP-EVT-1",
            "allocations": [{"invoice_id": invoice["id"], "amount": invoice["total"]}],
        },
    ).json()
    team.finance2.post(f"/api/v1/billing/payments/{payment['id']}/confirm")
    regs = team.events.get(f"{E}/{event['id']}/registrations").json()["items"]
    assert regs[0]["status"] == "confirmed"
    assert regs[0]["attendees"][0]["status"] == "confirmed"

    second = _book(
        team.public,
        event,
        [_attendee(event["tickets"]["non_member"], "Second", email="second@example.com")],
    ).json()
    invoice2 = team.finance.get(
        "/api/v1/billing/invoices", params={"q": second["invoice_number"]}
    ).json()["items"][0]
    approval = team.finance.post(
        f"/api/v1/billing/invoices/{invoice2['id']}/void", json={"reason": "No-show booking"}
    ).json()
    team.manager.post(f"/api/v1/approvals/{approval['approval']['id']}/approve", json={})
    regs = {
        r["reference"]: r
        for r in team.events.get(f"{E}/{event['id']}/registrations").json()["items"]
    }
    assert regs[second["reference"]]["status"] == "cancelled"
    assert team.events.get(f"{E}/{event['id']}").json()["stats"]["places_taken"] == 1


def test_capacity_limits(team: Team) -> None:
    event = _make_event(team.events, capacity=2)
    t = event["tickets"]["non_member"]
    too_many = _book(
        team.public, event, [_attendee(t, f"P{i}", email=f"p{i}@example.com") for i in range(3)]
    )
    assert too_many.status_code == 422
    assert "Only 2 places left" in too_many.json()["error"]["message"]
    assert (
        _book(
            team.public,
            event,
            [
                _attendee(t, "Person A", email="a@example.com"),
                _attendee(t, "Person B", email="b@example.com"),
            ],
        ).status_code
        == 201
    )
    full = _book(team.public, event, [_attendee(t, "Person C", email="c@example.com")])
    assert full.json()["error"]["message"] == "This event is full."
    assert team.public.get(f"{P}/{event['slug']}").json()["registration_open"] is False


def test_ticket_type_capacity(team: Team) -> None:
    event = _make_event(team.events)
    early = team.events.post(
        f"{E}/{event['id']}/ticket-types",
        json={
            "name": "Early bird",
            "audience": "non_member",
            "price": "1200000",
            "capacity": 1,
            "sales_end_at": _iso(30),
        },
    ).json()
    assert (
        _book(
            team.public, event, [_attendee(early["id"], "Person A", email="a@example.com")]
        ).status_code
        == 201
    )
    sold_out = _book(
        team.public, event, [_attendee(early["id"], "Person B", email="b@example.com")]
    )
    assert sold_out.json()["error"]["message"] == "Early bird is sold out."


def test_same_person_cannot_register_twice(team: Team) -> None:
    event = _make_event(team.events)
    t = event["tickets"]["non_member"]
    assert _book(team.public, event, [_attendee(t, email="once@example.com")]).status_code == 201
    assert _book(team.public, event, [_attendee(t, email="ONCE@example.com")]).status_code == 409


def test_deadline_closes_registration(team: Team) -> None:
    event = _make_event(team.events, registration_closes_at=_iso(1))
    team.events.patch(f"{E}/{event['id']}", json={"registration_closes_at": _iso(-1)})
    response = _book(
        team.public, event, [_attendee(event["tickets"]["non_member"], email="late@example.com")]
    )
    assert response.status_code == 422
    assert "deadline" in response.json()["error"]["message"]


def test_free_event_is_confirmed_at_once(team: Team) -> None:
    event = team.events.post(
        E,
        json={
            "title": "Webinar: Risk 101",
            "starts_at": _iso(5),
            "ends_at": _iso(5.1),
            "mode": "online",
        },
    ).json()
    ticket = team.events.post(
        f"{E}/{event['id']}/ticket-types", json={"name": "Free", "audience": "anyone", "price": "0"}
    ).json()
    team.events.post(f"{E}/{event['id']}/publish")
    booking = _book(team.public, event, [_attendee(ticket["id"], email="free@example.com")]).json()
    assert booking["status"] == "confirmed"
    assert booking["invoice_number"] is None


def test_complimentary_tickets_are_staff_only(team: Team) -> None:
    event = _make_event(team.events)
    comp = event["tickets"]["complimentary"]
    assert (
        _book(team.public, event, [_attendee(comp, email="sneaky@example.com")]).status_code == 422
    )
    staff = team.events.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Events Office",
            "booker_email": "events@iia-uganda.org",
            "attendees": [_attendee(comp, "Keynote Speaker", email="speaker@example.com")],
            "notes": "Keynote speaker",
        },
    )
    assert staff.status_code == 201, staff.text
    assert staff.json()["status"] == "confirmed"
    assert staff.json()["source"] == "staff"


def test_ticket_price_is_locked_once_sold(team: Team) -> None:
    event = _make_event(team.events)
    t = event["tickets"]["non_member"]
    _book(team.public, event, [_attendee(t, email="bought@example.com")])
    assert (
        team.events.patch(f"{E}/{event['id']}/ticket-types/{t}", json={"price": "1"}).status_code
        == 422
    )
    assert team.events.delete(f"{E}/{event['id']}/ticket-types/{t}").status_code == 422
    assert (
        team.events.patch(
            f"{E}/{event['id']}/ticket-types/{t}", json={"is_active": False}
        ).status_code
        == 200
    )


def test_cancelling_registrations(team: Team) -> None:
    event = _make_event(team.events)
    paid = _book(
        team.public, event, [_attendee(event["tickets"]["non_member"], email="inv@example.com")]
    ).json()
    regs = {
        r["reference"]: r
        for r in team.events.get(f"{E}/{event['id']}/registrations").json()["items"]
    }
    blocked = team.events.post(
        f"/api/v1/registrations/{regs[paid['reference']]['id']}/cancel", json={"reason": "Asked to"}
    )
    assert blocked.status_code == 422
    assert "void" in blocked.json()["error"]["message"]

    comp = team.events.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Office",
            "booker_email": "o@example.com",
            "attendees": [
                _attendee(event["tickets"]["complimentary"], "Guest", email="guest@example.com")
            ],
        },
    ).json()
    cancelled = team.events.post(
        f"/api/v1/registrations/{comp['id']}/cancel", json={"reason": "Not coming"}
    )
    assert cancelled.json()["status"] == "cancelled"


def test_programme_and_export(team: Team) -> None:
    event = _make_event(team.events)
    session = team.events.post(
        f"{E}/{event['id']}/sessions",
        json={
            "title": "Opening keynote",
            "starts_at": _iso(60),
            "ends_at": _iso(60.05),
            "speakers": "Dr A. Speaker",
        },
    )
    assert session.status_code == 201
    team.events.post(
        f"{E}/{event['id']}/speakers", json={"name": "Dr A. Speaker", "role": "Keynote"}
    )
    team.events.post(f"{E}/{event['id']}/sponsors", json={"name": "Big Bank", "tier": "Platinum"})
    detail = team.public.get(f"{P}/{event['slug']}").json()
    assert detail["sessions"][0]["title"] == "Opening keynote"
    assert detail["speakers"][0]["name"] == "Dr A. Speaker"
    assert detail["sponsors"][0]["tier"] == "Platinum"

    _book(
        team.public,
        event,
        [
            _attendee(
                event["tickets"]["non_member"],
                "Csv Person",
                email="csv@example.com",
                dietary_needs="Vegetarian",
            )
        ],
    )
    export = team.events.get(f"{E}/{event['id']}/attendees.csv")
    text = export.content.decode("utf-8-sig")
    assert "Csv Person" in text
    assert "Vegetarian" in text
    assert "Awaiting payment" in text


def test_cancelled_event_stops_registration(team: Team) -> None:
    event = _make_event(team.events)
    team.events.post(f"{E}/{event['id']}/cancel", json={"reason": "Venue unavailable"})
    response = _book(
        team.public, event, [_attendee(event["tickets"]["non_member"], email="x@example.com")]
    )
    assert response.json()["error"]["message"] == "This event has been cancelled."
