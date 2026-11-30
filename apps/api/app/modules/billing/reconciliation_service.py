"""Import MTN / Airtel / bank statements (CSV) and match them to payments.

Finance downloads a statement as CSV and uploads it. Each money-in line is
stored once (re-uploading the same statement is safe), then:

- if a payment with the same transaction ID exists → matched, payment marked
  as verified on the statement;
- else if the reference/narration mentions an open invoice number → suggested
  invoice, ready to turn into a payment with one click;
- else → unmatched, listed for Finance to resolve.
"""

import csv
import io
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.billing import payment_service
from app.modules.billing.invoice_service import find_open_invoice_by_number, get_invoice
from app.modules.billing.models import (
    Payment,
    PaymentMethod,
    PaymentSource,
    PaymentStatus,
    StatementImport,
    StatementLine,
    StatementLineStatus,
    StatementSource,
)
from app.modules.billing.money import format_amount, q
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000
FIELDS = ("date", "amount", "reference", "payer_name", "payer_phone", "narration")
REQUIRED_FIELDS = ("date", "amount")

SOURCE_METHOD = {
    StatementSource.MTN: PaymentMethod.MTN_MOBILE_MONEY,
    StatementSource.AIRTEL: PaymentMethod.AIRTEL_MONEY,
    StatementSource.BANK: PaymentMethod.BANK_TRANSFER,
}

# Header words that usually identify each field (lower-case, compared by "contains").
_HINTS: dict[str, tuple[str, ...]] = {
    "date": ("transaction date", "trans date", "value date", "date"),
    "amount": ("credit", "amount", "deposit", "money in", "paid in"),
    "reference": (
        "transaction id",
        "txn id",
        "trans id",
        "external id",
        "reference",
        "ref",
        "receipt",
    ),
    "payer_name": ("from name", "sender", "payer", "name"),
    "payer_phone": ("msisdn", "from number", "phone", "mobile"),
    "narration": ("narration", "description", "details", "remarks", "message", "particulars"),
}

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%Y",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d-%m-%Y",
    "%d-%m-%Y %H:%M:%S",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%b-%y",
    "%d.%m.%Y",
)


def _decode(content: bytes) -> str:
    if len(content) > MAX_FILE_BYTES:
        raise BusinessRuleError("The file is larger than 5 MB. Split the statement and try again.")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BusinessRuleError("The file could not be read as text. Save it as CSV and try again.")


