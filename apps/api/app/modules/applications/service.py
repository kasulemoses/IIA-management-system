"""Membership applications: from a public draft to an approved member.

    draft --submit--> submitted --approve--> approved (member created, billed, portal invite)
      ^                  |  \\--reject--> rejected
      |                  v
      +---- returned <--return for correction
    draft/submitted/returned --withdraw--> withdrawn

Applicants have no login. A secret link (only its hash is stored) lets them come
back to their application; a new link is emailed when they ask for one or when
staff return the application, and older links stop working.
"""

import contextlib
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.core.security import generate_token, hash_token
from app.modules.applications import emails
from app.modules.applications.models import (
    OPEN_STATUSES,
    REQUIRED_DOCUMENTS,
    Application,
    ApplicationDocument,
    ApplicationStatus,
    DocumentKind,
)
from app.modules.applications.schemas import (
    DECLARATIONS,
    ApplicantUpdate,
    ApplicantView,
    ApplicationDetails,
    ApplicationOut,
    ApplicationSummary,
    ChecklistItem,
    DocumentOut,
    InvoiceBrief,
    PublicCategory,
    StartIn,
    StartOut,
)
from app.modules.audit import service as audit
from app.modules.billing import invoice_service
from app.modules.billing.models import CatalogItem, Invoice, InvoiceStatus
from app.modules.files import service as files
from app.modules.files.models import StoredFile
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.identity.service import users_by_id
from app.modules.membership import member_service
from app.modules.membership.models import Member, MembershipCategory
from app.modules.portal import accounts
from app.modules.settings.service import get_org, next_number

SLA_DAYS = 7
MAX_DOCUMENTS = 10

STAFF_CHECKS: dict[str, str] = {
    "identity": "ID or passport matches the details given",
    "experience": "At least 1 year of relevant experience",
    "reference": "Referee confirmed the reference",
    "certificate": "Academic certificate checked",
    "photo": "Photo is suitable for the member record",
}
FEE_CHECK = ("fee_paid", "Application fee paid")

DOCUMENT_LABELS = {
    DocumentKind.PHOTO: "passport-size photo",
    DocumentKind.CERTIFICATE: "highest academic certificate",
    DocumentKind.REFERENCE: "reference letter",
    DocumentKind.CV: "CV",
    DocumentKind.OTHER: "other document",
}
ALLOWED_TYPES = {
    DocumentKind.PHOTO: frozenset({"jpg", "png"}),
}
DEFAULT_TYPES = frozenset({"pdf", "jpg", "png"})

REQUIRED_FIELDS: dict[str, str] = {
    "date_of_birth": "date of birth",
    "nationality": "nationality",
    "national_id": "national ID or passport number",
    "address": "address",
    "employer_name": "employer",
    "job_title": "job title",
    "years_experience": "years of experience",
    "highest_qualification": "highest qualification",
    "institution": "institution",
    "referee_name": "referee's name",
    "referee_relationship": "how you know your referee",
}


# --- Lookups -------------------------------------------------------------------------


def public_categories(db: Session) -> list[PublicCategory]:
    org = get_org(db)
    categories = list(
        db.scalars(
            select(MembershipCategory)
            .where(MembershipCategory.is_active.is_(True))
            .order_by(MembershipCategory.sort_order, MembershipCategory.name)
        )
    )
    ids = {c.joining_fee_item_id for c in categories} | {c.annual_fee_item_id for c in categories}
    prices = {
        i.id: i.unit_price
        for i in db.scalars(select(CatalogItem).where(CatalogItem.id.in_({x for x in ids if x})))
    }
    return [
        PublicCategory(
            id=c.id,
            code=c.code,
            name=c.name,
            description=c.description,
            requirements=c.requirements,
            joining_fee=prices.get(c.joining_fee_item_id) if c.joining_fee_item_id else None,
            annual_fee=prices.get(c.annual_fee_item_id) if c.annual_fee_item_id else None,
            currency=org.currency,
        )
        for c in categories
    ]


