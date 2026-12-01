"""Public membership/letter checks, and staff access to cards and letters."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.email import EmailSender, get_email_sender
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.membership import member_service
from app.modules.standing import service
from app.modules.standing.models import GoodStandingLetter
from app.modules.standing.schemas import (
    CancelIn,
    LetterCheckOut,
    LetterIn,
    LetterOut,
    VerificationOut,
)

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Reader = Annotated[Principal, Depends(require(Permission.MEMBERS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.MEMBERS_MANAGE))]

public_router = APIRouter(prefix="/public/verify", tags=["verification"])
router = APIRouter(tags=["standing"])


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def letters_out(letters: list[GoodStandingLetter]) -> list[LetterOut]:
    out = []
    for letter in letters:
        item = LetterOut.model_validate(letter)
        item.verify_url = service.letter_url(letter.verify_code)
        out.append(item)
    return out


@public_router.get("", response_model=VerificationOut)
def verify_by_number(
    db: DbSession, number: Annotated[str, Query(min_length=2, max_length=50)]
) -> VerificationOut:
    return VerificationOut.model_validate(service.verify_number(db, number), from_attributes=True)


@public_router.get("/letters/{code}", response_model=LetterCheckOut)
def verify_letter(code: str, db: DbSession) -> LetterCheckOut:
    return LetterCheckOut.model_validate(service.check_letter(db, code), from_attributes=True)


@public_router.get("/{code}", response_model=VerificationOut)
def verify_member(code: str, db: DbSession) -> VerificationOut:
    return VerificationOut.model_validate(service.verify_code(db, code), from_attributes=True)


@router.get("/members/{member_id}/card.pdf", response_class=Response)
def member_card(member_id: uuid.UUID, db: DbSession, _: Reader) -> Response:
    member = member_service.get_member(db, member_id)
    return pdf_response(
        service.card_pdf(db, member), f"card-{member.iia_global_id or member.id}.pdf"
    )


@router.get("/members/{member_id}/letters", response_model=list[LetterOut])
def member_letters(member_id: uuid.UUID, db: DbSession, _: Reader) -> list[LetterOut]:
    return letters_out(service.letters_for(db, member_id))


@router.post(
    "/members/{member_id}/letters", response_model=LetterOut, status_code=status.HTTP_201_CREATED
)
def issue_letter(
    member_id: uuid.UUID,
    body: LetterIn,
    db: DbSession,
    principal: Manager,
    sender: Sender,
    meta: Meta,
) -> LetterOut:
    member = member_service.get_member(db, member_id, lock=True)
    letter = service.request_letter(
        db,
        member,
        requested_by=principal.user,
        addressed_to=body.addressed_to,
        purpose=body.purpose,
        sender=sender,
        meta=meta,
    )
    return letters_out([letter])[0]


@router.get("/letters/{letter_id}/pdf", response_class=Response)
def letter_pdf(letter_id: uuid.UUID, db: DbSession, _: Reader) -> Response:
    letter = service.get_letter(db, letter_id)
    return pdf_response(service.letter_pdf(db, letter), f"{letter.number}.pdf")


@router.post("/letters/{letter_id}/cancel", response_model=LetterOut)
def cancel_letter(
    letter_id: uuid.UUID, body: CancelIn, db: DbSession, principal: Manager, meta: Meta
) -> LetterOut:
    letter = service.cancel_letter(
        db, service.get_letter(db, letter_id), actor=principal.user, reason=body.reason, meta=meta
    )
    return letters_out([letter])[0]
