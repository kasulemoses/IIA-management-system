import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, EmailStr, Field

from app.modules.identity.schemas import UserRef
from app.modules.membership.status import MemberStatus
from app.modules.portal.accounts import PortalAccess
from app.modules.portal.models import (
    ChangeStatus,
    NoticeAudience,
    SupportCategory,
    SupportStatus,
)

# --- Accounts -------------------------------------------------------------------


class ActivationRequest(BaseModel):
    email: EmailStr


class PortalAccessUpdate(BaseModel):
    enabled: bool


class PortalAccessOut(BaseModel):
    state: PortalAccess
    email: str | None
    last_login_at: datetime | None


# --- Profile --------------------------------------------------------------------


class DirectProfileUpdate(BaseModel):
    """Details a member may change themselves, straight away."""

    phone: str | None = Field(default=None, max_length=50)
    alt_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    district: str | None = Field(default=None, max_length=80)
    employer_name: str | None = Field(default=None, max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    sector: str | None = Field(default=None, max_length=120)
    newsletter_opt_in: bool | None = None


class ReviewedProfileChange(BaseModel):
    """Identity details: a membership officer checks these before they change."""

    title: str | None = Field(default=None, max_length=30)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    other_names: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    gender: str | None = Field(default=None, max_length=30)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=80)
    national_id: str | None = Field(default=None, max_length=50)


class ProfileChangeIn(BaseModel):
    changes: ReviewedProfileChange
    note: str | None = Field(default=None, max_length=1000)


class FieldChange(BaseModel):
    field: str
    label: str
    from_value: str | None
    to_value: str | None


class ProfileChangeOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    status: ChangeStatus
    changes: list[FieldChange]
    note: str | None
    requested_at: datetime
    decided_by: UserRef | None
    decided_at: datetime | None
    decision_note: str | None


class DecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class RejectIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


class PortalProfile(BaseModel):
    id: uuid.UUID
    iia_global_id: str | None
    title: str | None
    first_name: str
    last_name: str
    other_names: str | None
    full_name: str
    email: str | None
    phone: str | None
    alt_phone: str | None
    gender: str | None
    date_of_birth: date | None
    nationality: str | None
    national_id: str | None
    address: str | None
    district: str | None
    organisation: str | None
    employer_name: str | None
    job_title: str | None
    sector: str | None
    category: str | None
    first_joined_on: date | None
    newsletter_opt_in: bool
    pending_change: ProfileChangeOut | None
    lifecycle: str = "member"


# --- Dashboard ------------------------------------------------------------------


class Standing(BaseModel):
    status: MemberStatus
    label: str
    good_standing: bool
    paid_through: date | None
    category: str | None
    iia_global_id: str | None
    member_since: date | None
    # Plain-language next step, e.g. "Pay invoice INV-2026-000012 to renew".
    message: str


class MoneyTotal(BaseModel):
    count: int
    amount: Decimal
    currency: str


class PortalTicket(BaseModel):
    attendee_id: uuid.UUID
    name: str
    ticket_type: str
    code: str | None  # only for confirmed bookings
    status: str


class PortalRegistration(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    is_booker: bool
    event_id: uuid.UUID
    event_title: str
    event_slug: str
    starts_at: datetime
    ends_at: datetime
    is_past: bool
    venue: str | None
    online_url: str | None
    total: Decimal
    currency: str
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    tickets: list[PortalTicket]


class NoticeOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    pinned: bool
    published_at: datetime | None
    expires_at: datetime | None
    is_read: bool = False


class RenewalInfo(BaseModel):
    year_label: str
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    balance: Decimal | None
    currency: str


class Overview(BaseModel):
    full_name: str
    first_name: str
    email: str | None
    standing: Standing
    outstanding: MoneyTotal
    upcoming: list[PortalRegistration]
    notices: list[NoticeOut]
    unread_notices: int
    open_support: int
    pending_change: bool
    payment_instructions: str
    renewal: RenewalInfo | None = None
    lifecycle: str = "member"


# --- Billing --------------------------------------------------------------------


class PortalInvoice(BaseModel):
    id: uuid.UUID
    number: str | None
    status: str
    description: str
    issue_date: date | None
    due_date: date | None
    currency: str
    total: Decimal
    amount_paid: Decimal
    balance: Decimal
    is_overdue: bool


class PortalPayment(BaseModel):
    id: uuid.UUID
    received_on: date
    method: str
    amount: Decimal
    currency: str
    external_reference: str | None
    receipt_number: str | None
    invoices: list[str]


# --- Notices (staff) ------------------------------------------------------------


class NoticeIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=10_000)
    audience: NoticeAudience = NoticeAudience.ALL_MEMBERS
    pinned: bool = False
    publish: bool = False
    expires_at: datetime | None = None


class StaffNoticeOut(NoticeOut):
    audience: NoticeAudience
    state: str  # draft | scheduled | live | expired
    read_count: int
    created_by: UserRef | None
    updated_at: datetime


# --- Support --------------------------------------------------------------------


class SupportIn(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    category: SupportCategory
    body: str = Field(min_length=3, max_length=10_000)


class SupportReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)


class SupportMessageOut(BaseModel):
    id: uuid.UUID
    from_staff: bool
    author_name: str
    body: str
    created_at: datetime


class SupportSummary(BaseModel):
    id: uuid.UUID
    reference: str
    subject: str
    category: SupportCategory
    status: SupportStatus
    member_id: uuid.UUID
    member_name: str
    created_at: datetime
    last_message_at: datetime
    message_count: int


class SupportOut(SupportSummary):
    messages: list[SupportMessageOut]
    closed_at: datetime | None


def as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


class StaffReplyIn(SupportReplyIn):
    close: bool = False


class MarkReadIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=200)