def _active_category(db: Session, category_id: uuid.UUID) -> MembershipCategory:
    category = db.get(MembershipCategory, category_id)
    if category is None or not category.is_active:
        raise BusinessRuleError("Choose a membership category that is open for applications.")
    return category


def by_token(db: Session, raw: str | None, *, lock: bool = False) -> Application:
    if not raw:
        raise NotFoundError("Open your application from the link in your email.")
    stmt = select(Application).where(Application.resume_token_hash == hash_token(raw))
    if lock:
        stmt = stmt.with_for_update()
    app = db.scalar(stmt)
    if app is None:
        raise NotFoundError(
            "This application link no longer works. Ask for a new one on the application page."
        )
    return app


def get(db: Session, application_id: uuid.UUID, *, lock: bool = False) -> Application:
    stmt = select(Application).where(Application.id == application_id)
    if lock:
        stmt = stmt.with_for_update()
    app = db.scalar(stmt)
    if app is None:
        raise NotFoundError("Application not found.")
    return app


def documents(
    db: Session, application_id: uuid.UUID
) -> list[tuple[ApplicationDocument, StoredFile]]:
    return [
        (d, f)
        for d, f in db.execute(
            select(ApplicationDocument, StoredFile)
            .join(StoredFile, StoredFile.id == ApplicationDocument.file_id)
            .where(ApplicationDocument.application_id == application_id)
            .order_by(ApplicationDocument.uploaded_at)
        )
    ]


def _documents_out(rows: Sequence[tuple[ApplicationDocument, StoredFile]]) -> list[DocumentOut]:
    return [
        DocumentOut(
            id=d.id,
            kind=DocumentKind(d.kind),
            filename=f.filename,
            content_type=f.content_type,
            size=f.size,
            uploaded_at=d.uploaded_at,
        )
        for d, f in rows
    ]


def _rotate_token(app: Application) -> str:
    raw = generate_token()
    app.resume_token_hash = hash_token(raw)
    return raw


def _details(app: Application) -> ApplicationDetails:
    return ApplicationDetails.model_validate(app.details or {})


def _declared(app: Application) -> list[str]:
    return list((app.declarations or {}).get("items", []))


# --- What is missing ----------------------------------------------------------------------


def missing(app: Application, docs: Sequence[tuple[ApplicationDocument, StoredFile]]) -> list[str]:
    details = _details(app)
    out = [
        f"Your {label}"
        for key, label in REQUIRED_FIELDS.items()
        if getattr(details, key) in (None, "")
    ]
    if not app.phone:
        out.append("Your phone number")
    if not (details.referee_email or details.referee_phone):
        out.append("Your referee's email or phone")
    have = {d.kind for d, _ in docs}
    out += [
        f"Upload your {DOCUMENT_LABELS[kind]}" for kind in REQUIRED_DOCUMENTS if kind not in have
    ]
    if set(_declared(app)) != set(DECLARATIONS):
        out.append("Tick all the declarations")
    return out


def warnings(app: Application) -> list[str]:
    details = _details(app)
    out = []
    if details.years_experience is not None and details.years_experience < 1:
        out.append(
            "Full membership needs at least 1 year of audit, risk or control experience. "
            "You can still apply; the secretariat will contact you about the right category."
        )
    return out


# --- Invoice --------------------------------------------------------------------------------


def _invoice(db: Session, app: Application) -> Invoice | None:
    return db.get(Invoice, app.invoice_id) if app.invoice_id else None


def _invoice_brief(invoice: Invoice | None) -> InvoiceBrief | None:
    if invoice is None:
        return None
    return InvoiceBrief(
        id=invoice.id,
        number=invoice.number,
        status=invoice.status,
        total=invoice.total,
        balance=invoice.balance,
        currency=invoice.currency,
    )


