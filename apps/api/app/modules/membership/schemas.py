import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.billing.schemas import ApprovalPending, InvoiceSummary
from app.modules.membership.models import Lifecycle
from app.modules.membership.status import MemberStatus

Text200 = Field(default=None, max_length=200)


class OrganisationIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    tin: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    sector: str | None = Field(default=None, max_length=120)
    contact_name: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class OrganisationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    tin: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    sector: str | None = Field(default=None, max_length=120)
    contact_name: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class OrganisationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    tin: str | None
    email: str | None
    phone: str | None
    address: str | None
    sector: str | None
    contact_name: str | None
    notes: str | None
    member_count: int = 0


class CategoryRef(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class OrganisationRef(BaseModel):
    id: uuid.UUID
    name: str


class MemberFields(BaseModel):
    iia_global_id: str | None = Field(default=None, max_length=50)
    title: str | None = Field(default=None, max_length=30)
    other_names: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    alt_phone: str | None = Field(default=None, max_length=50)
    gender: str | None = Field(default=None, max_length=30)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=80)
    national_id: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    district: str | None = Field(default=None, max_length=80)
    organisation_id: uuid.UUID | None = None
    employer_name: str | None = Text200
    job_title: str | None = Text200
    sector: str | None = Field(default=None, max_length=120)
    category_id: uuid.UUID | None = None
    first_joined_on: date | None = None
    newsletter_opt_in: bool | None = None
    notes: str | None = Field(default=None, max_length=4000)


class MemberCreate(MemberFields):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)


class MemberUpdate(MemberFields):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)


class MemberSummary(BaseModel):
    id: uuid.UUID
    full_name: str
    iia_global_id: str | None
    email: str | None
    phone: str | None
    employer: str | None
    category: CategoryRef | None
    status: MemberStatus
    status_label: str
    paid_through: date | None


class PeriodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    year_start: date
    year_end: date
    label: str
    status: str
    source: str
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    paid_on: date | None
    notes: str | None


class MemberOut(MemberSummary):
    first_name: str
    last_name: str
    title: str | None
    other_names: str | None
    alt_phone: str | None
    gender: str | None
    date_of_birth: date | None
    nationality: str | None
    national_id: str | None
    address: str | None
    district: str | None
    organisation: OrganisationRef | None
    employer_name: str | None
    job_title: str | None
    sector: str | None
    lifecycle: Lifecycle
    lifecycle_reason: str | None
    first_joined_on: date | None
    newsletter_opt_in: bool
    source: str
    notes: str | None
    created_at: datetime
    periods: list[PeriodOut]
    invoices: list[InvoiceSummary]
    # Member portal login: none | invited | active | disabled
    portal_access: str = "none"
    portal_last_login_at: datetime | None = None
    pending_profile_change_id: uuid.UUID | None = None


class LifecycleChange(BaseModel):
    lifecycle: Lifecycle
    reason: str = Field(min_length=3, max_length=2000)


class BillYear(BaseModel):
    year_start: date | None = Field(
        default=None, description="Any date in the membership year; default: the year due"
    )
    bill_organisation: bool = False
    include_joining_fee: bool | None = None
    issue: bool = True


class BillYearResult(BaseModel):
    invoice: InvoiceSummary
    period: PeriodOut
    notes: list[str]


class RecordPeriod(BaseModel):
    year_start: date = Field(description="Any date in the membership year paid")
    reason: str = Field(min_length=3, max_length=2000)


class StatusCount(BaseModel):
    status: MemberStatus
    label: str
    count: int


class ImportPreviewOut(BaseModel):
    headers: list[str]
    sample: list[dict[str, str]]
    suggested_mapping: dict[str, str | None]
    labels: dict[str, str]
    row_count: int


class ImportCheckOut(BaseModel):
    summary: dict[str, int]
    rows: list[dict[str, Any]]


class MemberImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    row_count: int
    created_count: int
    updated_count: int
    skipped_count: int
    imported_at: datetime
    report: list[dict[str, Any]] | None = None


__all__ = ["ApprovalPending"]
