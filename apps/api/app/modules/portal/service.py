"""Member portal: what a signed-in member sees and can do, plus the staff side of it."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, false, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.billing.invoice_service import OPEN_STATUSES
from app.modules.billing.models import (
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    Payment,
    PaymentAllocation,
    PaymentStatus,
    Receipt,
)
from app.modules.events.models import (
    Attendee,
    Event,
    Registration,
    RegistrationStatus,
    TicketType,
)
from app.modules.identity.models import User
from app.modules.identity.schemas import UserRef
from app.modules.identity.service import users_by_id
from app.modules.membership import member_service
from app.modules.membership.models import Member, MembershipCategory, Organisation
from app.modules.membership.status import GOOD_STANDING, LABELS, MemberStatus
from app.modules.notifications import service as notifications
from app.modules.portal import emails
from app.modules.portal.models import (
    ChangeStatus,
    Notice,
    NoticeAudience,
    NoticeRead,
    ProfileChangeRequest,
    SupportMessage,
    SupportRequest,
    SupportStatus,
)
from app.modules.portal.schemas import (
    FieldChange,
    MoneyTotal,
    NoticeIn,
    NoticeOut,
    PortalInvoice,
    PortalPayment,
    PortalProfile,
    PortalRegistration,
    PortalTicket,
    ProfileChangeOut,
    StaffNoticeOut,
    Standing,
    SupportMessageOut,
    SupportOut,
    SupportSummary,
    as_text,
)
from app.modules.settings.service import get_org, local_today, next_number

# Members change these themselves; staff check the rest first.
DIRECT_FIELDS = (
    "phone",
    "alt_phone",
    "address",
    "district",
    "employer_name",
    "job_title",
    "sector",
    "newsletter_opt_in",
)
REVIEWED_FIELDS: dict[str, str] = {
    "title": "Title",
    "first_name": "First name",
    "last_name": "Last name",
    "other_names": "Other names",
    "email": "Email",
    "gender": "Gender",
    "date_of_birth": "Date of birth",
    "nationality": "Nationality",
    "national_id": "National ID / passport",
}


def member_for_login(db: Session, user: User) -> Member | None:
    return db.scalar(select(Member).where(Member.user_id == user.id))


def _notify_staff(db: Session, sender: EmailSender, message_for: Any) -> None:
    to = get_org(db).email
    if to:
        sender.send(message_for(to))


# --- Profile ----------------------------------------------------------------------


def _text(value: Any) -> str | None:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, date):
        return value.isoformat()
    return as_text(value)


def pending_change(db: Session, member_id: uuid.UUID) -> ProfileChangeRequest | None:
    return db.scalar(
        select(ProfileChangeRequest).where(
            ProfileChangeRequest.member_id == member_id,
            ProfileChangeRequest.status == ChangeStatus.PENDING,
        )
    )


def present_changes(
    db: Session, requests: Sequence[ProfileChangeRequest]
) -> list[ProfileChangeOut]:
    members = {
        m.id: m
        for m in db.scalars(select(Member).where(Member.id.in_({r.member_id for r in requests})))
    }
    refs = {
        k: UserRef.model_validate(v)
        for k, v in users_by_id(db, {r.decided_by_id for r in requests if r.decided_by_id}).items()
    }
    return [
        ProfileChangeOut(
            id=r.id,
            member_id=r.member_id,
            member_name=members[r.member_id].full_name,
            status=ChangeStatus(r.status),
            changes=[
                FieldChange(
                    field=f,
                    label=REVIEWED_FIELDS.get(f, f),
                    from_value=c.get("from"),
                    to_value=c.get("to"),
                )
                for f, c in r.changes.items()
            ],
            note=r.note,
            requested_at=r.requested_at,
            decided_by=refs.get(r.decided_by_id) if r.decided_by_id else None,
            decided_at=r.decided_at,
            decision_note=r.decision_note,
        )
        for r in requests
    ]


def profile(db: Session, member: Member) -> PortalProfile:
    category = db.get(MembershipCategory, member.category_id) if member.category_id else None
    org = db.get(Organisation, member.organisation_id) if member.organisation_id else None
    pending = pending_change(db, member.id)
    return PortalProfile(
        id=member.id,
        iia_global_id=member.iia_global_id,
        title=member.title,
        first_name=member.first_name,
        last_name=member.last_name,
        other_names=member.other_names,
        full_name=member.full_name,
        email=member.email,
        phone=member.phone,
        alt_phone=member.alt_phone,
        gender=member.gender,
        date_of_birth=member.date_of_birth,
        nationality=member.nationality,
        national_id=member.national_id,
        address=member.address,
        district=member.district,
        organisation=org.name if org else None,
        employer_name=member.employer_name,
        job_title=member.job_title,
        sector=member.sector,
        category=category.name if category else None,
        first_joined_on=member.first_joined_on,
        newsletter_opt_in=member.newsletter_opt_in,
        pending_change=present_changes(db, [pending])[0] if pending else None,
        lifecycle=member.lifecycle,
    )


def update_direct(
    db: Session, member: Member, *, user: User, changes: dict[str, Any], meta: RequestMeta
) -> Member:
    allowed = {k: v for k, v in changes.items() if k in DIRECT_FIELDS}
    if "newsletter_opt_in" in allowed and allowed["newsletter_opt_in"] is None:
        del allowed["newsletter_opt_in"]
    return member_service.update_member(
        db, actor=user, member_id=member.id, changes=allowed, meta=meta
    )


def _email_taken(db: Session, email: str, member: Member) -> bool:
    other_member = db.scalar(select(Member.id).where(Member.email == email, Member.id != member.id))
    other_login = db.scalar(
        select(User.id).where(User.email == email, User.id != member.user_id)
        if member.user_id
        else select(User.id).where(User.email == email)
    )
    return bool(other_member or other_login)


def request_change(
    db: Session,
    member: Member,
    *,
    user: User,
    changes: dict[str, Any],
    note: str | None,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> ProfileChangeRequest:
    if pending_change(db, member.id):
        raise ConflictError(
            "You already have a change waiting for review. Withdraw it to make a new one."
        )
    diff: dict[str, dict[str, str | None]] = {}
    for field, value in changes.items():
        if field not in REVIEWED_FIELDS:
            continue
        new, old = _text(value), _text(getattr(member, field))
        same = (new or "").lower() == (old or "").lower() if field == "email" else new == old
        if not same:
            diff[field] = {"from": old, "to": new}
    if not diff:
        raise BusinessRuleError("Nothing has changed.")
    for required in ("first_name", "last_name"):
        if required in diff and not diff[required]["to"]:
            raise BusinessRuleError("First and last name are required.")
    if "email" in diff:
        new_email = diff["email"]["to"]
        if not new_email:
            raise BusinessRuleError("You sign in with your email address, so it can't be removed.")
        if _email_taken(db, new_email, member):
            raise ConflictError("That email address is already in use. Contact the secretariat.")
    request = ProfileChangeRequest(
        member_id=member.id,
        changes=diff,
        note=(note or "").strip() or None,
        status=ChangeStatus.PENDING,
        requested_by_id=user.id,
        requested_at=utcnow(),
    )
    db.add(request)
    db.flush()
    audit.record(
        db,
        action="portal.profile_change_requested",
        summary=f"{member.full_name} asked to change: "
        + ", ".join(REVIEWED_FIELDS[f].lower() for f in diff),
        actor=user,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
        changes=diff,
    )
    _notify_staff(db, sender, lambda to: emails.profile_change_submitted(member, to, settings))
    return request


def _locked_change(db: Session, request_id: uuid.UUID) -> ProfileChangeRequest:
    request = db.scalar(
        select(ProfileChangeRequest).where(ProfileChangeRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise NotFoundError("Change request not found.")
    if request.status != ChangeStatus.PENDING:
        raise ConflictError("This change request has already been dealt with.")
    return request


def withdraw_change(
    db: Session, member: Member, request_id: uuid.UUID, *, user: User, meta: RequestMeta
) -> None:
    request = _locked_change(db, request_id)
    if request.member_id != member.id:
        raise NotFoundError("Change request not found.")
    request.status = ChangeStatus.WITHDRAWN
    request.decided_at = utcnow()
    request.decided_by_id = user.id
    audit.record(
        db,
        action="portal.profile_change_withdrawn",
        summary=f"{member.full_name} withdrew a profile change",
        actor=user,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )


def _parsed(field: str, value: str | None) -> Any:
    if value is not None and field == "date_of_birth":
        return date.fromisoformat(value)
    return value


def decide_change(
    db: Session,
    request_id: uuid.UUID,
    *,
    approve: bool,
    note: str | None,
    actor: User,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> ProfileChangeRequest:
    request = _locked_change(db, request_id)
    member = member_service.get_member(db, request.member_id, lock=True)
    if approve:
        if "email" in request.changes:
            new_email = request.changes["email"]["to"]
            if new_email and _email_taken(db, new_email, member):
                raise ConflictError(f"{new_email} is now used by someone else. Reject this change.")
        values = {f: _parsed(f, c["to"]) for f, c in request.changes.items()}
        member_service.update_member(
            db, actor=actor, member_id=member.id, changes=values, meta=meta
        )
    request.status = ChangeStatus.APPROVED if approve else ChangeStatus.REJECTED
    request.decided_by_id = actor.id
    request.decided_at = utcnow()
    request.decision_note = (note or "").strip() or None
    notifications.notify(
        db,
        member.id,
        kind="profile.approved" if approve else "profile.rejected",
        title="Your profile change was approved"
        if approve
        else "Your profile change was not approved",
        body=request.decision_note or "",
        link="/portal/profile",
    )
    audit.record(
        db,
        action="portal.profile_change_approved" if approve else "portal.profile_change_rejected",
        summary=f"{'Approved' if approve else 'Rejected'} profile change for {member.full_name}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
        changes={"request_id": str(request.id), "note": request.decision_note},
    )
    if member.email:
        sender.send(
            emails.profile_change_decided(
                member,
                member.email,
                approved=approve,
                note=request.decision_note,
                settings=settings,
            )
        )
    return request


def query_changes(status: ChangeStatus | None) -> Select[ProfileChangeRequest]:
    stmt = select(ProfileChangeRequest).order_by(ProfileChangeRequest.requested_at.desc())
    if status:
        stmt = stmt.where(ProfileChangeRequest.status == status)
    return stmt


def member_changes(db: Session, member_id: uuid.UUID) -> list[ProfileChangeRequest]:
    return list(
        db.scalars(
            select(ProfileChangeRequest)
            .where(ProfileChangeRequest.member_id == member_id)
            .order_by(ProfileChangeRequest.requested_at.desc())
            .limit(20)
        )
    )


# --- Billing ---------------------------------------------------------------------


def _invoice_scope(member: Member) -> ColumnElement[bool]:
    """Invoices billed to the member's record, or sent to their email address."""
    by_email = (
        func.lower(Invoice.customer_email) == member.email.lower() if member.email else false()
    )
    return and_(
        Invoice.status != InvoiceStatus.DRAFT,
        or_(Invoice.member_id == member.id, by_email),
    )


