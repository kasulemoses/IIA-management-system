"""/portal (signed-in members), /auth/member-activation (public) and the staff side."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select

from app.core.email import EmailSender, get_email_sender
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.billing import invoice_service, payment_service
from app.modules.billing.pdf import invoice_pdf
from app.modules.events.tickets import ticket_rows, tickets_pdf
from app.modules.identity.deps import AnySession, AppSettings, DbSession, require
from app.modules.identity.models import User, UserType
from app.modules.identity.principal import Principal
from app.modules.identity.service import SessionState
from app.modules.membership import member_service
from app.modules.membership.models import Lifecycle, Member
from app.modules.membership.status import MemberStatus
from app.modules.portal import accounts, service
from app.modules.portal.models import ChangeStatus, Notice, ProfileChangeRequest, SupportStatus
from app.modules.portal.schemas import (
    ActivationRequest,
    DecisionIn,
    DirectProfileUpdate,
    MarkReadIn,
    NoticeIn,
    NoticeOut,
    Overview,
    PortalAccessOut,
    PortalAccessUpdate,
    PortalInvoice,
    PortalPayment,
    PortalProfile,
    PortalRegistration,
    ProfileChangeIn,
    ProfileChangeOut,
    RejectIn,
    RenewalInfo,
    StaffNoticeOut,
    StaffReplyIn,
    SupportIn,
    SupportOut,
    SupportReplyIn,
    SupportSummary,
)
from app.modules.renewals import service as renewals
from app.modules.settings.service import get_org, local_today

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Pages = Annotated[PageParams, Depends(get_page_params)]


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


# --- Who is asking ------------------------------------------------------------------


@dataclass(frozen=True)
class MemberContext:
    user: User
    member: Member


def get_member_context(ctx: AnySession, db: DbSession) -> MemberContext:
    if ctx.state == SessionState.MFA_REQUIRED:
        raise AuthenticationError("Enter your verification code to continue.")
    if ctx.user.user_type != UserType.MEMBER:
        raise PermissionDeniedError("The member portal is for IIA Uganda members.")
    member = service.member_for_login(db, ctx.user)
    if member is None or member.lifecycle == Lifecycle.DECEASED:
        raise PermissionDeniedError(
            "Your login is not linked to a member record. Please contact the secretariat."
        )
    return MemberContext(user=ctx.user, member=member)


Me = Annotated[MemberContext, Depends(get_member_context)]

public_router = APIRouter(tags=["portal"])
router = APIRouter(prefix="/portal", tags=["portal"])
staff_router = APIRouter(tags=["portal"])


@public_router.post("/auth/member-activation", status_code=status.HTTP_202_ACCEPTED)
def request_activation(
    body: ActivationRequest, db: DbSession, settings: AppSettings, sender: Sender, meta: Meta
) -> dict[str, str]:
    accounts.request_activation(
        db, email=str(body.email), settings=settings, sender=sender, meta=meta
    )
    return {"message": "If that email belongs to a member record, we have sent an activation link."}


# --- Member: dashboard and profile ------------------------------------------------------


@router.get("/overview", response_model=Overview)
def overview(me: Me, db: DbSession) -> Overview:
    m = me.member
    standing = service.standing(db, m)
    counts = service.support_counts(db, m.id)
    return Overview(
        full_name=m.full_name,
        first_name=m.first_name,
        email=m.email,
        standing=standing,
        outstanding=service.outstanding(db, m),
        upcoming=service.registrations(db, m, upcoming_only=True, limit=3),
        notices=service.member_notices(db, m, good_standing=standing.good_standing, limit=3),
        unread_notices=service.unread_count(db, m, good_standing=standing.good_standing),
        open_support=counts[SupportStatus.OPEN] + counts[SupportStatus.ANSWERED],
        pending_change=service.pending_change(db, m.id) is not None,
        payment_instructions=get_org(db).payment_instructions,
        renewal=_renewal(db, m, standing.status),
        lifecycle=m.lifecycle,
    )


RENEWAL_NOTICE_DAYS = 60


def _renewal(db: DbSession, member: Member, status: MemberStatus) -> RenewalInfo | None:
    """What to renew, shown when the year is ending, has ended, or an invoice is waiting."""
    if member.lifecycle != Lifecycle.MEMBER or status == MemberStatus.NEVER_PAID:
        return None
    year = renewals.next_year_for(db, member)
    invoice = renewals.open_invoice_for(db, member.id, year)
    soon = (
        member.paid_through is not None
        and (member.paid_through - local_today()).days <= RENEWAL_NOTICE_DAYS
    )
    if invoice is None and not soon:
        return None
    return RenewalInfo(
        year_label=year.label,
        invoice_id=invoice.id if invoice else None,
        invoice_number=invoice.number if invoice else None,
        balance=invoice.balance if invoice else None,
        currency=get_org(db).currency,
    )


@router.get("/profile", response_model=PortalProfile)
def get_profile(me: Me, db: DbSession) -> PortalProfile:
    return service.profile(db, me.member)


@router.patch("/profile", response_model=PortalProfile)
def update_profile(body: DirectProfileUpdate, me: Me, db: DbSession, meta: Meta) -> PortalProfile:
    member = service.update_direct(
        db, me.member, user=me.user, changes=body.model_dump(exclude_unset=True), meta=meta
    )
    return service.profile(db, member)


@router.get("/profile/changes", response_model=list[ProfileChangeOut])
def list_my_changes(me: Me, db: DbSession) -> list[ProfileChangeOut]:
    return service.present_changes(db, service.member_changes(db, me.member.id))


@router.post(
    "/profile/changes", response_model=ProfileChangeOut, status_code=status.HTTP_201_CREATED
)
def request_change(
    body: ProfileChangeIn,
    me: Me,
    db: DbSession,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ProfileChangeOut:
    request = service.request_change(
        db,
        me.member,
        user=me.user,
        changes=body.changes.model_dump(exclude_unset=True),
        note=body.note,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.present_changes(db, [request])[0]


@router.post("/profile/changes/{request_id}/withdraw", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_change(request_id: uuid.UUID, me: Me, db: DbSession, meta: Meta) -> None:
    service.withdraw_change(db, me.member, request_id, user=me.user, meta=meta)


# --- Member: billing --------------------------------------------------------------------


@router.get("/invoices", response_model=list[PortalInvoice])
def my_invoices(me: Me, db: DbSession) -> list[PortalInvoice]:
    return service.invoices(db, me.member)


@router.get("/invoices/{invoice_id}/pdf", response_class=Response)
def my_invoice_pdf(invoice_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    invoice = service.get_invoice(db, me.member, invoice_id)
    content = invoice_pdf(get_org(db), invoice, invoice_service.get_lines(db, invoice.id))
    return _pdf(content, f"{invoice.number or 'invoice'}.pdf")


@router.get("/payments", response_model=list[PortalPayment])
def my_payments(me: Me, db: DbSession) -> list[PortalPayment]:
    return service.payments(db, me.member)


@router.get("/payments/{payment_id}/receipt.pdf", response_class=Response)
def my_receipt_pdf(payment_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    payment = service.get_payment(db, me.member, payment_id)
    receipt = payment_service.get_receipt_for_payment(db, payment.id)
    return _pdf(payment_service.render_receipt(db, receipt, payment), f"{receipt.number}.pdf")


# --- Member: events -----------------------------------------------------------------------


@router.get("/registrations", response_model=list[PortalRegistration])
def my_registrations(me: Me, db: DbSession) -> list[PortalRegistration]:
    return service.registrations(db, me.member)


@router.get("/registrations/{registration_id}/tickets.pdf", response_class=Response)
def my_tickets_pdf(registration_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    reg, event, attendees = service.ticket_attendees(db, me.member, registration_id)
    content = tickets_pdf(event, ticket_rows(db, attendees), get_org(db).short_name)
    return _pdf(content, f"tickets-{reg.reference}.pdf")


# --- Member: notices -------------------------------------------------------------------------


@router.get("/notices", response_model=list[NoticeOut])
def my_notices(me: Me, db: DbSession) -> list[NoticeOut]:
    good = service.standing(db, me.member).good_standing
    return service.member_notices(db, me.member, good_standing=good)


@router.post("/notices/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_notices_read(body: MarkReadIn, me: Me, db: DbSession) -> None:
    good = service.standing(db, me.member).good_standing
    visible = {n.id for n in service.member_notices(db, me.member, good_standing=good)}
    service.mark_read(db, me.member, [i for i in body.ids if i in visible])


# --- Member: support -------------------------------------------------------------------------


@router.get("/support", response_model=list[SupportSummary])
def my_support(me: Me, db: DbSession) -> list[SupportSummary]:
    rows = list(db.scalars(service.query_support(member_id=me.member.id).limit(100)))
    return service.summaries(db, rows)


@router.post("/support", response_model=SupportOut, status_code=status.HTTP_201_CREATED)
def open_support(
    body: SupportIn, me: Me, db: DbSession, settings: AppSettings, sender: Sender, meta: Meta
) -> SupportOut:
    request = service.open_support(
        db,
        me.member,
        user=me.user,
        subject=body.subject,
        category=body.category,
        body=body.body,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.present_support(db, [request], with_messages=True)[0]


@router.get("/support/{request_id}", response_model=SupportOut)
def my_support_request(request_id: uuid.UUID, me: Me, db: DbSession) -> SupportOut:
    request = service.get_support(db, request_id, member=me.member)
    return service.present_support(db, [request], with_messages=True)[0]


@router.post("/support/{request_id}/messages", response_model=SupportOut)
def reply_to_support(
    request_id: uuid.UUID,
    body: SupportReplyIn,
    me: Me,
    db: DbSession,
    settings: AppSettings,
    sender: Sender,
) -> SupportOut:
    request = service.member_reply(
        db,
        me.member,
        request_id,
        user=me.user,
        body=body.body,
        settings=settings,
        sender=sender,
    )
    return service.present_support(db, [request], with_messages=True)[0]


@router.post("/support/{request_id}/close", response_model=SupportOut)
def close_my_support(request_id: uuid.UUID, me: Me, db: DbSession, meta: Meta) -> SupportOut:
    request = service.get_support(db, request_id, member=me.member, lock=True)
    service.set_support_closed(db, request, closed=True, actor=me.user, meta=meta)
    return service.present_support(db, [request], with_messages=True)[0]


# --- Staff: portal accounts ----------------------------------------------------------------

MemberReader = Annotated[Principal, Depends(require(Permission.MEMBERS_READ))]
MemberManager = Annotated[Principal, Depends(require(Permission.MEMBERS_MANAGE))]
NoticeManager = Annotated[Principal, Depends(require(Permission.NOTIFICATIONS_SEND))]
SupportAgent = Annotated[Principal, Depends(require(Permission.SUPPORT_MANAGE))]


def _access(db: DbSession, member: Member) -> PortalAccessOut:
    user = accounts.login_for(db, member)
    return PortalAccessOut(
        state=accounts.access_state(user),
        email=user.email if user else member.email,
        last_login_at=user.last_login_at if user else None,
    )


@staff_router.post("/members/{member_id}/portal-invite", response_model=PortalAccessOut)
def invite_member(
    member_id: uuid.UUID,
    db: DbSession,
    principal: MemberManager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> PortalAccessOut:
    member = member_service.get_member(db, member_id, lock=True)
    accounts.invite(db, member, actor=principal.user, settings=settings, sender=sender, meta=meta)
    return _access(db, member)


@staff_router.post("/members/{member_id}/portal-access", response_model=PortalAccessOut)
def set_portal_access(
    member_id: uuid.UUID,
    body: PortalAccessUpdate,
    db: DbSession,
    principal: MemberManager,
    meta: Meta,
) -> PortalAccessOut:
    member = member_service.get_member(db, member_id, lock=True)
    accounts.set_access(db, member, enabled=body.enabled, actor=principal.user, meta=meta)
    return _access(db, member)


# --- Staff: profile changes -------------------------------------------------------------------


@staff_router.get("/profile-changes", response_model=Page[ProfileChangeOut])
def list_profile_changes(
    db: DbSession,
    _: MemberReader,
    params: Pages,
    status_filter: Annotated[ChangeStatus | None, Query(alias="status")] = None,
    member_id: uuid.UUID | None = None,
) -> Page[ProfileChangeOut]:
    stmt = service.query_changes(status_filter)
    if member_id:
        stmt = stmt.where(ProfileChangeRequest.member_id == member_id)
    rows, total = paginate(db, stmt, params)
    return Page(
        items=service.present_changes(db, rows),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@staff_router.post("/profile-changes/{request_id}/approve", response_model=ProfileChangeOut)
def approve_profile_change(
    request_id: uuid.UUID,
    body: DecisionIn,
    db: DbSession,
    principal: MemberManager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ProfileChangeOut:
    request = service.decide_change(
        db,
        request_id,
        approve=True,
        note=body.note,
        actor=principal.user,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.present_changes(db, [request])[0]


@staff_router.post("/profile-changes/{request_id}/reject", response_model=ProfileChangeOut)
def reject_profile_change(
    request_id: uuid.UUID,
    body: RejectIn,
    db: DbSession,
    principal: MemberManager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ProfileChangeOut:
    request = service.decide_change(
        db,
        request_id,
        approve=False,
        note=body.note,
        actor=principal.user,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.present_changes(db, [request])[0]


# --- Staff: notices ----------------------------------------------------------------------------


@staff_router.get("/notices", response_model=list[StaffNoticeOut])
def list_notices(db: DbSession, _: NoticeManager) -> list[StaffNoticeOut]:
    rows = list(
        db.scalars(
            select(Notice)
            .order_by(Notice.published_at.desc().nulls_first(), Notice.created_at.desc())
            .limit(200)
        )
    )
    return service.staff_notices(db, rows)


@staff_router.post("/notices", response_model=StaffNoticeOut, status_code=status.HTTP_201_CREATED)
def create_notice(
    body: NoticeIn, db: DbSession, principal: NoticeManager, meta: Meta
) -> StaffNoticeOut:
    notice = service.save_notice(db, None, body, actor=principal.user, meta=meta)
    return service.staff_notices(db, [notice])[0]


@staff_router.get("/notices/{notice_id}", response_model=StaffNoticeOut)
def get_notice(notice_id: uuid.UUID, db: DbSession, _: NoticeManager) -> StaffNoticeOut:
    return service.staff_notices(db, [service.get_notice(db, notice_id)])[0]


@staff_router.put("/notices/{notice_id}", response_model=StaffNoticeOut)
def update_notice(
    notice_id: uuid.UUID, body: NoticeIn, db: DbSession, principal: NoticeManager, meta: Meta
) -> StaffNoticeOut:
    notice = service.save_notice(
        db, service.get_notice(db, notice_id), body, actor=principal.user, meta=meta
    )
    return service.staff_notices(db, [notice])[0]


@staff_router.delete("/notices/{notice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notice(
    notice_id: uuid.UUID, db: DbSession, principal: NoticeManager, meta: Meta
) -> None:
    service.delete_notice(db, notice_id, actor=principal.user, meta=meta)


# --- Staff: support requests ----------------------------------------------------------------------


@staff_router.get("/support-requests", response_model=Page[SupportSummary])
def list_support(
    db: DbSession,
    _: SupportAgent,
    params: Pages,
    status_filter: Annotated[SupportStatus | None, Query(alias="status")] = None,
    q: str | None = None,
    member_id: uuid.UUID | None = None,
) -> Page[SupportSummary]:
    stmt = service.query_support(member_id=member_id, status=status_filter, q=q)
    rows, total = paginate(db, stmt, params)
    return Page(
        items=service.summaries(db, rows),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@staff_router.get("/support-requests/counts", response_model=dict[str, int])
def support_counts(db: DbSession, _: SupportAgent) -> dict[str, int]:
    return service.support_counts(db)


@staff_router.get("/support-requests/{request_id}", response_model=SupportOut)
def get_support(request_id: uuid.UUID, db: DbSession, _: SupportAgent) -> SupportOut:
    return service.present_support(db, [service.get_support(db, request_id)], with_messages=True)[0]


@staff_router.post("/support-requests/{request_id}/reply", response_model=SupportOut)
def reply_support(
    request_id: uuid.UUID,
    body: StaffReplyIn,
    db: DbSession,
    principal: SupportAgent,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> SupportOut:
    request = service.staff_reply(
        db,
        request_id,
        actor=principal.user,
        body=body.body,
        close=body.close,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.present_support(db, [request], with_messages=True)[0]


@staff_router.post("/support-requests/{request_id}/close", response_model=SupportOut)
def close_support(
    request_id: uuid.UUID, db: DbSession, principal: SupportAgent, meta: Meta
) -> SupportOut:
    request = service.get_support(db, request_id, lock=True)
    service.set_support_closed(db, request, closed=True, actor=principal.user, meta=meta)
    return service.present_support(db, [request], with_messages=True)[0]


@staff_router.post("/support-requests/{request_id}/reopen", response_model=SupportOut)
def reopen_support(
    request_id: uuid.UUID, db: DbSession, principal: SupportAgent, meta: Meta
) -> SupportOut:
    request = service.get_support(db, request_id, lock=True)
    service.set_support_closed(db, request, closed=False, actor=principal.user, meta=meta)
    return service.present_support(db, [request], with_messages=True)[0]
