"""Staff endpoints: the message log, reminder wording, daily jobs, announcements."""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import ColumnElement, func, or_, select

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.events.models import Event
from app.modules.identity.deps import AppSettings, DbSession, require
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.messaging import announcements, templates
from app.modules.messaging.jobs import JOBS, run_jobs_now
from app.modules.messaging.models import (
    Announcement,
    AnnouncementAudience,
    JobRun,
    MessageStatus,
    MessageTemplate,
    OutboundAttachment,
    OutboundMessage,
)
from app.modules.messaging.outbox import wake_after_commit
from app.modules.messaging.schemas import (
    AnnouncementIn,
    AnnouncementOut,
    DeliverySummary,
    JobOut,
    JobsOut,
    MessageDetail,
    MessageOut,
    ReachOut,
    TemplateOut,
    TemplateUpdate,
)
from app.modules.messaging.worker import is_running
from app.modules.settings.service import get_org

router = APIRouter(prefix="/messaging", tags=["messaging"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Reader = Annotated[Principal, Depends(require(Permission.MESSAGES_READ))]
Admin = Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))]
Wording = Annotated[Principal, Depends(require(Permission.NOTIFICATIONS_SEND))]
Writer = Annotated[Principal, Depends(require(Permission.ANNOUNCEMENTS_WRITE))]

LOG_ONLY_BACKENDS = {"console"}


def _present(m: OutboundMessage) -> MessageOut:
    return MessageOut(
        id=m.id,
        channel=m.channel,
        status=m.status,
        to=m.to,
        subject=m.subject,
        category=m.category,
        sensitive=m.sensitive,
        attempts=m.attempts,
        last_error=m.last_error,
        created_at=m.created_at,
        sent_at=m.sent_at,
        next_attempt_at=m.next_attempt_at if m.status == MessageStatus.QUEUED else None,
        backend=m.backend,
        log_only=m.status == MessageStatus.SENT and m.backend in LOG_ONLY_BACKENDS,
    )


# --- Message log -------------------------------------------------------------------


@router.get("/summary", response_model=DeliverySummary)
def delivery_summary(db: DbSession, settings: AppSettings, _: Reader) -> DeliverySummary:
    def count(*where: ColumnElement[bool]) -> int:
        return db.scalar(select(func.count()).select_from(OutboundMessage).where(*where)) or 0

    return DeliverySummary(
        email_backend=settings.email_backend,
        sms_backend=settings.sms_backend,
        email_delivers=settings.email_backend not in LOG_ONLY_BACKENDS,
        sms_delivers=settings.sms_backend not in LOG_ONLY_BACKENDS,
        queued=count(OutboundMessage.status == MessageStatus.QUEUED),
        failed=count(OutboundMessage.status == MessageStatus.FAILED),
        sent_last_24h=count(
            OutboundMessage.status == MessageStatus.SENT,
            OutboundMessage.sent_at >= utcnow() - timedelta(hours=24),
        ),
    )


@router.get("/messages", response_model=Page[MessageOut])
def list_messages(
    db: DbSession,
    _: Reader,
    params: Annotated[PageParams, Depends(get_page_params)],
    channel: str | None = None,
    message_status: Annotated[str | None, Query(alias="status")] = None,
    category: str | None = None,
    q: str | None = None,
    announcement_id: uuid.UUID | None = None,
) -> Page[MessageOut]:
    stmt = select(OutboundMessage).order_by(OutboundMessage.created_at.desc())
    if channel:
        stmt = stmt.where(OutboundMessage.channel == channel)
    if message_status:
        stmt = stmt.where(OutboundMessage.status == message_status)
    if category:
        stmt = stmt.where(OutboundMessage.category.startswith(category))
    if announcement_id:
        stmt = stmt.where(OutboundMessage.announcement_id == announcement_id)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(OutboundMessage.to.ilike(term), OutboundMessage.subject.ilike(term)))
    rows, total = paginate(db, stmt, params)
    return Page(
        items=[_present(m) for m in rows], total=total, page=params.page, page_size=params.page_size
    )


def _get_message(db: DbSession, message_id: uuid.UUID) -> OutboundMessage:
    message = db.get(OutboundMessage, message_id)
    if message is None:
        raise NotFoundError("Message not found.")
    return message


@router.get("/messages/{message_id}", response_model=MessageDetail)
def get_message(message_id: uuid.UUID, db: DbSession, _: Reader) -> MessageDetail:
    m = _get_message(db, message_id)
    names = db.scalars(
        select(OutboundAttachment.filename).where(OutboundAttachment.message_id == m.id)
    ).all()
    return MessageDetail(
        **_present(m).model_dump(),
        body=None if m.sensitive else m.body,
        attachments=list(names),
        provider_ref=m.provider_ref,
    )