def _is_overdue(invoice: Invoice) -> bool:
    return bool(
        invoice.status in OPEN_STATUSES and invoice.due_date and invoice.due_date < local_today()
    )


def invoices(db: Session, member: Member) -> list[PortalInvoice]:
    rows = list(
        db.scalars(
            select(Invoice)
            .where(_invoice_scope(member))
            .order_by(Invoice.issue_date.desc().nulls_last(), Invoice.created_at.desc())
        )
    )
    descriptions: dict[uuid.UUID, list[str]] = {}
    if rows:
        for invoice_id, text in db.execute(
            select(InvoiceLine.invoice_id, InvoiceLine.description)
            .where(InvoiceLine.invoice_id.in_([i.id for i in rows]))
            .order_by(InvoiceLine.position)
        ):
            descriptions.setdefault(invoice_id, []).append(text)
    return [
        PortalInvoice(
            id=i.id,
            number=i.number,
            status=i.status,
            description="; ".join(descriptions.get(i.id, [])),
            issue_date=i.issue_date,
            due_date=i.due_date,
            currency=i.currency,
            total=i.total,
            amount_paid=i.amount_paid,
            balance=i.balance,
            is_overdue=_is_overdue(i),
        )
        for i in rows
    ]


def get_invoice(db: Session, member: Member, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id, _invoice_scope(member)))
    if invoice is None:
        raise NotFoundError("Invoice not found.")
    return invoice


