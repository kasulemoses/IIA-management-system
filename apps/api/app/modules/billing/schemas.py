import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.approvals.schemas import ApprovalOut
from app.modules.billing.models import (
    InvoiceStatus,
    ItemKind,
    PaymentMethod,
    PaymentStatus,
    StatementLineStatus,
    StatementSource,
)
from app.modules.identity.schemas import UserRef

Amount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
TaxRate = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
Note = Annotated[str, Field(min_length=3, max_length=2000)]


class ApprovalPending(BaseModel):
    """Returned (HTTP 202) when a change has been sent for a second person's approval."""

    approval: ApprovalOut


# --- Catalog & categories --------------------------------------------------------


class CatalogItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str
    kind: ItemKind
    unit_price: Decimal
    currency: str
    tax_rate: Decimal
    allow_custom_amount: bool
    is_active: bool
    revenue_account: str | None


class CatalogItemCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    kind: ItemKind
    unit_price: Price
    tax_rate: TaxRate = Decimal(0)
    allow_custom_amount: bool = False
    revenue_account: str | None = Field(default=None, max_length=50)
    note: str | None = Field(default=None, max_length=2000)


class CatalogItemUpdate(BaseModel):
    """Details that don't affect price; applied immediately."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    revenue_account: str | None = Field(default=None, max_length=50)


class PriceChange(BaseModel):
    unit_price: Price
    note: str | None = Field(default=None, max_length=2000)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str
    requirements: str
    is_active: bool
    sort_order: int
    joining_fee: CatalogItemOut | None
    annual_fee: CatalogItemOut | None
    reactivation_fee: CatalogItemOut | None


class CategoryCreate(BaseModel):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    requirements: str | None = Field(default=None, max_length=4000)
    joining_fee: Price
    annual_fee: Price
    reactivation_fee: Price
    note: str | None = Field(default=None, max_length=2000)


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    requirements: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


# --- Invoices ------------------------------------------------------------------


class InvoiceLineIn(BaseModel):
    catalog_item_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    quantity: Quantity = Decimal(1)
    unit_price: Price | None = None


class InvoiceIn(BaseModel):
    customer_name: str = Field(min_length=2, max_length=200)
    customer_email: EmailStr | None = None
    customer_phone: str | None = Field(default=None, max_length=50)
    customer_address: str | None = Field(default=None, max_length=1000)
    customer_tin: str | None = Field(default=None, max_length=30)
    customer_reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=100)


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    catalog_item_id: uuid.UUID | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    tax_rate: Decimal
    line_subtotal: Decimal
    line_tax: Decimal
    line_total: Decimal


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str | None
    status: InvoiceStatus
    customer_name: str
    customer_email: str | None
    customer_reference: str | None
    member_id: uuid.UUID | None = None
    organisation_id: uuid.UUID | None = None
    currency: str
    total: Decimal
    amount_paid: Decimal
    balance: Decimal
    issue_date: date | None
    due_date: date | None
    is_overdue: bool
    source: str
    created_at: datetime


class InvoicePayment(BaseModel):
    payment_id: uuid.UUID
    amount: Decimal
    status: PaymentStatus
    method: PaymentMethod
    received_on: date
    external_reference: str | None
    receipt_number: str | None


class InvoiceOut(InvoiceSummary):
    customer_phone: str | None
    customer_address: str | None
    customer_tin: str | None
    notes: str | None
    subtotal: Decimal
    tax_total: Decimal
    source_ref: str | None
    lines: list[InvoiceLineOut]
    payments: list[InvoicePayment]
    issued_at: datetime | None
    issued_by: UserRef | None
    created_by: UserRef | None
    voided_at: datetime | None
    void_reason: str | None


class IssueOptions(BaseModel):
    send_email: bool = True


class VoidRequest(BaseModel):
    reason: Note


# --- Payments ------------------------------------------------------------------


class AllocationIn(BaseModel):
    invoice_id: uuid.UUID
    amount: Amount


class PaymentIn(BaseModel):
    method: PaymentMethod
    amount: Amount
    received_on: date
    payer_name: str | None = Field(default=None, max_length=200)
    payer_phone: str | None = Field(default=None, max_length=50)
    external_reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=200)


class AllocationOut(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str | None
    customer_name: str
    amount: Decimal


class PaymentOut(BaseModel):
    id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    source: str
    amount: Decimal
    currency: str
    allocated: Decimal
    unallocated: Decimal
    received_on: date
    payer_name: str | None
    payer_phone: str | None
    external_reference: str | None
    notes: str | None
    statement_verified: bool
    allocations: list[AllocationOut]
    receipt_number: str | None
    recorded_by: UserRef | None
    confirmed_by: UserRef | None
    confirmed_at: datetime | None
    rejected_reason: str | None
    reversal_reason: str | None
    created_at: datetime


class RejectIn(BaseModel):
    reason: Note


class AllocateIn(BaseModel):
    invoice_id: uuid.UUID
    amount: Amount


# --- Statements ------------------------------------------------------------------


class StatementPreviewOut(BaseModel):
    headers: list[str]
    sample: list[dict[str, str]]
    suggested_mapping: dict[str, str | None]
    row_count: int


class StatementImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: StatementSource
    filename: str
    row_count: int
    credit_count: int
    matched_count: int
    duplicate_count: int
    uploaded_at: datetime
    uploaded_by: UserRef | None


class StatementLineOut(BaseModel):
    id: uuid.UUID
    import_id: uuid.UUID
    source: StatementSource
    line_number: int
    transaction_date: date | None
    amount: Decimal | None
    reference: str | None
    payer_name: str | None
    payer_phone: str | None
    narration: str | None
    status: StatementLineStatus
    payment_id: uuid.UUID | None
    suggested_invoice_id: uuid.UUID | None
    suggested_invoice_number: str | None
    error: str | None


class CreatePaymentFromLine(BaseModel):
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=200)


class MatchLine(BaseModel):
    payment_id: uuid.UUID


class IgnoreLine(BaseModel):
    reason: Note


class BillingAttentionOut(BaseModel):
    payments_awaiting_confirmation: int
    payments_with_unallocated_credit: int
    unmatched_statement_lines: int
    statement_lines_with_suggested_invoice: int
    partially_paid_invoices: int
    overdue_invoices: int