@router.post("/messages/{message_id}/retry", response_model=MessageOut)
def retry_message(message_id: uuid.UUID, db: DbSession, principal: Admin, meta: Meta) -> MessageOut:
    m = _get_message(db, message_id)
    if m.status != MessageStatus.FAILED:
        raise ConflictError("Only a failed message can be sent again.")
    m.status = MessageStatus.QUEUED
    m.next_attempt_at = utcnow()
    m.attempts = 0
    wake_after_commit(db)
    audit.record(
        db,
        action="messaging.message_retried",
        summary=f"Queued the {m.channel} to {m.to} again",
        actor=principal.user,
        meta=meta,
        entity_type="outbound_message",
        entity_id=m.id,
    )
    return _present(m)


@router.post("/messages/{message_id}/cancel", response_model=MessageOut)
def cancel_message(
    message_id: uuid.UUID, db: DbSession, principal: Admin, meta: Meta
) -> MessageOut:
    m = _get_message(db, message_id)
    if m.status != MessageStatus.QUEUED:
        raise ConflictError("Only a message that is still waiting can be cancelled.")
    m.status = MessageStatus.CANCELLED
    audit.record(
        db,
        action="messaging.message_cancelled",
        summary=f"Cancelled the {m.channel} to {m.to}",
        actor=principal.user,
        meta=meta,
        entity_type="outbound_message",
        entity_id=m.id,
    )
    return _present(m)


# --- Wording -------------------------------------------------------------------------


def _template_out(
    definition: templates.TemplateDefinition, custom: MessageTemplate | None
) -> TemplateOut:
    return TemplateOut(
        key=definition.key,
        name=definition.name,
        description=definition.description,
        placeholders=definition.placeholders,
        subject=custom.subject if custom else definition.subject,
        body=custom.body if custom else definition.body,
        sms_body=custom.sms_body if custom else definition.sms_body,
        enabled=custom.enabled if custom else True,
        customised=custom is not None,
        default_subject=definition.subject,
        default_body=definition.body,
        default_sms_body=definition.sms_body,
        updated_at=custom.updated_at if custom else None,
    )


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(db: DbSession, _: Reader) -> list[TemplateOut]:
    return [_template_out(d, c) for d, c in templates.list_templates(db)]


@router.put("/templates/{key}", response_model=TemplateOut)
def update_template(
    key: str, body: TemplateUpdate, db: DbSession, principal: Wording, meta: Meta
) -> TemplateOut:
    definition = templates.get_definition(key)
    sms = body.sms_body.strip() if body.sms_body and body.sms_body.strip() else None
    templates.check_placeholders(definition, body.subject, body.body, sms)
    custom = db.get(MessageTemplate, key)
    if custom is None:
        custom = MessageTemplate(key=key)
        db.add(custom)
    custom.subject = body.subject.strip()
    custom.body = body.body.strip()
    custom.sms_body = sms
    custom.enabled = body.enabled
    custom.updated_by_id = principal.user.id
    db.flush()
    audit.record(
        db,
        action="messaging.template_updated",
        summary=f"Changed the wording of “{definition.name}”"
        + ("" if body.enabled else " (turned off)"),
        actor=principal.user,
        meta=meta,
        entity_type="message_template",
        entity_id=key,
    )
    db.refresh(custom)
    return _template_out(definition, custom)


@router.delete("/templates/{key}", response_model=TemplateOut)
def reset_template(key: str, db: DbSession, principal: Wording, meta: Meta) -> TemplateOut:
    definition = templates.get_definition(key)
    custom = db.get(MessageTemplate, key)
    if custom is not None:
        db.delete(custom)
        audit.record(
            db,
            action="messaging.template_reset",
            summary=f"Reset “{definition.name}” to the standard wording",
            actor=principal.user,
            meta=meta,
            entity_type="message_template",
            entity_id=key,
        )
    return _template_out(definition, None)


# --- Daily jobs -------------------------------------------------------------------------


@router.get("/jobs", response_model=JobsOut)
def list_jobs(db: DbSession, _: Reader) -> JobsOut:
    out: list[JobOut] = []
    for job in JOBS:
        last = db.scalar(
            select(JobRun).where(JobRun.job == job.key).order_by(JobRun.run_date.desc()).limit(1)
        )
        out.append(
            JobOut(
                key=job.key,
                name=job.name,
                last_run_date=last.run_date if last else None,
                last_finished_at=last.finished_at if last else None,
                last_result=last.result if last else None,
            )
        )
    return JobsOut(daily_hour=get_org(db).daily_jobs_hour, worker_running=is_running(), jobs=out)


