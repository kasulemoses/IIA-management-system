import json
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.permissions import SystemRole
from app.modules.membership import member_service
from app.modules.membership.models import MembershipCategory
from app.modules.membership.status import MemberStatus, StandingRules, derive
from app.modules.settings.service import local_today, membership_year_for
from tests.factories import MakeStaff, SignIn

M = "/api/v1/members"


@dataclass
class Team:
    membership: TestClient
    finance: TestClient
    finance2: TestClient
    manager: TestClient


@pytest.fixture
def team(sign_in: SignIn, make_staff: MakeStaff) -> Team:
    return Team(
        membership=sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER, SystemRole.FINANCE_OFFICER)),
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER)),
        manager=sign_in(make_staff(SystemRole.MANAGEMENT)),
    )


@pytest.fixture
def professional(db_session: Session) -> MembershipCategory:
    category = db_session.scalar(
        select(MembershipCategory).where(MembershipCategory.code == "PROFESSIONAL")
    )
    assert category is not None
    return category


def _member(
    client: TestClient, category: MembershipCategory | None = None, **extra: Any
) -> dict[str, Any]:
    body = {"first_name": "Jane", "last_name": "Nakato", **extra}
    if category:
        body["category_id"] = str(category.id)
    response = client.post(M, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _pay_and_confirm(team: Team, invoice: dict[str, Any], ref: str) -> None:
    payment = team.finance.post(
        "/api/v1/billing/payments",
        json={
            "method": "bank_transfer",
            "amount": invoice["total"],
            "received_on": date.today().isoformat(),
            "external_reference": ref,
            "allocations": [{"invoice_id": invoice["id"], "amount": invoice["total"]}],
        },
    ).json()
    assert (
        team.finance2.post(f"/api/v1/billing/payments/{payment['id']}/confirm").status_code == 200
    )


# --- Standing rules --------------------------------------------------------------


@pytest.mark.parametrize(
    ("paid_through", "expected"),
    [
        (None, MemberStatus.NEVER_PAID),
        (date(2027, 5, 31), MemberStatus.ACTIVE),
        (date(2026, 11, 30), MemberStatus.ACTIVE),  # paid through today
        (date(2026, 11, 1), MemberStatus.GRACE),  # 29 days ago
        (date(2026, 10, 31), MemberStatus.EXPIRED),  # 30 days ago with 29-day grace
        (date(2024, 12, 1), MemberStatus.EXPIRED),  # just under 2 years
        (date(2024, 11, 29), MemberStatus.LAPSED),  # over 2 years
    ],
)
def test_standing_is_derived_from_paid_through(
    paid_through: date | None, expected: MemberStatus
) -> None:
    rules = StandingRules(
        today=date(2026, 11, 30), grace_period_days=29, reactivation_after_years=2
    )
    assert derive("member", paid_through, rules) == expected


def test_lifecycle_overrides_payments() -> None:
    rules = StandingRules(
        today=date(2026, 11, 30), grace_period_days=30, reactivation_after_years=2
    )
    assert derive("resigned", date(2027, 5, 31), rules) == MemberStatus.RESIGNED


def test_leap_day_lapse_cutoff() -> None:
    rules = StandingRules(today=date(2028, 2, 29), grace_period_days=30, reactivation_after_years=2)
    assert rules.lapse_cutoff == date(2026, 2, 28)


# --- Members -------------------------------------------------------------------


def test_create_search_and_update_member(team: Team, professional: MembershipCategory) -> None:
    created = _member(
        team.membership, professional, title="Dr", email="jane@example.com", iia_global_id="IIA-555"
    )
    assert created["full_name"] == "Dr Jane Nakato"
    assert created["status"] == "never_paid"
    assert created["category"]["code"] == "PROFESSIONAL"

    found = team.membership.get(M, params={"q": "nakatoo"}).json()  # typo still finds her
    assert found["total"] == 1

    updated = team.membership.patch(f"{M}/{created['id']}", json={"job_title": "Head of Audit"})
    assert updated.json()["job_title"] == "Head of Audit"
    audit = team.manager.get(
        "/api/v1/audit-events", params={"entity_type": "member", "entity_id": created["id"]}
    ).json()["items"]
    assert any(e["action"] == "membership.member_updated" for e in audit)


def test_email_and_global_id_must_be_unique(team: Team) -> None:
    _member(team.membership, email="dup@example.com", iia_global_id="G-1")
    by_email = team.membership.post(
        M, json={"first_name": "A", "last_name": "B", "email": "DUP@example.com"}
    )
    assert by_email.status_code == 409
    by_id = team.membership.post(
        M, json={"first_name": "A", "last_name": "B", "iia_global_id": "g-1"}
    )
    assert by_id.status_code == 409


def test_staff_without_member_access_are_refused(sign_in: SignIn, make_staff: MakeStaff) -> None:
    checkin = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    assert checkin.get(M).status_code == 403


# --- Billing a membership year -----------------------------------------------------


def test_paid_membership_invoice_makes_member_active(
    team: Team, professional: MembershipCategory
) -> None:
    member = _member(team.membership, professional, email="pay@example.com")
    billed = team.membership.post(f"{M}/{member['id']}/bill", json={})
    assert billed.status_code == 201, billed.text
    result = billed.json()
    assert result["invoice"]["status"] == "issued"
    assert result["invoice"]["member_id"] == member["id"]
    assert result["invoice"]["total"] == "500000.00"  # joining 50,000 + annual 450,000
    assert result["notes"] == ["Joining fee added (first membership)."]
    year = membership_year_for(local_today(), 6)
    assert result["period"]["label"] == year.label

    _pay_and_confirm(team, result["invoice"], "BANK-M1")
    detail = team.membership.get(f"{M}/{member['id']}").json()
    assert detail["status"] == "active"
    assert detail["paid_through"] == year.end.isoformat()
    assert detail["periods"][0]["status"] == "paid"
    assert detail["invoices"][0]["status"] == "paid"


def test_reversed_payment_takes_membership_back(
    team: Team, professional: MembershipCategory
) -> None:
    member = _member(team.membership, professional)
    invoice = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()["invoice"]
    _pay_and_confirm(team, invoice, "CHQ-M2")
    payment_id = team.finance.get(
        "/api/v1/billing/payments", params={"invoice_id": invoice["id"]}
    ).json()["items"][0]["id"]
    approval = team.finance.post(
        f"/api/v1/billing/payments/{payment_id}/reverse", json={"reason": "Cheque bounced"}
    ).json()["approval"]
    team.manager.post(f"/api/v1/approvals/{approval['id']}/approve", json={})

    detail = team.membership.get(f"{M}/{member['id']}").json()
    assert detail["status"] == "never_paid"
    assert detail["periods"][0]["status"] == "pending"


def test_voided_invoice_cancels_the_year(team: Team, professional: MembershipCategory) -> None:
    member = _member(team.membership, professional)
    invoice = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()["invoice"]
    approval = team.finance.post(
        f"/api/v1/billing/invoices/{invoice['id']}/void", json={"reason": "Wrong category"}
    ).json()["approval"]
    team.manager.post(f"/api/v1/approvals/{approval['id']}/approve", json={})
    assert team.membership.get(f"{M}/{member['id']}").json()["periods"][0]["status"] == "cancelled"
    # The year can be billed again
    assert team.membership.post(f"{M}/{member['id']}/bill", json={}).status_code == 201


def test_same_year_cannot_be_billed_twice(team: Team, professional: MembershipCategory) -> None:
    member = _member(team.membership, professional)
    assert team.membership.post(f"{M}/{member['id']}/bill", json={}).status_code == 201
    assert team.membership.post(f"{M}/{member['id']}/bill", json={}).status_code == 409


def test_paid_member_is_billed_for_the_next_year(
    team: Team, professional: MembershipCategory
) -> None:
    member = _member(team.membership, professional)
    first = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()
    _pay_and_confirm(team, first["invoice"], "BANK-NEXT")
    second = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()
    current = membership_year_for(local_today(), 6)
    assert second["period"]["year_start"] == (current.end + timedelta(days=1)).isoformat()
    assert second["invoice"]["total"] == "450000.00"  # renewal: no joining fee


def test_lapsed_member_pays_reactivation(team: Team, professional: MembershipCategory) -> None:
    member = _member(team.membership, professional)
    old = team.membership.post(
        f"{M}/{member['id']}/bill", json={"year_start": "2020-07-01", "include_joining_fee": False}
    ).json()
    _pay_and_confirm(team, old["invoice"], "BANK-OLD")
    detail = team.membership.get(f"{M}/{member['id']}").json()
    assert detail["status"] == "lapsed"

    renewal = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()
    assert renewal["invoice"]["total"] == "650000.00"  # 450,000 + 200,000 reactivation
    assert any("Reactivation" in note for note in renewal["notes"])


def test_status_moves_through_grace_with_time(
    team: Team, professional: MembershipCategory, db_session: Session
) -> None:
    member = _member(team.membership, professional)
    invoice = team.membership.post(f"{M}/{member['id']}/bill", json={}).json()["invoice"]
    _pay_and_confirm(team, invoice, "BANK-TIME")
    year_end = membership_year_for(local_today(), 6).end
    days_left = (year_end - local_today()).days
    record = member_service.get_member(db_session, uuid.UUID(member["id"]))
    # (Checked directly: travelling weeks ahead would also expire the test's login session.)
    with clock.travel(timedelta(days=days_left + 5)):
        assert member_service.member_status(db_session, record) == MemberStatus.GRACE
    with clock.travel(timedelta(days=days_left + 45)):
        assert member_service.member_status(db_session, record) == MemberStatus.EXPIRED


def test_bill_the_employer(team: Team, professional: MembershipCategory) -> None:
    org = team.membership.post(
        "/api/v1/organisations",
        json={"name": "Bank of Uganda", "email": "hr@bou.example", "tin": "100"},
    ).json()
    member = _member(team.membership, professional, organisation_id=org["id"])
    result = team.membership.post(
        f"{M}/{member['id']}/bill", json={"bill_organisation": True, "issue": False}
    ).json()
    invoice = team.finance.get(f"/api/v1/billing/invoices/{result['invoice']['id']}").json()
    assert invoice["customer_name"] == "Bank of Uganda"
    assert invoice["customer_tin"] == "100"
    assert invoice["customer_reference"].startswith("For Jane Nakato")
    assert invoice["organisation_id"] == org["id"]
    orgs = team.membership.get("/api/v1/organisations").json()["items"]
    assert orgs[0]["member_count"] == 1


def test_resigned_member_cannot_be_billed(team: Team, professional: MembershipCategory) -> None:
    member = _member(team.membership, professional)
    changed = team.membership.post(
        f"{M}/{member['id']}/lifecycle",
        json={"lifecycle": "resigned", "reason": "Left the profession"},
    )
    assert changed.json()["status"] == "resigned"
    assert team.membership.post(f"{M}/{member['id']}/bill", json={}).status_code == 422


def test_past_year_needs_approval(team: Team, professional: MembershipCategory) -> None:
    member = _member(team.membership, professional)
    response = team.membership.post(
        f"{M}/{member['id']}/periods",
        json={"year_start": "2025-06-01", "reason": "Paid in ERP, receipt 991"},
    )
    assert response.status_code == 202
    assert team.membership.get(f"{M}/{member['id']}").json()["periods"] == []
    team.manager.post(f"/api/v1/approvals/{response.json()['approval']['id']}/approve", json={})
    periods = team.membership.get(f"{M}/{member['id']}").json()["periods"]
    assert (periods[0]["label"], periods[0]["source"], periods[0]["status"]) == (
        "2025/26",
        "manual",
        "paid",
    )


def test_status_counts_and_filter(team: Team, professional: MembershipCategory) -> None:
    _member(team.membership, professional)
    resigned = _member(team.membership, professional, first_name="Old", email="old@example.com")
    team.membership.post(
        f"{M}/{resigned['id']}/lifecycle", json={"lifecycle": "resigned", "reason": "Retired"}
    )
    counts = {c["status"]: c["count"] for c in team.membership.get(f"{M}/status-counts").json()}
    assert counts["never_paid"] == 1
    assert counts["resigned"] == 1
    listed = team.membership.get(M, params={"status": "resigned"}).json()["items"]
    assert [m["full_name"] for m in listed] == ["Old Nakato"]


# --- Import ------------------------------------------------------------------------

CSV = """Membership No,Surname,First Name,Email,Phone,Category,Employer,Paid Until,Status
IIA-001,Okello,Peter,peter@example.com,0772000001,Professional / Full member,Bank of Uganda,2025/26,Active
IIA-002,Namuli,Grace,grace@example.com,0772000002,PROFESSIONAL,URA,31/05/2023,Active
IIA-003,Mugisha,John,not-an-email,0772000003,Professional,MTN,2019/20,Resigned
IIA-004,,Single,,0772000004,Professional,,2025/26,Active
IIA-001,Duplicate,Row,dup@example.com,,Professional,,2025/26,Active
IIA-006,Achieng,Mary,mary@example.com,,Student,,2025/26,Active
"""


def _upload(
    client: TestClient, path: str, content: str, mapping: dict[str, Any] | None = None
) -> Any:
    data = {"mapping": json.dumps(mapping)} if mapping is not None else {}
    return client.post(
        f"/api/v1/member-imports{path}",
        files={"file": ("members.csv", content.encode(), "text/csv")},
        data=data,
    )


def test_import_preview_check_and_commit(team: Team) -> None:
    preview = _upload(team.membership, "/preview", CSV).json()
    mapping = preview["suggested_mapping"]
    assert mapping["iia_global_id"] == "Membership No"
    assert mapping["last_name"] == "Surname"
    assert mapping["first_name"] == "First Name"
    assert mapping["paid_through"] == "Paid Until"
    assert mapping["category"] == "Category"

    check = _upload(team.membership, "/check", CSV, mapping).json()
    rows = {r["row"]: r for r in check["rows"]}
    assert check["summary"]["create"] == 3
    assert rows[2]["paid_year"] == "2025/26"
    assert any("not valid" in w for w in rows[4]["warnings"])  # bad email dropped, still imported
    assert rows[5]["action"] == "error"  # only one name
    assert "also appears on row 2" in rows[6]["errors"][0]  # duplicate member number
    assert "Unknown membership category" in rows[7]["errors"][0]
    assert team.membership.get(M).json()["total"] == 0  # dry run saved nothing

    result = _upload(team.membership, "", CSV, mapping)
    assert result.status_code == 201, result.text
    assert (result.json()["created_count"], result.json()["skipped_count"]) == (3, 3)

    members = {m["iia_global_id"]: m for m in team.membership.get(M).json()["items"]}
    assert members["IIA-002"]["status"] in {"expired", "lapsed"}
    assert members["IIA-003"]["status"] == "resigned"
    assert members["IIA-001"]["employer"] == "Bank of Uganda"

    again = _upload(team.membership, "/check", CSV, mapping).json()
    assert again["summary"]["create"] == 0
    assert again["summary"]["unchanged"] == 3


def test_reimport_updates_existing_members(team: Team) -> None:
    first = "Member ID,Full Name,Email,Paid Until\nIIA-9,Ruth Auma,ruth@example.com,2024/25\n"
    _upload(
        team.membership,
        "",
        first,
        {
            "iia_global_id": "Member ID",
            "full_name": "Full Name",
            "email": "Email",
            "paid_through": "Paid Until",
        },
    )
    newer = "Member ID,Full Name,Email,Paid Until\nIIA-9,Ruth Auma,ruth.auma@example.com,2025/26\n"
    mapping = {
        "iia_global_id": "Member ID",
        "full_name": "Full Name",
        "email": "Email",
        "paid_through": "Paid Until",
    }
    check = _upload(team.membership, "/check", newer, mapping).json()
    assert check["rows"][0]["action"] == "update"
    assert set(check["rows"][0]["changed"]) == {"email", "paid_year"}
    _upload(team.membership, "", newer, mapping)
    member = team.membership.get(M, params={"q": "Ruth"}).json()["items"][0]
    assert member["email"] == "ruth.auma@example.com"
    assert member["paid_through"] == "2026-05-31"


def test_import_requires_a_name_column(team: Team) -> None:
    response = _upload(team.membership, "/check", "Email\na@example.com\n", {"email": "Email"})
    assert response.status_code == 422


def test_export_csv(team: Team, professional: MembershipCategory) -> None:
    _member(team.membership, professional, email="x@example.com", iia_global_id="EXP-1")
    response = team.membership.get(f"{M}/export.csv")
    assert response.headers["content-type"].startswith("text/csv")
    text = response.content.decode("utf-8-sig")
    assert "EXP-1,,Jane,Nakato,x@example.com" in text
