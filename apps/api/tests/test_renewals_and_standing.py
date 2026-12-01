from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.modules.billing.models import CatalogItem
from app.modules.identity.models import User, UserType
from app.modules.identity.service import create_session
from app.modules.membership.models import Member, MembershipCategory
from app.modules.renewals import service as renewals
from app.modules.settings.service import get_org, local_today
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

M = "/api/v1/members"
R = "/api/v1/renewals"
P = "/api/v1/portal"
V = "/api/v1/public/verify"


@dataclass
class Team:
    office: TestClient  # membership + finance officer
    finance: TestClient
    finance2: TestClient
    events: TestClient


@pytest.fixture
def team(sign_in: SignIn, make_staff: MakeStaff, db_session: Session) -> Team:
    get_org(db_session).email = "secretariat@iia.test"
    return Team(
        office=sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER, SystemRole.FINANCE_OFFICER)),
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        events=sign_in(make_staff(SystemRole.EVENTS_OFFICER)),
    )


@pytest.fixture
def professional(db_session: Session) -> MembershipCategory:
    category = db_session.scalar(
        select(MembershipCategory).where(MembershipCategory.code == "PROFESSIONAL")
    )
    assert category is not None
    return category


def _member(
    team: Team,
    db: Session,
    category: MembershipCategory | None,
    name: str,
    paid_through: date | None,
    **extra: Any,
) -> Member:
    body: dict[str, Any] = {"first_name": "Test", "last_name": name, **extra}
    if category:
        body["category_id"] = str(category.id)
    r = team.office.post(M, json=body)
    assert r.status_code == 201, r.text
    member = db.get_one(Member, r.json()["id"])
    member.paid_through = paid_through  # standing is derived from this date
    db.flush()
    return member


def _portal(
    db: Session, settings: Settings, client_factory: ClientFactory, member: Member
) -> TestClient:
    assert member.email
    user = User(email=member.email, full_name=member.full_name, user_type=UserType.MEMBER)
    db.add(user)
    db.flush()
    member.user_id = user.id
    raw, _ = create_session(db, user=user, settings=settings, meta=RequestMeta())
    db.flush()
    c = client_factory()
    c.cookies.set(settings.session_cookie_name, raw)
    return c


def _pay(team: Team, invoice_id: str, amount: str, ref: str) -> None:
    payment = team.finance.post(
        "/api/v1/billing/payments",
        json={
            "method": "bank_transfer",
            "amount": amount,
            "received_on": date.today().isoformat(),
            "external_reference": ref,
            "allocations": [{"invoice_id": invoice_id, "amount": amount}],
        },
    ).json()
    r = team.finance2.post(f"/api/v1/billing/payments/{payment['id']}/confirm")
    assert r.status_code == 200, r.text


# --- Bulk renewal billing -----------------------------------------------------------------


def test_bulk_billing_for_the_next_year(
    team: Team, db_session: Session, professional: MembershipCategory, mailbox: MemoryEmailSender
) -> None:
    today = local_today()
    year = renewals.year_containing(db_session, today)
    next_year = renewals.year_containing(db_session, year.end + timedelta(days=1))
    _member(team, db_session, professional, "Active", year.end, email="a@example.com")
    _member(team, db_session, professional, "Grace", today - timedelta(days=5))
    _member(team, db_session, professional, "Expired", today - timedelta(days=200))
    _member(team, db_session, professional, "Lapsed", today - timedelta(days=900))
    _member(team, db_session, None, "NoCategory", year.end)
    _member(team, db_session, professional, "Never", None)

    body = {"year_start": next_year.start.isoformat()}
    preview = team.office.post(f"{R}/preview", json=body).json()
    assert preview["year"]["label"] == next_year.label
    assert preview["to_bill"] == 3  # active, grace, expired (lapsed and never-paid left out)
    assert preview["no_category"] == 1
    assert team.events.post(f"{R}/preview", json=body).status_code == 403

    first = team.office.post(f"{R}/bill", json={**body, "limit": 2}).json()
    assert len(first["billed"]) == 2 and first["remaining"] == 1
    assert all(b["invoice_number"] for b in first["billed"])
    rest = team.office.post(f"{R}/bill", json=body).json()
    assert len(rest["billed"]) == 1 and rest["remaining"] == 0
    assert team.office.post(f"{R}/bill", json=body).json()["billed"] == []  # nothing left

    # Lapsed members are only billed when asked, and then pay the reactivation fee.
    lapsed = team.office.post(f"{R}/bill", json={**body, "statuses": ["lapsed"]}).json()
    assert len(lapsed["billed"]) == 1
    assert any("Reactivation" in n for n in lapsed["billed"][0]["notes"])

    overview = team.office.get(f"{R}/overview", params={"year_start": next_year.start}).json()
    assert overview["invoiced_unpaid"] == 4
    assert overview["not_billed"] == 0  # the never-paid member is not due a renewal


