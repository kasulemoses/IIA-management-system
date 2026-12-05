"""Write a report to Excel (one sheet per table) or PDF (landscape A4)."""

import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.clock import format_local, utcnow
from app.modules.reports.model import Column, Kind, Report, Section, Value
from app.modules.settings.models import OrganisationSettings

NAVY_HEX = "17365D"
NAVY = colors.HexColor(f"#{NAVY_HEX}")
MUTED = colors.HexColor("#475569")
LIGHT = colors.HexColor("#EEF4FB")
RULE = colors.HexColor("#E2E8F0")


def display(value: Value, kind: Kind) -> str:
    if value is None or value == "":
        return "—"
    if kind == Kind.MONEY:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
        return f"{amount:,.0f}" if amount == amount.to_integral_value() else f"{amount:,.2f}"
    if kind == Kind.NUMBER and isinstance(value, int | Decimal):
        return f"{value:,}"
    if kind == Kind.PERCENT and isinstance(value, int | Decimal):
        return f"{value}%"
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return str(value)


def filename(report: Report, extension: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", f"{report.title} {report.period}").strip("-").lower()
    return f"{slug}.{extension}"


# --- Excel ----------------------------------------------------------------------------

_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor=NAVY_HEX)
_TOTAL_FONT = Font(bold=True)
_TITLE_FONT = Font(bold=True, size=14, color=NAVY_HEX)
_FORMATS = {
    Kind.MONEY: "#,##0.##",
    Kind.NUMBER: "#,##0",
    Kind.DATE: "dd mmm yyyy",
    Kind.PERCENT: '0"%"',
}


def _cell_value(value: Value) -> float | int | str | date | None:
    """Excel stores numbers as floats; exact amounts stay exact to the cent."""
    if isinstance(value, Decimal):
        return float(value)
    return value


def _sheet_title(title: str, taken: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "", title)[:31] or "Sheet"
    name, n = base, 2
    while name in taken:
        suffix = f" ({n})"
        name, n = base[: 31 - len(suffix)] + suffix, n + 1
    taken.add(name)
    return name


def _write_table(ws: Worksheet, start_row: int, columns: list[Column], section: Section) -> None:
    for c, col in enumerate(columns, start=1):
        cell = ws.cell(row=start_row, column=c, value=col.label)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    rows = [*section.rows, *([section.total] if section.total else [])]
    for r, row in enumerate(rows, start=start_row + 1):
        is_total = section.total is not None and r == start_row + len(rows)
        for c, col in enumerate(columns, start=1):
            cell = ws.cell(row=r, column=c, value=_cell_value(row.get(col.key)))
            if col.kind in _FORMATS:
                cell.number_format = _FORMATS[col.kind]
            if is_total:
                cell.font = _TOTAL_FONT
    for c, col in enumerate(columns, start=1):
        longest = max(
            [len(col.label)] + [len(display(row.get(col.key), col.kind)) for row in rows[:500]]
        )
        ws.column_dimensions[get_column_letter(c)].width = min(max(10, longest + 2), 60)
    ws.freeze_panes = f"A{start_row + 1}"


def to_xlsx(report: Report, org: OrganisationSettings) -> bytes:
    wb = Workbook()
    summary = wb.active
    if summary is None:  # a new workbook always has one sheet
        summary = wb.create_sheet()
    taken: set[str] = set()
    summary.title = _sheet_title("Summary", taken)
    summary["A1"] = f"{org.short_name}: {report.title}"
    summary["A1"].font = _TITLE_FONT
    summary["A2"] = report.period
    summary["A3"] = f"Produced {format_local(utcnow())}"
    row = 5
    for figure in report.figures:
        summary.cell(row=row, column=1, value=figure.label)
        cell = summary.cell(row=row, column=2, value=_cell_value(figure.value))
        if figure.kind in _FORMATS:
            cell.number_format = _FORMATS[figure.kind]
        if figure.note:
            summary.cell(row=row, column=3, value=figure.note)
        row += 1
    for note in report.notes:
        row += 1
        summary.cell(row=row, column=1, value=note)
    summary.column_dimensions["A"].width = 42
    summary.column_dimensions["B"].width = 20
    summary.column_dimensions["C"].width = 50

    for section in report.sections:
        ws = wb.create_sheet(_sheet_title(section.title, taken))
        ws["A1"] = section.title
        ws["A1"].font = Font(bold=True, size=12, color=NAVY_HEX)
        start = 3
        if section.note:
            ws["A2"] = section.note
        _write_table(ws, start, section.columns, section)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# --- PDF ------------------------------------------------------------------------------