def fee_paid(db: Session, app: Application) -> bool:
    invoice = _invoice(db, app)
    if invoice is None:
        # No application fee was charged (the category has none).
        return app.first_submitted_at is not None
    return invoice.status == InvoiceStatus.PAID


def _bill_application_fee(
    db: Session, app: Application, *, settings: Settings, sender: EmailSender, meta: RequestMeta
) -> Invoice | None:
    del settings
    category = db.get_one(MembershipCategory, app.category_id)
    item = (
        db.get(CatalogItem, category.joining_fee_item_id) if category.joining_fee_item_id else None
    )
    if item is None or not item.is_active or item.unit_price <= 0:
        return None
    details = _details(app)
    invoice = invoice_service.create_draft(
        db,
        actor=None,
        data=invoice_service.InvoiceInput(
            customer_name=f"{app.first_name} {app.last_name}",
            customer_email=app.email,
            customer_phone=app.phone,
            customer_address=details.address,
            customer_tin=None,
            customer_reference=app.reference,
            notes=f"Membership application {app.reference}",
            lines=[invoice_service.LineInput(item.id, None, Decimal(1), None)],
        ),
        meta=meta,
        source="application",
        source_ref=str(app.id),
    )
    invoice_service.issue(db, actor=None, invoice_id=invoice.id, sender=sender, meta=meta)
    return invoice


# --- Applicant actions ----------------------------------------------------------------------


def _open_for(db: Session, email: str) -> Application | None:
    return db.scalar(
        select(Application)
        .where(
            Application.email == email,
            Application.status.in_(
                (ApplicationStatus.DRAFT, ApplicationStatus.SUBMITTED, ApplicationStatus.RETURNED)
            ),
        )
        .order_by(Application.created_at.desc())
        .limit(1)
    )


def start(
    db: Session, data: StartIn, *, settings: Settings, sender: EmailSender, meta: RequestMeta
) -> StartOut:
    _active_category(db, data.category_id)
    email = str(data.email).strip()
    existing = _open_for(db, email)
    if existing is not None:
        if existing.status == ApplicationStatus.SUBMITTED:
            return StartOut(
                token=None,
                reference=None,
                message="An application with this email is already being reviewed. "
                "We will contact you by email.",
            )
        sender.send(emails.resume(existing, _rotate_token(existing), settings))
        return StartOut(
            token=None,
            reference=None,
            message="You already have an application in progress. We have emailed you a "
            "link to continue it.",
        )
    app = Application(
        reference=next_number(db, key="application", prefix="APP"),
        status=ApplicationStatus.DRAFT,
        category_id=data.category_id,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        phone=(data.phone or "").strip() or None,
        details={},
    )
    token = _rotate_token(app)
    db.add(app)
    db.flush()
    audit.record(
        db,
        action="applications.started",
        summary=f"{app.first_name} {app.last_name} started application {app.reference}",
        actor_label=f"applicant:{app.email}",
        meta=meta,
        entity_type="application",
        entity_id=app.id,
    )
    sender.send(emails.started(app, token, settings))
    return StartOut(
        token=token,
        reference=app.reference,
        message="Application started. We have also emailed you a link to come back to it.",
    )


def request_resume(db: Session, *, email: str, settings: Settings, sender: EmailSender) -> None:
    """Email a fresh link. Looks the same to the caller whatever happens."""
    app = _open_for(db, email.strip())
    if app is not None and app.status in OPEN_STATUSES:
        sender.send(emails.resume(app, _rotate_token(app), settings))


def _require_editable(app: Application) -> None:
    if app.status not in OPEN_STATUSES:
        raise ConflictError(
            "This application has been submitted and can't be changed now."
            if app.status == ApplicationStatus.SUBMITTED
            else f"This application is {app.status} and can't be changed."
        )


