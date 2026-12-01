from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.modules.identity.models import User, UserType
from app.modules.identity.service import create_session
from app.modules.membership.models import Member, MembershipCategory
from app.modules.settings.service import get_org
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, MakeStaff, SignIn

M = "/api/v1/members"
P = "/api/v1/portal"
E = "/api/v1/events"


@dataclass
class Team:
    membership: TestClient  # membership + finance officer
    finance: TestClient
    finance2: TestClient
    events: TestClient
    manager: TestClient  # management: publishes notices, answers support
    public: TestClient


@pytest.fixture
def team(
    sign_in: SignIn, make_staff: MakeStaff, client_factory: ClientFactory, db_session: Session
) -> Team:
    get_org(db_session).email = "secretariat@iia.test"
    return Team(
        membership=sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER, SystemRole.FINANCE_OFFICER)),
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        events=sign_in(make_staff(SystemRole.EVENTS_OFFICER)),
        manager=sign_in(make_staff(SystemRole.MANAGEMENT)),
        public=client_factory(),
    )


@pytest.fixture
def professional(db_session: Session) -> MembershipCategory:
    category = db_session.scalar(
        select(MembershipCategory).where(MembershipCategory.code == "PROFESSIONAL")
    )
    assert category is not None
    return category


def _member(client: TestClient, **extra: Any) -> dict[str, Any]:
    body = {"first_name": "Jane", "last_name": "Nakato", "email": "jane@example.com", **extra}
    r = client.post(M, json=body)
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


MemberLogin = Any


@pytest.fixture
def member_login(
    db_session: Session, settings: Settings, client_factory: ClientFactory
) -> MemberLogin:
    """A signed-in portal client for a member record (skips the activation email)."""

    def make(member_id: str) -> TestClient:
        member = db_session.get_one(Member, member_id)
        assert member.email
        user = User(email=member.email, full_name=member.full_name, user_type=UserType.MEMBER)
        db_session.add(user)
        db_session.flush()
        member.user_id = user.id
        raw, _ = create_session(db_session, user=user, settings=settings, meta=RequestMeta())
        db_session.flush()
        c = client_factory()
        c.cookies.set(settings.session_cookie_name, raw)
        return c

    return make


def _token(mail: MemoryEmailSender) -> str:
    link = next(line for line in mail.outbox[-1].text.splitlines() if "/activate?token=" in line)
    return parse_qs(urlparse(link.strip()).query)["token"][0]


def _pay(team: Team, invoice: dict[str, Any], ref: str) -> dict[str, Any]:
    payment: dict[str, Any] = team.finance.post(
        "/api/v1/billing/payments",
        json={
            "method": "bank_transfer",
            "amount": invoice["total"],
            "received_on": date.today().isoformat(),
            "external_reference": ref,
            "allocations": [{"invoice_id": invoice["id"], "amount": invoice["total"]}],
        },
    ).json()
    r = team.finance2.post(f"/api/v1/billing/payments/{payment['id']}/confirm")
    assert r.status_code == 200, r.text
    return payment


# --- Activation and sign-in ---------------------------------------------------------------


