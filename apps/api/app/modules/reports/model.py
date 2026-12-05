"""A report is a title, a period, some headline figures and some tables.

Every report is built once in this shape and then shown on screen, written to
Excel or printed to PDF, so the three always agree.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Union

from app.core.clock import local_zone

Value = Union[str, int, Decimal, date, None]  # noqa: UP007 - used at runtime


class Kind(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    MONEY = "money"
    DATE = "date"
    PERCENT = "percent"


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    kind: Kind = Kind.TEXT


@dataclass(frozen=True)
class Figure:
    label: str
    value: Value
    kind: Kind = Kind.NUMBER
    note: str | None = None


@dataclass
class Section:
    title: str
    columns: list[Column]
    rows: list[dict[str, Value]] = field(default_factory=list)
    total: dict[str, Value] | None = None
    note: str | None = None
    empty: str = "Nothing in this period."


@dataclass
class Report:
    key: str
    title: str
    period: str
    figures: list[Figure] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Period:
    """Inclusive Kampala calendar dates."""

    start: date
    end: date

    @property
    def label(self) -> str:
        if self.start.day == 1 and self.end == month_end(self.start):
            return self.start.strftime("%B %Y")
        return f"{self.start:%-d %b %Y} \u2013 {self.end:%-d %b %Y}"

    @property
    def starts_at(self) -> datetime:
        return datetime.combine(self.start, time.min, tzinfo=local_zone())

    @property
    def ends_before(self) -> datetime:
        """First instant after the period."""
        return datetime.combine(self.end + timedelta(days=1), time.min, tzinfo=local_zone())


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def month_period(year: int, month: int) -> Period:
    start = date(year, month, 1)
    return Period(start, month_end(start))


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)