def update(db: Session, app: Application, data: ApplicantUpdate) -> Application:
    _require_editable(app)
    if data.category_id is not None:
        _active_category(db, data.category_id)
        app.category_id = data.category_id
    if data.first_name is not None:
        app.first_name = data.first_name.strip()
    if data.last_name is not None:
        app.last_name = data.last_name.strip()
    if "phone" in data.model_fields_set:
        app.phone = (data.phone or "").strip() or None
    if data.details is not None:
        merged = dict(app.details or {})
        for key, value in data.details.model_dump(mode="json", exclude_unset=True).items():
            merged[key] = value.strip() if isinstance(value, str) else value
            if merged[key] == "":
                merged[key] = None
        app.details = merged
    if data.declarations is not None:
        unknown = set(data.declarations) - set(DECLARATIONS)
        if unknown:
            raise BusinessRuleError("Unknown declaration.")
        items = sorted(set(data.declarations))
        complete = set(items) == set(DECLARATIONS)
        app.declarations = {
            "items": items,
            "accepted_at": utcnow().isoformat() if complete else None,
        }
    return app


def add_document(
    db: Session, app: Application, *, kind: DocumentKind, content: bytes, filename: str
) -> ApplicationDocument:
    _require_editable(app)
    current = documents(db, app.id)
    if kind != DocumentKind.OTHER:
        for doc, stored in current:
            if doc.kind == kind:
                db.delete(doc)
                db.flush()
                files.delete(db, stored.id)
                current = [(d, f) for d, f in current if d.id != doc.id]
    if len(current) >= MAX_DOCUMENTS:
        raise BusinessRuleError(f"You can upload at most {MAX_DOCUMENTS} documents.")
    stored = files.save(
        db,
        content=content,
        filename=filename,
        allowed=ALLOWED_TYPES.get(kind, DEFAULT_TYPES),
    )
    doc = ApplicationDocument(application_id=app.id, kind=kind, file_id=stored.id)
    db.add(doc)
    db.flush()
    return doc


def _document(db: Session, app: Application, document_id: uuid.UUID) -> ApplicationDocument:
    doc = db.get(ApplicationDocument, document_id)
    if doc is None or doc.application_id != app.id:
        raise NotFoundError("Document not found.")
    return doc


def remove_document(db: Session, app: Application, document_id: uuid.UUID) -> None:
    _require_editable(app)
    doc = _document(db, app, document_id)
    file_id = doc.file_id
    db.delete(doc)
    db.flush()
    files.delete(db, file_id)


def document_file(db: Session, app: Application, document_id: uuid.UUID) -> StoredFile:
    return files.load(db, _document(db, app, document_id).file_id)


def _match_member(db: Session, app: Application) -> Member | None:
    previous_id = _details(app).previous_member_id
    conditions: list[ColumnElement[bool]] = [Member.email == app.email]
    if previous_id:
        conditions.append(Member.iia_global_id == previous_id)
    return db.scalar(select(Member).where(or_(*conditions)).limit(1))


def submit(
    db: Session, app: Application, *, settings: Settings, sender: EmailSender, meta: RequestMeta
) -> Application:
    _require_editable(app)
    gaps = missing(app, documents(db, app.id))
    if gaps:
        raise BusinessRuleError(
            "Some parts of the application are not finished yet.", details={"missing": gaps}
        )
    now = utcnow()
    resubmitted = app.status == ApplicationStatus.RETURNED
    if app.first_submitted_at is None:
        app.first_submitted_at = now
        app.due_at = now + timedelta(days=SLA_DAYS)
    app.submitted_at = now
    app.status = ApplicationStatus.SUBMITTED
    matched = _match_member(db, app)
    app.matched_member_id = matched.id if matched else None
    invoice = _invoice(db, app)
    if invoice is None and not resubmitted:
        invoice = _bill_application_fee(db, app, settings=settings, sender=sender, meta=meta)
        app.invoice_id = invoice.id if invoice else None
    audit.record(
        db,
        action="applications.resubmitted" if resubmitted else "applications.submitted",
        summary=f"{app.first_name} {app.last_name} "
        f"{'resubmitted' if resubmitted else 'submitted'} application {app.reference}",
        actor_label=f"applicant:{app.email}",
        meta=meta,
        entity_type="application",
        entity_id=app.id,
    )
    if not resubmitted:
        sender.send(emails.submitted(app, invoice.number if invoice else None, settings))
    org_email = get_org(db).email
    if org_email:
        sender.send(emails.to_staff(app, org_email, settings, resubmitted=resubmitted))
    return app


