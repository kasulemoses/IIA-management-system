import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, EmailStr, Field

from app.modules.applications.models import ApplicationStatus, DocumentKind


class RefereeRelationship(StrEnum):
    SUPERVISOR = "supervisor"
    IIA_MEMBER = "iia_member"


class ApplicationDetails(BaseModel):
    """Everything beyond name, email and phone. All optional while drafting."""

    title: str | None = Field(default=None, max_length=30)
    other_names: str | None = Field(default=None, max_length=100)
    gender: str | None = Field(default=None, max_length=30)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=80)
    national_id: str | None = Field(default=None, max_length=50)
    alt_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    district: str | None = Field(default=None, max_length=80)

    employer_name: str | None = Field(default=None, max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    sector: str | None = Field(default=None, max_length=120)
    years_experience: int | None = Field(default=None, ge=0, le=60)

    highest_qualification: str | None = Field(default=None, max_length=200)
    institution: str | None = Field(default=None, max_length=200)
    year_completed: int | None = Field(default=None, ge=1950, le=2100)
    professional_qualifications: str | None = Field(default=None, max_length=500)

    referee_name: str | None = Field(default=None, max_length=200)
    referee_relationship: RefereeRelationship | None = None
    referee_organisation: str | None = Field(default=None, max_length=200)
    referee_email: EmailStr | None = None
    referee_phone: str | None = Field(default=None, max_length=50)
    referee_member_id: str | None = Field(default=None, max_length=50)

    previous_member: bool | None = None
    previous_member_id: str | None = Field(default=None, max_length=50)


DECLARATIONS = {
    "accurate": "The information I have given is true and complete.",
    "code_of_ethics": "I will follow the IIA Code of Ethics and the Institute's rules.",
    "data_consent": (
        "IIA Uganda may process my personal data to handle this application and my "
        "membership, and share my details with IIA Global (Data Protection and Privacy Act 2019)."
    ),
}


# --- Applicant side ---------------------------------------------------------------


class PublicCategory(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str
    requirements: str
    joining_fee: Decimal | None
    annual_fee: Decimal | None
    currency: str


class StartIn(BaseModel):
    category_id: uuid.UUID
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)


class StartOut(BaseModel):
    # Set when a new application was created; otherwise a resume link was emailed.
    token: str | None
    reference: str | None
    message: str


class ResumeIn(BaseModel):
    email: EmailStr


class ApplicantUpdate(BaseModel):
    category_id: uuid.UUID | None = None
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=50)
    details: ApplicationDetails | None = None
    declarations: list[str] | None = None  # keys of DECLARATIONS ticked


class DocumentOut(BaseModel):
    id: uuid.UUID
    kind: DocumentKind
    filename: str
    content_type: str
    size: int
    uploaded_at: datetime


class InvoiceBrief(BaseModel):
    id: uuid.UUID
    number: str | None
    status: str
    total: Decimal
    balance: Decimal
    currency: str


class ApplicantView(BaseModel):
    id: uuid.UUID
    reference: str
    status: ApplicationStatus
    category_id: uuid.UUID
    category_name: str
    first_name: str
    last_name: str
    email: str
    phone: str | None
    details: ApplicationDetails
    declarations: list[str]
    declaration_texts: dict[str, str]
    documents: list[DocumentOut]
    missing: list[str]  # what still stops submission, in plain words
    warnings: list[str]
    editable: bool
    submitted_at: datetime | None
    return_message: str | None
    decision_note: str | None
    invoice: InvoiceBrief | None
    payment_instructions: str


# --- Staff side ----------------------------------------------------------------------


class ChecklistItem(BaseModel):
    key: str
    label: str
    done: bool
    automatic: bool
    by: str | None = None
    at: datetime | None = None


class ApplicationSummary(BaseModel):
    id: uuid.UUID
    reference: str
    status: ApplicationStatus
    full_name: str
    email: str
    category_name: str
    submitted_at: datetime | None
    due_at: datetime | None
    days_waiting: int | None
    overdue: bool
    fee_paid: bool
    returned_count: int
    created_at: datetime


class ApplicationOut(ApplicationSummary):
    category_id: uuid.UUID
    first_name: str
    last_name: str
    phone: str | None
    details: ApplicationDetails
    declarations: list[str]
    declarations_accepted_at: datetime | None
    documents: list[DocumentOut]
    checklist: list[ChecklistItem]
    reviewer_notes: str | None
    return_message: str | None
    returned_at: datetime | None
    decided_at: datetime | None
    decided_by: str | None
    decision_note: str | None
    invoice: InvoiceBrief | None
    member_id: uuid.UUID | None
    member_iia_global_id: str | None
    matched_member_id: uuid.UUID | None
    matched_member_name: str | None
    exported_at: datetime | None
    missing: list[str]
    warnings: list[str]


class ChecklistUpdate(BaseModel):
    key: str
    done: bool


class NotesIn(BaseModel):
    reviewer_notes: str | None = Field(default=None, max_length=5000)


class ReturnIn(BaseModel):
    message: str = Field(min_length=10, max_length=3000)


class DecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    reason: str = Field(min_length=10, max_length=2000)


class GlobalIdIn(BaseModel):
    iia_global_id: str = Field(min_length=2, max_length=50)


class ApplicationCounts(BaseModel):
    counts: dict[str, int]
    overdue: int
    awaiting_global_id: int
    awaiting_export: int
