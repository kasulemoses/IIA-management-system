"""CPD and certificates: staff review, member portal and the public certificate check."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.core.email import EmailSender, get_email_sender
from app.core.errors import BusinessRuleError, NotFoundError
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.cpd import service
from app.modules.cpd.certificate import event_dates
from app.modules.cpd.models import ActivityType, AttendanceCertificate, CpdRecord, CpdStatus
from app.modules.cpd.schemas import (
    ApproveIn,
    CertificateCheckOut,
    CertificateOut,
    ClearanceIn,
    ClearanceOut,
    CpdRecordIn,
    CpdRecordOut,
    CpdYearOut,
    EventCertificateRow,
    EventCertificatesOut,
    IssueResult,
    RejectIn,
    SubmissionOut,
)
from app.modules.events import event_service
from app.modules.events.models import Event
from app.modules.files import service as files
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.membership import member_service
from app.modules.portal.router import Me

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
MemberReader = Annotated[Principal, Depends(require(Permission.MEMBERS_READ))]
CpdManager = Annotated[Principal, Depends(require(Permission.CPD_MANAGE))]
EventReader = Annotated[Principal, Depends(require(Permission.EVENTS_READ))]
EventManager = Annotated[Principal, Depends(require(Permission.EVENTS_MANAGE))]
Year = Annotated[int | None, Query(ge=2000, le=2100)]

router = APIRouter(tags=["cpd"])
portal_router = APIRouter(prefix="/portal", tags=["cpd"])
public_router = APIRouter(prefix="/public/verify", tags=["verification"])


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def _evidence(db: DbSession, record: CpdRecord) -> Response:
    if record.evidence_file_id is None:
        raise NotFoundError("No evidence was uploaded for this record.")
    stored = files.load(db, record.evidence_file_id)
    return Response(
        content=stored.data,
        media_type=stored.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{stored.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


def _record_out(record: CpdRecord) -> CpdRecordOut:
    out = CpdRecordOut.model_validate(record)
    out.has_evidence = record.evidence_file_id is not None
    return out


def _year_out(summary: service.YearSummary) -> CpdYearOut:
    return CpdYearOut(
        year=summary.year,
        target=summary.target,
        approved=summary.approved,
        pending=summary.pending,
        remaining=summary.remaining,
        records=[_record_out(r) for r in summary.records],
    )


def _certificate_out(cert: AttendanceCertificate, event: Event) -> CertificateOut:
    return CertificateOut(
        id=cert.id,
        number=cert.number,
        name=cert.name,
        event_id=event.id,
        event_title=event.title,
        event_dates=event_dates(event),
        cpd_hours=cert.cpd_hours,
        issued_at=cert.issued_at,
        verify_url=service.certificate_url(cert.verify_code),
    )


# --- Staff: members' CPD ------------------------------------------------------------------


@router.get("/members/{member_id}/cpd", response_model=CpdYearOut)
def member_cpd(
    member_id: uuid.UUID, db: DbSession, _: MemberReader, year: Year = None
) -> CpdYearOut:
    member = member_service.get_member(db, member_id)
    return _year_out(service.summary(db, member.id, year))


@router.get("/members/{member_id}/certificates", response_model=list[CertificateOut])
def member_certificates(
    member_id: uuid.UUID, db: DbSession, _: MemberReader
) -> list[CertificateOut]:
    member = member_service.get_member(db, member_id)
    return [_certificate_out(c, e) for c, e in service.member_certificates(db, member)]


@router.post(
    "/members/{member_id}/cpd", response_model=CpdRecordOut, status_code=status.HTTP_201_CREATED
)
def add_member_cpd(
    member_id: uuid.UUID, body: CpdRecordIn, db: DbSession, principal: CpdManager, meta: Meta
) -> CpdRecordOut:
    member = member_service.get_member(db, member_id)
    record = service.add_manual(
        db, member, service.RecordIn(**body.model_dump()), actor=principal.user, meta=meta
    )
    return _record_out(record)


@router.get("/cpd/submissions", response_model=list[SubmissionOut])
def list_submissions(
    db: DbSession, _: CpdManager, status_: Annotated[CpdStatus | None, Query(alias="status")] = None
) -> list[SubmissionOut]:
    out = []
    for record, member in service.submissions(db, status_):
        item = SubmissionOut.model_validate(
            {
                **_record_out(record).model_dump(),
                "member_id": member.id,
                "member_name": member.full_name,
                "membership_number": member.iia_global_id,
                "submitted_by_id": record.submitted_by_id,
            }
        )
        out.append(item)
    return out


@router.post("/cpd/records/{record_id}/approve", response_model=CpdRecordOut)
def approve_record(
    record_id: uuid.UUID, body: ApproveIn, db: DbSession, principal: CpdManager, meta: Meta
) -> CpdRecordOut:
    record = service.get_record(db, record_id, lock=True)
    service.approve(db, record, actor=principal.user, hours=body.hours, note=body.note, meta=meta)
    return _record_out(record)


@router.post("/cpd/records/{record_id}/reject", response_model=CpdRecordOut)
def reject_record(
    record_id: uuid.UUID, body: RejectIn, db: DbSession, principal: CpdManager, meta: Meta
) -> CpdRecordOut:
    record = service.get_record(db, record_id, lock=True)
    service.reject(db, record, actor=principal.user, note=body.note, meta=meta)
    return _record_out(record)


@router.delete("/cpd/records/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_record(record_id: uuid.UUID, db: DbSession, principal: CpdManager, meta: Meta) -> None:
    service.delete(
        db, service.get_record(db, record_id, lock=True), actor=principal.user, meta=meta
    )


@router.get("/cpd/records/{record_id}/evidence", response_class=Response)
def record_evidence(record_id: uuid.UUID, db: DbSession, _: MemberReader) -> Response:
    return _evidence(db, service.get_record(db, record_id))


# --- Staff: event certificates ---------------------------------------------------------------


@router.get("/events/{event_id}/certificates", response_model=EventCertificatesOut)
def event_certificates(event_id: uuid.UUID, db: DbSession, _: EventReader) -> EventCertificatesOut:
    event = event_service.get_event(db, event_id)
    return EventCertificatesOut(
        finished=service.event_finished(event),
        cpd_hours=event.cpd_hours,
        rows=[
            EventCertificateRow(
                attendee_id=row.attendee.id,
                full_name=row.attendee.full_name,
                certificate_name=row.attendee.certificate_name,
                email=row.attendee.email,
                member_id=row.certificate.member_id if row.certificate else row.attendee.member_id,
                state=row.state,
                certificate_id=row.certificate.id if row.certificate else None,
                certificate_number=row.certificate.number if row.certificate else None,
                cleared=bool(row.certificate and row.certificate.cleared),
                emailed_at=row.certificate.emailed_at if row.certificate else None,
            )
            for row in service.event_certificates(db, event)
        ],
    )


@router.post("/events/{event_id}/certificates/issue", response_model=IssueResult)
def issue_certificates(
    event_id: uuid.UUID, db: DbSession, _: EventManager, sender: Sender
) -> IssueResult:
    event = event_service.get_event(db, event_id, lock=True)
    if not service.event_finished(event):
        raise BusinessRuleError("Certificates are issued once the event has ended.")
    return IssueResult(issued=service.issue_for_event(db, event, sender=sender))


@router.post(
    "/events/{event_id}/attendees/{attendee_id}/clear-certificate",
    response_model=ClearanceOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def clear_certificate(
    event_id: uuid.UUID,
    attendee_id: uuid.UUID,
    body: ClearanceIn,
    db: DbSession,
    principal: EventManager,
    meta: Meta,
) -> ClearanceOut:
    event = event_service.get_event(db, event_id)
    request = service.request_clearance(
        db, event, attendee_id, requested_by=principal.user, reason=body.reason, meta=meta
    )
    return ClearanceOut(approval_id=request.id, status=request.status)


@router.get("/certificates/{certificate_id}/pdf", response_class=Response)
def certificate_pdf(certificate_id: uuid.UUID, db: DbSession, _: EventReader) -> Response:
    cert = service.get_certificate(db, certificate_id)
    return _pdf(service.certificate_file(db, cert), f"{cert.number}.pdf")


# --- Member portal -------------------------------------------------------------------------------


@portal_router.get("/cpd", response_model=CpdYearOut)
def my_cpd(me: Me, db: DbSession, year: Year = None) -> CpdYearOut:
    return _year_out(service.summary(db, me.member.id, year))


@portal_router.post("/cpd", response_model=CpdRecordOut, status_code=status.HTTP_201_CREATED)
async def submit_cpd(
    me: Me,
    db: DbSession,
    meta: Meta,
    title: Annotated[str, Form(min_length=3, max_length=300)],
    activity_date: Annotated[date, Form()],
    hours: Annotated[Decimal, Form(gt=0, le=200, decimal_places=1)],
    evidence: Annotated[UploadFile, File()],
    activity_type: Annotated[ActivityType, Form()] = ActivityType.OTHER,
    provider: Annotated[str | None, Form(max_length=200)] = None,
    description: Annotated[str | None, Form(max_length=2000)] = None,
) -> CpdRecordOut:
    content = await evidence.read(files.MAX_BYTES + 1)
    record = service.submit(
        db,
        me.member,
        service.RecordIn(
            title=title,
            provider=provider,
            activity_type=activity_type,
            activity_date=activity_date,
            hours=hours,
            description=description,
        ),
        user=me.user,
        evidence=content,
        evidence_name=evidence.filename or "evidence",
        meta=meta,
    )
    return _record_out(record)


@portal_router.delete("/cpd/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_cpd(record_id: uuid.UUID, me: Me, db: DbSession, meta: Meta) -> None:
    record = service.get_record(db, record_id, lock=True)
    service.withdraw(db, record, me.member, user=me.user, meta=meta)


@portal_router.get("/cpd/{record_id}/evidence", response_class=Response)
def my_evidence(record_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    record = service.get_record(db, record_id)
    if record.member_id != me.member.id:
        raise NotFoundError("CPD record not found.")
    return _evidence(db, record)


@portal_router.get("/certificates", response_model=list[CertificateOut])
def my_certificates(me: Me, db: DbSession) -> list[CertificateOut]:
    return [_certificate_out(c, e) for c, e in service.member_certificates(db, me.member)]


@portal_router.get("/certificates/{certificate_id}/pdf", response_class=Response)
def my_certificate_pdf(certificate_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    cert = service.get_certificate(db, certificate_id)
    if cert.member_id != me.member.id:
        raise NotFoundError("Certificate not found.")
    return _pdf(service.certificate_file(db, cert), f"{cert.number}.pdf")


# --- Public check -------------------------------------------------------------------------------


@public_router.get("/certificates/{code}", response_model=CertificateCheckOut)
def verify_certificate(code: str, db: DbSession) -> CertificateCheckOut:
    return CertificateCheckOut.model_validate(
        service.check_certificate(db, code), from_attributes=True
    )