def test_member_activates_and_signs_in(
    team: Team, mailbox: MemoryEmailSender, client_factory: ClientFactory
) -> None:
    member = _member(team.membership)
    assert team.membership.get(f"{M}/{member['id']}").json()["portal_access"] == "none"

    # Unknown addresses get the same answer and no email.
    r = team.public.post("/api/v1/auth/member-activation", json={"email": "nobody@example.com"})
    assert r.status_code == 202
    assert mailbox.outbox == []

    r = team.public.post("/api/v1/auth/member-activation", json={"email": "JANE@example.com"})
    assert r.status_code == 202
    assert mailbox.outbox[-1].to == "jane@example.com"
    assert team.membership.get(f"{M}/{member['id']}").json()["portal_access"] == "invited"

    token = _token(mailbox)
    r = team.public.post(
        "/api/v1/auth/invitations/accept", json={"token": token, "password": DEFAULT_PASSWORD}
    )
    assert r.status_code == 204, r.text

    browser = client_factory()
    me = browser.post(
        "/api/v1/auth/login", json={"email": "jane@example.com", "password": DEFAULT_PASSWORD}
    ).json()
    assert me["user"]["user_type"] == "member"
    assert me["session_state"] == "active"  # members don't need two-step verification

    r = browser.get(f"{P}/overview")
    assert r.status_code == 200, r.text
    overview = r.json()
    assert overview["first_name"] == "Jane"
    assert overview["standing"]["status"] == "never_paid"

    # Members never reach staff routes, even ones open to any staff member.
    assert browser.get(M).status_code == 403
    assert browser.get("/api/v1/settings/organisation").status_code == 403
    assert browser.get("/api/v1/approvals").status_code == 403
    # ...and staff don't get a portal.
    assert team.membership.get(f"{P}/overview").status_code == 403

    # Asking again once active sends a "you already have an account" email instead.
    team.public.post("/api/v1/auth/member-activation", json={"email": "jane@example.com"})
    assert "already active" in mailbox.outbox[-1].text
    assert team.membership.get(f"{M}/{member['id']}").json()["portal_access"] == "active"


def test_staff_invitation_rules(
    team: Team, make_staff: MakeStaff, mailbox: MemoryEmailSender
) -> None:
    no_email = _member(team.membership, email=None)
    r = team.membership.post(f"{M}/{no_email['id']}/portal-invite")
    assert r.status_code == 422

    make_staff(email="clash@example.com")
    clash = _member(team.membership, email="clash@example.com")
    assert team.membership.post(f"{M}/{clash['id']}/portal-invite").status_code == 409

    member = _member(team.membership)
    r = team.membership.post(f"{M}/{member['id']}/portal-invite")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "invited"
    assert mailbox.outbox[-1].to == "jane@example.com"
    assert team.events.post(f"{M}/{member['id']}/portal-invite").status_code == 403

    # Switching access off stops the activation link working.
    token = _token(mailbox)
    off = team.membership.post(f"{M}/{member['id']}/portal-access", json={"enabled": False})
    assert off.json()["state"] == "disabled"
    r = team.public.post(
        "/api/v1/auth/invitations/accept", json={"token": token, "password": DEFAULT_PASSWORD}
    )
    assert r.status_code == 400


def test_disabled_member_is_signed_out(team: Team, member_login: MemberLogin) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])
    assert portal.get(f"{P}/overview").status_code == 200
    team.membership.post(f"{M}/{member['id']}/portal-access", json={"enabled": False})
    assert portal.get(f"{P}/overview").status_code == 401


# --- Profile ------------------------------------------------------------------------------------


