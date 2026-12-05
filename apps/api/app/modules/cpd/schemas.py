import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.cpd.models import ActivityType


class CpdRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: str
    status: str
    title: str
    provider: str | None
    activity_type: str
    activity_date: date
    hours: Decimal
    hours_claimed: Decimal | None
    description: str | None
    event_id: uuid.UUID | None
    has_evidence: bool = False
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class CpdYearOut(BaseModel):
    year: int
    target: int
    approved: Decimal
    pending: Decimal
    remaining: Decimal
    records: list[CpdRecordOut]


class CpdRecordIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    provider: str | None = Field(default=None, max_length=200)
    activity_type: ActivityType = ActivityType.OTHER
    activity_date: date
    hours: Decimal = Field(gt=0, le=200, decimal_places=1)
    description: str | None = Field(default=None, max_length=2000)


class ApproveIn(BaseModel):
    hours: Decimal | None = Field(default=None, gt=0, le=200, decimal_places=1)
    note: str | None = Field(default=None, max_length=1000)


class RejectIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


class SubmissionOut(CpdRecordOut):
    member_id: uuid.UUID
    member_name: str
    membership_number: str | None
    submitted_by_id: uuid.UUID | None


class CertificateOut(BaseModel):
    id: uuid.UUID
    number: str
    name: str
    event_id: uuid.UUID
    event_title: str
    event_dates: str
    cpd_hours: Decimal | None
    issued_at: datetime
    verify_url: str


class EventCertificateRow(BaseModel):
    attendee_id: uuid.UUID
    full_name: str
    certificate_name: str | None
    email: str | None
    member_id: uuid.UUID | None
    state: str
    certificate_id: uuid.UUID | None
    certificate_number: str | None
    cleared: bool
    emailed_at: datetime | None


class EventCertificatesOut(BaseModel):
    finished: bool
    cpd_hours: Decimal | None
    rows: list[EventCertificateRow]


class IssueResult(BaseModel):
    issued: int


class ClearanceIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class ClearanceOut(BaseModel):
    approval_id: uuid.UUID
    status: str


class CertificateCheckOut(BaseModel):
    valid: bool
    number: str
    name: str
    event_title: str
    event_dates: str
    cpd_hours: Decimal | None
    issued_on: date
