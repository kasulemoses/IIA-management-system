from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.modules.membership.models import MembershipCategory
from app.modules.settings.service import get_org
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

P = "/api/v1/public"
A = "/api/v1/applications"
H = "X-Application-Token"

PDF = b"%PDF-1.4\n% test\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64

DETAILS = {
    "date_of_birth": "1990-04-02",
    "nationality": "Ugandan",
    "national_id": "CM900000000000",
    "address": "Plot 1, Kampala Road",
    "district": "Kampala",
    "employer_name": "Uganda Revenue Authority",
    "job_title": "Internal Auditor",
    "years_experience": 3,
    "highest_qualification": "BCom (Accounting)",
    "institution": "Makerere University",
    "referee_name": "Sarah Supervisor",
    "referee_relationship": "supervisor",
    "referee_email": "sarah@example.com",
}
ALL_DECLARATIONS = ["accurate", "code_of_ethics", "data_consent"]


@dataclass
class Team:
    reviewer: TestClient  # membership officer: reviews, can't approve
    manager: TestClient  # management: approves
    finance: TestClient
    finance2: TestClient
    events: TestClient


@pytest.fixture
def team(sign_in: SignIn, make_staff: MakeStaff, db_session: Session) -> Team:
    get_org(db_session).email = "secretariat@iia.test"
    return Team(
        reviewer=sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER)),
        manager=sign_in(make_staff(SystemRole.MANAGEMENT)),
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