def test_member_updates_contact_details_directly(team: Team, member_login: MemberLogin) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])
    r = portal.patch(
        f"{P}/profile",
        json={"phone": "+256 700 000001", "job_title": "Audit Manager", "first_name": "Hacked"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == "+256 700 000001"
    assert r.json()["first_name"] == "Jane"  # identity details need review
    detail = team.membership.get(f"{M}/{member['id']}").json()
    assert detail["job_title"] == "Audit Manager"


def test_identity_changes_need_staff_approval(
    team: Team, member_login: MemberLogin, mailbox: MemoryEmailSender, db_session: Session
) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])

    r = portal.post(f"{P}/profile/changes", json={"changes": {"first_name": "Jane"}})
    assert r.status_code == 422  # nothing changed

    r = portal.post(
        f"{P}/profile/changes",
        json={
            "changes": {
                "first_name": "Janet",
                "email": "janet@example.com",
                "date_of_birth": "1990-02-03",
            },
            "note": "Name on my national ID",
        },
    )
    assert r.status_code == 201, r.text
    request = r.json()
    assert {c["field"] for c in request["changes"]} == {"first_name", "email", "date_of_birth"}
    assert mailbox.outbox[-1].to == "secretariat@iia.test"
    assert portal.get(f"{P}/profile").json()["first_name"] == "Jane"  # not yet
    assert (
        portal.post(f"{P}/profile/changes", json={"changes": {"last_name": "X"}}).status_code == 409
    )
    detail = team.membership.get(f"{M}/{member['id']}").json()
    assert detail["pending_profile_change_id"] == request["id"]

    pending = team.membership.get("/api/v1/profile-changes", params={"status": "pending"}).json()
    assert [p["id"] for p in pending["items"]] == [request["id"]]
    assert (
        team.events.post(f"/api/v1/profile-changes/{request['id']}/approve", json={}).status_code
        == 403
    )

    r = team.membership.post(f"/api/v1/profile-changes/{request['id']}/approve", json={})
    assert r.status_code == 200, r.text
    profile = portal.get(f"{P}/profile").json()
    assert (profile["first_name"], profile["email"], profile["date_of_birth"]) == (
        "Janet",
        "janet@example.com",
        "1990-02-03",
    )
    # The login moved to the new address with the record.
    login = db_session.scalar(select(User).where(User.email == "janet@example.com"))
    assert login is not None and login.full_name == "Janet Nakato"
    assert mailbox.outbox[-1].to == "janet@example.com"
    assert "approved" in mailbox.outbox[-1].subject

    # Rejected and withdrawn requests.
    second = portal.post(f"{P}/profile/changes", json={"changes": {"last_name": "Other"}}).json()
    assert (
        team.membership.post(
            f"/api/v1/profile-changes/{second['id']}/reject", json={"note": "No"}
        ).status_code
        == 422
    )  # reason too short
    r = team.membership.post(
        f"/api/v1/profile-changes/{second['id']}/reject",
        json={"note": "Send your marriage certificate"},
    )
    assert r.json()["status"] == "rejected"
    third = portal.post(f"{P}/profile/changes", json={"changes": {"gender": "Female"}}).json()
    assert portal.post(f"{P}/profile/changes/{third['id']}/withdraw").status_code == 204
    history = portal.get(f"{P}/profile/changes").json()
    assert [h["status"] for h in history] == ["withdrawn", "rejected", "approved"]


def test_email_change_must_be_free(team: Team, member_login: MemberLogin) -> None:
    _member(team.membership, first_name="Other", email="taken@example.com")
    member = _member(team.membership)
    portal = member_login(member["id"])
    r = portal.post(f"{P}/profile/changes", json={"changes": {"email": "taken@example.com"}})
    assert r.status_code == 409
    r = portal.post(f"{P}/profile/changes", json={"changes": {"email": None}})
    assert r.status_code == 422
    # Staff can't remove the email of someone who signs in with it either.
    assert team.membership.patch(f"{M}/{member['id']}", json={"email": None}).status_code == 422


# --- Billing ---------------------------------------------------------------------------------------


