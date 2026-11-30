from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.modules.billing.models import CatalogItem
from app.modules.settings.service import local_today, membership_year_for, next_number
from tests.factories import MakeStaff, SignIn

B = "/api/v1/billing"


@dataclass
class Team:
    finance: TestClient
    finance2: TestClient
    manager: TestClient
    bizdev: TestClient
    admin: TestClient


@pytest.fixture
def team(sign_in: SignIn, make_staff: MakeStaff) -> Team:
    return Team(
        finance=sign_in(make_staff(SystemRole.FINANCE_OFFICER, name="Naswiba")),
        finance2=sign_in(make_staff(SystemRole.FINANCE_OFFICER, name="Second Finance")),
        manager=sign_in(make_staff(SystemRole.MANAGEMENT, name="Bridgette")),
        bizdev=sign_in(make_staff(SystemRole.BUSINESS_DEVELOPMENT, name="BizDev")),
        admin=sign_in(make_staff(SystemRole.SYSTEM_ADMIN, name="Admin")),
    )


def _item(db: Session, code: str) -> CatalogItem:
    item = db.scalar(select(CatalogItem).where(CatalogItem.code == code))
    assert item is not None
    return item


def _issued_invoice(
    client: TestClient,
    db: Session,
    *,
    lines: list[dict[str, Any]] | None = None,
    email: str | None = "member@example.com",
) -> dict[str, Any]:
    sub = _item(db, "MEMBERSHIP-ANNUAL-FULL")
    body = {
        "customer_name": "Jane Auditor",
        "customer_email": email,
        "customer_reference": "IIA-12345",
        "lines": lines or [{"catalog_item_id": str(sub.id)}],
    }
    draft = client.post(f"{B}/invoices", json=body)
    assert draft.status_code == 201, draft.text
    issued = client.post(f"{B}/invoices/{draft.json()['id']}/issue", json={"send_email": True})
    assert issued.status_code == 200, issued.text
    result: dict[str, Any] = issued.json()
    return result