# --- Reminders -------------------------------------------------------------------------------


def test_reminders_follow_the_schedule_once(
    team: Team, db_session: Session, professional: MembershipCategory, mailbox: MemoryEmailSender
) -> None:
    today = local_today()
    soon = _member(
        team, db_session, professional, "Soon", today + timedelta(days=30), email="s@example.com"
    )
    _member(
        team, db_session, professional, "Expired", today - timedelta(days=30), email="e@example.com"
    )
    _member(
        team, db_session, professional, "Between", today + timedelta(days=45), email="b@example.com"
    )
    _member(team, db_session, professional, "NoEmail", today + timedelta(days=30))

    due = {r["member_name"]: r["when"] for r in team.office.get(f"{R}/reminders").json()}
    assert due == {
        "Test Soon": "30 days before expiry",
        "Test Expired": "30 days after expiry",
    }
    mailbox.outbox.clear()
    sent = team.office.post(f"{R}/reminders/send").json()
    assert sent["sent"] == 2
    by_to = {m.to: m for m in mailbox.outbox}
    assert "renew" in by_to["s@example.com"].subject.lower()
    assert "expired" in by_to["e@example.com"].subject.lower()
    assert "/portal" in by_to["s@example.com"].text

    # Sending again the same day sends nothing new.
    assert team.office.post(f"{R}/reminders/send").json()["sent"] == 0
    # Once renewed (paid-up date moves on), the old schedule no longer applies.
    soon.paid_through = today + timedelta(days=400)
    db_session.flush()
    assert renewals.due_reminders(db_session, today) == []


# --- Portal: renew, card, leave ---------------------------------------------------------------


def test_member_renews_from_the_portal(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
) -> None:
    year = renewals.year_containing(db_session, local_today())
    following = renewals.year_containing(db_session, year.end + timedelta(days=1))
    member = _member(team, db_session, professional, "Renewer", year.end, email="r@example.com")
    portal = _portal(db_session, settings, client_factory, member)

    invoice = portal.post(f"{P}/renew").json()  # early renewal: the following year
    assert invoice["total"] == "450000.00" and invoice["status"] == "issued"
    assert following.label in invoice["description"]
    again = portal.post(f"{P}/renew").json()
    assert again["id"] == invoice["id"]  # the same open invoice, not a second one
    renewal = portal.get(f"{P}/overview").json()["renewal"]
    assert (
        renewal["invoice_number"] == invoice["number"] and renewal["year_label"] == following.label
    )

    _pay(team, invoice["id"], "450000.00", "BANK-R1")
    # Paid for next year already: no invoice two years ahead.
    assert portal.post(f"{P}/renew").status_code == 409
    assert portal.get(f"{P}/overview").json()["renewal"] is None


def test_renewal_prompt_appears_near_the_end_of_the_year(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
) -> None:
    member = _member(
        team,
        db_session,
        professional,
        "Soon",
        local_today() + timedelta(days=20),
        email="n@example.com",
    )
    portal = _portal(db_session, settings, client_factory, member)
    renewal = portal.get(f"{P}/overview").json()["renewal"]
    assert renewal is not None and renewal["invoice_id"] is None