def test_member_sees_own_invoices_payments_and_receipts(
    team: Team, member_login: MemberLogin, professional: MembershipCategory
) -> None:
    member = _member(team.membership, category_id=str(professional.id))
    other = _member(team.membership, first_name="Paul", email="paul@example.com")
    portal = member_login(member["id"])
    other_portal = member_login(other["id"])

    invoice = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()["invoice"]
    overview = portal.get(f"{P}/overview").json()
    assert overview["outstanding"]["count"] == 1
    assert overview["outstanding"]["amount"] == "500000.00"
    assert f"Invoice {invoice['number']} is waiting for payment" in overview["standing"]["message"]

    invoices = portal.get(f"{P}/invoices").json()
    assert [i["number"] for i in invoices] == [invoice["number"]]
    assert "Annual subscription" in invoices[0]["description"] or invoices[0]["description"]
    pdf = portal.get(f"{P}/invoices/{invoice['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert other_portal.get(f"{P}/invoices/{invoice['id']}/pdf").status_code == 404
    assert other_portal.get(f"{P}/invoices").json() == []

    payment = _pay(team, invoice, "BANK-P1")
    payments = portal.get(f"{P}/payments").json()
    assert len(payments) == 1 and payments[0]["receipt_number"]
    assert payments[0]["invoices"] == [invoice["number"]]
    receipt = portal.get(f"{P}/payments/{payment['id']}/receipt.pdf")
    assert receipt.status_code == 200 and receipt.content.startswith(b"%PDF")
    assert other_portal.get(f"{P}/payments/{payment['id']}/receipt.pdf").status_code == 404

    overview = portal.get(f"{P}/overview").json()
    assert overview["standing"]["status"] == "active"
    assert overview["standing"]["good_standing"] is True
    assert overview["outstanding"]["count"] == 0


# --- Events ------------------------------------------------------------------------------------------


def _event(team: Team) -> dict[str, Any]:
    starts = utcnow() + timedelta(days=10)
    event: dict[str, Any] = team.events.post(
        E,
        json={
            "title": "Annual Conference",
            "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(hours=8)).isoformat(),
            "venue_name": "Speke Resort",
        },
    ).json()
    tickets = {}
    for name, audience, price in (
        ("Guest", "complimentary", "0"),
        ("Delegate", "non_member", "300000"),
    ):
        r = team.events.post(
            f"{E}/{event['id']}/ticket-types",
            json={"name": name, "audience": audience, "price": price},
        )
        tickets[audience] = r.json()["id"]
    assert team.events.post(f"{E}/{event['id']}/publish").status_code == 200
    event["tickets"] = tickets
    return event


def test_member_sees_bookings_and_downloads_tickets(team: Team, member_login: MemberLogin) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])
    event = _event(team)

    # Booked by her employer: she only sees her own ticket.
    paid = team.events.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "HR Office",
            "booker_email": "hr@company.example",
            "attendees": [
                {
                    "ticket_type_id": event["tickets"]["non_member"],
                    "full_name": "Jane Nakato",
                    "email": "jane@example.com",
                },
                {
                    "ticket_type_id": event["tickets"]["non_member"],
                    "full_name": "A Colleague",
                    "email": "colleague@example.com",
                },
            ],
        },
    ).json()
    # Booked by herself, free.
    free = team.events.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Jane Nakato",
            "booker_email": "jane@example.com",
            "attendees": [
                {"ticket_type_id": event["tickets"]["complimentary"], "full_name": "Guest Person"},
            ],
        },
    ).json()

    regs = {r["reference"]: r for r in portal.get(f"{P}/registrations").json()}
    assert set(regs) == {paid["reference"], free["reference"]}
    mine = regs[paid["reference"]]
    assert mine["is_booker"] is False and mine["invoice_id"] is None
    assert [t["name"] for t in mine["tickets"]] == ["Jane Nakato"]
    assert mine["tickets"][0]["code"] is None  # not paid yet
    assert regs[free["reference"]]["is_booker"] is True
    assert regs[free["reference"]]["tickets"][0]["code"]

    assert portal.get(f"{P}/registrations/{paid['id']}/tickets.pdf").status_code == 422
    pdf = portal.get(f"{P}/registrations/{free['id']}/tickets.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    upcoming = portal.get(f"{P}/overview").json()["upcoming"]
    assert {u["reference"] for u in upcoming} == {paid["reference"], free["reference"]}

    stranger = member_login(
        _member(team.membership, first_name="Paul", email="paul@example.com")["id"]
    )
    assert stranger.get(f"{P}/registrations").json() == []
    assert stranger.get(f"{P}/registrations/{free['id']}/tickets.pdf").status_code == 404


# --- Notices ----------------------------------------------------------------------------------------


def test_notices_reach_the_right_members(team: Team, member_login: MemberLogin) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])

    draft = team.manager.post("/api/v1/notices", json={"title": "Draft", "body": "Not yet"})
    assert draft.status_code == 201 and draft.json()["state"] == "draft"
    everyone = team.manager.post(
        "/api/v1/notices",
        json={"title": "AGM on 5 June", "body": "All members are invited.", "publish": True},
    ).json()
    team.manager.post(
        "/api/v1/notices",
        json={
            "title": "Members-only rate",
            "body": "For members in good standing.",
            "audience": "good_standing",
            "publish": True,
        },
    )
    team.manager.post(
        "/api/v1/notices",
        json={
            "title": "Old news",
            "body": "Expired.",
            "publish": True,
            "expires_at": (utcnow() + timedelta(seconds=1)).isoformat(),
        },
    )
    assert (
        team.membership.post("/api/v1/notices", json={"title": "x", "body": "y"}).status_code == 403
    )

    notices = portal.get(f"{P}/notices").json()
    titles = [n["title"] for n in notices]
    assert "AGM on 5 June" in titles
    assert "Draft" not in titles
    assert "Members-only rate" not in titles  # she has not paid yet
    assert portal.get(f"{P}/overview").json()["unread_notices"] == len(notices)

    assert portal.post(f"{P}/notices/read", json={"ids": [everyone["id"]]}).status_code == 204
    assert portal.get(f"{P}/overview").json()["unread_notices"] == len(notices) - 1
    staff_view = {n["id"]: n for n in team.manager.get("/api/v1/notices").json()}
    assert staff_view[everyone["id"]]["read_count"] == 1

    # Unpublishing hides it again.
    r = team.manager.put(
        f"/api/v1/notices/{everyone['id']}",
        json={"title": "AGM on 5 June", "body": "All members are invited.", "publish": False},
    )
    assert r.json()["state"] == "draft"
    assert "AGM on 5 June" not in [n["title"] for n in portal.get(f"{P}/notices").json()]
    assert team.manager.delete(f"/api/v1/notices/{everyone['id']}").status_code == 204


