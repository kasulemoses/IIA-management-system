import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.membership.status import MemberStatus


class YearRef(BaseModel):
    label: str
    start: date
    end: date


class RenewalOverview(BaseModel):
    year: YearRef
    next_year: YearRef
    members: int
    paid: int
    invoiced_unpaid: int
    not_billed: int
    no_category: int
    reminder_days: list[int]
    reminders_due_today: int


class BulkIn(BaseModel):
    year_start: date
    statuses: list[MemberStatus] = Field(
        default_factory=lambda: [MemberStatus.ACTIVE, MemberStatus.GRACE, MemberStatus.EXPIRED],
        min_length=1,
    )
    limit: int = Field(default=100, ge=1, le=200)


class BulkPreview(BaseModel):
    year: YearRef
    to_bill: int
    by_status: dict[str, int]
    already_billed: int
    no_category: int
    other_status: int
    sample: list[str]


class BilledRow(BaseModel):
    member_id: uuid.UUID
    member_name: str
    invoice_number: str | None
    total: Decimal
    notes: list[str]


class FailedRow(BaseModel):
    member_id: uuid.UUID
    member_name: str
    reason: str


class BulkResultOut(BaseModel):
    billed: list[BilledRow]
    failed: list[FailedRow]
    remaining: int


class DueReminderOut(BaseModel):
    member_id: uuid.UUID
    member_name: str
    email: str | None
    paid_through: date | None
    when: str


class RemindersSent(BaseModel):
    sent: int
    reminders: list[DueReminderOut]