def outstanding(db: Session, member: Member) -> MoneyTotal:
    count, amount = db.execute(
        select(func.count(), func.coalesce(func.sum(Invoice.total - Invoice.amount_paid), 0)).where(
            _invoice_scope(member), Invoice.status.in_(OPEN_STATUSES)
        )
    ).one()
    return MoneyTotal(count=count, amount=Decimal(amount), currency=get_org(db).currency)


def _member_payments(db: Session, member: Member) -> list[tuple[Payment, list[str]]]:
    """Confirmed payments that went only to this member's invoices.

    A payment that also covered other people's invoices (e.g. a company paying for
    several staff) is left out, because its receipt names the other invoices.
    """
    mine = {i.id: i.number for i in db.scalars(select(Invoice).where(_invoice_scope(member)))}
    if not mine:
        return []
    payment_ids = select(PaymentAllocation.payment_id).where(PaymentAllocation.invoice_id.in_(mine))
    payments = list(
        db.scalars(
            select(Payment)
            .where(Payment.id.in_(payment_ids), Payment.status == PaymentStatus.CONFIRMED)
            .order_by(Payment.received_on.desc(), Payment.created_at.desc())
        )
    )
    allocations: dict[uuid.UUID, list[uuid.UUID]] = {}
    if payments:
        for payment_id, invoice_id in db.execute(
            select(PaymentAllocation.payment_id, PaymentAllocation.invoice_id).where(
                PaymentAllocation.payment_id.in_([p.id for p in payments])
            )
        ):
            allocations.setdefault(payment_id, []).append(invoice_id)
    out = []
    for p in payments:
        invoice_ids = allocations.get(p.id, [])
        if invoice_ids and all(i in mine for i in invoice_ids):
            out.append((p, [mine[i] or "" for i in invoice_ids]))
    return out