# --- Support -------------------------------------------------------------------------------------------


def test_support_request_conversation(
    team: Team,
    member_login: MemberLogin,
    mailbox: MemoryEmailSender,
    make_staff: MakeStaff,
    sign_in: SignIn,
) -> None:
    member = _member(team.membership)
    portal = member_login(member["id"])

    r = portal.post(
        f"{P}/support",
        json={"subject": "Receipt missing", "category": "billing", "body": "I paid by MTN."},
    )
    assert r.status_code == 201, r.text
    request = r.json()
    assert request["reference"].startswith("SUP-")
    assert request["status"] == "open"
    assert mailbox.outbox[-1].to == "secretariat@iia.test"

    finance_officer = team.finance
    listed = finance_officer.get("/api/v1/support-requests", params={"status": "open"}).json()
    assert [s["id"] for s in listed["items"]] == [request["id"]]
    checkin_only = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    assert checkin_only.get("/api/v1/support-requests").status_code == 403

    r = finance_officer.post(
        f"/api/v1/support-requests/{request['id']}/reply",
        json={"body": "Found it, receipt attached in the portal."},
    )
    assert r.json()["status"] == "answered"
    assert mailbox.outbox[-1].to == "jane@example.com"

    thread = portal.get(f"{P}/support/{request['id']}").json()
    assert [m["from_staff"] for m in thread["messages"]] == [False, True]
    assert portal.get(f"{P}/overview").json()["open_support"] == 1

    closed = portal.post(f"{P}/support/{request['id']}/close").json()
    assert closed["status"] == "closed"
    reopened = portal.post(f"{P}/support/{request['id']}/messages", json={"body": "One more thing"})
    assert reopened.json()["status"] == "open"
    assert "Member replied" in mailbox.outbox[-1].subject

    stranger = member_login(
        _member(team.membership, first_name="Paul", email="paul@example.com")["id"]
    )
    assert stranger.get(f"{P}/support/{request['id']}").status_code == 404
    assert stranger.get(f"{P}/support").json() == []
    counts = finance_officer.get("/api/v1/support-requests/counts").json()
    assert counts["open"] == 1
