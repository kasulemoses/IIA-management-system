import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.standing.models import LetterStatus


class VerificationOut(BaseModel):
    name: str
    membership_number: str | None
    status: str
    status_label: str
    good_standing: bool
    checked_at: datetime


class LetterCheckOut(BaseModel):
    number: str
    member_name: str
    issued_on: date | None
    valid_until: date | None
    status: str
    currently_valid: bool
    member_status_label: str


class LetterIn(BaseModel):
    addressed_to: str | None = Field(default=None, max_length=300)
    purpose: str | None = Field(default=None, max_length=1000)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class LetterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    status: LetterStatus
    addressed_to: str | None
    purpose: str | None
    invoice_id: uuid.UUID | None
    issued_at: datetime | None
    valid_until: date | None
    created_at: datetime
    verify_url: str = ""


class CardOut(BaseModel):
    full_name: str
    membership_number: str | None
    category: str | None
    status: str
    status_label: str
    good_standing: bool
    paid_through: date | None
    verify_url: str
    has_photo: bool