def payments(db: Session, member: Member) -> list[PortalPayment]:
    rows = _member_payments(db, member)
    receipts = (
        dict(
            db.execute(
                select(Receipt.payment_id, Receipt.number).where(
                    Receipt.payment_id.in_([p.id for p, _ in rows]), Receipt.voided_at.is_(None)
                )
            ).all()
        )
        if rows
        else {}
    )
    return [
        PortalPayment(
            id=p.id,
            received_on=p.received_on,
            method=p.method,
            amount=p.amount,
            currency=p.currency,
            external_reference=p.external_reference,
            receipt_number=receipts.get(p.id),
            invoices=sorted(n for n in numbers if n),
        )
        for p, numbers in rows
    ]


def get_payment(db: Session, member: Member, payment_id: uuid.UUID) -> Payment:
    for p, _ in _member_payments(db, member):
        if p.id == payment_id:
            return p
    raise NotFoundError("Payment not found.")


# --- Membership standing --------------------------------------------------------------


def _long_date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def standing(db: Session, member: Member) -> Standing:
    status = member_service.member_status(db, member)
    org = get_org(db)
    category = db.get(MembershipCategory, member.category_id) if member.category_id else None
    pt = member.paid_through
    messages = {
        MemberStatus.ACTIVE: f"Your membership is paid up to {_long_date(pt)}." if pt else "",
        MemberStatus.GRACE: (
            "Your membership year has ended. Renew by "
            f"{_long_date(pt + timedelta(days=org.grace_period_days))} "
            "to stay in good standing."
            if pt
            else ""
        ),
        MemberStatus.EXPIRED: "You are not in good standing. Pay your annual subscription "
        "to restore it.",
        MemberStatus.LAPSED: "Your membership has lapsed. Contact the secretariat about "
        "reactivating it.",
        MemberStatus.NEVER_PAID: "Your first subscription has not been paid yet.",
    }
    message = messages.get(
        status, f"Your membership is {LABELS[status].lower()}. Contact the secretariat."
    )
    waiting = db.scalar(
        select(Invoice.number)
        .where(
            Invoice.member_id == member.id,
            Invoice.source == "membership",
            Invoice.status.in_(OPEN_STATUSES),
        )
        .order_by(Invoice.issue_date)
        .limit(1)
    )
    if waiting:
        message += f" Invoice {waiting} is waiting for payment."
    return Standing(
        status=status,
        label=LABELS[status],
        good_standing=status in GOOD_STANDING,
        paid_through=pt,
        category=category.name if category else None,
        iia_global_id=member.iia_global_id,
        member_since=member.first_joined_on,
        message=message,
    )


