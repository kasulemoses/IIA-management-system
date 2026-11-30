"""Invoice and receipt PDFs (ReportLab, pure Python, works on serverless hosts).

Documents are rendered from stored data each time, so a reprint is always
identical to the original.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.clock import local_time
from app.modules.billing.models import Invoice, InvoiceLine, Payment, Receipt
from app.modules.billing.money import format_amount
from app.modules.settings.models import OrganisationSettings

NAVY = colors.HexColor("#17365D")
MUTED = colors.HexColor("#475569")
LIGHT = colors.HexColor("#EEF4FB")

METHOD_LABELS = {
    "mtn_mobile_money": "MTN Mobile Money",
    "airtel_money": "Airtel Money",
    "bank_transfer": "Bank transfer",
    "cash": "Cash",
    "cheque": "Cheque",
    "card": "Card",
    "other": "Other",
}

_styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=_styles["Normal"], fontSize=9, leading=12)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10, textColor=MUTED)
TITLE = ParagraphStyle(
    "title", parent=BODY, fontSize=18, leading=22, textColor=NAVY, alignment=TA_RIGHT
)
ORG = ParagraphStyle("org", parent=BODY, fontSize=13, leading=16, textColor=NAVY)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)


def _p(text: str | None, style: ParagraphStyle = BODY) -> Paragraph:
    """Escaped paragraph; newlines become line breaks."""
    return Paragraph(escape(text or "").replace("\n", "<br/>"), style)


def _date(value: date | None) -> str:
    return value.strftime("%d %b %Y") if value else "—"


def _datetime(value: datetime | None) -> str:
    return local_time(value).strftime("%d %b %Y %H:%M") if value else "—"


def _facts_style(facts: list[tuple[str, str]]) -> list[Paragraph]:
    return [Paragraph(f"<b>{escape(k)}:</b> {escape(v)}", RIGHT) for k, v in facts]


def _header_table(org: OrganisationSettings, title: str, facts: list[tuple[str, str]]) -> Table:
    org_lines = [org.address, org.phone, org.email, org.website]
    left: list[object] = [_p(org.legal_name, ORG), _p("\n".join(x for x in org_lines if x), SMALL)]
    if org.tin:
        left.append(_p(f"TIN: {org.tin}", SMALL))
    right: list[object] = [_p(title, TITLE), Spacer(1, 4), *_facts_style(facts)]
    table = Table([[left, right]], colWidths=[100 * mm, 74 * mm])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def _party(label: str, lines: Sequence[str | None]) -> list[object]:
    return [_p(label, SMALL), _p("\n".join(x for x in lines if x))]


def _grid(rows: list[list[object]], widths: list[float], money_cols: Sequence[int]) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#E2E8F0")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    style += [("ALIGN", (c, 0), (c, -1), "RIGHT") for c in money_cols]
    table.setStyle(TableStyle(style))
    return table


def _totals(rows: list[tuple[str, str]], bold_last: bool = True) -> Table:
    table = Table(rows, colWidths=[40 * mm, 40 * mm], hAlign="RIGHT")
    style = [
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
    ]
    if bold_last:
        style += [
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, -1), (-1, -1), LIGHT),
        ]
    table.setStyle(TableStyle(style))
    return table


def _build(story: list[object], title: str) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=title,
        author="IIA Uganda",
    )
    doc.build(story)
    return buffer.getvalue()


def invoice_pdf(org: OrganisationSettings, invoice: Invoice, lines: Sequence[InvoiceLine]) -> bytes:
    c = invoice.currency
    title = "INVOICE" if invoice.status != "draft" else "DRAFT INVOICE"
    facts = [
        ("Invoice no.", invoice.number or "Not yet issued"),
        ("Date", _date(invoice.issue_date)),
        ("Due", _date(invoice.due_date)),
    ]
    if invoice.status == "void":
        facts.append(("Status", "VOID"))
    story: list[object] = [_header_table(org, title, facts), Spacer(1, 10 * mm)]
    story += _party(
        "BILL TO",
        [
            invoice.customer_name,
            invoice.customer_address,
            invoice.customer_email,
            invoice.customer_phone,
            f"TIN: {invoice.customer_tin}" if invoice.customer_tin else None,
            f"Ref: {invoice.customer_reference}" if invoice.customer_reference else None,
        ],
    )
    story.append(Spacer(1, 6 * mm))

    rows: list[list[object]] = [["Description", "Qty", "Unit price", "Amount"]]
    for line in lines:
        rows.append(
            [
                _p(line.description),
                f"{line.quantity.normalize():f}",
                format_amount(line.unit_price, c),
                format_amount(line.line_total, c),
            ]
        )
    story.append(_grid(rows, [92 * mm, 16 * mm, 33 * mm, 33 * mm], money_cols=(1, 2, 3)))
    story.append(Spacer(1, 4 * mm))
    totals = [("Subtotal", format_amount(invoice.subtotal, c))]
    if invoice.tax_total:
        totals.append(("Tax", format_amount(invoice.tax_total, c)))
    totals.append(("Total", format_amount(invoice.total, c)))
    if invoice.amount_paid:
        totals += [
            ("Paid", format_amount(invoice.amount_paid, c)),
            ("Balance due", format_amount(invoice.balance, c)),
        ]
    story.append(_totals(totals))

    if org.payment_instructions:
        story += [Spacer(1, 8 * mm), _p("HOW TO PAY", SMALL), _p(org.payment_instructions)]
    reference = invoice.number or "your invoice number"
    story += [
        Spacer(1, 3 * mm),
        _p(f"Please quote {reference} as the payment reference.", SMALL),
    ]
    if invoice.notes:
        story += [Spacer(1, 4 * mm), _p("NOTES", SMALL), _p(invoice.notes)]
    if org.invoice_footer:
        story += [Spacer(1, 8 * mm), _p(org.invoice_footer, SMALL)]
    return _build(story, f"Invoice {invoice.number or 'draft'}")


@dataclass(frozen=True)
class ReceiptLine:
    invoice_number: str | None
    description: str
    amount: Decimal


def receipt_pdf(
    org: OrganisationSettings,
    receipt: Receipt,
    payment: Payment,
    lines: Sequence[ReceiptLine],
    *,
    received_from: str,
    confirmed_by: str | None,
) -> bytes:
    c = payment.currency
    facts = [
        ("Receipt no.", receipt.number),
        ("Date", _datetime(receipt.issued_at)),
    ]
    if receipt.voided_at:
        facts.append(("Status", "VOID - payment reversed"))
    story: list[object] = [_header_table(org, "OFFICIAL RECEIPT", facts), Spacer(1, 10 * mm)]
    story += _party("RECEIVED FROM", [received_from, payment.payer_phone])
    story.append(Spacer(1, 6 * mm))

    rows: list[list[object]] = [["Invoice", "For", "Amount"]]
    for line in lines:
        rows.append(
            [line.invoice_number or "—", _p(line.description), format_amount(line.amount, c)]
        )
    allocated = sum((line.amount for line in lines), Decimal(0))
    if payment.amount > allocated:
        rows.append(
            [
                "—",
                _p("Credit on account (unallocated)"),
                format_amount(payment.amount - allocated, c),
            ]
        )
    story.append(_grid(rows, [36 * mm, 105 * mm, 33 * mm], money_cols=(2,)))
    story.append(Spacer(1, 4 * mm))
    story.append(_totals([("Amount received", format_amount(payment.amount, c))]))

    details: list[tuple[str, str]] = [
        ("Payment method", METHOD_LABELS.get(payment.method, payment.method)),
        ("Transaction ID / reference", payment.external_reference or "—"),
        ("Date received", _date(payment.received_on)),
        ("Confirmed by", confirmed_by or "—"),
    ]
    detail_rows: list[list[object]] = [["Payment details", ""]]
    detail_rows += [[label, value] for label, value in details]
    story += [
        Spacer(1, 8 * mm),
        _grid(detail_rows, [60 * mm, 114 * mm], ()),
    ]
    story += [
        Spacer(1, 10 * mm),
        _p("Thank you. This receipt was generated electronically.", SMALL),
    ]
    return _build(story, f"Receipt {receipt.number}")
