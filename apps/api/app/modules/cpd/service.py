"""CPD hours and attendance certificates.

Certificates go only to attendees who were checked in and whose ticket is fully
paid (or free). An attendee who was let in without paying gets one only once
they pay, or once management clears them through an approval request. Members
are credited the event's CPD hours at the same moment.

Members add other CPD (courses, webinars, ...) with evidence; the membership
office approves or rejects it. Only approved hours count towards the yearly
target in the organisation settings (0 means no target yet).
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import extract, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.config import get_settings
from app.core.email import Attachment, EmailMessage, EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest, ApprovalStatus
from app.modules.audit import service as audit
from app.modules.cpd.certificate import certificate_pdf, event_dates, format_hours, hours_text
from app.modules.cpd.models import (
    AttendanceCertificate,
    CpdRecord,
    CpdSource,
    CpdStatus,
)
from app.modules.events.models import (
    Attendee,
    CheckIn,
    CheckInResult,
    Event,
    EventStatus,
    Registration,
    RegistrationStatus,
)
from app.modules.files import service as files
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.membership.member_service import standing_rules
from app.modules.membership.models import Member
from app.modules.membership.status import GOOD_STANDING, status_filter
from app.modules.messaging import templates
from app.modules.messaging.outbox import OutboxEmailSender
from app.modules.notifications import service as notifications
from app.modules.settings.service import get_org, local_today, next_number

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CLEAR_CERTIFICATE = "cpd.clear_certificate"
EVIDENCE_TYPES = frozenset({"pdf", "png", "jpg"})
# The daily job looks back this far for events whose certificates are still due.
CATCH_UP_DAYS = 365


def _url(path: str) -> str:
    return f"{get_settings().web_base_url.rstrip('/')}{path}"


def certificate_url(code: str) -> str:
    return _url(f"/verify/certificate/{code}")


def _code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(10))


def _first_name(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


# --- Who attended ----------------------------------------------------------------------


def _attended_ids(event_id: uuid.UUID) -> Any:
    return select(CheckIn.attendee_id).where(
        CheckIn.event_id == event_id,
        CheckIn.result == CheckInResult.ACCEPTED,
        CheckIn.undone_at.is_(None),
        CheckIn.attendee_id.is_not(None),
    )


def attended(db: Session, event: Event) -> list[Attendee]:
    return list(
        db.scalars(
            select(Attendee)
            .where(Attendee.event_id == event.id, Attendee.id.in_(_attended_ids(event.id)))
            .order_by(Attendee.full_name)
        )
    )


def event_finished(event: Event) -> bool:
    return event.status != EventStatus.CANCELLED and event.ends_at <= utcnow()


def _member_for(db: Session, attendee: Attendee) -> Member | None:
    if attendee.member_id:
        return db.get(Member, attendee.member_id)
    if attendee.email:
        return db.scalars(
            select(Member).where(Member.email == attendee.email).order_by(Member.created_at)
        ).first()
    return None


def _recipient(db: Session, attendee: Attendee) -> str | None:
    if attendee.email:
        return attendee.email
    registration = db.get(Registration, attendee.registration_id)
    return registration.booker_email if registration else None


# --- Issuing ------------------------------------------------------------------------------


def get_certificate(db: Session, certificate_id: uuid.UUID) -> AttendanceCertificate:
    cert = db.get(AttendanceCertificate, certificate_id)
    if cert is None:
        raise NotFoundError("Certificate not found.")
    return cert


def certificate_file(db: Session, cert: AttendanceCertificate) -> bytes:
    event = db.get_one(Event, cert.event_id)
    return certificate_pdf(get_org(db), event, cert, certificate_url(cert.verify_code))


def _send(
    db: Session, cert: AttendanceCertificate, attendee: Attendee, sender: EmailSender
) -> None:
    to = _recipient(db, attendee)
    if not to:
        return
    event = db.get_one(Event, cert.event_id)
    org = get_org(db)
    rendered = templates.render(
        db,
        "event.certificate",
        {
            "org_name": org.short_name,
            "first_name": _first_name(attendee.full_name),
            "event_title": event.title,
            "event_dates": event_dates(event),
            "cpd_hours": hours_text(cert.cpd_hours) or "No CPD hours",
            "verify_link": certificate_url(cert.verify_code),
        },
    )
    if not rendered.enabled:
        return
    sender.send(
        EmailMessage(
            category="event.certificate",
            to=to,
            subject=rendered.subject,
            text=rendered.body,
            attachments=(
                Attachment(filename=f"{cert.number}.pdf", content=certificate_file(db, cert)),
            ),
        )
    )
    cert.emailed_at = utcnow()


def _credit(db: Session, event: Event, attendee: Attendee, member: Member) -> CpdRecord | None:
    hours = event.cpd_hours or Decimal(0)
    if hours <= 0:
        return None
    existing = db.scalar(select(CpdRecord).where(CpdRecord.attendee_id == attendee.id))
    if existing is not None:
        return existing
    record = CpdRecord(
        member_id=member.id,
        source=CpdSource.EVENT,
        status=CpdStatus.APPROVED,
        title=event.title,
        provider=get_org(db).short_name,
        activity_type="conference",
        activity_date=local_time(event.starts_at).date(),
        hours=hours,
        event_id=event.id,
        attendee_id=attendee.id,
        reviewed_at=utcnow(),
    )
    db.add(record)
    return record


def _issue(
    db: Session,
    event: Event,
    attendee: Attendee,
    *,
    sender: EmailSender | None,
    cleared: bool = False,
) -> AttendanceCertificate:
    member = _member_for(db, attendee)
    while True:
        code = _code()
        if not db.scalar(
            select(AttendanceCertificate.id).where(AttendanceCertificate.verify_code == code)
        ):
            break
    cert = AttendanceCertificate(
        attendee_id=attendee.id,
        event_id=event.id,
        member_id=member.id if member else None,
        number=next_number(db, key="certificate", prefix="CERT"),
        verify_code=code,
        name=(attendee.certificate_name or attendee.full_name).strip(),
        cpd_hours=event.cpd_hours if event.cpd_hours and event.cpd_hours > 0 else None,
        cleared=cleared,
        issued_at=utcnow(),
    )
    db.add(cert)
    if member is not None:
        _credit(db, event, attendee, member)
        notifications.notify(
            db,
            member.id,
            kind="cpd.certificate",
            title=f"Your certificate for {event.title} is ready",
            body=(
                f"{hours_text(cert.cpd_hours)} added to your CPD record."
                if cert.cpd_hours
                else "Download it under CPD & certificates."
            ),
            link="/portal/cpd",
        )
    db.flush()
    if sender is not None:
        _send(db, cert, attendee, sender)
    return cert


def issue_for_event(db: Session, event: Event, *, sender: EmailSender | None) -> int:
    """Issue every certificate that is due for a finished event. Safe to repeat."""
    if not event_finished(event):
        return 0
    issued = set(
        db.scalars(
            select(AttendanceCertificate.attendee_id).where(
                AttendanceCertificate.event_id == event.id
            )
        )
    )
    count = 0
    for attendee in attended(db, event):
        if attendee.id in issued or attendee.status != RegistrationStatus.CONFIRMED:
            continue
        _issue(db, event, attendee, sender=sender)
        count += 1
    if count:
        audit.record(
            db,
            action="cpd.certificates_issued",
            summary=f"Issued {count} attendance certificate(s) for {event.title}",
            actor_label="system",
            entity_type="event",
            entity_id=event.id,
        )
    return count


def issue_due(db: Session, *, sender: EmailSender, today: date | None = None) -> int:
    """Daily job: certificates for events that ended in the last year."""
    since = utcnow() - timedelta(days=CATCH_UP_DAYS)
    events = db.scalars(
        select(Event).where(
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.ends_at <= utcnow(),
            Event.ends_at >= since,
        )
    ).all()
    return sum(issue_for_event(db, event, sender=sender) for event in events)


@dataclass(frozen=True)
class CertificateRow:
    attendee: Attendee
    certificate: AttendanceCertificate | None
    member: Member | None
    state: str  # issued | awaiting_event | awaiting_payment | clearance_requested | cancelled


def event_certificates(db: Session, event: Event) -> list[CertificateRow]:
    certs = {
        c.attendee_id: c
        for c in db.scalars(
            select(AttendanceCertificate).where(AttendanceCertificate.event_id == event.id)
        )
    }
    pending_clearance = {
        str(r.payload.get("attendee_id"))
        for r in db.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.action == CLEAR_CERTIFICATE,
                ApprovalRequest.status == ApprovalStatus.PENDING,
                ApprovalRequest.entity_id == str(event.id),
            )
        )
    }
    rows = []
    for attendee in attended(db, event):
        cert = certs.get(attendee.id)
        if cert is not None:
            state = "issued"
        elif attendee.status == RegistrationStatus.CANCELLED:
            state = "cancelled"
        elif attendee.status == RegistrationStatus.PENDING_PAYMENT:
            state = (
                "clearance_requested"
                if str(attendee.id) in pending_clearance
                else "awaiting_payment"
            )
        else:
            state = "awaiting_event"
        member = db.get(Member, cert.member_id) if cert and cert.member_id else None
        rows.append(CertificateRow(attendee, cert, member, state))
    return rows


def request_clearance(
    db: Session,
    event: Event,
    attendee_id: uuid.UUID,
    *,
    requested_by: User,
    reason: str,
    meta: RequestMeta,
) -> ApprovalRequest:
    attendee = db.get(Attendee, attendee_id)
    if attendee is None or attendee.event_id != event.id:
        raise NotFoundError("Attendee not found.")
    if attendee.id not in set(db.scalars(_attended_ids(event.id))):
        raise BusinessRuleError("Only attendees who were checked in can get a certificate.")
    if attendee.status != RegistrationStatus.PENDING_PAYMENT:
        raise BusinessRuleError("Clearance is only needed for attendees who have not paid.")
    if db.scalar(
        select(AttendanceCertificate.id).where(AttendanceCertificate.attendee_id == attendee.id)
    ):
        raise ConflictError("This attendee already has a certificate.")
    for pending in db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.action == CLEAR_CERTIFICATE,
            ApprovalRequest.status == ApprovalStatus.PENDING,
        )
    ):
        if pending.payload.get("attendee_id") == str(attendee.id):
            raise ConflictError("A clearance request for this attendee is already waiting.")
    return approvals.create_request(
        db,
        action=CLEAR_CERTIFICATE,
        summary=(f"Issue a certificate to {attendee.full_name} for {event.title} without payment"),
        payload={"attendee_id": str(attendee.id), "event_id": str(event.id)},
        requested_by=requested_by,
        meta=meta,
        entity_type="event",
        entity_id=str(event.id),
        note=reason,
    )


def _execute_clearance(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    attendee = db.get(Attendee, uuid.UUID(request.payload["attendee_id"]))
    if attendee is None:
        raise NotFoundError("The attendee no longer exists.")
    event = db.get_one(Event, attendee.event_id)
    if not event_finished(event):
        raise BusinessRuleError("Certificates are issued once the event has ended.")
    existing = db.scalar(
        select(AttendanceCertificate).where(AttendanceCertificate.attendee_id == attendee.id)
    )
    if existing is not None:
        return {"certificate": existing.number, "already_issued": True}
    # Sent through the outbox so the email leaves with the approval's commit.
    cert = _issue(db, event, attendee, sender=OutboxEmailSender(db), cleared=True)
    audit.record(
        db,
        action="cpd.certificate_cleared",
        summary=f"Certificate {cert.number} issued to {attendee.full_name} without payment",
        actor=decider.user,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
    return {"certificate": cert.number}


approvals.register_handler(CLEAR_CERTIFICATE, _execute_clearance)


@dataclass(frozen=True)
class CertificateCheck:
    valid: bool
    number: str
    name: str
    event_title: str
    event_dates: str
    cpd_hours: Decimal | None
    issued_on: date


def check_certificate(db: Session, code: str) -> CertificateCheck:
    cert = db.scalar(
        select(AttendanceCertificate).where(AttendanceCertificate.verify_code == code.upper())
    )
    if cert is None:
        raise NotFoundError("No certificate has this code.")
    event = db.get_one(Event, cert.event_id)
    return CertificateCheck(
        valid=True,
        number=cert.number,
        name=cert.name,
        event_title=event.title,
        event_dates=event_dates(event),
        cpd_hours=cert.cpd_hours,
        issued_on=local_time(cert.issued_at).date(),
    )


def member_certificates(db: Session, member: Member) -> list[tuple[AttendanceCertificate, Event]]:
    rows = db.execute(
        select(AttendanceCertificate, Event)
        .join(Event, Event.id == AttendanceCertificate.event_id)
        .where(AttendanceCertificate.member_id == member.id)
        .order_by(Event.starts_at.desc())
    )
    return [(c, e) for c, e in rows]


# --- CPD records ----------------------------------------------------------------------------


def target_hours(db: Session) -> int:
    return get_org(db).cpd_annual_target_hours


def year_records(db: Session, member_id: uuid.UUID, year: int) -> list[CpdRecord]:
    return list(
        db.scalars(
            select(CpdRecord)
            .where(
                CpdRecord.member_id == member_id,
                extract("year", CpdRecord.activity_date) == year,
            )
            .order_by(CpdRecord.activity_date.desc(), CpdRecord.created_at.desc())
        )
    )


@dataclass(frozen=True)
class YearSummary:
    year: int
    target: int
    approved: Decimal
    pending: Decimal
    records: list[CpdRecord]

    @property
    def remaining(self) -> Decimal:
        return max(Decimal(self.target) - self.approved, Decimal(0))


def summary(db: Session, member_id: uuid.UUID, year: int | None = None) -> YearSummary:
    year = year or local_today().year
    records = year_records(db, member_id, year)
    return YearSummary(
        year=year,
        target=target_hours(db),
        approved=sum((r.hours for r in records if r.status == CpdStatus.APPROVED), Decimal(0)),
        pending=sum((r.hours for r in records if r.status == CpdStatus.PENDING), Decimal(0)),
        records=records,
    )


def _check_date(activity_date: date) -> None:
    today = local_today()
    if activity_date > today:
        raise BusinessRuleError("The activity date cannot be in the future.")
    if activity_date.year < today.year - 3:
        raise BusinessRuleError("Activities more than three years old cannot be added.")


@dataclass(frozen=True)
class RecordIn:
    title: str
    provider: str | None
    activity_type: str
    activity_date: date
    hours: Decimal
    description: str | None


def submit(
    db: Session,
    member: Member,
    data: RecordIn,
    *,
    user: User,
    evidence: bytes,
    evidence_name: str,
    meta: RequestMeta,
) -> CpdRecord:
    _check_date(data.activity_date)
    stored = files.save(
        db, content=evidence, filename=evidence_name, allowed=EVIDENCE_TYPES, uploaded_by=user.id
    )
    record = CpdRecord(
        member_id=member.id,
        source=CpdSource.EXTERNAL,
        status=CpdStatus.PENDING,
        title=data.title.strip(),
        provider=(data.provider or "").strip() or None,
        activity_type=data.activity_type,
        activity_date=data.activity_date,
        hours=data.hours,
        description=(data.description or "").strip() or None,
        evidence_file_id=stored.id,
        submitted_by_id=user.id,
    )
    db.add(record)
    db.flush()
    audit.record(
        db,
        action="cpd.submitted",
        summary=f"{member.full_name} submitted {format_hours(data.hours)} CPD hours: {record.title}",
        actor=user,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    return record


def add_manual(
    db: Session, member: Member, data: RecordIn, *, actor: User, meta: RequestMeta
) -> CpdRecord:
    _check_date(data.activity_date)
    record = CpdRecord(
        member_id=member.id,
        source=CpdSource.MANUAL,
        status=CpdStatus.APPROVED,
        title=data.title.strip(),
        provider=(data.provider or "").strip() or None,
        activity_type=data.activity_type,
        activity_date=data.activity_date,
        hours=data.hours,
        description=(data.description or "").strip() or None,
        submitted_by_id=actor.id,
        reviewed_by_id=actor.id,
        reviewed_at=utcnow(),
    )
    db.add(record)
    db.flush()
    audit.record(
        db,
        action="cpd.added",
        summary=f"Added {format_hours(data.hours)} CPD hours for {member.full_name}: {record.title}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    return record


def get_record(db: Session, record_id: uuid.UUID, *, lock: bool = False) -> CpdRecord:
    stmt = select(CpdRecord).where(CpdRecord.id == record_id)
    if lock:
        stmt = stmt.with_for_update()
    record = db.scalar(stmt)
    if record is None:
        raise NotFoundError("CPD record not found.")
    return record


def approve(
    db: Session,
    record: CpdRecord,
    *,
    actor: User,
    hours: Decimal | None,
    note: str | None,
    meta: RequestMeta,
) -> CpdRecord:
    if record.status != CpdStatus.PENDING:
        raise BusinessRuleError("Only submissions waiting for review can be approved.")
    if record.submitted_by_id == actor.id:
        raise BusinessRuleError("Someone else must review hours you submitted.")
    if hours is not None and hours != record.hours:
        record.hours_claimed = record.hours
        record.hours = hours
    record.status = CpdStatus.APPROVED
    record.reviewed_by_id = actor.id
    record.reviewed_at = utcnow()
    record.review_note = (note or "").strip() or None
    member = db.get_one(Member, record.member_id)
    notifications.notify(
        db,
        member.id,
        kind="cpd.approved",
        title=f"{format_hours(record.hours)} CPD hours approved",
        body=record.title + (f". Note: {record.review_note}" if record.review_note else ""),
        link="/portal/cpd",
    )
    audit.record(
        db,
        action="cpd.approved",
        summary=f"Approved {format_hours(record.hours)} CPD hours for {member.full_name}: {record.title}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    return record


def reject(
    db: Session, record: CpdRecord, *, actor: User, note: str, meta: RequestMeta
) -> CpdRecord:
    if record.status != CpdStatus.PENDING:
        raise BusinessRuleError("Only submissions waiting for review can be rejected.")
    record.status = CpdStatus.REJECTED
    record.reviewed_by_id = actor.id
    record.reviewed_at = utcnow()
    record.review_note = note.strip()
    member = db.get_one(Member, record.member_id)
    notifications.notify(
        db,
        member.id,
        kind="cpd.rejected",
        title="A CPD submission was not accepted",
        body=f"{record.title}. Reason: {record.review_note}",
        link="/portal/cpd",
    )
    audit.record(
        db,
        action="cpd.rejected",
        summary=f"Rejected CPD submission from {member.full_name}: {record.title}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    return record


def delete(db: Session, record: CpdRecord, *, actor: User, meta: RequestMeta) -> None:
    member = db.get_one(Member, record.member_id)
    if record.source == CpdSource.EVENT:
        raise BusinessRuleError("Hours from an event cannot be deleted; they follow attendance.")
    evidence = record.evidence_file_id
    audit.record(
        db,
        action="cpd.deleted",
        summary=f"Deleted CPD record for {member.full_name}: {record.title}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    db.delete(record)
    db.flush()
    if evidence:
        files.delete(db, evidence)


def withdraw(
    db: Session, record: CpdRecord, member: Member, *, user: User, meta: RequestMeta
) -> None:
    if record.member_id != member.id:
        raise NotFoundError("CPD record not found.")
    if record.status != CpdStatus.PENDING:
        raise BusinessRuleError("Only submissions still waiting for review can be withdrawn.")
    delete(db, record, actor=user, meta=meta)


def submissions(db: Session, status: str | None) -> list[tuple[CpdRecord, Member]]:
    stmt = (
        select(CpdRecord, Member)
        .join(Member, Member.id == CpdRecord.member_id)
        .where(CpdRecord.source == CpdSource.EXTERNAL)
    )
    if status:
        stmt = stmt.where(CpdRecord.status == status)
    order = CpdRecord.created_at if status == CpdStatus.PENDING else CpdRecord.created_at.desc()
    return [(r, m) for r, m in db.execute(stmt.order_by(order).limit(500))]


def hours_by_member(db: Session, year: int) -> dict[uuid.UUID, Decimal]:
    rows = db.execute(
        select(CpdRecord.member_id, func.sum(CpdRecord.hours))
        .where(
            CpdRecord.status == CpdStatus.APPROVED,
            extract("year", CpdRecord.activity_date) == year,
        )
        .group_by(CpdRecord.member_id)
    )
    return {member_id: Decimal(total) for member_id, total in rows}


# --- Reminder ---------------------------------------------------------------------------------


def behind_members(db: Session, year: int) -> list[tuple[Member, Decimal]]:
    """Members in good standing with an email who are below the target this year."""
    target = target_hours(db)
    if target <= 0:
        return []
    rules = standing_rules(db, local_today())
    members = db.scalars(
        select(Member).where(
            Member.email.is_not(None), or_(*(status_filter(s, rules) for s in GOOD_STANDING))
        )
    ).all()
    hours = hours_by_member(db, year)
    return [
        (m, hours.get(m.id, Decimal(0))) for m in members if hours.get(m.id, Decimal(0)) < target
    ]
