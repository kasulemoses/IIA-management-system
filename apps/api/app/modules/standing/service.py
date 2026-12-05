"""Proof of membership: the digital card, public verification and good-standing letters.

The public check shows only the member's name, membership number and current
standing (requirements 7.6). Card and letter QR codes carry random codes, not
record IDs, so they can't be guessed or counted.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics import renderPDF
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Spacer
from reportlab.platypus.flowables import Flowable
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import get_settings
from app.core.email import Attachment, EmailMessage, EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.billing import hooks, invoice_service
from app.modules.billing.models import CatalogItem, Invoice, InvoiceStatus
from app.modules.billing.pdf import BODY, NAVY, SMALL, _build, _header_table, _p
from app.modules.events.tickets import _qr_drawing
from app.modules.files import service as files
from app.modules.identity.models import User
from app.modules.membership import member_service
from app.modules.membership.models import Lifecycle, Member, MembershipCategory
from app.modules.membership.status import GOOD_STANDING, LABELS
from app.modules.notifications import service as notifications
from app.modules.settings.service import get_org, next_number
from app.modules.standing.models import GoodStandingLetter, LetterStatus

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LETTER_FEE_CODE = "LETTER-GOOD-STANDING"


def _code(length: int = 10) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def _url(path: str) -> str:
    return f"{get_settings().web_base_url.rstrip('/')}{path}"


def ensure_verify_code(db: Session, member: Member) -> str:
    if not member.verify_code:
        while True:
            code = _code()
            if not db.scalar(select(Member.id).where(Member.verify_code == code)):
                break
        member.verify_code = code
        db.flush()
    return member.verify_code


def card_url(code: str) -> str:
    return _url(f"/verify/{code}")


# --- Public verification ---------------------------------------------------------------


@dataclass(frozen=True)
class Verification:
    name: str
    membership_number: str | None
    status: str
    status_label: str
    good_standing: bool
    checked_at: datetime


def _verification(db: Session, member: Member) -> Verification:
    status = member_service.member_status(db, member)
    return Verification(
        name=member.full_name,
        membership_number=member.iia_global_id,
        status=status.value,
        status_label=LABELS[status],
        good_standing=status in GOOD_STANDING,
        checked_at=utcnow(),
    )


def verify_code(db: Session, code: str) -> Verification:
    member = db.scalar(select(Member).where(Member.verify_code == code.strip().upper()))
    if member is None:
        raise NotFoundError("No member matches this code.")
    return _verification(db, member)


def verify_number(db: Session, number: str) -> Verification:
    member = db.scalar(select(Member).where(Member.iia_global_id == number.strip()))
    if member is None:
        raise NotFoundError("No member has this membership number.")
    return _verification(db, member)


# --- Membership card ---------------------------------------------------------------------


def card_pdf(db: Session, member: Member) -> bytes:
    """A card-sized PDF (85.6 x 54 mm, like a bank card) with a verification QR."""
    code = ensure_verify_code(db, member)
    org = get_org(db)
    category = db.get(MembershipCategory, member.category_id) if member.category_id else None
    status = member_service.member_status(db, member)
    w, h = 85.6 * mm, 54 * mm
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(w, h))
    pdf.setTitle(f"Membership card - {member.full_name}")
    pdf.setFillColor(NAVY)
    pdf.rect(0, h - 13 * mm, w, 13 * mm, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(4 * mm, h - 6 * mm, org.short_name.upper())
    pdf.setFont("Helvetica", 6)
    pdf.drawString(4 * mm, h - 10 * mm, "Member of The Institute of Internal Auditors")

    x = 4 * mm
    if member.photo_file_id:
        try:
            photo = files.load(db, member.photo_file_id)
            pdf.drawImage(
                ImageReader(BytesIO(photo.data)),
                x,
                6 * mm,
                20 * mm,
                25 * mm,
                preserveAspectRatio=True,
                anchor="c",
            )
            x = 27 * mm
        except (NotFoundError, OSError):
            x = 4 * mm
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(x, h - 19 * mm, member.full_name[:34])
    pdf.setFont("Helvetica", 6.5)
    lines = [
        f"Membership no: {member.iia_global_id or 'pending'}",
        f"Category: {category.name if category else '-'}",
        f"Paid up to: {member.paid_through.strftime('%d %b %Y') if member.paid_through else '-'}",
        f"Status: {LABELS[status]}",
    ]
    for i, line in enumerate(lines):
        pdf.drawString(x, h - (25 + i * 4) * mm, line[:46])
    qr = _qr_drawing(card_url(code), 20 * mm)
    renderPDF.draw(qr, pdf, w - 23 * mm, 3 * mm)
    pdf.setFont("Helvetica", 5)
    pdf.drawRightString(w - 3 * mm, 2 * mm, f"Scan to check standing · {code}")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


# --- Good-standing letters -------------------------------------------------------------------


def letter_url(code: str) -> str:
    return _url(f"/verify/letter/{code}")


def _letter_fee(db: Session) -> CatalogItem | None:
    item = db.scalar(select(CatalogItem).where(CatalogItem.code == LETTER_FEE_CODE))
    if item is None or not item.is_active or item.unit_price <= Decimal(0):
        return None
    return item


def letters_for(db: Session, member_id: uuid.UUID) -> list[GoodStandingLetter]:
    return list(
        db.scalars(
            select(GoodStandingLetter)
            .where(GoodStandingLetter.member_id == member_id)
            .order_by(GoodStandingLetter.created_at.desc())
        )
    )


def get_letter(db: Session, letter_id: uuid.UUID) -> GoodStandingLetter:
    letter = db.get(GoodStandingLetter, letter_id)
    if letter is None:
        raise NotFoundError("Letter not found.")
    return letter


class _QrFlowable(Flowable):  # type: ignore[misc]  # reportlab is untyped
    def __init__(self, data: str, size: float) -> None:
        super().__init__()
        self.drawing = _qr_drawing(data, size)
        self.size = size

    def wrap(self, *_args: object) -> tuple[float, float]:
        return self.size, self.size

    def draw(self) -> None:
        renderPDF.draw(self.drawing, self.canv, 0, 0)


def letter_pdf(db: Session, letter: GoodStandingLetter) -> bytes:
    if letter.status != LetterStatus.ISSUED or letter.issued_at is None:
        raise BusinessRuleError("The letter is issued once its fee is paid.")
    org = get_org(db)
    member = db.get_one(Member, letter.member_id)
    category = db.get(MembershipCategory, member.category_id) if member.category_id else None
    issued = letter.issued_at.date()
    paid = letter.valid_until.strftime("%d %B %Y") if letter.valid_until else "—"
    body = [
        _header_table(
            org,
            "LETTER OF GOOD STANDING",
            [("Ref", letter.number), ("Date", issued.strftime("%d %b %Y"))],
        ),
        Spacer(1, 14 * mm),
        _p(letter.addressed_to or "To whom it may concern"),
        Spacer(1, 6 * mm),
        Paragraph(f"<b>RE: {escape(member.full_name.upper())}</b>", BODY),
        Spacer(1, 4 * mm),
        _p(
            f"This is to confirm that {member.full_name}"
            + (f", membership number {member.iia_global_id}," if member.iia_global_id else "")
            + f" is a member of {org.legal_name}"
            + (f" (category: {category.name})" if category else "")
            + f" and is in good standing as at {issued.strftime('%d %B %Y')}. The member's annual "
            f"subscription is paid up to {paid}, and the member is bound by the "
            "International Professional Practices Framework and the IIA Code of Ethics."
        ),
        Spacer(1, 3 * mm),
    ]
    if letter.purpose:
        body += [_p(f"This letter is issued for: {letter.purpose}"), Spacer(1, 3 * mm)]
    body += [
        _p(
            "This letter is valid while the member remains in good standing. Its authenticity "
            f"and the member's current standing can be checked at {letter_url(letter.verify_code)}."
        ),
        Spacer(1, 16 * mm),
        _p(org.letter_signatory_name or "______________________"),
        _p(org.letter_signatory_title or "", SMALL),
        _p(org.legal_name, SMALL),
        Spacer(1, 10 * mm),
    ]
    body += [
        _QrFlowable(letter_url(letter.verify_code), 26 * mm),
        _p(f"Verification code {letter.verify_code}", SMALL),
    ]
    return _build(body, f"Letter of good standing {letter.number}")


def _send_letter(db: Session, letter: GoodStandingLetter, sender: EmailSender) -> None:
    member = db.get_one(Member, letter.member_id)
    if not member.email:
        return
    sender.send(
        EmailMessage(
            category="standing.letter",
            to=member.email,
            subject=f"Your letter of good standing {letter.number}",
            text=(
                f"Hello {member.first_name},\n\nYour letter of good standing is attached. "
                "Anyone can check that it is genuine by scanning its QR code or visiting:\n"
                f"{letter_url(letter.verify_code)}\n\nIIA Uganda"
            ),
            attachments=(
                Attachment(filename=f"{letter.number}.pdf", content=letter_pdf(db, letter)),
            ),
        )
    )


def _issue(db: Session, letter: GoodStandingLetter, sender: EmailSender | None) -> None:
    member = db.get_one(Member, letter.member_id)
    letter.status = LetterStatus.ISSUED
    letter.issued_at = utcnow()
    letter.valid_until = member.paid_through
    db.flush()
    notifications.notify(
        db,
        member.id,
        kind="standing.letter",
        title=f"Your letter of good standing {letter.number} is ready",
        body="Download it under Card & letters.",
        link="/portal/card",
    )
    audit.record(
        db,
        action="standing.letter_issued",
        summary=f"Issued letter of good standing {letter.number} for {member.full_name}",
        actor_label="system",
        entity_type="member",
        entity_id=member.id,
    )
    if sender is not None:
        _send_letter(db, letter, sender)


def request_letter(
    db: Session,
    member: Member,
    *,
    requested_by: User,
    addressed_to: str | None,
    purpose: str | None,
    sender: EmailSender,
    meta: RequestMeta,
) -> GoodStandingLetter:
    if (
        member.lifecycle != Lifecycle.MEMBER
        or member_service.member_status(db, member) not in GOOD_STANDING
    ):
        raise BusinessRuleError(
            "A letter of good standing can only be issued while the membership is paid up "
            "(active or in the grace period)."
        )
    pending = db.scalar(
        select(GoodStandingLetter).where(
            GoodStandingLetter.member_id == member.id,
            GoodStandingLetter.status == LetterStatus.PENDING_PAYMENT,
        )
    )
    if pending is not None:
        raise ConflictError(
            f"Letter {pending.number} is waiting for its fee to be paid.",
            details={"letter_id": str(pending.id)},
        )
    while True:
        code = _code()
        if not db.scalar(
            select(GoodStandingLetter.id).where(GoodStandingLetter.verify_code == code)
        ):
            break
    letter = GoodStandingLetter(
        number=next_number(db, key="good_standing_letter", prefix="LGS"),
        member_id=member.id,
        status=LetterStatus.PENDING_PAYMENT,
        verify_code=code,
        addressed_to=(addressed_to or "").strip() or None,
        purpose=(purpose or "").strip() or None,
        requested_by_id=requested_by.id,
    )
    db.add(letter)
    db.flush()
    audit.record(
        db,
        action="standing.letter_requested",
        summary=f"Letter of good standing {letter.number} requested for {member.full_name}",
        actor=requested_by,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    fee = _letter_fee(db)
    if fee is None:
        _issue(db, letter, sender)
        return letter
    invoice = invoice_service.create_draft(
        db,
        actor=requested_by,
        data=invoice_service.InvoiceInput(
            customer_name=member.full_name,
            customer_email=member.email,
            customer_phone=member.phone,
            customer_address=member.address,
            customer_tin=None,
            customer_reference=member.iia_global_id,
            notes=f"Letter of good standing {letter.number}",
            lines=[invoice_service.LineInput(fee.id, None, Decimal(1), None)],
        ),
        meta=meta,
        source="good_standing_letter",
        source_ref=str(letter.id),
    )
    invoice.member_id = member.id
    invoice_service.issue(db, actor=requested_by, invoice_id=invoice.id, sender=sender, meta=meta)
    letter.invoice_id = invoice.id
    return letter


def cancel_letter(
    db: Session, letter: GoodStandingLetter, *, actor: User, reason: str, meta: RequestMeta
) -> GoodStandingLetter:
    if letter.status == LetterStatus.CANCELLED:
        raise ConflictError("This letter is already cancelled.")
    letter.status = LetterStatus.CANCELLED
    audit.record(
        db,
        action="standing.letter_cancelled",
        summary=f"Cancelled letter of good standing {letter.number}: {reason}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=letter.member_id,
    )
    return letter


@hooks.on_invoice_status_change
def _issue_paid_letters(db: Session, invoice: Invoice, sender: EmailSender | None) -> None:
    if invoice.status != InvoiceStatus.PAID:
        return
    letter = db.scalar(
        select(GoodStandingLetter).where(
            GoodStandingLetter.invoice_id == invoice.id,
            GoodStandingLetter.status == LetterStatus.PENDING_PAYMENT,
        )
    )
    if letter is not None:
        _issue(db, letter, sender)


@dataclass(frozen=True)
class LetterCheck:
    number: str
    member_name: str
    issued_on: date | None
    valid_until: date | None
    status: str
    currently_valid: bool
    member_status_label: str


def check_letter(db: Session, code: str) -> LetterCheck:
    letter = db.scalar(
        select(GoodStandingLetter).where(GoodStandingLetter.verify_code == code.strip().upper())
    )
    if letter is None or letter.status == LetterStatus.PENDING_PAYMENT:
        raise NotFoundError("No letter matches this code.")
    member = db.get_one(Member, letter.member_id)
    status = member_service.member_status(db, member)
    return LetterCheck(
        number=letter.number,
        member_name=member.full_name,
        issued_on=letter.issued_at.date() if letter.issued_at else None,
        valid_until=letter.valid_until,
        status=letter.status,
        currently_valid=letter.status == LetterStatus.ISSUED and status in GOOD_STANDING,
        member_status_label=LABELS[status],
    )