def withdraw(db: Session, app: Application, *, meta: RequestMeta) -> Application:
    if app.status not in (*OPEN_STATUSES, ApplicationStatus.SUBMITTED):
        raise ConflictError(f"This application is already {app.status}.")
    app.status = ApplicationStatus.WITHDRAWN
    app.decided_at = utcnow()
    audit.record(
        db,
        action="applications.withdrawn",
        summary=f"{app.first_name} {app.last_name} withdrew application {app.reference}",
        actor_label=f"applicant:{app.email}",
        meta=meta,
        entity_type="application",
        entity_id=app.id,
    )
    return app


def applicant_view(db: Session, app: Application) -> ApplicantView:
    docs = documents(db, app.id)
    category = db.get_one(MembershipCategory, app.category_id)
    return ApplicantView(
        id=app.id,
        reference=app.reference,
        status=ApplicationStatus(app.status),
        category_id=app.category_id,
        category_name=category.name,
        first_name=app.first_name,
        last_name=app.last_name,
        email=app.email,
        phone=app.phone,
        details=_details(app),
        declarations=_declared(app),
        declaration_texts=DECLARATIONS,
        documents=_documents_out(docs),
        missing=missing(app, docs) if app.status in OPEN_STATUSES else [],
        warnings=warnings(app),
        editable=app.status in OPEN_STATUSES,
        submitted_at=app.submitted_at,
        return_message=app.return_message if app.status == ApplicationStatus.RETURNED else None,
        decision_note=app.decision_note if app.status == ApplicationStatus.REJECTED else None,
        invoice=_invoice_brief(_invoice(db, app)),
        payment_instructions=get_org(db).payment_instructions,
    )


# --- Staff review ----------------------------------------------------------------------------


def _days_waiting(app: Application, now: datetime) -> int | None:
    if app.first_submitted_at is None:
        return None
    end = app.decided_at or now
    return max(0, (end - app.first_submitted_at).days)


def _overdue(app: Application, now: datetime) -> bool:
    return bool(app.status == ApplicationStatus.SUBMITTED and app.due_at and app.due_at < now)


def summaries(db: Session, apps: Sequence[Application]) -> list[ApplicationSummary]:
    now = utcnow()
    names = (
        dict(
            db.execute(
                select(MembershipCategory.id, MembershipCategory.name).where(
                    MembershipCategory.id.in_({a.category_id for a in apps})
                )
            ).all()
        )
        if apps
        else {}
    )
    paid = (
        set(
            db.scalars(
                select(Invoice.id).where(
                    Invoice.id.in_({a.invoice_id for a in apps if a.invoice_id}),
                    Invoice.status == InvoiceStatus.PAID,
                )
            )
        )
        if any(a.invoice_id for a in apps)
        else set()
    )
    return [
        ApplicationSummary(
            id=a.id,
            reference=a.reference,
            status=ApplicationStatus(a.status),
            full_name=f"{a.first_name} {a.last_name}",
            email=a.email,
            category_name=names.get(a.category_id, ""),
            submitted_at=a.submitted_at,
            due_at=a.due_at,
            days_waiting=_days_waiting(a, now),
            overdue=_overdue(a, now),
            fee_paid=(a.invoice_id in paid) if a.invoice_id else a.first_submitted_at is not None,
            returned_count=a.return_count,
            created_at=a.created_at,
        )
        for a in apps
    ]


