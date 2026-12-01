"""Shared helpers for importing spreadsheets saved as CSV (statements, member lists)."""

import csv
import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.errors import BusinessRuleError

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000

# Day-first formats first: Ugandan spreadsheets write 05/12/2026 for 5 December.
DATE_FORMATS = (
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
    "%d %B %Y",
    "%d-%b-%y",
    "%d.%m.%Y",
)


def decode(content: bytes) -> str:
    if len(content) > MAX_FILE_BYTES:
        raise BusinessRuleError("The file is larger than 5 MB. Split it and try again.")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BusinessRuleError("The file could not be read as text. Save it as CSV and try again.")


def read_csv(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    """Header names and rows (values stripped). Detects comma, semicolon or tab."""
    text = decode(content)
    try:
        dialect: Any = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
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
        cleaned = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
        if any(cleaned.values()):  # skip completely blank lines
            rows.append(cleaned)
    return headers, rows


def suggest_mapping(
    headers: Sequence[str], fields: Sequence[str], hints: Mapping[str, Sequence[str]]
) -> dict[str, str | None]:
    """Guess which column holds each field, by header words (each column used once)."""
    lowered = {h: h.lower().replace("_", " ") for h in headers}
    used: set[str] = set()
    mapping: dict[str, str | None] = {}
    for field in fields:
        choice = None
        for hint in hints.get(field, ()):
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


def validate_mapping(
    headers: Sequence[str],
    mapping: Mapping[str, Any],
    fields: Sequence[str],
    required: Sequence[str],
    labels: Mapping[str, str] | None = None,
) -> dict[str, str | None]:
    clean: dict[str, str | None] = {}
    for field in fields:
        column = mapping.get(field) or None
        if column is not None and column not in headers:
            raise BusinessRuleError(f"Column {column!r} (for {field}) is not in the file.")
        clean[field] = column
    missing = [labels.get(f, f) if labels else f for f in required if not clean[f]]
    if missing:
        raise BusinessRuleError("Choose the column for: " + ", ".join(missing))
    return clean


@dataclass(frozen=True)
class Preview:
    headers: list[str]
    sample: list[dict[str, str]]
    suggested_mapping: dict[str, str | None]
    row_count: int


def preview(content: bytes, fields: Sequence[str], hints: Mapping[str, Sequence[str]]) -> Preview:
    headers, rows = read_csv(content)
    return Preview(
        headers=headers,
        sample=rows[:5],
        suggested_mapping=suggest_mapping(headers, fields, hints),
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
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None
