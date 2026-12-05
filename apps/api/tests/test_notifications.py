from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.modules.identity.models import User, UserType
from app.modules.identity.service import create_session
from app.modules.membership.models import Member, MembershipCategory
from app.modules.settings.service import local_today
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

M = "/api/v1/members"
N = "/api/v1/portal/notifications"
PDF = b"%PDF-1.4\n% evidence\n"


def _member(client: TestClient, db: Session, email: str) -> Member:
    category = db.scalar(
        select(MembershipCategory).where(MembershipCategory.code == "PROFESSIONAL")
    )
    assert category is not None
    r = client.post(
        M,
        json={
            "first_name": email.split("@", maxsplit=1)[0].title(),
            "last_name": "Nakato",
            "email": email,
            "category_id": str(category.id),
        },
    )
    assert r.status_code == 201, r.text
    return db.get_one(Member, r.json()["id"])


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


def test_bell_collects_invoice_payment_and_cpd_news(
    sign_in: SignIn,
    make_staff: MakeStaff,
    db_session: Session,
    settings: Settings,
    client_factory: ClientFactory,
) -> None:
    office = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER, SystemRole.FINANCE_OFFICER))
    finance = sign_in(make_staff(SystemRole.FINANCE_OFFICER))
    member = _member(office, db_session, "bell@example.com")
    other = _member(office, db_session, "quiet@example.com")
    portal = _login(db_session, settings, client_factory, member)
    quiet = _login(db_session, settings, client_factory, other)

    empty = portal.get(N).json()
    assert empty["unread"] == 0 and empty["items"] == []

    invoice: dict[str, Any] = office.post(f"{M}/{member.id}/bill", json={}).json()["invoice"]
    payment = office.post(
        "/api/v1/billing/payments",
        json={
            "method": "bank_transfer",
            "amount": invoice["total"],
            "received_on": date.today().isoformat(),
            "external_reference": "BELL-1",
            "allocations": [{"invoice_id": invoice["id"], "amount": invoice["total"]}],
        },
    ).json()
    assert finance.post(f"/api/v1/billing/payments/{payment['id']}/confirm").status_code == 200

    submitted = portal.post(
        "/api/v1/portal/cpd",
        data={
            "title": "Fraud webinar",
            "activity_date": (local_today() - timedelta(days=1)).isoformat(),
            "hours": "2",
        },
        files={"evidence": ("e.pdf", PDF, "application/pdf")},
    )
    assert submitted.status_code == 201, submitted.text
    assert (
        office.post(f"/api/v1/cpd/records/{submitted.json()['id']}/approve", json={}).status_code
        == 200
    )

    bell = portal.get(N).json()
    titles = [n["title"] for n in bell["items"]]
    assert titles == [
        "2 CPD hours approved",
        f"Payment received for {invoice['number']}",
        f"Invoice {invoice['number']} is ready",
    ]
    assert bell["unread"] == 3
    assert {n["link"] for n in bell["items"]} == {"/portal/cpd", "/portal/billing"}
    assert "UGX" in bell["items"][2]["body"]

    # Another member sees nothing and cannot mark someone else's items.
    newest = bell["items"][0]["id"]
    assert quiet.get(N).json()["items"] == []
    assert quiet.post(f"{N}/read", json={"ids": [newest]}).json()["marked"] == 0

    one = portal.post(f"{N}/read", json={"ids": [newest]}).json()
    assert one == {"marked": 1, "unread": 2}
    rest = portal.post(f"{N}/read", json={}).json()
    assert rest == {"marked": 2, "unread": 0}
    assert all(n["read_at"] for n in portal.get(N).json()["items"])

    # Staff accounts have no bell.
    assert office.get(N).status_code == 403