def checklist(db: Session, app: Application) -> list[ChecklistItem]:
    saved = app.checklist or {}
    items = [
        ChecklistItem(
            key=key,
            label=label,
            done=bool(saved.get(key, {}).get("done")),
            automatic=False,
            by=saved.get(key, {}).get("by"),
            at=saved.get(key, {}).get("at"),
        )
        for key, label in STAFF_CHECKS.items()
    ]
    items.append(
        ChecklistItem(key=FEE_CHECK[0], label=FEE_CHECK[1], done=fee_paid(db, app), automatic=True)
    )
    return items


def detail(db: Session, app: Application) -> ApplicationOut:
    summary = summaries(db, [app])[0]
    docs = documents(db, app.id)
    member = db.get(Member, app.member_id) if app.member_id else None
    matched = db.get(Member, app.matched_member_id) if app.matched_member_id else None
    decider = (
        users_by_id(db, {app.decided_by_id}).get(app.decided_by_id) if app.decided_by_id else None
    )
    accepted = (app.declarations or {}).get("accepted_at")
    return ApplicationOut(
        **summary.model_dump(),
        category_id=app.category_id,
        first_name=app.first_name,
        last_name=app.last_name,
        phone=app.phone,
        details=_details(app),
        declarations=_declared(app),
        declarations_accepted_at=datetime.fromisoformat(accepted) if accepted else None,
        documents=_documents_out(docs),
        checklist=checklist(db, app),
        reviewer_notes=app.reviewer_notes,
        return_message=app.return_message,
        returned_at=app.returned_at,
        decided_at=app.decided_at,
        decided_by=decider.full_name if decider else None,
        decision_note=app.decision_note,
        invoice=_invoice_brief(_invoice(db, app)),
        member_id=app.member_id,
        member_iia_global_id=member.iia_global_id if member else None,
        matched_member_id=app.matched_member_id,
        matched_member_name=matched.full_name if matched else None,
        exported_at=app.exported_at,
        missing=missing(app, docs),
        warnings=warnings(app),
    )


def _require_submitted(app: Application) -> None:
    if app.status != ApplicationStatus.SUBMITTED:
        raise ConflictError(
            "Only submitted applications can be reviewed."
            if app.status != ApplicationStatus.RETURNED
            else "This application is with the applicant for correction."
        )


def set_check(
    db: Session, app: Application, *, key: str, done: bool, actor: User, meta: RequestMeta
) -> Application:
    _require_submitted(app)
    if key not in STAFF_CHECKS:
        raise BusinessRuleError("Unknown checklist item.")
    saved = dict(app.checklist or {})
    saved[key] = {"done": done, "by": actor.full_name, "at": utcnow().isoformat()}
    app.checklist = saved
    audit.record(
        db,
        action="applications.checklist",
        summary=f"{app.reference}: {'ticked' if done else 'unticked'} “{STAFF_CHECKS[key]}”",
        actor=actor,
        meta=meta,
        entity_type="application",
        entity_id=app.id,
    )
    return app


def set_notes(app: Application, notes: str | None) -> Application:
    app.reviewer_notes = (notes or "").strip() or None
    return app


