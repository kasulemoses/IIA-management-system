"""Announcements: one message to many members by email, SMS and/or portal notice.

A staff member writes it and asks for approval; someone else with the right to
decide approvals (management) approves it, and only then is it sent. Approving
queues every message in the same transaction, so it's all or nothing.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import EmailMessage
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.core.sms import normalize_phone
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest, ApprovalStatus
from app.modules.audit import service as audit
from app.modules.events.models import Attendee, Event, Registration, RegistrationStatus
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.membership.member_service import standing_rules
from app.modules.membership.models import Member
from app.modules.membership.status import GOOD_STANDING, MemberStatus, status_filter
from app.modules.messaging.models import (
    Announcement,
    AnnouncementAudience,
    AnnouncementStatus,
)
from app.modules.messaging.outbox import enqueue_email, enqueue_sms
from app.modules.portal.models import Notice, NoticeAudience
from app.modules.settings.service import get_org

SEND_ANNOUNCEMENT = "messaging.send_announcement"

AUDIENCE_LABELS = {
    AnnouncementAudience.ALL_MEMBERS: "all members",
    AnnouncementAudience.GOOD_STANDING: "members in good standing",
    AnnouncementAudience.NOT_GOOD_STANDING: "members not in good standing",
    AnnouncementAudience.EVENT_ATTENDEES: "confirmed attendees of an event",
}

_NOT_GOOD = (
    MemberStatus.EXPIRED,
    MemberStatus.LAPSED,
    MemberStatus.NEVER_PAID,
    MemberStatus.SUSPENDED,
)


@dataclass(frozen=True)
class Recipient:
    name: str
    email: str | None
    phone: str | None


def _first_name(name: str) -> str:
    return name.split(maxsplit=1)[0] if name.split() else name


def recipients(db: Session, a: Announcement) -> list[Recipient]:
    """Everyone the announcement goes to, one entry per person (by email or phone)."""
    found: list[Recipient] = []
    if a.audience == AnnouncementAudience.EVENT_ATTENDEES:
        rows = db.execute(
            select(Attendee, Registration)
            .join(Registration, Registration.id == Attendee.registration_id)
            .where(
                Attendee.event_id == a.event_id,
                Registration.status == RegistrationStatus.CONFIRMED,
            )
        ).all()
        for attendee, registration in rows:
            found.append(
                Recipient(
                    attendee.full_name,
                    attendee.email or registration.booker_email,
                    attendee.phone or registration.booker_phone,
                )
            )
    else:
        rules = standing_rules(db)
        if a.audience == AnnouncementAudience.GOOD_STANDING:
            statuses: tuple[MemberStatus, ...] = tuple(GOOD_STANDING)
        elif a.audience == AnnouncementAudience.NOT_GOOD_STANDING:
            statuses = _NOT_GOOD
        else:
            statuses = (*GOOD_STANDING, *_NOT_GOOD)
        members = db.scalars(
            select(Member)
            .where(or_(*(status_filter(s, rules) for s in statuses)))
            .order_by(Member.full_name)
        ).all()
        found = [Recipient(m.first_name + " " + m.last_name, m.email, m.phone) for m in members]

    seen_email: set[str] = set()
    seen_phone: set[str] = set()
    unique: list[Recipient] = []
    for r in found:
        email = r.email.strip().lower() if r.email else None
        phone = normalize_phone(r.phone)
        if (email and email in seen_email) or (not email and phone and phone in seen_phone):
            continue
        if email:
            seen_email.add(email)
        if phone:
            seen_phone.add(phone)
        unique.append(Recipient(r.name, email, phone))
    return unique


@dataclass(frozen=True)
class Reach:
    people: int
    emails: int
    phones: int


def reach(db: Session, a: Announcement) -> Reach:
    people = recipients(db, a)
    return Reach(
        people=len(people),
        emails=sum(1 for p in people if p.email),
        phones=sum(1 for p in people if p.phone),
    )


# --- Drafts ----------------------------------------------------------------------


EDITABLE = {AnnouncementStatus.DRAFT, AnnouncementStatus.REJECTED}


def _validate(db: Session, a: Announcement) -> None:
    if not (a.send_email or a.send_sms or a.post_notice):
        raise BusinessRuleError("Choose at least one way to send it: email, SMS or portal notice.")
    if a.audience == AnnouncementAudience.EVENT_ATTENDEES:
        if a.event_id is None or db.get(Event, a.event_id) is None:
            raise BusinessRuleError("Choose the event whose attendees should receive it.")
        if a.post_notice:
            raise BusinessRuleError(
                "Portal notices go to members, not event attendees. Untick the portal notice."
            )
    else:
        a.event_id = None
        if a.post_notice and a.audience == AnnouncementAudience.NOT_GOOD_STANDING:
            raise BusinessRuleError(
                "Portal notices can go to all members or members in good standing only."
            )
    if a.send_sms and not (a.sms_body or "").strip():
        raise BusinessRuleError("Write the SMS text (SMS can't carry the full email).")


def sync_status(db: Session, a: Announcement) -> None:
    """Bring a pending announcement in line with its approval request."""
    if a.status != AnnouncementStatus.PENDING_APPROVAL or a.approval_request_id is None:
        return
    request = db.get(ApprovalRequest, a.approval_request_id)
    if request is None:
        return
    if request.status == ApprovalStatus.REJECTED:
        a.status = AnnouncementStatus.REJECTED
    elif request.status == ApprovalStatus.CANCELLED:
        a.status = AnnouncementStatus.DRAFT


def get(db: Session, announcement_id: uuid.UUID) -> Announcement:
    a = db.get(Announcement, announcement_id)
    if a is None:
        raise NotFoundError("Announcement not found.")
    sync_status(db, a)
    return a


def save(
    db: Session,
    *,
    actor: User,
    data: dict[str, Any],
    meta: RequestMeta,
    announcement_id: uuid.UUID | None = None,
) -> Announcement:
    if announcement_id is None:
        a = Announcement(created_by_id=actor.id, status=AnnouncementStatus.DRAFT)
        db.add(a)
    else:
        a = get(db, announcement_id)
        if a.status not in EDITABLE:
            raise ConflictError("Only a draft or rejected announcement can be changed.")
        a.status = AnnouncementStatus.DRAFT
    for name, value in data.items():
        setattr(a, name, value.strip() if isinstance(value, str) else value)
    if a.sms_body is not None and not a.sms_body.strip():
        a.sms_body = None
    _validate(db, a)
    db.flush()
    audit.record(
        db,
        action="messaging.announcement_saved",
        summary=f"Saved announcement draft “{a.title}”",
        actor=actor,
        meta=meta,
        entity_type="announcement",
        entity_id=a.id,
    )
    return a


def delete(db: Session, *, actor: User, announcement_id: uuid.UUID, meta: RequestMeta) -> None:
    a = get(db, announcement_id)
    if a.status not in EDITABLE:
        raise ConflictError("Only a draft or rejected announcement can be deleted.")
    audit.record(
        db,
        action="messaging.announcement_deleted",
        summary=f"Deleted announcement draft “{a.title}”",
        actor=actor,
        meta=meta,
        entity_type="announcement",
        entity_id=a.id,
    )
    db.delete(a)


def submit(
    db: Session, *, actor: Principal, announcement_id: uuid.UUID, meta: RequestMeta
) -> Announcement:
    a = get(db, announcement_id)
    if a.status not in EDITABLE:
        raise ConflictError("This announcement has already been sent for approval.")
    _validate(db, a)
    counts = reach(db, a)
    if counts.people == 0:
        raise BusinessRuleError("Nobody matches this audience, so there is no one to send it to.")
    channels = [
        name
        for name, on in (("email", a.send_email), ("SMS", a.send_sms), ("portal", a.post_notice))
        if on
    ]
    request = approvals.create_request(
        db,
        action=SEND_ANNOUNCEMENT,
        summary=(
            f"Send announcement “{a.title}” to {counts.people} "
            f"{AUDIENCE_LABELS[AnnouncementAudience(a.audience)]} by {', '.join(channels)}"
        ),
        payload={"announcement_id": str(a.id)},
        requested_by=actor.user,
        meta=meta,
        entity_type="announcement",
        entity_id=str(a.id),
    )
    a.approval_request_id = request.id
    a.status = AnnouncementStatus.PENDING_APPROVAL
    return a


def _execute(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    a = db.get(Announcement, uuid.UUID(request.payload["announcement_id"]))
    if a is None or a.status != AnnouncementStatus.PENDING_APPROVAL:
        raise ConflictError("This announcement is no longer waiting to be sent.")
    org = get_org(db)
    emails = sms = 0
    for person in recipients(db, a):
        greeting = f"Dear {_first_name(person.name)},\n\n"
        if a.send_email and person.email:
            enqueue_email(
                db,
                EmailMessage(
                    to=person.email,
                    subject=a.title,
                    text=f"{greeting}{a.body}\n\n{org.short_name}",
                    category="announcement",
                ),
                announcement_id=a.id,
            )
            emails += 1
        queued_sms = (
            enqueue_sms(db, person.phone, a.sms_body, category="announcement", announcement_id=a.id)
            if a.send_sms and a.sms_body
            else None
        )
        if queued_sms is not None:
            sms += 1
    if a.post_notice:
        notice = Notice(
            title=a.title,
            body=a.body,
            audience=(
                NoticeAudience.GOOD_STANDING
                if a.audience == AnnouncementAudience.GOOD_STANDING
                else NoticeAudience.ALL_MEMBERS
            ),
            published_at=utcnow(),
            created_by_id=a.created_by_id,
            updated_by_id=decider.user.id,
        )
        db.add(notice)
        db.flush()
        a.notice_id = notice.id
    a.status = AnnouncementStatus.SENT
    a.sent_at = utcnow()
    a.email_count = emails
    a.sms_count = sms
    audit.record(
        db,
        action="messaging.announcement_sent",
        summary=f"Announcement “{a.title}” queued: {emails} email(s), {sms} SMS",
        actor=decider.user,
        meta=meta,
        entity_type="announcement",
        entity_id=a.id,
    )
    return {"emails": emails, "sms": sms, "notice": a.notice_id is not None}


approvals.register_handler(SEND_ANNOUNCEMENT, _execute)