# --- Events and tickets -------------------------------------------------------------


def _attendee_match(member: Member) -> ColumnElement[bool]:
    by_email = Attendee.email == member.email if member.email else false()
    return or_(Attendee.member_id == member.id, by_email)


def _registration_scope(member: Member) -> ColumnElement[bool]:
    booked = Registration.booker_email == member.email if member.email else false()
    attending = Registration.id.in_(select(Attendee.registration_id).where(_attendee_match(member)))
    return or_(booked, attending)


def _is_booker(member: Member, registration: Registration) -> bool:
    return bool(member.email) and registration.booker_email.lower() == (member.email or "").lower()


def _visible_attendees(
    db: Session, member: Member, registrations: Sequence[Registration]
) -> dict[uuid.UUID, list[Attendee]]:
    if not registrations:
        return {}
    booked = {r.id for r in registrations if _is_booker(member, r)}
    stmt = (
        select(Attendee)
        .where(Attendee.registration_id.in_([r.id for r in registrations]))
        .where(or_(Attendee.registration_id.in_(booked), _attendee_match(member)))
        .order_by(Attendee.created_at, Attendee.full_name)
    )
    out: dict[uuid.UUID, list[Attendee]] = {}
    for a in db.scalars(stmt):
        out.setdefault(a.registration_id, []).append(a)
    return out


def registrations(
    db: Session, member: Member, *, upcoming_only: bool = False, limit: int | None = None
) -> list[PortalRegistration]:
    stmt = (
        select(Registration, Event)
        .join(Event, Event.id == Registration.event_id)
        .where(_registration_scope(member))
    )
    if upcoming_only:
        stmt = stmt.where(
            Event.ends_at >= utcnow(), Registration.status != RegistrationStatus.CANCELLED
        ).order_by(Event.starts_at)
    else:
        stmt = stmt.order_by(Event.starts_at.desc())
    if limit:
        stmt = stmt.limit(limit)
    rows = [(r, e) for r, e in db.execute(stmt)]
    regs = [r for r, _ in rows]
    attendees = _visible_attendees(db, member, regs)
    all_attendees = [a for group in attendees.values() for a in group]
    types = (
        {
            t.id: t.name
            for t in db.scalars(
                select(TicketType).where(
                    TicketType.id.in_({a.ticket_type_id for a in all_attendees})
                )
            )
        }
        if all_attendees
        else {}
    )
    numbers = (
        dict(
            db.execute(
                select(Invoice.id, Invoice.number).where(
                    Invoice.id.in_({r.invoice_id for r in regs if r.invoice_id})
                )
            ).all()
        )
        if any(r.invoice_id for r in regs)
        else {}
    )
    now = utcnow()
    out = []
    for reg, event in rows:
        confirmed = reg.status == RegistrationStatus.CONFIRMED
        booker = _is_booker(member, reg)
        out.append(
            PortalRegistration(
                id=reg.id,
                reference=reg.reference,
                status=reg.status,
                is_booker=booker,
                event_id=event.id,
                event_title=event.title,
                event_slug=event.slug,
                starts_at=event.starts_at,
                ends_at=event.ends_at,
                is_past=event.ends_at < now,
                venue=event.venue_name,
                online_url=event.online_url if confirmed else None,
                total=reg.total if booker else Decimal(0),
                currency=reg.currency,
                invoice_id=reg.invoice_id if booker else None,
                invoice_number=numbers.get(reg.invoice_id) if booker and reg.invoice_id else None,
                tickets=[
                    PortalTicket(
                        attendee_id=a.id,
                        name=a.full_name,
                        ticket_type=types.get(a.ticket_type_id, ""),
                        code=a.ticket_code
                        if confirmed and a.status != RegistrationStatus.CANCELLED
                        else None,
                        status=a.status,
                    )
                    for a in attendees.get(reg.id, [])
                ],
            )
        )
    return out


def ticket_attendees(
    db: Session, member: Member, registration_id: uuid.UUID
) -> tuple[Registration, Event, list[Attendee]]:
    reg = db.scalar(
        select(Registration).where(Registration.id == registration_id, _registration_scope(member))
    )
    if reg is None:
        raise NotFoundError("Booking not found.")
    if reg.status != RegistrationStatus.CONFIRMED:
        raise BusinessRuleError("Tickets are available once the booking is paid.")
    attendees = [
        a
        for a in _visible_attendees(db, member, [reg]).get(reg.id, [])
        if a.status != RegistrationStatus.CANCELLED
    ]
    return reg, db.get_one(Event, reg.event_id), attendees


