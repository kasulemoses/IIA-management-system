"""The certificate of attendance PDF (landscape A4, one page)."""

from decimal import Decimal
from io import BytesIO

from reportlab.graphics import renderPDF
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from app.core.clock import local_time
from app.modules.cpd.models import AttendanceCertificate
from app.modules.events.models import Event, EventMode
from app.modules.events.tickets import _qr_drawing
from app.modules.settings.models import OrganisationSettings

NAVY = colors.HexColor("#17365D")
GOLD = colors.HexColor("#B08D3C")
MUTED = colors.HexColor("#475569")
DASH = "\u2013"


def hours_text(hours: Decimal | None) -> str:
    if not hours:
        return ""
    return f"{format_hours(hours)} CPD hour{'' if hours == 1 else 's'}"


def format_hours(hours: Decimal) -> str:
    """2.0 -> '2', 1.5 -> '1.5', 10.0 -> '10'."""
    return f"{hours.normalize():f}"


def event_dates(event: Event) -> str:
    start, end = local_time(event.starts_at).date(), local_time(event.ends_at).date()
    if start == end:
        return start.strftime("%d %B %Y").lstrip("0")
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}{DASH}{end.day} {end:%B %Y}"
    if start.year == end.year:
        return f"{start.day} {start:%B} {DASH} {end.day} {end:%B %Y}"
    return f"{start.day} {start:%B %Y} {DASH} {end.day} {end:%B %Y}"


def _fit(text: str, font: str, size: float, width: float, minimum: float = 10) -> float:
    while size > minimum and stringWidth(text, font, size) > width:
        size -= 0.5
    return size


def _centred(c: Canvas, text: str, y: float, font: str, size: float, width: float) -> None:
    size = _fit(text, font, size, width)
    c.setFont(font, size)
    c.drawCentredString(A4[1] / 2, y, text)


def _footer(
    c: Canvas, org: OrganisationSettings, cert: AttendanceCertificate, verify_url: str
) -> None:
    page_w = landscape(A4)[0]
    # Signature, bottom left.
    base = 30 * mm
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.5)
    c.line(30 * mm, base + 8 * mm, 100 * mm, base + 8 * mm)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(30 * mm, base + 3 * mm, org.letter_signatory_name or "")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(30 * mm, base - 2 * mm, org.letter_signatory_title or "")
    c.drawString(30 * mm, base - 7 * mm, f"Issued {local_time(cert.issued_at):%d %B %Y}")

    # Verification, bottom right.
    size = 26 * mm
    x = page_w - 30 * mm - size
    renderPDF.draw(_qr_drawing(verify_url, size), c, x, base - 8 * mm)
    c.setFont("Helvetica", 8)
    c.drawRightString(x - 3 * mm, base + 10 * mm, f"Certificate {cert.number}")
    c.drawRightString(x - 3 * mm, base + 5 * mm, f"Verification code {cert.verify_code}")
    c.drawRightString(x - 3 * mm, base, "Scan the code to check this certificate")


def certificate_pdf(
    org: OrganisationSettings, event: Event, cert: AttendanceCertificate, verify_url: str
) -> bytes:
    buffer = BytesIO()
    page_w, page_h = landscape(A4)
    c = Canvas(buffer, pagesize=landscape(A4))
    c.setTitle(f"Certificate of attendance {cert.number}")
    c.setAuthor(org.short_name)

    # Frame: a navy outer rule and a thin gold inner rule.
    c.setStrokeColor(NAVY)
    c.setLineWidth(3)
    c.rect(10 * mm, 10 * mm, page_w - 20 * mm, page_h - 20 * mm)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.8)
    c.rect(14 * mm, 14 * mm, page_w - 28 * mm, page_h - 28 * mm)

    width = page_w - 60 * mm
    c.setFillColor(NAVY)
    _centred(c, org.legal_name.upper(), page_h - 34 * mm, "Helvetica-Bold", 14, width)
    c.setFillColor(GOLD)
    _centred(c, "CERTIFICATE OF ATTENDANCE", page_h - 52 * mm, "Helvetica-Bold", 28, width)

    c.setFillColor(MUTED)
    _centred(c, "This is to certify that", page_h - 70 * mm, "Times-Italic", 15, width)
    c.setFillColor(NAVY)
    _centred(c, cert.name, page_h - 86 * mm, "Times-Bold", 30, width)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.6)
    c.line(page_w / 2 - 80 * mm, page_h - 90 * mm, page_w / 2 + 80 * mm, page_h - 90 * mm)

    c.setFillColor(MUTED)
    _centred(c, "attended", page_h - 101 * mm, "Times-Italic", 15, width)
    c.setFillColor(NAVY)
    _centred(c, event.title, page_h - 115 * mm, "Helvetica-Bold", 20, width)
    y = page_h - 125 * mm
    if event.theme:
        c.setFillColor(MUTED)
        _centred(c, event.theme, y, "Helvetica-Oblique", 11, width)
        y -= 7 * mm
    where = "online" if event.mode == EventMode.ONLINE else (event.venue_name or "")
    c.setFillColor(colors.black)
    _centred(c, ", ".join(p for p in (event_dates(event), where) if p), y, "Helvetica", 12, width)
    hours = hours_text(cert.cpd_hours)
    if hours:
        c.setFillColor(NAVY)
        _centred(c, f"Awarded {hours}", y - 9 * mm, "Helvetica-Bold", 13, width)

    _footer(c, org, cert, verify_url)
    c.showPage()
    c.save()
    return buffer.getvalue()