def return_for_correction(
    db: Session,
    app: Application,
    *,
    message: str,
    actor: User,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> Application:
    _require_submitted(app)
    app.status = ApplicationStatus.RETURNED
    app.return_message = message.strip()
    app.returned_at = utcnow()
    app.return_count += 1
    token = _rotate_token(app)
    audit.record(
        db,
        action="applications.returned",
        summary=f"Returned {app.reference} to {app.first_name} {app.last_name} for correction",
        actor=actor,
        meta=meta,
        entity_type="application",
        entity_id=app.id,
        changes={"message": app.return_message},
    )
    sender.send(emails.returned(app, token, settings))
    return app


def approve(
    db: Session,
    app: Application,
    *,
    note: str | None,
    actor: Principal,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> Application:
    _require_submitted(app)
    not_done = [i.label for i in checklist(db, app) if not i.done]
    if not_done:
        raise BusinessRuleError(
            "Finish the checklist before approving.", details={"missing": not_done}
        )
    clash = db.scalar(select(Member).where(Member.email == app.email))
    if clash is not None:
        raise ConflictError(
            f"{app.email} already belongs to member {clash.full_name}. Former members are "
            "reactivated (reactivation fee + subscription), not re-admitted. Reject this "
            "application or change the member record first.",
            details={"member_id": str(clash.id)},
        )
    details = _details(app)
    member = member_service.create_member(
        db,
        actor=actor.user,
        data={
            "title": details.title,
            "first_name": app.first_name,
            "last_name": app.last_name,
            "other_names": details.other_names,
            "email": app.email,
            "phone": app.phone,
            "alt_phone": details.alt_phone,
            "gender": details.gender,
            "date_of_birth": details.date_of_birth,
            "nationality": details.nationality,
            "national_id": details.national_id,
            "address": details.address,
            "district": details.district,
            "employer_name": details.employer_name,
            "job_title": details.job_title,
            "sector": details.sector,
            "category_id": app.category_id,
            "first_joined_on": utcnow().date(),
            "notes": f"Joined through application {app.reference}.",
        },
        meta=meta,
        source="application",
    )
    app.member_id = member.id
    photo = next((f for d, f in documents(db, app.id) if d.kind == DocumentKind.PHOTO), None)
    if photo is not None:
        member.photo_file_id = photo.id
    app.status = ApplicationStatus.APPROVED
    app.decided_at = utcnow()
    app.decided_by_id = actor.user.id
    app.decision_note = (note or "").strip() or None
    # The joining fee was the application fee, so the first invoice is the subscription only.
    member_service.create_membership_invoice(
        db,
        actor=actor.user,
        request=member_service.MembershipInvoiceRequest(
            member_id=member.id, include_joining_fee=False
        ),
        sender=sender,
        meta=meta,
    )
    audit.record(
        db,
        action="applications.approved",
        summary=f"Approved application {app.reference}: {member.full_name} is now a member",
        actor=actor.user,
        meta=meta,
        entity_type="application",
        entity_id=app.id,
        changes={"member_id": str(member.id), "note": app.decision_note},
    )
    sender.send(emails.approved(app, settings))
    # e.g. the email is a staff login; staff can sort the portal account out later
    with contextlib.suppress(BusinessRuleError, ConflictError):
        accounts.invite(db, member, actor=actor.user, settings=settings, sender=sender, meta=meta)
    return app


def reject(
    db: Session,
    app: Application,
    *,
    reason: str,
    actor: User,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> Application:
    if app.status not in (ApplicationStatus.SUBMITTED, ApplicationStatus.RETURNED):
        raise ConflictError("Only submitted or returned applications can be rejected.")
    app.status = ApplicationStatus.REJECTED
    app.decided_at = utcnow()
    app.decided_by_id = actor.id
    app.decision_note = reason.strip()
    audit.record(
        db,
        action="applications.rejected",
        summary=f"Rejected application {app.reference}",
        actor=actor,
        meta=meta,
        entity_type="application",
        entity_id=app.id,
        changes={"reason": app.decision_note},
    )
    sender.send(emails.rejected(app, settings))
    return app


def set_global_id(
    db: Session, app: Application, *, value: str, actor: User, meta: RequestMeta
) -> Member:
    if app.status != ApplicationStatus.APPROVED or app.member_id is None:
        raise ConflictError("Enter the IIA Global ID after the application is approved.")
    return member_service.update_member(
        db,
        actor=actor,
        member_id=app.member_id,
        changes={"iia_global_id": value.strip()},
        meta=meta,
    )


# --- Lists, counts and the IIA Global export ---------------------------------------------------


def query(
    *, status: ApplicationStatus | None, q: str | None, overdue: bool = False
) -> Select[Application]:
    stmt = select(Application)
    if status:
        stmt = stmt.where(Application.status == status)
    else:
        stmt = stmt.where(Application.status != ApplicationStatus.DRAFT)
    if overdue:
        stmt = stmt.where(
            Application.status == ApplicationStatus.SUBMITTED, Application.due_at < utcnow()
        )
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Application.reference.ilike(like),
                Application.email.ilike(like),
                (Application.first_name + " " + Application.last_name).ilike(like),
            )
        )
    order = (
        Application.due_at.asc().nulls_last()
        if status == ApplicationStatus.SUBMITTED
        else Application.updated_at.desc()
    )
    return stmt.order_by(order)


def _awaiting_global_id() -> ColumnElement[bool]:
    return and_(
        Application.status == ApplicationStatus.APPROVED,
        Application.member_id.in_(select(Member.id).where(Member.iia_global_id.is_(None))),
    )


def counts(db: Session) -> dict[str, Any]:
    by_status = {s.value: 0 for s in ApplicationStatus}
    by_status.update(
        dict(
            db.execute(select(Application.status, func.count()).group_by(Application.status)).all()
        )
    )
    overdue = db.scalar(
        select(func.count()).where(
            Application.status == ApplicationStatus.SUBMITTED, Application.due_at < utcnow()
        )
    )
    awaiting_id = db.scalar(select(func.count()).where(_awaiting_global_id()))
    awaiting_export = db.scalar(
        select(func.count()).where(
            Application.status == ApplicationStatus.APPROVED, Application.exported_at.is_(None)
        )
    )
    return {
        "counts": by_status,
        "overdue": overdue or 0,
        "awaiting_global_id": awaiting_id or 0,
        "awaiting_export": awaiting_export or 0,
    }


EXPORT_COLUMNS = [
    "Application reference",
    "First name",
    "Last name",
    "Other names",
    "Email",
    "Phone",
    "Date of birth",
    "Gender",
    "Nationality",
    "Country",
    "City / district",
    "Employer",
    "Job title",
    "Membership type",
    "Approved on",
    "IIA Global ID",
]


def export_rows(db: Session, *, only_new: bool) -> list[tuple[uuid.UUID, list[str]]]:
    stmt = (
        select(Application, Member, MembershipCategory)
        .join(Member, Member.id == Application.member_id)
        .join(MembershipCategory, MembershipCategory.id == Application.category_id)
        .where(Application.status == ApplicationStatus.APPROVED)
        .order_by(Application.decided_at)
    )
    if only_new:
        stmt = stmt.where(Application.exported_at.is_(None))
    rows = []
    for app, member, category in db.execute(stmt):
        rows.append(
            (
                app.id,
                [
                    app.reference,
                    member.first_name,
                    member.last_name,
                    member.other_names or "",
                    member.email or "",
                    member.phone or "",
                    member.date_of_birth.isoformat() if member.date_of_birth else "",
                    member.gender or "",
                    member.nationality or "",
                    "Uganda",
                    member.district or "",
                    member.employer_name or "",
                    member.job_title or "",
                    category.name,
                    app.decided_at.date().isoformat() if app.decided_at else "",
                    member.iia_global_id or "",
                ],
            )
        )
    return rows


def mark_sent(db: Session, ids: Sequence[uuid.UUID], *, actor: User, meta: RequestMeta) -> int:
    apps = list(
        db.scalars(
            select(Application).where(
                Application.id.in_(ids),
                Application.status == ApplicationStatus.APPROVED,
                Application.exported_at.is_(None),
            )
        )
    )
    now = utcnow()
    for app in apps:
        app.exported_at = now
    if apps:
        audit.record(
            db,
            action="applications.sent_to_iia_global",
            summary=f"Marked {len(apps)} approved application(s) as sent to IIA Global",
            actor=actor,
            meta=meta,
            entity_type="application",
            changes={"references": [a.reference for a in apps]},
        )
    return len(apps)