# --- Notices ------------------------------------------------------------------------


def _live(now: datetime) -> ColumnElement[bool]:
    return and_(
        Notice.published_at.is_not(None),
        Notice.published_at <= now,
        or_(Notice.expires_at.is_(None), Notice.expires_at > now),
    )


def member_notices(
    db: Session, member: Member, *, good_standing: bool, limit: int | None = None
) -> list[NoticeOut]:
    audiences = [NoticeAudience.ALL_MEMBERS] + (
        [NoticeAudience.GOOD_STANDING] if good_standing else []
    )
    stmt = (
        select(Notice)
        .where(_live(utcnow()), Notice.audience.in_(audiences))
        .order_by(Notice.pinned.desc(), Notice.published_at.desc())
    )
    if limit:
        stmt = stmt.limit(limit)
    rows = list(db.scalars(stmt))
    read = (
        set(
            db.scalars(
                select(NoticeRead.notice_id).where(
                    NoticeRead.member_id == member.id,
                    NoticeRead.notice_id.in_([n.id for n in rows]),
                )
            )
        )
        if rows
        else set()
    )
    return [
        NoticeOut(
            id=n.id,
            title=n.title,
            body=n.body,
            pinned=n.pinned,
            published_at=n.published_at,
            expires_at=n.expires_at,
            is_read=n.id in read,
        )
        for n in rows
    ]


def unread_count(db: Session, member: Member, *, good_standing: bool) -> int:
    return sum(1 for n in member_notices(db, member, good_standing=good_standing) if not n.is_read)


def mark_read(db: Session, member: Member, notice_ids: Sequence[uuid.UUID]) -> None:
    if not notice_ids:
        return
    db.execute(
        insert(NoticeRead)
        .values([{"notice_id": i, "member_id": member.id} for i in notice_ids])
        .on_conflict_do_nothing()
    )


def notice_state(notice: Notice, now: datetime) -> str:
    if notice.published_at is None:
        return "draft"
    if notice.published_at > now:
        return "scheduled"
    if notice.expires_at and notice.expires_at <= now:
        return "expired"
    return "live"


def staff_notices(db: Session, rows: Sequence[Notice]) -> list[StaffNoticeOut]:
    now = utcnow()
    counts = (
        dict(
            db.execute(
                select(NoticeRead.notice_id, func.count())
                .where(NoticeRead.notice_id.in_([n.id for n in rows]))
                .group_by(NoticeRead.notice_id)
            ).all()
        )
        if rows
        else {}
    )
    refs = {
        k: UserRef.model_validate(v)
        for k, v in users_by_id(db, {n.created_by_id for n in rows if n.created_by_id}).items()
    }
    return [
        StaffNoticeOut(
            id=n.id,
            title=n.title,
            body=n.body,
            pinned=n.pinned,
            published_at=n.published_at,
            expires_at=n.expires_at,
            audience=NoticeAudience(n.audience),
            state=notice_state(n, now),
            read_count=counts.get(n.id, 0),
            created_by=refs.get(n.created_by_id) if n.created_by_id else None,
            updated_at=n.updated_at,
        )
        for n in rows
    ]


def get_notice(db: Session, notice_id: uuid.UUID) -> Notice:
    notice = db.get(Notice, notice_id)
    if notice is None:
        raise NotFoundError("Notice not found.")
    return notice


def _apply_notice(notice: Notice, body: NoticeIn, now: datetime) -> None:
    if body.expires_at and body.expires_at <= now and body.publish:
        raise BusinessRuleError("The expiry time is in the past.")
    notice.title = body.title.strip()
    notice.body = body.body.strip()
    notice.audience = body.audience
    notice.pinned = body.pinned
    notice.expires_at = body.expires_at
    if body.publish and notice.published_at is None:
        notice.published_at = now
    elif not body.publish:
        notice.published_at = None