def test_card_and_public_verification(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
) -> None:
    today = local_today()
    member = _member(
        team,
        db_session,
        professional,
        "Carded",
        today + timedelta(days=100),
        email="c@example.com",
        iia_global_id="IIA-123",
    )
    portal = _portal(db_session, settings, client_factory, member)
    card = portal.get(f"{P}/card").json()
    assert card["good_standing"] and card["membership_number"] == "IIA-123"
    code = card["verify_url"].rsplit("/", 1)[-1]
    pdf = portal.get(f"{P}/card.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    public = client_factory()
    by_code = public.get(f"{V}/{code}").json()
    assert by_code == {**by_code, "name": "Test Carded", "status": "active", "good_standing": True}
    assert set(by_code) == {
        "name",
        "membership_number",
        "status",
        "status_label",
        "good_standing",
        "checked_at",
    }  # nothing else about the member is public
    assert public.get(V, params={"number": "IIA-123"}).json()["name"] == "Test Carded"
    assert public.get(V, params={"number": "nope"}).status_code == 404
    assert public.get(f"{V}/ZZZZZZZZZZ").status_code == 404
    assert team.office.get(f"{M}/{member.id}/card.pdf").status_code == 200


def test_member_suspends_themselves(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
    mailbox: MemoryEmailSender,
) -> None:
    member = _member(
        team,
        db_session,
        professional,
        "Leaver",
        local_today() + timedelta(days=20),
        email="l@example.com",
    )
    portal = _portal(db_session, settings, client_factory, member)
    body = {"action": "suspended", "reason": "Studying abroad", "confirm": False}
    assert portal.post(f"{P}/membership/leave", json=body).status_code == 422
    assert (
        portal.post(
            f"{P}/membership/leave", json={**body, "action": "deceased", "confirm": True}
        ).status_code
        == 422
    )
    assert portal.post(f"{P}/membership/leave", json={**body, "confirm": True}).status_code == 204
    assert mailbox.outbox[-1].to == "secretariat@iia.test"
    detail = team.office.get(f"{M}/{member.id}").json()
    assert detail["lifecycle"] == "suspended" and "Studying abroad" in detail["lifecycle_reason"]
    assert portal.post(f"{P}/renew").status_code == 422
    public = client_factory().get(
        f"{V}/{portal.get(f'{P}/card').json()['verify_url'].rsplit('/', 1)[-1]}"
    )
    assert public.json()["good_standing"] is False


# --- Letters of good standing ---------------------------------------------------------------------


def test_free_letter_is_issued_straight_away(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
    mailbox: MemoryEmailSender,
) -> None:
    member = _member(
        team,
        db_session,
        professional,
        "Letter",
        local_today() + timedelta(days=90),
        email="g@example.com",
    )
    portal = _portal(db_session, settings, client_factory, member)
    letter = portal.post(
        f"{P}/letters", json={"addressed_to": "The Embassy", "purpose": "Visa"}
    ).json()
    assert letter["status"] == "issued" and letter["number"].startswith("LGS-")
    assert mailbox.outbox[-1].attachments[0].filename == f"{letter['number']}.pdf"
    pdf = portal.get(f"{P}/letters/{letter['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    public = client_factory()
    code = letter["verify_url"].rsplit("/", 1)[-1]
    check = public.get(f"{V}/letters/{code}").json()
    assert check["currently_valid"] and check["member_name"] == "Test Letter"

    # The letter stops counting once the member is no longer in good standing.
    member.paid_through = local_today() - timedelta(days=200)
    db_session.flush()
    assert public.get(f"{V}/letters/{code}").json()["currently_valid"] is False
    assert portal.post(f"{P}/letters", json={}).status_code == 422


def test_paid_letter_waits_for_the_fee(
    team: Team,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
    professional: MembershipCategory,
) -> None:
    fee = db_session.scalar(select(CatalogItem).where(CatalogItem.code == "LETTER-GOOD-STANDING"))
    assert fee is not None
    fee.is_active, fee.unit_price = True, Decimal(20000)
    member = _member(
        team,
        db_session,
        professional,
        "Payer",
        local_today() + timedelta(days=90),
        email="p@example.com",
    )
    portal = _portal(db_session, settings, client_factory, member)

    letter = team.office.post(f"{M}/{member.id}/letters", json={}).json()
    assert letter["status"] == "pending_payment" and letter["invoice_id"]
    assert portal.get(f"{P}/letters/{letter['id']}/pdf").status_code == 422
    assert portal.post(f"{P}/letters", json={}).status_code == 409  # one waiting at a time
    code = letter["verify_url"].rsplit("/", 1)[-1]
    assert client_factory().get(f"{V}/letters/{code}").status_code == 404  # not issued yet

    _pay(team, letter["invoice_id"], "20000.00", "BANK-L1")
    letters = portal.get(f"{P}/letters").json()
    assert letters[0]["status"] == "issued"
    cancelled = team.office.post(
        f"/api/v1/letters/{letter['id']}/cancel", json={"reason": "Issued in error"}
    ).json()
    assert cancelled["status"] == "cancelled"
    assert client_factory().get(f"{V}/letters/{code}").json()["currently_valid"] is False