_styles = getSampleStyleSheet()
BODY = ParagraphStyle("rbody", parent=_styles["Normal"], fontSize=8, leading=10)
HEAD = ParagraphStyle("rhead", parent=BODY, textColor=colors.white, fontName="Helvetica-Bold")
SMALL = ParagraphStyle("rsmall", parent=BODY, fontSize=8, textColor=MUTED)
TITLE = ParagraphStyle("rtitle", parent=BODY, fontSize=16, leading=20, textColor=NAVY)
H2 = ParagraphStyle("rh2", parent=BODY, fontSize=11, leading=14, textColor=NAVY, spaceBefore=8)
PAGE_WIDTH = landscape(A4)[0] - 30 * mm
# Relative widths: text columns get more room than numbers.
_WEIGHT = {Kind.TEXT: 3.0, Kind.DATE: 1.4, Kind.MONEY: 1.6, Kind.NUMBER: 1.0, Kind.PERCENT: 1.0}
PDF_ROW_LIMIT = 2000


BODY_RIGHT = ParagraphStyle("rbodyr", parent=BODY, alignment=2)
HEAD_RIGHT = ParagraphStyle("rheadr", parent=HEAD, alignment=2)
_NUMERIC = (Kind.MONEY, Kind.NUMBER, Kind.PERCENT)


def _p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def _figures_table(report: Report) -> Table:
    cells = [
        [_p(f.label, SMALL), _p(display(f.value, f.kind), H2), _p(f.note or "", SMALL)]
        for f in report.figures
    ]
    # Two figures per row.
    rows = []
    for i in range(0, len(cells), 2):
        pair = cells[i : i + 2]
        left = [pair[0][0], pair[0][1], pair[0][2]]
        right = [pair[1][0], pair[1][1], pair[1][2]] if len(pair) > 1 else [_p("")]
        rows.append([left, right])
    table = Table(rows, colWidths=[PAGE_WIDTH / 2] * 2)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white),
            ]
        )
    )
    return table


def _section_table(section: Section) -> Table:
    weights = [_WEIGHT[c.kind] for c in section.columns]
    widths = [PAGE_WIDTH * w / sum(weights) for w in weights]
    header = [_p(c.label, HEAD_RIGHT if c.kind in _NUMERIC else HEAD) for c in section.columns]
    body_rows = section.rows[:PDF_ROW_LIMIT]
    rows = [header] + [
        [
            _p(display(row.get(c.key), c.kind), BODY_RIGHT if c.kind in _NUMERIC else BODY)
            for c in section.columns
        ]
        for row in body_rows
    ]
    if section.total:
        total = section.total
        rows.append(
            [
                Paragraph(
                    f"<b>{escape(display(total[c.key], c.kind))}</b>",
                    BODY_RIGHT if c.kind in _NUMERIC else BODY,
                )
                if c.key in total
                else ""
                for c in section.columns
            ]
        )
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if section.total:
        style.append(("BACKGROUND", (0, -1), (-1, -1), LIGHT))

    table.setStyle(TableStyle(style))
    return table


def to_pdf(report: Report, org: OrganisationSettings) -> bytes:
    story: list[object] = [
        _p(f"{org.short_name}: {report.title}", TITLE),
        _p(f"{report.period} · produced {format_local(utcnow())}", SMALL),
        Spacer(1, 6),
    ]
    if report.figures:
        story += [_figures_table(report), Spacer(1, 6)]
    for note in report.notes:
        story.append(_p(note, SMALL))
    for section in report.sections:
        heading: list[object] = [_p(section.title, H2)]
        if section.note:
            heading.append(_p(section.note, SMALL))
        if not section.rows:
            story.append(KeepTogether([*heading, _p(section.empty, SMALL)]))
            continue
        story += [*heading, Spacer(1, 3), _section_table(section)]
        if len(section.rows) > PDF_ROW_LIMIT:
            story.append(
                _p(
                    f"Only the first {PDF_ROW_LIMIT:,} of {len(section.rows):,} rows are printed. "
                    "Download the Excel file for all of them.",
                    SMALL,
                )
            )
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"{report.title}, {report.period}",
        author=org.short_name,
    )
    doc.build(story)
    return buffer.getvalue()
