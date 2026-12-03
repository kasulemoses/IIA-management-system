"""Tickets: QR codes, ticket and badge PDFs, and ticket emails.

The QR code holds the ticket's web address (``{WEB_BASE_URL}/t/{code}``), so a
phone camera opens the ticket page, and the check-in scanner reads the code
from the end of it. The code is 10 random characters from a 32-letter alphabet
(50 bits): unguessable, so holding it is proof of holding the ticket.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.config import get_settings
from app.core.email import Attachment, EmailMessage, EmailSender
from app.core.errors import BusinessRuleError
from app.modules.events.models import (
    Attendee,
    Event,
    EventMode,
    Registration,
    RegistrationStatus,
    TicketType,
)
from app.modules.settings.service import get_org

_CODE_RE = re.compile(r"[A-HJ-NP-Z2-9]{10}")
BRAND = colors.HexColor("#0b3d6e")
MUTED = colors.HexColor("#5b6470")


def normalise_code(raw: str) -> str | None:
    """Pull a ticket code out of whatever a scanner or person typed.

    Accepts the bare code, the code with spaces or dashes ("ABCDE-FGHJK"), or
    the full ticket URL from the QR code.
    """
    text = raw.strip().rstrip("/")
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    text = re.sub(r"[\s-]", "", text).upper()
    return text if _CODE_RE.fullmatch(text) else None


def display_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def ticket_url(code: str) -> str:
    return f"{get_settings().web_base_url.rstrip('/')}/t/{code}"


def _qr_drawing(data: str, size: float) -> Drawing:
    widget = QrCodeWidget(data, barLevel="M", barBorder=2)
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    return drawing


def qr_svg(code: str) -> bytes:
    return str(renderSVG.drawToString(_qr_drawing(ticket_url(code), 240))).encode()


# --- PDFs ------------------------------------------------------------------------


@dataclass(frozen=True)
class TicketRow:
    attendee: Attendee
    ticket_type: TicketType
    reference: str


def _where(event: Event) -> str:
    if event.mode == EventMode.ONLINE:
        return "Online"
    return event.venue_name or "Venue to be confirmed"


def _when(event: Event) -> str:
    start, end = local_time(event.starts_at), local_time(event.ends_at)
    if start.date() == end.date():
        return f"{start:%a %d %b %Y}, {start:%H:%M}-{end:%H:%M}"
    return f"{start:%a %d %b %Y} - {end:%a %d %b %Y}"


def _fit(text: str, font: str, size: float, width: float, minimum: float = 8) -> float:
    while size > minimum and stringWidth(text, font, size) > width:
        size -= 0.5
    return size


def _clip(text: str, font: str, size: float, width: float) -> str:
    if stringWidth(text, font, size) <= width:
        return text
    while text and stringWidth(text + "...", font, size) > width:
        text = text[:-1]
    return text + "..."


def tickets_pdf(event: Event, rows: Sequence[TicketRow], org_name: str) -> bytes:
    """One A4 page per attendee."""
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"Tickets - {event.title}")
    width, height = A4
    left, inner = 20 * mm, width - 40 * mm
    for row in rows:
        a = row.attendee
        pdf.setFillColor(BRAND)
        pdf.rect(0, height - 28 * mm, width, 28 * mm, stroke=0, fill=1)
        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(left, height - 12 * mm, org_name.upper())
        pdf.setFont("Helvetica", 10)
        pdf.drawString(left, height - 19 * mm, "Event ticket - admits one")

        y = height - 45 * mm
        pdf.setFillColor(colors.black)
        size = _fit(event.title, "Helvetica-Bold", 20, inner, 12)
        pdf.setFont("Helvetica-Bold", size)
        pdf.drawString(left, y, _clip(event.title, "Helvetica-Bold", size, inner))
        pdf.setFont("Helvetica", 11)
        pdf.setFillColor(MUTED)
        pdf.drawString(left, y - 8 * mm, _when(event))
        pdf.drawString(left, y - 14 * mm, _clip(_where(event), "Helvetica", 11, inner))

        qr = 70 * mm
        renderPDF.draw(
            _qr_drawing(ticket_url(a.ticket_code), qr), pdf, (width - qr) / 2, y - 95 * mm
        )
        pdf.setFillColor(colors.black)
        pdf.setFont("Courier-Bold", 16)
        pdf.drawCentredString(width / 2, y - 103 * mm, display_code(a.ticket_code))

        y -= 120 * mm
        facts = [
            ("Attendee", a.full_name),
            ("Organisation", a.organisation or "-"),
            ("Ticket", row.ticket_type.name),
            ("Booking", row.reference),
        ]
        for label, value in facts:
            pdf.setFont("Helvetica", 9)
            pdf.setFillColor(MUTED)
            pdf.drawString(left, y, label.upper())
            pdf.setFont("Helvetica-Bold", 13)
            pdf.setFillColor(colors.black)
            pdf.drawString(left + 35 * mm, y, _clip(value, "Helvetica-Bold", 13, inner - 35 * mm))
            y -= 9 * mm
        pdf.setFont("Helvetica", 9)
        pdf.setFillColor(MUTED)
        pdf.drawString(
            left,
            25 * mm,
            "Show this QR code (printed or on your phone) at the registration desk.",
        )
        pdf.drawString(
            left, 20 * mm, "Each ticket admits one person and can be checked in once a day."
        )
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


BADGE_W, BADGE_H = 95 * mm, 68 * mm
BADGE_COLS, BADGE_ROWS = 2, 4


def badges_pdf(event: Event, rows: Sequence[TicketRow]) -> bytes:
    """Name badges, eight to an A4 sheet (95 x 68 mm), with a small QR for session scans."""
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"Badges - {event.title}")
    width, height = A4
    margin_x = (width - BADGE_COLS * BADGE_W) / 2
    margin_y = (height - BADGE_ROWS * BADGE_H) / 2
    per_page = BADGE_COLS * BADGE_ROWS
    for index, row in enumerate(rows):
        if index and index % per_page == 0:
            pdf.showPage()
        slot = index % per_page
        x = margin_x + (slot % BADGE_COLS) * BADGE_W
        y = height - margin_y - (slot // BADGE_COLS + 1) * BADGE_H
        _badge(pdf, event, row, x, y)
    if not rows:
        pdf.setFont("Helvetica", 12)
        pdf.drawString(20 * mm, height - 30 * mm, "No attendees to print.")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _badge(pdf: Canvas, event: Event, row: TicketRow, x: float, y: float) -> None:
    a = row.attendee
    pad = 5 * mm
    pdf.setStrokeColor(colors.HexColor("#c8ced6"))
    pdf.setDash(2, 2)
    pdf.rect(x, y, BADGE_W, BADGE_H, stroke=1, fill=0)  # cutting guide
    pdf.setDash()
    pdf.setFillColor(BRAND)
    pdf.rect(x, y + BADGE_H - 11 * mm, BADGE_W, 11 * mm, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    title = _clip(event.title, "Helvetica-Bold", 9, BADGE_W - 2 * pad)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(x + pad, y + BADGE_H - 7 * mm, title)

    text_w = BADGE_W - 2 * pad  # the QR sits below the name and job line
    name = a.certificate_name or a.full_name
    size = _fit(name, "Helvetica-Bold", 20, text_w, 10)
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", size)
    pdf.drawString(x + pad, y + BADGE_H - 24 * mm, _clip(name, "Helvetica-Bold", size, text_w))
    detail = " - ".join(p for p in (a.job_title, a.organisation) if p)
    if detail:
        pdf.setFont("Helvetica", 9)
        pdf.setFillColor(MUTED)
        pdf.drawString(x + pad, y + BADGE_H - 31 * mm, _clip(detail, "Helvetica", 9, text_w))

    qr = 22 * mm
    renderPDF.draw(
        _qr_drawing(ticket_url(a.ticket_code), qr), pdf, x + BADGE_W - pad - qr, y + 12 * mm
    )
    pdf.setFillColor(colors.HexColor("#e8eef5"))
    pdf.rect(x, y, BADGE_W, 10 * mm, stroke=0, fill=1)
    pdf.setFillColor(BRAND)
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(x + pad, y + 3.5 * mm, row.ticket_type.name.upper()[:40])


# --- Loading and sending -----------------------------------------------------------


def ticket_rows(db: Session, attendees: Sequence[Attendee]) -> list[TicketRow]:
    if not attendees:
        return []
    types = {
        t.id: t
        for t in db.scalars(
            select(TicketType).where(TicketType.id.in_({a.ticket_type_id for a in attendees}))
        )
    }
    refs = dict(
        db.execute(
            select(Registration.id, Registration.reference).where(
                Registration.id.in_({a.registration_id for a in attendees})
            )
        ).all()
    )
    return [TicketRow(a, types[a.ticket_type_id], refs[a.registration_id]) for a in attendees]


def _ticket_lines(rows: Sequence[TicketRow]) -> str:
    return "\n".join(
        f"  - {r.attendee.full_name} ({r.ticket_type.name}): {ticket_url(r.attendee.ticket_code)}"
        for r in rows
    )


def _event_lines(event: Event) -> str:
    lines = f"When: {_when(event)}\nWhere: {_where(event)}"
    if event.mode != EventMode.IN_PERSON and event.online_url:
        lines += f"\nJoin online: {event.online_url}"
    return lines


def send_tickets(
    db: Session, registration: Registration, *, sender: EmailSender, at: datetime | None = None
) -> int:
    """Email the booker all tickets, and each attendee with their own address their ticket.

    Returns the number of emails sent.
    """
    if registration.status != RegistrationStatus.CONFIRMED:
        raise BusinessRuleError("Tickets are sent once the registration is confirmed (paid).")
    event = db.get_one(Event, registration.event_id)
    attendees = list(
        db.scalars(
            select(Attendee)
            .where(Attendee.registration_id == registration.id)
            .order_by(Attendee.created_at, Attendee.full_name)
        )
    )
    rows = ticket_rows(db, attendees)
    org = get_org(db)
    signature = f"\n\n{org.short_name}"
    filename = f"tickets-{registration.reference}.pdf"
    sender.send(
        EmailMessage(
            category="event.tickets",
            to=registration.booker_email,
            subject=f"Your tickets: {event.title}",
            text=(
                f"Dear {registration.booker_name},\n\n"
                f"Your registration {registration.reference} for {event.title} is confirmed.\n\n"
                f"{_event_lines(event)}\n\n"
                f"Tickets (also attached as a PDF):\n{_ticket_lines(rows)}\n\n"
                "Each attendee shows their QR code at the registration desk."
                f"{signature}"
            ),
            attachments=(Attachment(filename, tickets_pdf(event, rows, org.short_name)),),
        )
    )
    sent = 1
    booker = registration.booker_email.casefold()
    for row in rows:
        email = row.attendee.email
        if not email or email.casefold() == booker:
            continue
        sender.send(
            EmailMessage(
                category="event.tickets",
                to=email,
                subject=f"Your ticket: {event.title}",
                text=(
                    f"Dear {row.attendee.full_name},\n\n"
                    f"{registration.booker_name} has registered you for {event.title}.\n\n"
                    f"{_event_lines(event)}\n\n"
                    f"Your ticket ({row.ticket_type.name}): {ticket_url(row.attendee.ticket_code)}\n\n"
                    "Show the QR code (attached, or on the ticket page) at the registration desk."
                    f"{signature}"
                ),
                attachments=(
                    Attachment(
                        f"ticket-{row.attendee.ticket_code}.pdf",
                        tickets_pdf(event, [row], org.short_name),
                    ),
                ),
            )
        )
        sent += 1
    registration.tickets_sent_at = at or utcnow()
    return sent


def confirmed_without_tickets(db: Session, event_id: uuid.UUID) -> list[Registration]:
    return list(
        db.scalars(
            select(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status == RegistrationStatus.CONFIRMED,
                Registration.tickets_sent_at.is_(None),
            )
            .order_by(Registration.created_at)
        )
    )