def _read(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = [h.strip() for h in (reader.fieldnames or []) if h and h.strip()]
    if not headers:
        raise BusinessRuleError("The file has no header row.")
    rows = []
    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            raise BusinessRuleError(
                f"The file has more than {MAX_ROWS:,} rows. Split it and try again."
            )
        rows.append({(k or "").strip(): (v or "").strip() for k, v in row.items() if k})
    return headers, rows


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    lowered = {h: h.lower() for h in headers}
    used: set[str] = set()
    mapping: dict[str, str | None] = {}
    for field in FIELDS:
        choice = None
        for hint in _HINTS[field]:
            for header, low in lowered.items():
                if header not in used and hint in low:
                    choice = header
                    break
            if choice:
                break
        if choice:
            used.add(choice)
        mapping[field] = choice
    return mapping


@dataclass(frozen=True)
class Preview:
    headers: list[str]
    sample: list[dict[str, str]]
    suggested_mapping: dict[str, str | None]
    row_count: int


def preview(content: bytes) -> Preview:
    headers, rows = _read(content)
    return Preview(
        headers=headers,
        sample=rows[:5],
        suggested_mapping=suggest_mapping(headers),
        row_count=len(rows),
    )


def parse_amount(raw: str) -> Decimal | None:
    cleaned = re.sub(r"[^\d.,\-()]", "", raw or "")
    if not cleaned:
        return None
    negative = cleaned.startswith("-") or (cleaned.startswith("(") and cleaned.endswith(")"))
    cleaned = cleaned.strip("-()").replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return -value if negative else value


def parse_date(raw: str) -> date | None:
    value = (raw or "").strip()
    if not value:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


_INVOICE_NO = re.compile(r"\b([A-Z]{2,10}-\d{4}-\d{3,})\b", re.IGNORECASE)


def _find_invoice_number(*texts: str | None) -> str | None:
    for text in texts:
        if text and (m := _INVOICE_NO.search(text)):
            return m.group(1).upper()
    return None


def _validate_mapping(headers: list[str], mapping: dict[str, Any]) -> dict[str, str | None]:
    clean: dict[str, str | None] = {}
    for field in FIELDS:
        column = mapping.get(field) or None
        if column is not None and column not in headers:
            raise BusinessRuleError(f"Column {column!r} (for {field}) is not in the file.")
        clean[field] = column
    missing = [f for f in REQUIRED_FIELDS if not clean[f]]
    if missing:
        raise BusinessRuleError("Choose the column for: " + ", ".join(missing))
    return clean


def import_statement(
    db: Session,
    *,
    actor: Principal,
    source: StatementSource,
    filename: str,
    content: bytes,
    mapping: dict[str, Any],
    meta: RequestMeta,
) -> StatementImport:
    headers, rows = _read(content)
    columns = _validate_mapping(headers, mapping)
    batch = StatementImport(
        source=source,
        filename=filename[:255],
        column_mapping=columns,
        row_count=len(rows),
        uploaded_by_id=actor.user.id,
    )
    db.add(batch)
    db.flush()

    method = SOURCE_METHOD[source]
    seen_refs: set[str] = set()
    for number, row in enumerate(rows, start=2):  # row 1 is the header

        def col(field: str, _row: dict[str, str] = row) -> str | None:
            name = columns[field]
            return (_row.get(name) or None) if name else None

        amount = parse_amount(col("amount") or "")
        tx_date = parse_date(col("date") or "")
        reference = col("reference")
        line = StatementLine(
            import_id=batch.id,
            source=source,
            line_number=number,
            transaction_date=tx_date,
            amount=q(amount) if amount is not None else None,
            reference=reference,
            payer_name=col("payer_name"),
            payer_phone=col("payer_phone"),
            narration=col("narration"),
            raw=row,
            status=StatementLineStatus.UNMATCHED,
        )
        already_imported = False
        if reference:
            already_imported = (
                reference.lower() in seen_refs
                or db.scalar(
                    select(StatementLine.id).where(
                        StatementLine.source == source,
                        StatementLine.reference == reference,
                        StatementLine.status != StatementLineStatus.DUPLICATE,
                    )
                )
                is not None
            )
        if reference:
            seen_refs.add(reference.lower())
        # Duplicates first: a line seen before (even one ignored last time) is never re-processed.
        if already_imported:
            line.status = StatementLineStatus.DUPLICATE
            batch.duplicate_count += 1
        elif amount is None or amount <= 0:
            line.status = StatementLineStatus.IGNORED
            line.error = "Not a money-in line." if amount is not None else "No amount."
        elif tx_date is None:
            line.status = StatementLineStatus.IGNORED
            line.error = f"Unrecognised date {col('date')!r}."
        else:
            batch.credit_count += 1
            if reference:
                payment = payment_service.find_by_reference(db, method, reference)
                if payment is not None:
                    line.status = StatementLineStatus.MATCHED
                    line.payment_id = payment.id
                    payment.statement_verified = True
                    batch.matched_count += 1
            if line.status == StatementLineStatus.UNMATCHED:
                number_found = _find_invoice_number(reference, line.narration)
                if number_found and (invoice := find_open_invoice_by_number(db, number_found)):
                    line.suggested_invoice_id = invoice.id
        db.add(line)
    db.flush()
    audit.record(
        db,
        action="billing.statement_imported",
        summary=(
            f"Imported {source.upper()} statement {filename}: {batch.credit_count} payments in, "
            f"{batch.matched_count} matched, {batch.duplicate_count} already imported"
        ),
        actor=actor.user,
        meta=meta,
        entity_type="statement_import",
        entity_id=batch.id,
    )
    return batch


def get_line(db: Session, line_id: uuid.UUID, *, lock: bool = False) -> StatementLine:
    stmt = select(StatementLine).where(StatementLine.id == line_id)
    if lock:
        stmt = stmt.with_for_update()
    line = db.scalar(stmt)
    if line is None:
        raise NotFoundError("Statement line not found.")
    return line


def _require_unmatched(line: StatementLine) -> None:
    if line.status != StatementLineStatus.UNMATCHED:
        raise ConflictError(f"This line is already {line.status}.")


def create_payment_from_line(
    db: Session,
    *,
    actor: Principal,
    line_id: uuid.UUID,
    allocations: list[payment_service.AllocationInput],
    sender: Any,
    meta: RequestMeta,
) -> Payment:
    """The statement proves the money arrived, so the payment is confirmed at once."""
    line = get_line(db, line_id, lock=True)
    _require_unmatched(line)
    assert line.amount is not None and line.transaction_date is not None  # noqa: S101
    payment = payment_service.record_payment(
        db,
        actor=actor.user,
        data=payment_service.PaymentInput(
            method=SOURCE_METHOD[StatementSource(line.source)],
            amount=line.amount,
            received_on=line.transaction_date,
            payer_name=line.payer_name,
            payer_phone=line.payer_phone,
            external_reference=line.reference or f"STMT-{line.id}",
            notes=line.narration,
            allocations=allocations,
        ),
        meta=meta,
        source=PaymentSource.STATEMENT,
    )
    payment.statement_verified = True
    line.status = StatementLineStatus.MATCHED
    line.payment_id = payment.id
    db.execute(
        update(StatementImport)
        .where(StatementImport.id == line.import_id)
        .values(matched_count=StatementImport.matched_count + 1)
    )
    payment_service.confirm_payment(
        db,
        actor=actor,
        payment_id=payment.id,
        sender=sender,
        meta=meta,
        skip_second_person_check=True,
    )
    return payment


def match_line_to_payment(
    db: Session, *, actor: Principal, line_id: uuid.UUID, payment_id: uuid.UUID, meta: RequestMeta
) -> StatementLine:
    line = get_line(db, line_id, lock=True)
    _require_unmatched(line)
    payment = payment_service.get_payment(db, payment_id, lock=True)
    if payment.status in (PaymentStatus.REJECTED, PaymentStatus.REVERSED):
        raise BusinessRuleError(f"That payment is {payment.status}.")
    if line.amount != payment.amount:
        raise BusinessRuleError(
            f"Amounts differ: statement {format_amount(line.amount or Decimal(0))}, "
            f"payment {format_amount(payment.amount)}."
        )
    already = db.scalar(select(StatementLine.id).where(StatementLine.payment_id == payment.id))
    if already:
        raise ConflictError("That payment is already matched to another statement line.")
    line.status = StatementLineStatus.MATCHED
    line.payment_id = payment.id
    payment.statement_verified = True
    db.execute(
        update(StatementImport)
        .where(StatementImport.id == line.import_id)
        .values(matched_count=StatementImport.matched_count + 1)
    )
    audit.record(
        db,
        action="billing.statement_line_matched",
        summary=f"Matched statement line {line.reference or line.line_number} to a recorded payment",
        actor=actor.user,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
    )
    return line


def ignore_line(
    db: Session, *, actor: Principal, line_id: uuid.UUID, reason: str, meta: RequestMeta
) -> StatementLine:
    line = get_line(db, line_id, lock=True)
    _require_unmatched(line)
    line.status = StatementLineStatus.IGNORED
    line.error = reason
    audit.record(
        db,
        action="billing.statement_line_ignored",
        summary=f"Ignored statement line {line.reference or line.line_number}: {reason}",
        actor=actor.user,
        meta=meta,
        entity_type="statement_import",
        entity_id=line.import_id,
    )
    return line


def query_imports() -> Select[StatementImport]:
    return select(StatementImport).order_by(StatementImport.uploaded_at.desc())


@dataclass(frozen=True)
class LineFilters:
    import_id: uuid.UUID | None = None
    status: StatementLineStatus | None = None


def query_lines(filters: LineFilters) -> Select[StatementLine]:
    stmt = select(StatementLine).order_by(
        StatementLine.transaction_date.desc(), StatementLine.line_number
    )
    if filters.import_id:
        stmt = stmt.where(StatementLine.import_id == filters.import_id)
    if filters.status:
        stmt = stmt.where(StatementLine.status == filters.status)
    return stmt


def suggested_invoice_number(db: Session, line: StatementLine) -> str | None:
    if line.suggested_invoice_id is None:
        return None
    return get_invoice(db, line.suggested_invoice_id).number


def currency(db: Session) -> str:
    return get_org(db).currency