def _start(
    client: TestClient, category: MembershipCategory, email: str = "amina@example.com"
) -> dict[str, Any]:
    r = client.post(
        f"{P}/applications",
        json={
            "category_id": str(category.id),
            "first_name": "Amina",
            "last_name": "Okot",
            "email": email,
            "phone": "+256700111222",
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _token_from(mail: MemoryEmailSender) -> str:
    line = next(x for x in mail.outbox[-1].text.splitlines() if "/apply/resume?token=" in x)
    return parse_qs(urlparse(line.strip()).query)["token"][0]


def _complete(client: TestClient, token: str) -> dict[str, Any]:
    h = {H: token}
    r = client.patch(
        f"{P}/applications/current",
        headers=h,
        json={"details": DETAILS, "declarations": ALL_DECLARATIONS},
    )
    assert r.status_code == 200, r.text
    for kind, name, content in (
        ("photo", "me.jpg", JPG),
        ("certificate", "degree.pdf", PDF),
        ("reference", "reference.pdf", PDF),
    ):
        r = client.post(
            f"{P}/applications/current/documents",
            headers=h,
            data={"kind": kind},
            files={"file": (name, content, "application/octet-stream")},
        )
        assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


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


def _tick_all(client: TestClient, app_id: str) -> None:
    for key in ("identity", "experience", "reference", "certificate", "photo"):
        r = client.put(f"{A}/{app_id}/checklist", json={"key": key, "done": True})
        assert r.status_code == 200, r.text


def test_categories_are_public(client: TestClient, professional: MembershipCategory) -> None:
    cats = client.get(f"{P}/membership-categories").json()
    pro = next(c for c in cats if c["code"] == "PROFESSIONAL")
    assert pro["joining_fee"] == "50000.00" and pro["annual_fee"] == "450000.00"


def test_applicant_drafts_uploads_and_submits(
    client: TestClient,
    professional: MembershipCategory,
    mailbox: MemoryEmailSender,
    db_session: Session,
) -> None:
    get_org(db_session).email = "secretariat@iia.test"
    started = _start(client, professional)
    token = started["token"]
    assert started["reference"].startswith("APP-")
    assert _token_from(mailbox) == token  # the emailed link opens the same application

    view = client.get(f"{P}/applications/current", headers={H: token}).json()
    assert view["status"] == "draft" and view["editable"]
    assert "Upload your reference letter" in view["missing"]
    assert client.get(f"{P}/applications/current").status_code == 404  # no token

    # Content decides the file type, not the name: a text file called .pdf is refused.
    bad = client.post(
        f"{P}/applications/current/documents",
        headers={H: token},
        data={"kind": "certificate"},
        files={"file": ("degree.pdf", b"just text", "application/pdf")},
    )
    assert bad.status_code == 422
    photo_as_pdf = client.post(
        f"{P}/applications/current/documents",
        headers={H: token},
        data={"kind": "photo"},
        files={"file": ("me.pdf", PDF, "application/pdf")},
    )
    assert photo_as_pdf.status_code == 422

    view = _complete(client, token)
    assert view["missing"] == []
    doc = view["documents"][0]
    got = client.get(f"{P}/applications/current/documents/{doc['id']}", headers={H: token})
    assert got.status_code == 200 and got.content == JPG

    mailbox.outbox.clear()
    submitted = client.post(f"{P}/applications/current/submit", headers={H: token}).json()
    assert submitted["status"] == "submitted" and not submitted["editable"]
    assert submitted["invoice"]["total"] == "50000.00"  # application (joining) fee
    recipients = [m.to for m in mailbox.outbox]
    assert "secretariat@iia.test" in recipients and "amina@example.com" in recipients
    assert (
        client.patch(
            f"{P}/applications/current", headers={H: token}, json={"phone": "1"}
        ).status_code
        == 409
    )
    pdf = client.get(f"{P}/applications/current/invoice.pdf", headers={H: token})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_review_approve_and_send_to_iia_global(
    client: TestClient,
    team: Team,
    professional: MembershipCategory,
    mailbox: MemoryEmailSender,
) -> None:
    token = _start(client, professional)["token"]
    doc = _complete(client, token)["documents"][0]
    submitted = client.post(f"{P}/applications/current/submit", headers={H: token}).json()

    listed = team.reviewer.get(A, params={"status": "submitted"}).json()
    app_id = listed["items"][0]["id"]
    assert listed["items"][0]["fee_paid"] is False and listed["items"][0]["days_waiting"] == 0
    detail = team.reviewer.get(f"{A}/{app_id}").json()
    assert detail["details"]["employer_name"] == "Uganda Revenue Authority"
    staff_doc = team.reviewer.get(f"{A}/{app_id}/documents/{doc['id']}")
    assert staff_doc.status_code == 200
    assert team.events.get(A).status_code == 403

    # Reviewers can't approve; approving needs the checklist and the fee.
    assert team.reviewer.post(f"{A}/{app_id}/approve", json={}).status_code == 403
    r = team.manager.post(f"{A}/{app_id}/approve", json={})
    assert r.status_code == 422 and "checklist" in r.json()["error"]["message"]
    _tick_all(team.reviewer, app_id)
    r = team.manager.post(f"{A}/{app_id}/approve", json={})
    assert r.status_code == 422
    assert "Application fee paid" in r.json()["error"]["details"]["missing"]

    _pay(team, submitted["invoice"]["id"], "50000.00", "BANK-APP-1")
    mailbox.outbox.clear()
    approved = team.manager.post(f"{A}/{app_id}/approve", json={"note": "Welcome"}).json()
    assert approved["status"] == "approved" and approved["member_id"]
    subjects = [m.subject for m in mailbox.outbox]
    assert any("approved" in s for s in subjects)
    assert any("member portal" in s.lower() for s in subjects)  # activation link

    member = team.reviewer.get(f"/api/v1/members/{approved['member_id']}").json()
    assert member["source"] == "application"
    assert member["portal_access"] == "invited"
    assert [i["total"] for i in member["invoices"]] == ["450000.00"]  # subscription only

    # IIA Global: export the new member, then record the number IIA Global issues.
    assert team.reviewer.get(f"{A}/counts").json()["awaiting_export"] == 1
    exported = team.reviewer.post(f"{A}/iia-global/export").text
    assert "Okot" in exported and "Uganda Revenue Authority" in exported
    assert team.reviewer.get(f"{A}/counts").json()["awaiting_export"] == 0
    assert "Okot" not in team.reviewer.post(f"{A}/iia-global/export").text  # sent already
    assert "Okot" in team.reviewer.get(f"{A}/iia-global.csv").text  # still in the full list
    r = team.reviewer.put(f"{A}/{app_id}/iia-global-id", json={"iia_global_id": "IIA-777"})
    assert r.json()["member_iia_global_id"] == "IIA-777"
    assert team.reviewer.get(f"{A}/counts").json()["awaiting_global_id"] == 0


def test_return_for_correction_and_resubmit(
    client: TestClient, team: Team, professional: MembershipCategory, mailbox: MemoryEmailSender
) -> None:
    token = _start(client, professional)["token"]
    _complete(client, token)
    client.post(f"{P}/applications/current/submit", headers={H: token})
    app_id = team.reviewer.get(A).json()["items"][0]["id"]

    r = team.reviewer.post(f"{A}/{app_id}/return", json={"message": "Short"})
    assert r.status_code == 422
    r = team.reviewer.post(
        f"{A}/{app_id}/return", json={"message": "Please upload a clearer certificate scan."}
    )
    assert r.json()["status"] == "returned"
    assert "clearer certificate" in mailbox.outbox[-1].text
    new_token = _token_from(mailbox)
    assert client.get(f"{P}/applications/current", headers={H: token}).status_code == 404
    view = client.get(f"{P}/applications/current", headers={H: new_token}).json()
    assert view["editable"] and "clearer certificate" in view["return_message"]

    mailbox.outbox.clear()
    again = client.post(f"{P}/applications/current/submit", headers={H: new_token}).json()
    assert again["status"] == "submitted"
    assert [m.to for m in mailbox.outbox] == ["secretariat@iia.test"]  # no second invoice
    detail = team.reviewer.get(f"{A}/{app_id}").json()
    assert detail["returned_count"] == 1 and detail["invoice"]["number"]


def test_one_open_application_per_email(
    client: TestClient, professional: MembershipCategory, mailbox: MemoryEmailSender
) -> None:
    first = _start(client, professional)
    second = _start(client, professional)
    assert second["token"] is None and "emailed" in second["message"]
    fresh = _token_from(mailbox)
    assert fresh != first["token"]
    assert client.get(f"{P}/applications/current", headers={H: first["token"]}).status_code == 404

    mailbox.outbox.clear()
    client.post(f"{P}/applications/resume", json={"email": "nobody@example.com"})
    assert mailbox.outbox == []
    client.post(f"{P}/applications/resume", json={"email": "AMINA@example.com"})
    assert (
        client.get(f"{P}/applications/current", headers={H: _token_from(mailbox)}).status_code
        == 200
    )


def test_reject_and_withdraw(
    client: TestClient, team: Team, professional: MembershipCategory, mailbox: MemoryEmailSender
) -> None:
    token = _start(client, professional)["token"]
    _complete(client, token)
    client.post(f"{P}/applications/current/submit", headers={H: token})
    app_id = team.reviewer.get(A).json()["items"][0]["id"]
    assert team.reviewer.post(f"{A}/{app_id}/reject", json={"reason": "x" * 20}).status_code == 403
    r = team.manager.post(
        f"{A}/{app_id}/reject", json={"reason": "Less than one year of audit experience."}
    )
    assert r.json()["status"] == "rejected"
    view = client.get(f"{P}/applications/current", headers={H: token}).json()
    assert view["status"] == "rejected" and "one year" in view["decision_note"]

    other = _start(client, professional, email="ben@example.com")["token"]
    assert (
        client.post(f"{P}/applications/current/withdraw", headers={H: other}).json()["status"]
        == "withdrawn"
    )
    assert team.reviewer.get(A, params={"status": "withdrawn"}).json()["total"] == 1


def test_existing_member_is_flagged_and_not_readmitted(
    client: TestClient, team: Team, professional: MembershipCategory
) -> None:
    team.reviewer.post(
        "/api/v1/members",
        json={"first_name": "Amina", "last_name": "Okot", "email": "amina@example.com"},
    )
    token = _start(client, professional)["token"]
    _complete(client, token)
    submitted = client.post(f"{P}/applications/current/submit", headers={H: token}).json()
    app_id = team.reviewer.get(A).json()["items"][0]["id"]
    assert team.reviewer.get(f"{A}/{app_id}").json()["matched_member_name"] == "Amina Okot"
    _tick_all(team.reviewer, app_id)
    _pay(team, submitted["invoice"]["id"], "50000.00", "BANK-APP-2")
    r = team.manager.post(f"{A}/{app_id}/approve", json={})
    assert r.status_code == 409 and "reactivated" in r.json()["error"]["message"]


def test_documents_belong_to_their_application(
    client_factory: ClientFactory, professional: MembershipCategory
) -> None:
    a, b = client_factory(), client_factory()
    token_a = _start(a, professional)["token"]
    token_b = _start(b, professional, email="ben@example.com")["token"]
    doc = _complete(a, token_a)["documents"][0]
    r = b.get(f"{P}/applications/current/documents/{doc['id']}", headers={H: token_b})
    assert r.status_code == 404