def save_notice(
    db: Session, notice: Notice | None, body: NoticeIn, *, actor: User, meta: RequestMeta
) -> Notice:
    now = utcnow()
    created = notice is None
    if notice is None:
        notice = Notice(created_by_id=actor.id)
        db.add(notice)
    _apply_notice(notice, body, now)
    notice.updated_by_id = actor.id
    db.flush()
    audit.record(
        db,
        action="portal.notice_created" if created else "portal.notice_updated",
        summary=f"{'Created' if created else 'Updated'} notice “{notice.title}” "
        f"({notice_state(notice, now)})",
        actor=actor,
        meta=meta,
        entity_type="notice",
        entity_id=notice.id,
    )
    return notice


def delete_notice(db: Session, notice_id: uuid.UUID, *, actor: User, meta: RequestMeta) -> None:
    notice = get_notice(db, notice_id)
    audit.record(
        db,
        action="portal.notice_deleted",
        summary=f"Deleted notice “{notice.title}”",
        actor=actor,
        meta=meta,
        entity_type="notice",
        entity_id=notice.id,
    )
    db.delete(notice)


# --- Support requests ------------------------------------------------------------------


def present_support(
    db: Session, rows: Sequence[SupportRequest], *, with_messages: bool = False
) -> list[SupportOut]:
    if not rows:
        return []
    ids = [r.id for r in rows]
    members = {
        m.id: m.full_name
        for m in db.scalars(select(Member).where(Member.id.in_({r.member_id for r in rows})))
    }
    counts = dict(
        db.execute(
            select(SupportMessage.request_id, func.count())
            .where(SupportMessage.request_id.in_(ids))
            .group_by(SupportMessage.request_id)
        ).all()
    )
    messages: dict[uuid.UUID, list[SupportMessage]] = {}
    authors: dict[uuid.UUID, User] = {}
    if with_messages:
        for m in db.scalars(
            select(SupportMessage)
            .where(SupportMessage.request_id.in_(ids))
            .order_by(SupportMessage.created_at, SupportMessage.id)
        ):
            messages.setdefault(m.request_id, []).append(m)
        authors = users_by_id(db, {m.author_id for group in messages.values() for m in group})
    return [
        SupportOut(
            id=r.id,
            reference=r.reference,
            subject=r.subject,
            category=r.category,
            status=r.status,
            member_id=r.member_id,
            member_name=members[r.member_id],
            created_at=r.created_at,
            last_message_at=r.last_message_at,
            message_count=counts.get(r.id, 0),
            closed_at=r.closed_at,
            messages=[
                SupportMessageOut(
                    id=m.id,
                    from_staff=m.from_staff,
                    author_name=authors[m.author_id].full_name if m.author_id in authors else "",
                    body=m.body,
                    created_at=m.created_at,
                )
                for m in messages.get(r.id, [])
            ],
        )
        for r in rows
    ]


def summaries(db: Session, rows: Sequence[SupportRequest]) -> list[SupportSummary]:
    return [
        SupportSummary.model_validate(s.model_dump(exclude={"messages", "closed_at"}))
        for s in present_support(db, rows)
    ]


def get_support(
    db: Session, request_id: uuid.UUID, *, member: Member | None = None, lock: bool = False
) -> SupportRequest:
    stmt = select(SupportRequest).where(SupportRequest.id == request_id)
    if member is not None:
        stmt = stmt.where(SupportRequest.member_id == member.id)
    if lock:
        stmt = stmt.with_for_update()
    request = db.scalar(stmt)
    if request is None:
        raise NotFoundError("Support request not found.")
    return request


def _add_message(
    db: Session, request: SupportRequest, *, author: User, from_staff: bool, body: str
) -> None:
    now = utcnow()
    db.add(
        SupportMessage(
            request_id=request.id,
            author_id=author.id,
            from_staff=from_staff,
            body=body.strip(),
            created_at=now,
        )
    )
    request.last_message_at = now