def _pay(
    client: TestClient, invoice: dict[str, Any], amount: str, ref: str, **extra: Any
) -> dict[str, Any]:
    body = {
        "method": "mtn_mobile_money",
        "amount": amount,
        "received_on": date.today().isoformat(),
        "external_reference": ref,
        "allocations": [{"invoice_id": invoice["id"], "amount": amount}] if invoice else [],
        **extra,
    }
    response = client.post(f"{B}/payments", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


# --- Settings & numbering ------------------------------------------------------


def test_membership_year_runs_june_to_may() -> None:
    year = membership_year_for(date(2026, 11, 30), start_month=6)
    assert (year.start, year.end, year.label) == (date(2026, 6, 1), date(2027, 5, 31), "2026/27")
    early = membership_year_for(date(2027, 3, 1), start_month=6)
    assert early.label == "2026/27"
    calendar = membership_year_for(date(2026, 3, 1), start_month=1)
    assert (calendar.end, calendar.label) == (date(2026, 12, 31), "2026")


def test_document_numbers_are_sequential_per_year(db_session: Session) -> None:
    first = next_number(db_session, key="test", prefix="T", on=date(2026, 1, 5))
    second = next_number(db_session, key="test", prefix="T", on=date(2026, 7, 5))
    new_year = next_number(db_session, key="test", prefix="T", on=date(2027, 1, 1))
    assert (first, second, new_year) == ("T-2026-000001", "T-2026-000002", "T-2027-000001")


def test_only_settings_managers_edit_organisation(team: Team) -> None:
    assert team.finance.get("/api/v1/settings/organisation").json()["currency"] == "UGX"
    assert (
        team.finance.patch("/api/v1/settings/organisation", json={"tin": "1000"}).status_code == 403
    )
    response = team.admin.patch(
        "/api/v1/settings/organisation",
        json={"tin": "1000123456", "payment_instructions": "MTN merchant code 123456"},
    )
    assert response.status_code == 200
    assert response.json()["tin"] == "1000123456"
    assert team.admin.get("/api/v1/settings/membership-year").json()["label"]


# --- Fees need a second person -------------------------------------------------


def test_price_change_takes_effect_only_after_approval(team: Team, db_session: Session) -> None:
    sub = _item(db_session, "MEMBERSHIP-ANNUAL-FULL")
    response = team.bizdev.post(f"{B}/catalog/{sub.id}/price", json={"unit_price": "500000"})
    assert response.status_code == 202
    approval_id = response.json()["approval"]["id"]

    db_session.refresh(sub)
    assert sub.unit_price == Decimal("450000.00")

    assert team.bizdev.post(f"/api/v1/approvals/{approval_id}/approve", json={}).status_code == 403
    assert team.manager.post(f"/api/v1/approvals/{approval_id}/approve", json={}).status_code == 200
    db_session.refresh(sub)
    assert sub.unit_price == Decimal("500000.00")


def test_stale_price_request_is_refused(team: Team, db_session: Session) -> None:
    sub = _item(db_session, "MEMBERSHIP-ANNUAL-FULL")
    approval_id = team.bizdev.post(
        f"{B}/catalog/{sub.id}/price", json={"unit_price": "460000"}
    ).json()["approval"]["id"]
    sub.unit_price = Decimal("470000")  # changed some other way in the meantime
    db_session.flush()
    assert team.manager.post(f"/api/v1/approvals/{approval_id}/approve", json={}).status_code == 409


def test_new_category_creates_its_fee_items_on_approval(team: Team) -> None:
    response = team.bizdev.post(
        "/api/v1/membership/categories",
        json={
            "code": "student",
            "name": "Student member",
            "joining_fee": "20000",
            "annual_fee": "50000",
            "reactivation_fee": "0",
        },
    )
    assert response.status_code == 202
    team.manager.post(f"/api/v1/approvals/{response.json()['approval']['id']}/approve", json={})

    categories = {c["code"]: c for c in team.finance.get("/api/v1/membership/categories").json()}
    student = categories["STUDENT"]
    assert student["annual_fee"]["unit_price"] == "50000.00"
    assert student["joining_fee"]["code"] == "STUDENT-JOINING"
    assert categories["PROFESSIONAL"]["annual_fee"]["unit_price"] == "450000.00"


def test_events_officer_cannot_see_billing(sign_in: SignIn, make_staff: MakeStaff) -> None:
    events = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    assert events.get(f"{B}/invoices").status_code == 403
    assert events.get(f"{B}/catalog").status_code == 403


# --- Invoices ------------------------------------------------------------------


def test_issue_invoice_numbers_and_emails_pdf(
    team: Team, db_session: Session, mailbox: MemoryEmailSender
) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    year = local_today().year
    assert invoice["number"] == f"INV-{year}-000001"
    assert invoice["status"] == "issued"
    assert invoice["total"] == "450000.00"
    assert invoice["due_date"]

    email = mailbox.outbox[-1]
    assert email.to == "member@example.com"
    assert invoice["number"] in email.subject
    assert email.attachments[0].content.startswith(b"%PDF")

    pdf = team.finance.get(f"{B}/invoices/{invoice['id']}/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")


def test_catalog_prices_cannot_be_overridden(team: Team, db_session: Session) -> None:
    sub = _item(db_session, "MEMBERSHIP-ANNUAL-FULL")
    response = team.finance.post(
        f"{B}/invoices",
        json={
            "customer_name": "Discount Seeker",
            "lines": [{"catalog_item_id": str(sub.id), "unit_price": "100000"}],
        },
    )
    assert response.status_code == 422
    assert "fee catalog" in response.json()["error"]["message"]


def test_donation_and_ad_hoc_lines(team: Team, db_session: Session) -> None:
    donation = _item(db_session, "DONATION")
    response = team.finance.post(
        f"{B}/invoices",
        json={
            "customer_name": "Sponsor Ltd",
            "lines": [
                {"catalog_item_id": str(donation.id), "unit_price": "250000"},
                {
                    "description": "Gold sponsorship package",
                    "unit_price": "5000000",
                    "quantity": "1",
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["total"] == "5250000.00"
    no_price = team.finance.post(
        f"{B}/invoices",
        json={"customer_name": "X Ltd", "lines": [{"catalog_item_id": str(donation.id)}]},
    )
    assert no_price.status_code == 422


def test_issued_invoices_are_immutable(team: Team, db_session: Session) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    sub = _item(db_session, "MEMBERSHIP-ANNUAL-FULL")
    body = {"customer_name": "Changed", "lines": [{"catalog_item_id": str(sub.id)}]}
    assert team.finance.put(f"{B}/invoices/{invoice['id']}", json=body).status_code == 409
    assert team.finance.delete(f"{B}/invoices/{invoice['id']}").status_code == 409


# --- Payments --------------------------------------------------------------------


def test_payment_confirmed_by_second_person_issues_receipt(
    team: Team, db_session: Session, mailbox: MemoryEmailSender
) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    payment = _pay(team.finance, invoice, "450000", "MP240101.1234.A00001")
    assert payment["status"] == "pending"
    assert team.finance.get(f"{B}/invoices/{invoice['id']}").json()["status"] == "issued"

    own = team.finance.post(f"{B}/payments/{payment['id']}/confirm")
    assert own.status_code == 403

    confirmed = team.finance2.post(f"{B}/payments/{payment['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["receipt_number"] == f"RCT-{local_today().year}-000001"
    assert body["confirmed_by"]["full_name"] == "Second Finance"

    paid = team.finance.get(f"{B}/invoices/{invoice['id']}").json()
    assert (paid["status"], paid["balance"]) == ("paid", "0.00")
    assert paid["payments"][0]["receipt_number"] == body["receipt_number"]

    assert mailbox.outbox[-1].subject.startswith(f"Receipt {body['receipt_number']}")
    receipt = team.finance.get(f"{B}/payments/{payment['id']}/receipt.pdf")
    assert receipt.content.startswith(b"%PDF")


def test_second_person_rule_can_be_switched_off(team: Team, db_session: Session) -> None:
    team.admin.patch(
        "/api/v1/settings/organisation", json={"payments_require_second_person": False}
    )
    invoice = _issued_invoice(team.finance, db_session)
    payment = _pay(team.finance, invoice, "450000", "CASH-001", method="cash")
    assert team.finance.post(f"{B}/payments/{payment['id']}/confirm").status_code == 200


def test_partial_payments_and_overallocation(team: Team, db_session: Session) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    first = _pay(team.finance, invoice, "200000", "REF-1")
    team.finance2.post(f"{B}/payments/{first['id']}/confirm")
    partly = team.finance.get(f"{B}/invoices/{invoice['id']}").json()
    assert (partly["status"], partly["balance"]) == ("partially_paid", "250000.00")

    too_much = team.finance.post(
        f"{B}/payments",
        json={
            "method": "bank_transfer",
            "amount": "300000",
            "received_on": date.today().isoformat(),
            "allocations": [{"invoice_id": invoice["id"], "amount": "300000"}],
        },
    )
    assert too_much.status_code == 422
    assert "250,000" in too_much.json()["error"]["message"]


def test_overpayment_is_kept_as_credit_and_can_be_applied(team: Team, db_session: Session) -> None:
    first = _issued_invoice(team.finance, db_session)
    second = _issued_invoice(team.finance, db_session)
    payment = team.finance.post(
        f"{B}/payments",
        json={
            "method": "bank_transfer",
            "amount": "900000",
            "received_on": date.today().isoformat(),
            "external_reference": "BANK-77",
            "allocations": [{"invoice_id": first["id"], "amount": "450000"}],
        },
    ).json()
    confirmed = team.finance2.post(f"{B}/payments/{payment['id']}/confirm").json()
    assert confirmed["unallocated"] == "450000.00"
    attention = team.finance.get(f"{B}/attention").json()
    assert attention["payments_with_unallocated_credit"] == 1

    applied = team.finance2.post(
        f"{B}/payments/{payment['id']}/allocate",
        json={"invoice_id": second["id"], "amount": "450000"},
    )
    assert applied.status_code == 200
    assert applied.json()["unallocated"] == "0.00"
    assert team.finance.get(f"{B}/invoices/{second['id']}").json()["status"] == "paid"


def test_duplicate_transaction_id_is_refused(team: Team, db_session: Session) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    _pay(team.finance, invoice, "100000", "MP-DUP-1")
    again = team.finance.post(
        f"{B}/payments",
        json={
            "method": "mtn_mobile_money",
            "amount": "100000",
            "received_on": date.today().isoformat(),
            "external_reference": "mp-dup-1",
        },
    )
    assert again.status_code == 409
    assert again.json()["error"]["details"]["payment_id"]


def test_reversal_needs_approval_and_reopens_invoice(team: Team, db_session: Session) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    payment = _pay(team.finance, invoice, "450000", "CHQ-1", method="cheque")
    team.finance2.post(f"{B}/payments/{payment['id']}/confirm")

    request = team.finance.post(
        f"{B}/payments/{payment['id']}/reverse", json={"reason": "Cheque bounced"}
    )
    assert request.status_code == 202
    approval_id = request.json()["approval"]["id"]
    assert team.finance.get(f"{B}/invoices/{invoice['id']}").json()["status"] == "paid"

    assert team.manager.post(f"/api/v1/approvals/{approval_id}/approve", json={}).status_code == 200
    assert team.finance.get(f"{B}/payments/{payment['id']}").json()["status"] == "reversed"
    reopened = team.finance.get(f"{B}/invoices/{invoice['id']}").json()
    assert (reopened["status"], reopened["balance"]) == ("issued", "450000.00")


def test_void_is_blocked_by_payments_and_needs_approval(team: Team, db_session: Session) -> None:
    paid_invoice = _issued_invoice(team.finance, db_session)
    _pay(team.finance, paid_invoice, "100000", "REF-V1")
    blocked = team.finance.post(
        f"{B}/invoices/{paid_invoice['id']}/void", json={"reason": "Mistake"}
    )
    assert blocked.status_code == 422

    invoice = _issued_invoice(team.finance, db_session)
    request = team.finance.post(
        f"{B}/invoices/{invoice['id']}/void", json={"reason": "Raised in error"}
    )
    assert request.status_code == 202
    team.manager.post(f"/api/v1/approvals/{request.json()['approval']['id']}/approve", json={})
    voided = team.finance.get(f"{B}/invoices/{invoice['id']}").json()
    assert (voided["status"], voided["void_reason"]) == ("void", "Raised in error")


# --- Statements --------------------------------------------------------------------


MTN_CSV = """Transaction ID,Date,From Name,From Number,Amount,Description
MP-EXISTING-1,{today},Jane Auditor,256772000001,"450,000",Membership
MP-NEW-2,{today},John Payer,256772000002,450000,Payment for {invoice}
MP-NEW-3,{today},Unknown Person,256772000003,75000,Misc
MP-OUT-4,{today},IIA Uganda,256772000004,-5000,Charges
"""


def test_statement_import_matches_and_creates_payments(team: Team, db_session: Session) -> None:
    known = _issued_invoice(team.finance, db_session)
    _pay(team.finance, known, "450000", "MP-EXISTING-1")
    target = _issued_invoice(team.finance, db_session)
    today = date.today().strftime("%d/%m/%Y")
    content = MTN_CSV.format(today=today, invoice=target["number"]).encode()

    preview = team.finance.post(
        f"{B}/statements/preview", files={"file": ("mtn.csv", content, "text/csv")}
    )
    assert preview.status_code == 200, preview.text
    mapping = preview.json()["suggested_mapping"]
    assert mapping["reference"] == "Transaction ID"
    assert mapping["amount"] == "Amount"
    assert mapping["payer_phone"] == "From Number"

    import_response = team.finance.post(
        f"{B}/statements",
        files={"file": ("mtn.csv", content, "text/csv")},
        data={"source": "mtn", "mapping": __import__("json").dumps(mapping)},
    )
    assert import_response.status_code == 201, import_response.text
    batch = import_response.json()
    assert (batch["row_count"], batch["credit_count"], batch["matched_count"]) == (4, 3, 1)

    lines = team.finance.get(f"{B}/statement-lines", params={"import_id": batch["id"]}).json()[
        "items"
    ]
    by_ref = {line["reference"]: line for line in lines}
    assert by_ref["MP-EXISTING-1"]["status"] == "matched"
    assert by_ref["MP-OUT-4"]["status"] == "ignored"
    suggested = by_ref["MP-NEW-2"]
    assert suggested["suggested_invoice_number"] == target["number"]

    payment = team.finance.post(
        f"{B}/statement-lines/{suggested['id']}/create-payment",
        json={"allocations": [{"invoice_id": target["id"], "amount": "450000"}]},
    )
    assert payment.status_code == 200, payment.text
    assert payment.json()["status"] == "confirmed"
    assert payment.json()["statement_verified"] is True
    assert team.finance.get(f"{B}/invoices/{target['id']}").json()["status"] == "paid"

    ignored = team.finance.post(
        f"{B}/statement-lines/{by_ref['MP-NEW-3']['id']}/ignore", json={"reason": "Not IIA income"}
    )
    assert ignored.json()["status"] == "ignored"

    again = team.finance.post(
        f"{B}/statements",
        files={"file": ("mtn.csv", content, "text/csv")},
        data={"source": "mtn", "mapping": __import__("json").dumps(mapping)},
    )
    assert again.status_code == 201, again.text
    # Every line was seen before (including the ignored debit), so nothing is re-processed.
    assert (again.json()["credit_count"], again.json()["duplicate_count"]) == (0, 4)


def test_statement_import_requires_date_and_amount_columns(team: Team) -> None:
    content = b"Ref,Value\nA,1\n"
    response = team.finance.post(
        f"{B}/statements",
        files={"file": ("x.csv", content, "text/csv")},
        data={"source": "bank", "mapping": '{"reference": "Ref"}'},
    )
    assert response.status_code == 422
    assert "date" in response.json()["error"]["message"]


def test_attention_summary(team: Team, db_session: Session) -> None:
    invoice = _issued_invoice(team.finance, db_session)
    _pay(team.finance, invoice, "100000", "REF-ATT")
    summary = team.finance.get(f"{B}/attention").json()
    assert summary["payments_awaiting_confirmation"] == 1
    assert summary["overdue_invoices"] == 0