@router.post("/jobs/run", response_model=dict[str, str])
def run_jobs(db: DbSession, settings: AppSettings, principal: Admin, meta: Meta) -> dict[str, str]:
    results = run_jobs_now(db, settings)
    audit.record(
        db,
        action="messaging.jobs_run",
        summary="Ran the daily reminders now: "
        + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in results.items()),
        actor=principal.user,
        meta=meta,
        entity_type="jobs",
    )
    return results


# --- Announcements ------------------------------------------------------------------------


def _announcement_out(db: DbSession, a: Announcement) -> AnnouncementOut:
    event = db.get(Event, a.event_id) if a.event_id else None
    creator = db.get(User, a.created_by_id) if a.created_by_id else None
    request = db.get(ApprovalRequest, a.approval_request_id) if a.approval_request_id else None
    delivered = failed = 0
    if a.sent_at is not None:
        counts = dict(
            db.execute(
                select(OutboundMessage.status, func.count())
                .where(OutboundMessage.announcement_id == a.id)
                .group_by(OutboundMessage.status)
            ).all()
        )
        delivered = int(counts.get(MessageStatus.SENT, 0))
        failed = int(counts.get(MessageStatus.FAILED, 0))
    return AnnouncementOut(
        id=a.id,
        title=a.title,
        body=a.body,
        sms_body=a.sms_body,
        audience=a.audience,
        audience_label=announcements.AUDIENCE_LABELS[AnnouncementAudience(a.audience)],
        event_id=a.event_id,
        event_title=event.title if event else None,
        send_email=a.send_email,
        send_sms=a.send_sms,
        post_notice=a.post_notice,
        status=a.status,
        approval_request_id=a.approval_request_id,
        decision_note=request.decision_note if request else None,
        email_count=a.email_count,
        sms_count=a.sms_count,
        sent_at=a.sent_at,
        created_at=a.created_at,
        created_by=creator.full_name if creator else None,
        delivered=delivered,
        failed=failed,
    )


@router.get("/announcements", response_model=list[AnnouncementOut])
def list_announcements(db: DbSession, _: Writer) -> list[AnnouncementOut]:
    rows = db.scalars(
        select(Announcement).order_by(Announcement.created_at.desc()).limit(200)
    ).all()
    for a in rows:
        announcements.sync_status(db, a)
    return [_announcement_out(db, a) for a in rows]


@router.post("/announcements/reach", response_model=ReachOut)
def preview_reach(body: AnnouncementIn, db: DbSession, _: Writer) -> ReachOut:
    """How many people a draft would reach, before saving it."""
    draft = Announcement(**body.model_dump())
    r = announcements.reach(db, draft)
    return ReachOut(people=r.people, emails=r.emails, phones=r.phones)


@router.post("/announcements", response_model=AnnouncementOut, status_code=status.HTTP_201_CREATED)
def create_announcement(
    body: AnnouncementIn, db: DbSession, principal: Writer, meta: Meta
) -> AnnouncementOut:
    a = announcements.save(db, actor=principal.user, data=body.model_dump(), meta=meta)
    return _announcement_out(db, a)


@router.get("/announcements/{announcement_id}", response_model=AnnouncementOut)
def get_announcement(announcement_id: uuid.UUID, db: DbSession, _: Writer) -> AnnouncementOut:
    return _announcement_out(db, announcements.get(db, announcement_id))


@router.get("/announcements/{announcement_id}/reach", response_model=ReachOut)
def announcement_reach(announcement_id: uuid.UUID, db: DbSession, _: Writer) -> ReachOut:
    r = announcements.reach(db, announcements.get(db, announcement_id))
    return ReachOut(people=r.people, emails=r.emails, phones=r.phones)


@router.put("/announcements/{announcement_id}", response_model=AnnouncementOut)
def update_announcement(
    announcement_id: uuid.UUID, body: AnnouncementIn, db: DbSession, principal: Writer, meta: Meta
) -> AnnouncementOut:
    a = announcements.save(
        db,
        actor=principal.user,
        data=body.model_dump(),
        meta=meta,
        announcement_id=announcement_id,
    )
    return _announcement_out(db, a)


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement(
    announcement_id: uuid.UUID, db: DbSession, principal: Writer, meta: Meta
) -> None:
    announcements.delete(db, actor=principal.user, announcement_id=announcement_id, meta=meta)


@router.post("/announcements/{announcement_id}/submit", response_model=AnnouncementOut)
def submit_announcement(
    announcement_id: uuid.UUID, db: DbSession, principal: Writer, meta: Meta
) -> AnnouncementOut:
    a = announcements.submit(db, actor=principal, announcement_id=announcement_id, meta=meta)
    return _announcement_out(db, a)
