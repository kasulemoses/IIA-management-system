"""Membership applications: the applicant's answers, documents and the review."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ApplicationStatus(StrEnum):
    DRAFT = "draft"  # the applicant is still filling it in
    SUBMITTED = "submitted"  # waiting for review
    RETURNED = "returned"  # sent back to the applicant for correction
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


OPEN_STATUSES = (ApplicationStatus.DRAFT, ApplicationStatus.RETURNED)
FINAL_STATUSES = (
    ApplicationStatus.APPROVED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
)


class DocumentKind(StrEnum):
    PHOTO = "photo"
    CERTIFICATE = "certificate"  # highest academic certificate
    REFERENCE = "reference"  # reference letter from a supervisor or IIA Uganda member
    CV = "cv"
    OTHER = "other"


REQUIRED_DOCUMENTS = (DocumentKind.PHOTO, DocumentKind.CERTIFICATE, DocumentKind.REFERENCE)


class Application(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "membership_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'submitted', 'returned', 'approved', 'rejected', 'withdrawn')",
            name="status_valid",
        ),
        Index(
            "ix_membership_applications_open_email",
            "email",
            postgresql_where=text("status IN ('draft', 'submitted', 'returned')"),
        ),
    )

    reference: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20), default=ApplicationStatus.DRAFT, index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("membership_categories.id"))

    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(CITEXT)
    phone: Mapped[str | None] = mapped_column(String(50))
    # Every other answer (personal, work, education, referee...), see schemas.ApplicationDetails.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # {"accepted_at": iso, "items": [...]} once the applicant ticks the declarations.
    declarations: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    # Secret link that lets the applicant come back to the form (hash only).
    resume_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)

    first_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Target decision date: 7 days after the first submission.
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    return_message: Mapped[str | None] = mapped_column(Text)
    return_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    # {"identity": {"done": true, "by": "Name", "at": iso}, ...}
    checklist: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    reviewer_notes: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)

    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"))
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"), index=True)
    # An existing member record with the same email or IIA ID, for the reviewer to check.
    matched_member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"))
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApplicationDocument(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "membership_application_documents"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('photo', 'certificate', 'reference', 'cv', 'other')", name="kind_valid"
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("membership_applications.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id"))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