def open_support(
    db: Session,
    member: Member,
    *,
    user: User,
    subject: str,
    category: str,
    body: str,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> SupportRequest:
    request = SupportRequest(
        reference=next_number(db, key="support", prefix="SUP"),
        member_id=member.id,
        subject=subject.strip(),
        category=category,
        status=SupportStatus.OPEN,
        last_message_at=utcnow(),
    )
    db.add(request)
    db.flush()
    _add_message(db, request, author=user, from_staff=False, body=body)
    audit.record(
        db,
        action="portal.support_opened",
        summary=f"{member.full_name} opened {request.reference}: {request.subject}",
        actor=user,
        meta=meta,
        entity_type="support_request",
        entity_id=request.id,
    )
    _notify_staff(
        db,
        sender,
        lambda to: emails.support_to_staff(
            reference=request.reference,
            subject=request.subject,
            member=member,
            body=body.strip(),
            to=to,
            settings=settings,
            new=True,
            request_id=str(request.id),
        ),
    )
    return request


def member_reply(
    db: Session,
    member: Member,
    request_id: uuid.UUID,
    *,
    user: User,
    body: str,
    settings: Settings,
    sender: EmailSender,
) -> SupportRequest:
    request = get_support(db, request_id, member=member, lock=True)
    _add_message(db, request, author=user, from_staff=False, body=body)
    request.status = SupportStatus.OPEN  # replying reopens a closed request
    request.closed_at = None
    request.closed_by_id = None
    _notify_staff(
        db,
        sender,
        lambda to: emails.support_to_staff(
            reference=request.reference,
            subject=request.subject,
            member=member,
            body=body.strip(),
            to=to,
            settings=settings,
            new=False,
            request_id=str(request.id),
        ),
    )
    return request


def staff_reply(
    db: Session,
    request_id: uuid.UUID,
    *,
    actor: User,
    body: str,
    close: bool,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> SupportRequest:
    request = get_support(db, request_id, lock=True)
    member = member_service.get_member(db, request.member_id)
    _add_message(db, request, author=actor, from_staff=True, body=body)
    if close:
        request.status = SupportStatus.CLOSED
        request.closed_at = utcnow()
        request.closed_by_id = actor.id
    else:
        request.status = SupportStatus.ANSWERED
    notifications.notify(
        db,
        member.id,
        kind="support.reply",
        title=f"New reply on {request.reference}",
        body=request.subject,
        link=f"/portal/support/{request.id}",
    )
    audit.record(
        db,
        action="portal.support_answered",
        summary=f"Replied to {request.reference}" + (" and closed it" if close else ""),
        actor=actor,
        meta=meta,
        entity_type="support_request",
        entity_id=request.id,
    )
    if member.email:
        sender.send(
            emails.support_reply(
                reference=request.reference,
                subject=request.subject,
                member=member,
                email=member.email,
                body=body.strip(),
                settings=settings,
                request_id=str(request.id),
            )
        )
    return request


def set_support_closed(
    db: Session,
    request: SupportRequest,
    *,
    closed: bool,
    actor: User,
    meta: RequestMeta,
) -> SupportRequest:
    if closed and request.status != SupportStatus.CLOSED:
        request.status = SupportStatus.CLOSED
        request.closed_at = utcnow()
        request.closed_by_id = actor.id
    elif not closed and request.status == SupportStatus.CLOSED:
        request.status = SupportStatus.OPEN
        request.closed_at = None
        request.closed_by_id = None
    else:
        return request
    audit.record(
        db,
        action="portal.support_closed" if closed else "portal.support_reopened",
        summary=f"{'Closed' if closed else 'Reopened'} {request.reference}",
        actor=actor,
        meta=meta,
        entity_type="support_request",
        entity_id=request.id,
    )
    return request


def query_support(
    *,
    member_id: uuid.UUID | None = None,
    status: SupportStatus | None = None,
    q: str | None = None,
) -> Select[SupportRequest]:
    stmt = select(SupportRequest).order_by(SupportRequest.last_message_at.desc())
    if member_id:
        stmt = stmt.where(SupportRequest.member_id == member_id)
    if status:
        stmt = stmt.where(SupportRequest.status == status)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                SupportRequest.subject.ilike(like),
                SupportRequest.reference.ilike(like),
                SupportRequest.member_id.in_(select(Member.id).where(Member.full_name.ilike(like))),
            )
        )
    return stmt


def support_counts(db: Session, member_id: uuid.UUID | None = None) -> dict[str, int]:
    stmt = select(SupportRequest.status, func.count()).group_by(SupportRequest.status)
    if member_id:
        stmt = stmt.where(SupportRequest.member_id == member_id)
    counts = {s.value: 0 for s in SupportStatus}
    counts.update(dict(db.execute(stmt).all()))
    return counts
