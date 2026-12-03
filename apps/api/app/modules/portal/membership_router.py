"""/portal: renewing, the membership card, letters of good standing, suspend/resign."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from app.core.email import EmailMessage, EmailSender, get_email_sender
from app.core.errors import BusinessRuleError, NotFoundError
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.identity.deps import DbSession
from app.modules.membership import member_service
from app.modules.membership.models import Lifecycle, MembershipCategory
from app.modules.membership.status import GOOD_STANDING, LABELS
from app.modules.portal.router import Me
from app.modules.portal.schemas import PortalInvoice
from app.modules.portal.service import invoices as portal_invoices
from app.modules.renewals import service as renewals
from app.modules.settings.service import get_org
from app.modules.standing import service as standing
from app.modules.standing.router import letters_out, pdf_response
from app.modules.standing.schemas import CardOut, LetterIn, LetterOut

router = APIRouter(prefix="/portal", tags=["portal"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]


@router.post("/renew", response_model=PortalInvoice)
def renew(me: Me, db: DbSession, sender: Sender, meta: Meta) -> PortalInvoice:
    invoice = renewals.renew_self(db, me.member, user=me.user, sender=sender, meta=meta)
    for item in portal_invoices(db, me.member):
        if item.id == invoice.id:
            return item
    raise NotFoundError("Invoice not found.")


@router.get("/card", response_model=CardOut)
def card(me: Me, db: DbSession) -> CardOut:
    m = me.member
    code = standing.ensure_verify_code(db, m)
    status_ = member_service.member_status(db, m)
    category = db.get(MembershipCategory, m.category_id) if m.category_id else None
    return CardOut(
        full_name=m.full_name,
        membership_number=m.iia_global_id,
        category=category.name if category else None,
        status=status_.value,
        status_label=LABELS[status_],
        good_standing=status_ in GOOD_STANDING,
        paid_through=m.paid_through,
        verify_url=standing.card_url(code),
        has_photo=m.photo_file_id is not None,
    )


@router.get("/card.pdf", response_class=Response)
def card_pdf(me: Me, db: DbSession) -> Response:
    return pdf_response(standing.card_pdf(db, me.member), "iia-uganda-membership-card.pdf")


@router.get("/letters", response_model=list[LetterOut])
def my_letters(me: Me, db: DbSession) -> list[LetterOut]:
    return letters_out(standing.letters_for(db, me.member.id))


@router.post("/letters", response_model=LetterOut, status_code=status.HTTP_201_CREATED)
def request_letter(body: LetterIn, me: Me, db: DbSession, sender: Sender, meta: Meta) -> LetterOut:
    letter = standing.request_letter(
        db,
        me.member,
        requested_by=me.user,
        addressed_to=body.addressed_to,
        purpose=body.purpose,
        sender=sender,
        meta=meta,
    )
    return letters_out([letter])[0]


@router.get("/letters/{letter_id}/pdf", response_class=Response)
def my_letter_pdf(letter_id: uuid.UUID, me: Me, db: DbSession) -> Response:
    letter = standing.get_letter(db, letter_id)
    if letter.member_id != me.member.id:
        raise NotFoundError("Letter not found.")
    return pdf_response(standing.letter_pdf(db, letter), f"{letter.number}.pdf")


class LeaveIn(BaseModel):
    action: Lifecycle
    reason: str = Field(min_length=3, max_length=1000)
    confirm: bool


@router.post("/membership/leave", status_code=status.HTTP_204_NO_CONTENT)
def suspend_or_resign(body: LeaveIn, me: Me, db: DbSession, sender: Sender, meta: Meta) -> None:
    """Members may suspend or end their own membership (no refund, requirements 5.8)."""
    if body.action not in (Lifecycle.SUSPENDED, Lifecycle.RESIGNED):
        raise BusinessRuleError("You can suspend or resign your membership.")
    if not body.confirm:
        raise BusinessRuleError("Please confirm that you understand there is no refund.")
    if me.member.lifecycle != Lifecycle.MEMBER:
        raise BusinessRuleError(f"Your membership is already {me.member.lifecycle}.")
    member_service.change_lifecycle(
        db,
        actor=me.user,
        member_id=me.member.id,
        lifecycle=body.action,
        reason=f"By the member: {body.reason.strip()}",
        meta=meta,
    )
    to = get_org(db).email
    if to:
        done = "suspended" if body.action == Lifecycle.SUSPENDED else "resigned from"
        sender.send(
            EmailMessage(
                category="membership.staff_alert",
                to=to,
                subject=f"{me.member.full_name} {done} their membership",
                text=(
                    f"{me.member.full_name} {done} their membership in the member portal.\n\n"
                    f"Reason: {body.reason.strip()}\n\nReinstate it from their member record if "
                    "they ask to come back.\n"
                ),
            )
        )
